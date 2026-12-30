"""Read every printed tick box on one form and say whether the bundle can tick it.

For each page this finds the printed boxes themselves — the Webdings glyphs CRUK forms use
and the small rectangles RCR forms use — and matches each one to the statement or side
effect the bundle already carries. Boxes the bundle does not carry are still listed: the
page must show the whole form, including the boxes nothing can tick yet.

    python tools/form_page.py <form-id>
    # writes prototype/data/<form-id>.json
"""

from __future__ import annotations

import html
import json
import pathlib
import sys

import pdfplumber

ROOT = pathlib.Path(__file__).resolve().parent.parent
FORMS = ROOT / "forms"
OUT = ROOT / "prototype" / "data"

ROW_TOLERANCE = 3.0


def is_bold(font: str) -> bool:
    lowered = font.lower()
    return any(
        marker in lowered
        for marker in ("-b", "bold", "semibold", "medi", "black", "heavy", "demi")
    )


def page_boxes(page) -> list[dict]:
    """Every printed tick box on the page, as {x, y, w, h, source} in PDF points."""
    boxes: list[dict] = []
    for word in page.extract_words(extra_attrs=["fontname"]):
        font = word["fontname"].lower()
        if "webding" in font and word["text"].strip().lower() in ("c", "o"):
            boxes.append(
                {
                    "x": (word["x0"] + word["x1"]) / 2.0,
                    "y": page.height - (word["top"] + word["bottom"]) / 2.0,
                    "w": word["x1"] - word["x0"],
                    "h": word["bottom"] - word["top"],
                    "source": "webding",
                    "top": word["top"],
                    "x0": word["x0"],
                    "x1": word["x1"],
                    "bottom": word["bottom"],
                }
            )
    for rect in page.rects:
        width = rect["x1"] - rect["x0"]
        height = rect["bottom"] - rect["top"]
        # A filled-and-stroked little square is a shaded decoration (the RCR frequency
        # bars), not a tick box: their tick boxes are stroke-only outlines.
        if rect.get("fill") and rect.get("stroke"):
            continue
        if 5.0 <= width <= 14.0 and 5.0 <= height <= 14.0:
            boxes.append(
                {
                    "x": (rect["x0"] + rect["x1"]) / 2.0,
                    "y": page.height - (rect["top"] + rect["bottom"]) / 2.0,
                    "w": width,
                    "h": height,
                    "source": "rect",
                    "top": rect["top"],
                    "x0": rect["x0"],
                    "x1": rect["x1"],
                    "bottom": rect["bottom"],
                }
            )
    # Some templates draw one printed box as two overlapping shapes (a fill and an inner
    # fill, 0.5 pt apart): keep one box per printed square, the larger of the pair.
    unique: list[dict] = []
    for box in sorted(boxes, key=lambda item: -(item["w"] * item["h"])):
        if any(
            abs(box["x"] - kept["x"]) < 3.0 and abs(box["y"] - kept["y"]) < 3.0
            for kept in unique
        ):
            continue
        unique.append(box)
    unique.sort(key=lambda box: (-box["y"], box["x"]))
    return unique


def rows_of(words: list[dict]) -> list[dict]:
    rows: list[dict] = []
    for word in sorted(words, key=lambda item: item["top"]):
        if rows and abs(word["top"] - rows[-1]["top"]) <= ROW_TOLERANCE:
            rows[-1]["words"].append(word)
            rows[-1]["top"] = min(rows[-1]["top"], word["top"])
            rows[-1]["bottom"] = max(rows[-1]["bottom"], word["bottom"])
        else:
            rows.append({"top": word["top"], "bottom": word["bottom"], "words": [word]})
    for row in rows:
        row["words"].sort(key=lambda item: item["x0"])
    return rows


