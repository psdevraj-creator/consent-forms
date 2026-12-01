"""Read an RCR radiotherapy consent form.

The RCR layout is a three-column table, unlike the CRUK forms:

    band label (x ≈ 40)  |  checkbox (x ≈ 141)  |  description (x ≈ 155)

The left column carries a frequency band ("Expected", "50%-100%", "Common", "10%-50%",
"Less common", "Rare", "Specific risks to you from your treatment"); the right column has one
checkbox per side effect, followed by its wording, which usually wraps over two or three lines.

This module turns that into the same structure the SACT importer produces, so the same
verifiers and the same PDF overlay apply unchanged.

    python tools/rt_extract.py <form id>     # print what would be imported
"""

from __future__ import annotations

import itertools
import pathlib
import re
import sys
import warnings

warnings.filterwarnings("ignore")
sys.path.insert(0, str(pathlib.Path(__file__).parent))

import pdfplumber

ROOT = pathlib.Path(__file__).resolve().parent.parent
RT = ROOT / "sources" / "rt"

LABEL_MAX_X = 130.0  # everything left of this is the band column
TEXT_MIN_X = 152.0  # descriptions start here, just right of the checkbox
BOX_MIN_X, BOX_MAX_X = 132.0, 160.0
BOX_MIN_SIZE, BOX_MAX_SIZE = 7.0, 13.0
PERCENT = re.compile(r"%|less than|more than", re.IGNORECASE)
SPLIT_CAPITAL = re.compile(r"\b([A-Z]) ([a-z])")
FOOTER = re.compile(
    r"patient initials|to be retained|date of issue|check www|the royal college|page \d|"
    r"continued on the next",
    re.IGNORECASE,
)
# Lines that close the table rather than name a side effect. A band picking one of these up is
# a blank write-in row or the signature line beneath the table, never a side effect.
CLOSING = re.compile(
    r"^(i confirm|i have had the above|other side effects|please state|other, please|"
    r"to be retained|patient initials)",
    re.IGNORECASE,
)


def lines_of(words: list[dict], tolerance: float = 2.2) -> list[dict]:
    """Group words into printed lines by baseline, then order each line left to right.

    Grouping by `bottom` rather than `top` matters here: the RCR forms mix font sizes on one
    line, so words on the same visual line have different tops and sorting by top scrambles
    the sentence.
    """
    rows: list[dict] = []
    for word in sorted(words, key=lambda w: (w["bottom"], w["x0"])):
        if rows and abs(word["bottom"] - rows[-1]["bottom"]) <= tolerance:
            rows[-1]["words"].append(word)
        else:
            rows.append({"bottom": word["bottom"], "words": [word]})
    for row in rows:
        row["words"].sort(key=lambda w: w["x0"])
        row["top"] = min(word["top"] for word in row["words"])
        row["x0"] = row["words"][0]["x0"]
        row["text"] = join_words(row["words"])
    return rows


def join_words(words: list[dict]) -> str:
    """Join a line's words, keeping the PDF's own spacing.

    Some RCR forms draw the first letter of a word slightly separately ("C hange"); the giveaway
    is a gap far smaller than a word space, so the join follows the measured gap rather than
    guessing from the letters.
    """
    text = ""
    previous: dict | None = None
    for word in words:
        if previous is not None:
            gap = word["x0"] - previous["x1"]
            text += word["text"] if gap < 1.0 else f" {word['text']}"
        else:
            text = word["text"]
        previous = word
    return re.sub(r"\s+", " ", text).strip()


def section_title(page: pdfplumber.page.Page) -> str:
    """The red section heading at the top of an RCR side-effect page."""
    words = page.extract_words(extra_attrs=["size"])
    head = [w for w in words if w["size"] >= 12.0 and w["top"] < 110.0]
    if not head:
        return ""
    return join_words(sorted(head, key=lambda w: w["x0"]))


def boxes_on(page: pdfplumber.page.Page) -> list[dict]:
    """The printed checkboxes in the side-effect table, one entry per box.

    Each box is drawn as two nested rectangles a fraction of a point apart; they are merged by
    vertical overlap so a side effect is not captured twice.
    """
    candidates = []
    for rect in page.rects:
        width = rect["x1"] - rect["x0"]
        height = rect["bottom"] - rect["top"]
        in_size = BOX_MIN_SIZE <= width <= BOX_MAX_SIZE and BOX_MIN_SIZE <= height <= BOX_MAX_SIZE
        if in_size and BOX_MIN_X <= rect["x0"] <= BOX_MAX_X:
            candidates.append(rect)
    candidates.sort(key=lambda rect: (rect["top"], rect["x0"]))

    merged: list[dict] = []
    for rect in candidates:
        if merged:
            last = merged[-1]
            same_column = abs(rect["x0"] - last["x0"]) < 3.0
            overlapping = abs(rect["top"] - last["top"]) < (BOX_MIN_SIZE / 2.0)
            if same_column and overlapping:
                last["top"] = min(last["top"], rect["top"])
                last["bottom"] = max(last["bottom"], rect["bottom"])
                last["x0"] = min(last["x0"], rect["x0"])
                last["x1"] = max(last["x1"], rect["x1"])
                continue
        merged.append(dict(rect))
    return merged


