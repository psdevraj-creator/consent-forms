"""Every tickable box on an RCR form that is not a side-effect box, with its wording.

The statement pages print choices — "Tick if relevant", Yes/No pairs, the site and aim of
treatment on page 1 — and each box must be tickable on screen, so each needs a position and the
words that belong to it.

    python tools/rt_statements.py rt-anal          # list what was found
    python tools/rt_statements.py rt-anal --proof  # draw them numbered, to look at
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
import warnings

warnings.filterwarnings("ignore")
sys.path.insert(0, str(pathlib.Path(__file__).parent))

import pdfplumber

ROOT = pathlib.Path(__file__).resolve().parent.parent
RT = ROOT / "sources" / "rt"
FORMS = ROOT / "forms"
OUT = ROOT / "target" / "rt-statements"

BOX_MIN = 6.5
BOX_MAX = 12.0
LINE_TOLERANCE = 7.0
# Glyphs of one word sit all but touching (measured ~0.0 pt); a real space is about 2 pt.
LIGATURE_GAP = 1.0


def tidy(text: str) -> str:
    """Normalise the forms' dashes and repair words split into a leading glyph."""
    return (
        text.replace("\ufffd", "–")
        .replace("\u25aa", "–")
        .replace("\u00ad", "")
        .strip()
    )


def join_glyphs(words: list[dict]) -> str:
    """Join words, closing gaps that are too small to be a space ("C urative" -> "Curative")."""
    out = ""
    previous_end = None
    for word in words:
        text = tidy(word["text"])
        if not out:
            out = text
        elif previous_end is not None and word["x0"] - previous_end < LIGATURE_GAP:
            out += text
        else:
            out += " " + text
        previous_end = word["x1"]
    return out


def boxes(page: pdfplumber.page.Page) -> list[dict]:
    """Small square boxes, with two drawings of the same box merged."""
    found = []
    for rect in page.rects:
        width = rect["x1"] - rect["x0"]
        height = rect["bottom"] - rect["top"]
        if not (BOX_MIN <= width <= BOX_MAX and BOX_MIN <= height <= BOX_MAX):
            continue
        found.append(
            {
                "x": (rect["x0"] + rect["x1"]) / 2.0,
                "y": page.height - (rect["top"] + rect["bottom"]) / 2.0,
                "x1": rect["x1"],
            }
        )
    found.sort(key=lambda box: (-box["y"], box["x"]))
    merged: list[dict] = []
    for box in found:
        if merged and abs(box["x"] - merged[-1]["x"]) < 2.0 and abs(box["y"] - merged[-1]["y"]) < 2.0:
            continue
        merged.append(box)
    return [
        {"x": round(box["x"], 2), "y": round(box["y"], 2), "x1": round(box["x1"], 2)}
        for box in merged
    ]