def box_text(rows: list[dict], box: dict, page_boxes_on_row) -> str:
    """The printed wording next to a box: to its right, stopping at the next box on the
    same row, then the lines underneath until the next box or a bold line."""
    parts: list[str] = []
    started = False
    for row in rows:
        on_box_row = row["top"] - 2.0 <= box["top"] <= row["bottom"] + 2.0
        if not started:
            if not on_box_row:
                continue
            # The words to the right of this box, up to the next printed box on the row.
            right_limit = min(
                (other["x0"] for other in page_boxes_on_row if other["x0"] > box["x1"] + 1.0),
                default=1e9,
            )
            right = [
                word
                for word in row["words"]
                if box["x1"] - 1.0 <= word["x0"] < right_limit
            ]
            parts.append(" ".join(word["text"] for word in right))
            started = True
            continue
        if any("webding" in word["fontname"].lower() for word in row["words"]):
            break
        if any(is_bold(word["fontname"]) and word["size"] >= 11.5 for word in row["words"]):
            break
        parts.append(" ".join(word["text"] for word in row["words"]))
    return " ".join(part.strip() for part in parts if part.strip()).strip()


def flat_side_effect_text(bundle: dict) -> list[str]:
    texts: list[str] = []
    for group in bundle.get("groups", []):
        heading = (group.get("heading") or "").strip()
        for item in group.get("items", []):
            texts.append(f"{heading}: {item}" if heading else item)
    return texts


def build(form_id: str) -> dict:
    bundle = json.loads((FORMS / f"{form_id}.json").read_text(encoding="utf-8"))
    statements = bundle.get("statements", [])
    side_effects = bundle.get("side_effects", [])
    side_texts = flat_side_effect_text(bundle)

    pages = []
    with pdfplumber.open(FORMS / f"{form_id}.pdf") as pdf:
        for number, page in enumerate(pdf.pages, start=1):
            words = page.extract_words(extra_attrs=["fontname", "size"])
            rows = rows_of(words)
            boxes = page_boxes(page)
            out_boxes = []
            for ordinal, box in enumerate(boxes, start=1):
                kind, index, text = "none", None, ""
                for statement in statements:
                    if (
                        statement.get("page") == number
                        and abs(statement.get("y", 0.0) - box["y"]) <= 4.0
                        and abs(statement.get("x", 0.0) - box["x"]) <= 30.0
                    ):
                        kind, index, text = "statement", statement["index"], statement["text"]
                        break
                if index is None:
                    for tick in side_effects:
                        if (
                            tick.get("page") == number
                            and abs(tick.get("y", 0.0) - box["y"]) <= 4.0
                            and abs(tick.get("box_x", 0.0) - box["x"]) <= 6.0
                        ):
                            kind, index = "side_effect", tick["index"]
                            text = side_texts[tick["index"]] if tick["index"] < len(side_texts) else ""
                            break
                if kind == "none":
                    text = box_text(rows, box, boxes)
                out_boxes.append(
                    {
                        "id": f"p{number}-{ordinal:02d}",
                        "x": round(box["x"], 2),
                        "y": round(box["y"], 2),
                        "w": round(box["w"], 2),
                        "h": round(box["h"], 2),
                        "source": box["source"],
                        "bundle_kind": kind if kind != "none" else None,
                        "bundle_index": index,
                        "in_bundle": kind != "none",
                        "text": text,
                    }
                )
            pages.append(
                {
                    "number": number,
                    "width": round(page.width, 2),
                    "height": round(page.height, 2),
                    "boxes": out_boxes,
                }
            )

    return {
        "id": form_id,
        "name": bundle.get("regimen_name") or form_id,
        "therapy": bundle.get("therapy") or ("sact" if not form_id.startswith("rt-") else "radiotherapy"),
        "pages": pages,
    }


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    for form_id in sys.argv[1:]:
        data = build(form_id)
        target = OUT / f"{form_id}.json"
        target.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        for page in data["pages"]:
            in_bundle = sum(1 for box in page["boxes"] if box["in_bundle"])
            from_pdf = len(page["boxes"]) - in_bundle
            print(
                f"  {form_id}  page {page['number']}: {len(page['boxes'])} boxes, "
                f"{in_bundle} already in bundle, {from_pdf} read from the PDF only"
            )
        print(f"  {html.escape(str(target))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