def band_blocks(labels: list[dict]) -> list[dict]:
    """Turn the left column into blocks: a band name, an optional frequency, and its range."""
    blocks: list[dict] = []
    for label in labels:
        text = label["text"]
        if PERCENT.search(text) and blocks:
            blocks[-1]["percent"] = text
            blocks[-1]["bottom"] = label["bottom"] + 40.0
            continue
        blocks.append({"name": text, "percent": "", "top": label["top"], "bottom": 10_000.0})
    return blocks


def band_at(blocks: list[dict], top: float) -> tuple[str, str]:
    """The band applying at a given vertical position."""
    name, percent = "Side effects", ""
    for block in blocks:
        if block["top"] <= top + 2.0:
            name, percent = block["name"], block["percent"]
    return name, percent


def column_centres(page: pdfplumber.page.Page) -> list[float]:
    """Distinct vertical columns of checkboxes, left to right."""
    xs = sorted(
        rect["x0"]
        for rect in page.rects
        if 7.0 <= rect["x1"] - rect["x0"] <= 13.0 and 7.0 <= rect["bottom"] - rect["top"] <= 13.0
        and rect["x0"] > 150.0
    )
    columns: list[float] = []
    for x in xs:
        if not columns or x - columns[-1] > 30.0:
            columns.append(x)
    return columns


def matrix_headers(
    page: pdfplumber.page.Page, columns: list[float], first_box_top: float
) -> dict[float, str]:
    """The band label printed in the header row above each matrix column."""
    words = page.extract_words()
    header_words = [
        w for w in words
        if first_box_top - 90.0 <= w["top"] < first_box_top - 3.0 and w["x0"] > 150.0
    ]
    headers: dict[float, str] = {}
    assigned: dict[float, list[dict]] = {column: [] for column in columns}
    for word in header_words:
        centre = (word["x0"] + word["x1"]) / 2.0
        column = min(columns, key=lambda c: abs(c - centre))
        assigned[column].append(word)
    for column, words in assigned.items():
        if not words:
            headers[column] = "Side effects"
            continue
        words.sort(key=lambda w: (w["bottom"], w["x0"]))
        headers[column] = " ".join(line["text"] for line in lines_of(words, tolerance=2.0)).strip()
    return headers


def finalise(entries: list[dict]) -> dict:
    """Group entries by heading, and number the ticks in the same order the items appear.

    The app pairs side effect *i* with tick *i*, so the two lists must be in one order. Grouping
    by heading reorders the items, so the ticks are renumbered to follow them.
    """
    order: list[str] = []
    for entry in entries:
        if entry["heading"] not in order:
            order.append(entry["heading"])

    groups: list[dict] = []
    ticks: list[dict] = []
    for heading in order:
        items = [entry for entry in entries if entry["heading"] == heading]
        groups.append({"heading": heading, "items": [entry["text"] for entry in items]})
        for entry in items:
            tick = dict(entry["tick"])
            tick["index"] = len(ticks)
            ticks.append(tick)
    return {"groups": groups, "side_effects": ticks}


