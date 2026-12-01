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
    """Boxes on this page with the words that belong to each.

    `skip` holds the side-effect boxes, already captured elsewhere. Reading stays on the box's
    own line: that keeps a statement in the left column from picking up the panel on the right.
    Long statements are truncated with an ellipsis rather than guessed at.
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

    items = []
    for box in candidates:
        label = ""
        on_line = [other for other in candidates if abs(other["y"] - box["y"]) < LINE_TOLERANCE]
        first = min(on_line, key=lambda other: other["x"])

        kept: list[dict] = []
        previous_end = None
        for word in sorted(
            (
                word
                for word in words
                if abs(word["y"] - box["y"]) < LINE_TOLERANCE
                and word["x0"] > box["x1"] - 0.5
                and word["x0"] - box["x1"] < (170.0 if box["x"] > 420.0 else 430.0)
            ),
            key=lambda w: w["x0"],
        ):
            if previous_end is not None and word["x0"] - previous_end > 22.0:
                break
            kept.append(word)
            previous_end = word["x1"]

        if len(on_line) > 1:
            label = "" if box["x"] > 420.0 else join_glyphs(
                sorted(
                    (
                        word
                        for word in words
                        if abs(word["y"] - box["y"]) < LINE_TOLERANCE
                        and word["x1"] < first["x"] - 1.0
                        and word["x0"] > first["x"] - 300.0
                    ),
                    key=lambda w: w["x0"],
                )
            )
            own = tidy(kept[0]["text"]).split("/")[0].strip() if kept else ""
            text = f"{label} {own}".strip()
        elif box["x"] > 420.0:
            first_word = tidy(kept[0]["text"]).strip().lower() if kept else ""
            text = (
                tidy(kept[0]["text"])
                if first_word in {"interpreter", "witness", "patient", "parent"}
                else join_glyphs(kept)
            )
        else:
            label = join_glyphs(
                sorted(
                    (
                        word
                        for word in words
                        if abs(word["y"] - box["y"]) < LINE_TOLERANCE
                        and word["x1"] < first["x"] - 1.0
                        and word["x0"] > first["x"] - 300.0
                    ),
                    key=lambda w: w["x0"],
                )
            )
            text = f"{label} {join_glyphs(kept)}".strip()

        text = " ".join(tidy(text).split())
        if text.startswith("(Tick as appropriate)"):
            text = text[len("(Tick as appropriate)"):].strip()
        # A statement that wraps continues on the following lines until it ends.
        if text and text[-1] not in ".:;?" and box["x"] <= 420.0:
            left = min((w["x0"] for w in kept), default=box["x1"]) - 260.0
            right = max((w["x1"] for w in kept), default=box["x1"] + 300.0) + 8.0
            cursor = box["y"] - 13.5
            for _ in range(4):
                more = sorted(
                    (
                        word
                        for word in words
                        if abs(word["y"] - cursor) < 6.0
                        and word["x0"] > max(left, 30.0)
                        and word["x1"] < right
                    ),
                    key=lambda w: w["x0"],
                )
                if not more:
                    break
                # A wrapped sentence carries on in lower case; a new row starts with a capital.
                if not more[0]["text"][:1].islower():
                    break
                text = f"{text} {join_glyphs(more)}".strip()
                cursor -= 13.5
                if text[-1] in ".:;?":
                    break
        if len(text) > 400:
            text = text[:397].rstrip() + "…"
        if not text:
            continue
        items.append({"x": box["x"], "y": box["y"], "text": text, "label": label.rstrip(":").strip()})

    items.sort(key=lambda item: (-item["y"], item["x"]))
    for index, item in enumerate(items):
        item["index"] = index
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
        if " Yes with " in text and text.rstrip().endswith(": No"):
            head, tail = text.split(" Yes with ", 1)
            tail = tail[: -len(": No")].rstrip()
            heading = f"{head.strip()} {tail.strip()}:"
            first = {**item, "text": f"{heading} Yes", "group": heading.rstrip(":")}
            out.append(first)
            # The following item is the same pair's "No" (sometimes duplicated).
            index += 1
            while index < len(items) and items[index]["text"].strip().startswith(tail):
                index += 1
            out.append(
                {
                    **item,
                    "x": items[index - 1]["x"],
                    "y": items[index - 1]["y"],
                    "text": f"{heading} No",
                    "group": heading.rstrip(":"),
                }
            )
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