def items_on(page: pdfplumber.page.Page, skip: set[tuple[int, int]]) -> list[dict]:
    """Boxes on this page with the words that belong to each, read column by column.

    These forms often print two columns of options side by side ("Site and side" on the left,
    "Radiotherapy to the neck" on the right). Reading a line straight across mixes them, so the
    boxes are first clustered into columns and each column is read on its own.
    """
    words = [
        {
            "text": word["text"],
            "x0": word["x0"],
            "x1": word["x1"],
            "y": page.height - (word["top"] + word["bottom"]) / 2.0,
        }
        for word in page.extract_words()
    ]

    candidates = [
        box
        for box in boxes(page)
        if not any(
            abs(box["x"] - point[0]) < 3.0 and abs(box["y"] - point[1]) < 3.0
            for point in skip
        )
    ]
    if not candidates:
        return []

    # Cluster the boxes into printed columns by their x position.
    columns: list[list[dict]] = []
    for box in sorted(candidates, key=lambda b: b["x"]):
        if columns and abs(box["x"] - columns[-1][0]["x"]) < 40.0:
            columns[-1].append(box)
        else:
            columns.append([box])

    items: list[dict] = []
    for index, column in enumerate(columns):
        left = min(box["x"] for box in column) - 8.0
        right = (
            columns[index + 1][0]["x"] - 12.0
            if index + 1 < len(columns)
            else page.width - 20.0
        )
        ordered = sorted(column, key=lambda b: -b["y"])
        top_box = ordered[0]

        # The heading of a column usually sits above its first box, inside the same column.
        heading = ""
        above = [
            word for word in words
            if 2.0 < word["y"] - top_box["y"] < 30.0
            and word["x0"] >= left - 20.0
            and word["x1"] <= right
        ]
        if above:
            nearest = max(above, key=lambda w: w["y"])["y"]
            heading = join_glyphs(
                sorted((w for w in above if abs(w["y"] - nearest) < 3.0), key=lambda w: w["x0"])
            ).rstrip(":").strip()
        if not heading:
            label_words = [
                word for word in words
                if abs(word["y"] - top_box["y"]) < LINE_TOLERANCE
                and word["x1"] < top_box["x"] - 1.0
                and word["x0"] > left - 160.0
            ]
            heading = join_glyphs(sorted(label_words, key=lambda w: w["x0"])).rstrip(":").strip()

        for box in ordered:
            option_words: list[dict] = []
            previous_end = None
            for word in sorted(
                (
                    word for word in words
                    if abs(word["y"] - box["y"]) < LINE_TOLERANCE
                    and word["x0"] > box["x"] + 6.0
                    and word["x0"] < min(right, box["x"] + 190.0)
                ),
                key=lambda w: w["x0"],
            ):
                if previous_end is not None and word["x0"] - previous_end > 9.0:
                    break
                option_words.append(word)
                previous_end = word["x1"]

            option = join_glyphs(option_words).strip()
            # A label printed to the left of the box, on its own line, names the heading.
            same_line_label = [
                word for word in words
                if abs(word["y"] - box["y"]) < LINE_TOLERANCE
                and word["x1"] < box["x"] - 1.0
                and word["x0"] > left - 160.0
            ]
            left_text = join_glyphs(sorted(same_line_label, key=lambda w: w["x0"])).strip()
            if left_text.rstrip().endswith(":") and len(left_text) < 70:
                heading = left_text.rstrip(":").strip()

            # Otherwise a label printed just above this box — never a line that carries an option.
            column_rows = [other["y"] for other in column]
            above_box = [
                word for word in words
                if 2.0 < word["y"] - box["y"] < 30.0
                and word["x0"] >= left - 20.0
                and word["x1"] <= right
                and not any(abs(word["y"] - row) < LINE_TOLERANCE for row in column_rows)
            ]
            if above_box:
                nearest = max(above_box, key=lambda w: w["y"])["y"]
                candidate = join_glyphs(
                    sorted(
                        (w for w in above_box if abs(w["y"] - nearest) < 3.0),
                        key=lambda w: w["x0"],
                    )
                ).strip()
                if candidate and (candidate.endswith(":") or len(candidate) < 25):
                    heading = candidate.rstrip(":").strip()

            text = f"{heading}: {option}" if heading else option
            items.append(
                {
                    "x": box["x"],
                    "y": box["y"],
                    "text": " ".join(text.split()),
                    "label": heading,
                }
            )

    items.sort(key=lambda item: (item["x"], -item["y"]))
    return items


def side_effect_points(bundle: dict, page_number: int) -> set[tuple[int, int]]:
    """The centres of the boxes already captured as side effects on this page."""
    return {
        (round(item["box_x"]), round(item["box_y"]))
        for item in bundle.get("side_effects", [])
        if item.get("page") == page_number
        and item.get("box_x") is not None
        and item.get("box_y") is not None
    }


def side_effect_wording(bundle: dict) -> set[str]:
    """Every side effect's wording, as printed, so its row marker is not captured twice."""
    return {
        " ".join(item.split()).lower()[:60]
        for group in bundle.get("groups", [])
        for item in group.get("items", [])
    }


def side_effect_rows(bundle: dict, page_number: int) -> list[float]:
    """The heights of the side-effect rows on this page, so their markers are skipped."""
    return [
        item["box_y"]
        for item in bundle.get("side_effects", [])
        if item.get("page") == page_number and item.get("box_y") is not None
    ]