def extract_matrix(pdf_path: pathlib.Path) -> dict:
    """Four-column forms: one symptom per row, one box per frequency band.

    The boxes sit on a grid, so the row a symptom belongs to is the band between the midpoints
    of the boxes above and below it — which holds however many lines the wording wraps over.
    """
    entries: list[dict] = []

    with pdfplumber.open(pdf_path) as pdf:
        for number, page in enumerate(pdf.pages, 1):
            columns = column_centres(page)
            if len(columns) < 3:
                continue
            section = section_title(page)
            # Only a side-effect table is read this way; the statement page also has boxes in
            # columns and must not be turned into symptoms.
            if not re.search(r"side[- ]effects", section, re.IGNORECASE):
                continue

            boxes = [
                rect for rect in page.rects
                if 7.0 <= rect["x1"] - rect["x0"] <= 13.0
                and 7.0 <= rect["bottom"] - rect["top"] <= 13.0
                and rect["x0"] > 150.0
                and rect["bottom"] < page.height - 55.0
            ]
            if not boxes:
                continue

            headers = matrix_headers(page, columns, min(b["top"] for b in boxes))

            # Row bands come from the table's own rules where they exist: a symptom can wrap
            # over three lines and its box may sit on the first line or in the middle of the
            # row, so neither spacing nor box-to-box boundaries hold on every form.
            rules = sorted(
                {
                    round(line["top"], 1)
                    for line in list(page.lines) + list(page.rects)
                    if abs(line["bottom"] - line["top"]) < 2.0
                    and line["x1"] - line["x0"] > 250.0
                    and 150.0 < line["top"] < page.height - 70.0
                }
            )
            if len(rules) >= 3:
                coarse = [(rules[i], rules[i + 1]) for i in range(len(rules) - 1)]
                coarse.append((rules[-1], page.height))
            else:
                row_starts = sorted({round(b["top"], 1) for b in boxes})
                coarse = [(max(0.0, start - 3.0), start) for start in row_starts]
                coarse.append((row_starts[-1], page.height))

            # A rule may bound a whole group rather than one symptom, so a band holding more
            # than one row of boxes is split again by those rows.
            bands: list[tuple[float, float]] = []
            for top, bottom in coarse:
                inside = sorted(
                    {
                        round(b["top"], 1)
                        for b in boxes
                        if top <= (b["top"] + b["bottom"]) / 2.0 < bottom
                    }
                )
                if len(inside) <= 1:
                    bands.append((top, bottom))
                    continue
                edges = [top, *[start - 3.0 for start in inside], bottom]
                bands.extend(itertools.pairwise(edges))

            symptom_words = [w for w in page.extract_words() if w["x0"] < columns[0] - 5.0]
            symptom_lines = lines_of(symptom_words)

            for top, bottom in bands:
                row_boxes = [
                    b for b in boxes if top <= (b["top"] + b["bottom"]) / 2.0 < bottom
                ]
                if not row_boxes:
                    continue
                text = " ".join(
                    line["text"]
                    for line in symptom_lines
                    if top <= (line["top"] + line["bottom"]) / 2.0 < bottom
                ).strip()
                # A group label can share the cell with the first symptom
                # ("General regardless of site: Tiredness"); the label is already implied by
                # the rows around it, so drop it rather than repeat it on every item.
                if ": " in text:
                    head, tail = text.split(": ", 1)
                    if len(head) < 60 and tail:
                        text = tail.strip()
                if not text or CLOSING.match(text):
                    continue
                for box in row_boxes:
                    column = min(columns, key=lambda c: abs(c - box["x0"]))
                    label = headers.get(column, "Side effects")
                    heading = f"{section} - {label}" if section else label
                    entries.append(
                        {
                            "heading": heading,
                            "text": text,
                            "tick": {
                                "page": number,
                                "box_x": round((box["x0"] + box["x1"]) / 2.0, 2),
                                "box_y": round(
                                    page.height - (box["top"] + box["bottom"]) / 2.0, 2
                                ),
                                "text_x": round(
                                    min((line["x0"] for line in symptom_lines), default=40.0), 2
                                ),
                                "y": round(page.height - box["top"] - 6.0, 2),
                                "band": heading,
                            },
                        }
                    )

    return finalise(entries)


def extract(pdf_path: pathlib.Path) -> dict:
    groups: dict[str, list[dict]] = {}
    ticks: list[dict] = []
    index = 0

    with pdfplumber.open(pdf_path) as pdf:
        for number, page in enumerate(pdf.pages, 1):
            words = page.extract_words()
            section = section_title(page)
            labels = lines_of([w for w in words if w["x0"] < LABEL_MAX_X])
            blocks = band_blocks(labels)
            body = lines_of([w for w in words if w["x0"] >= LABEL_MAX_X])
            boxes = boxes_on(page)

            for position, box in enumerate(boxes):
                start = box["top"] - 2.5
                stop = boxes[position + 1]["top"] - 2.5 if position + 1 < len(boxes) else 10_000.0
                chunk = [
                    line for line in body
                    if start <= line["top"] < stop
                    and line["x0"] >= TEXT_MIN_X
                    and line["top"] < page.height - 85.0
                    and not FOOTER.search(line["text"])
                ]
                text = " ".join(line["text"] for line in chunk).strip()
                if not text:
                    continue
                name, percent = band_at(blocks, box["top"] + 4.0)
                heading = f"{name} ({percent})" if percent else name
                if section:
                    heading = f"{section} - {heading}"

                ticks.append(
                    {
                        "index": index,
                        "page": number,
                        "box_x": round((box["x0"] + box["x1"]) / 2.0, 2),
                        "box_y": round(page.height - (box["top"] + box["bottom"]) / 2.0, 2),
                        "text_x": round(min((line["x0"] for line in chunk), default=TEXT_MIN_X), 2),
                        "y": round(page.height - box["top"] - 6.0, 2),
                        "band": heading,
                    }
                )
                groups.setdefault(heading, []).append(text)
                index += 1

    return {
        "groups": [{"heading": name, "items": items} for name, items in groups.items()],
        "side_effects": ticks,
    }


def main() -> int:
    form_id = sys.argv[1] if len(sys.argv) > 1 else "rt-prostate"
    result = extract(RT / f"{form_id}.pdf")
    print(f"{form_id}: {len(result['side_effects'])} side effects")
    for group in result["groups"]:
        print(f"\n  {group['heading']}  ({len(group['items'])})")
        for item in group["items"]:
            print(f"     - {item[:110]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