def collected(form_id: str) -> list[dict]:
    """Every statement item on one form, grouped the way the form prints them."""
    bundle_path = FORMS / f"{form_id}.json"
    if not bundle_path.exists():
        return []
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    known = side_effect_wording(bundle)
    items: list[dict] = []
    with pdfplumber.open(FORMS / f"{form_id}.pdf") as pdf:
        for number, page in enumerate(pdf.pages, 1):
            rows = side_effect_rows(bundle, number)
            group = ""
            previous_y: float | None = None
            for item in items_on(page, side_effect_points(bundle, number)):
                if any(abs(item["y"] - row) < 8.0 for row in rows):
                    continue  # a marker on a side-effect row, already captured
                if " ".join(item["text"].split()).lower()[:60] in known:
                    continue
                label = item.pop("label", "")
                if label:
                    group = label.rstrip(":").strip()
                elif previous_y is not None and previous_y - item["y"] > 26.0:
                    group = ""
                previous_y = item["y"]
                item["page"] = number
                item["group"] = group
                items.append(item)
    return _repair_yes_no_pairs(items)


def _repair_yes_no_pairs(items: list[dict]) -> list[dict]:
    """Repair the "☐ Yes with ☐ No" pair that wraps across a line.

    The forms print "Concurrent systemic anti-cancer therapy: ☐ Yes ☐ No". Reading word by word,
    the first box swallows the second option and the second box keeps only the tail. Both are put
    back into one heading with two options.
    """
    out: list[dict] = []
    index = 0
    while index < len(items):
        item = items[index]
        text = item["text"]
        if text.rstrip().endswith("Yes with"):
            head = text.rstrip()[: -len("Yes with")].rstrip().rstrip(":").strip()
            # The following row carries the tail of the heading and the "No" option.
            if index + 1 < len(items):
                nxt = items[index + 1]
                tail = nxt["text"].split(":")[0].strip()
                heading = f"{head} {tail}:"
                out.append({**item, "text": f"{heading} Yes", "group": heading.rstrip(":")})
                out.append({**nxt, "text": f"{heading} No", "group": heading.rstrip(":")})
                index += 2
                continue
        out.append(item)
        index += 1
    for new_index, item in enumerate(out):
        item["index"] = new_index
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("form_id")
    parser.add_argument("--proof", action="store_true")
    args = parser.parse_args()

    items = collected(args.form_id)
    current = None
    for item in items:
        if item["page"] != current:
            current = item["page"]
            print(f"page {current}")
        print(f"   {item['x']:6.1f} {item['y']:6.1f}  {item['text'][:90]}")
    print(f"total {len(items)}")

    if args.proof:
        import pypdfium2 as pdfium
        from PIL import ImageDraw

        OUT.mkdir(parents=True, exist_ok=True)
        document = pdfium.PdfDocument(str(FORMS / f"{args.form_id}.pdf"))
        with pdfplumber.open(FORMS / f"{args.form_id}.pdf") as pdf:
            for number, page in enumerate(pdf.pages, 1):
                on_page = [item for item in items if item["page"] == number]
                if not on_page:
                    continue
                image = document[number - 1].render(scale=2.0).to_pil()
                draw = ImageDraw.Draw(image)
                for item in on_page:
                    x = item["x"] * 2.0
                    y = (page.height - item["y"]) * 2.0
                    draw.rectangle((x - 8, y - 8, x + 8, y + 8), outline=(200, 0, 0), width=2)
                    draw.text((x + 10, y - 6), str(item["index"] + 1), fill=(200, 0, 0))
                target = OUT / f"{args.form_id}-p{number}.png"
                image.save(target)
                print(f"  {target}")

                listing = OUT / f"{args.form_id}-p{number}.txt"
                listing.write_text(
                    "\n".join(f"{item['index'] + 1}. {item['text']}" for item in on_page) + "\n",
                    encoding="utf-8",
                )
            return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
