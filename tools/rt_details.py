"""Find the patient-detail lines on an RCR form and prove where text would go.

Each label ("Patient name:", "Date of birth:", …) sits above a ruled line; the handwriting goes
on that line. This locates the rule under each label and prints the position a typed value would
occupy. `--draw` renders a copy with sample values drawn in, so the positions can be looked at.

    python tools/rt_details.py rt-breast --draw
"""

from __future__ import annotations

import argparse
import pathlib
import sys
import warnings

warnings.filterwarnings("ignore")
sys.path.insert(0, str(pathlib.Path(__file__).parent))

import pdfplumber

ROOT = pathlib.Path(__file__).resolve().parent.parent
RT = ROOT / "sources" / "rt"

# Label as printed -> field key used by the app.
LABELS = {
    "patient name": "name",
    "date of birth": "dob",
    "patient unique identifier": "identifier",
    "name of hospital": "hospital",
    "responsible consultant": "consultant",
    "special requirements": "requirements",
}


def find_fields(page: pdfplumber.page.Page) -> dict[str, dict]:
    words = page.extract_words()
    rules = [
        line for line in page.lines
        if abs(line["bottom"] - line["top"]) < 2.0 and line["x1"] - line["x0"] > 80.0
    ]
    out: dict[str, dict] = {}

    for label, key in LABELS.items():
        hit = None
        for word in words:
            if word["text"].lower().startswith(label.split()[0].lower()):
                line = " ".join(
                    w["text"] for w in words
                    if abs(w["top"] - word["top"]) < 3.0 and w["x0"] >= word["x0"]
                ).lower()
                if line.startswith(label):
                    hit = word
                    break
        if hit is None:
            continue

        # The rule this label belongs to: the nearest horizontal line just below it that starts
        # at the label's own column, so the right-hand fields do not measure the left rule.
        below = [
            line for line in rules
            if line["top"] >= hit["bottom"] - 2.0 and line["top"] - hit["bottom"] < 40.0
        ]
        same_column = [line for line in below if abs(line["x0"] - hit["x0"]) < 25.0]
        candidates = same_column or below
        if not candidates:
            continue
        rule = min(candidates, key=lambda line: line["top"])

        out[key] = {
            "page": None,
            "x": round(hit["x0"], 2),
            "y": round(page.height - rule["top"] + 2.0, 2),
            "width": round(min(rule["x1"], page.width - 40.0) - hit["x0"] - 4.0, 2),
            "size": 9.5,
        }
    return out


def page_headers(pdf) -> list[dict]:
    """The patient name and identifier lines repeated at the top of pages 2 onwards.

    RCR forms repeat them on every continuation page, and a full-version print must not leave
    those blank.
    """
    out: list[dict] = []
    for number, page in enumerate(pdf.pages, 1):
        if number == 1:
            continue
        words = page.extract_words()
        rules = [
            line
            for line in page.lines
            if abs(line["bottom"] - line["top"]) < 2.0 and line["x1"] - line["x0"] > 80.0
        ]
        found: dict[str, dict] = {}
        for label, key in (
            ("patient name", "name"),
            ("patient unique identifier", "identifier"),
        ):
            hit = None
            for word in words:
                line_text = " ".join(
                    w["text"] for w in words
                    if abs(w["top"] - word["top"]) < 3.0 and w["x0"] >= word["x0"]
                ).lower()
                if line_text.startswith(label):
                    hit = word
                    break
            if hit is None:
                continue
            below = [line for line in rules if line["top"] >= hit["bottom"] - 2.0]
            same_column = [line for line in below if abs(line["x0"] - hit["x0"]) < 25.0]
            candidates = same_column or below
            if not candidates:
                continue
            rule = min(candidates, key=lambda line: line["top"])
            if rule["top"] - hit["bottom"] > 40.0:
                continue
            found[key] = {
                "page": number,
                "x": round(hit["x0"], 2),
                "y": round(page.height - rule["top"] + 2.0, 2),
                "size": 9.5,
                "max_width": round(min(rule["x1"], page.width - 40.0) - hit["x0"] - 4.0, 2),
            }
        if found:
            out.append({"page": number, **found})
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("form_id")
    parser.add_argument("--draw", action="store_true")
    args = parser.parse_args()

    path = RT / f"{args.form_id}.pdf"
    with pdfplumber.open(path) as pdf:
        page = pdf.pages[0]
        fields = find_fields(page)
        for key, value in fields.items():
            print(f"  {key:12s} x={value['x']:6.1f} y={value['y']:6.1f} w={value['width']:6.1f}")

    if args.draw and fields:
        import pypdfium2 as pdfium
        from PIL import ImageDraw

        image = pdfium.PdfDocument(str(path))[0].render(scale=2.0).to_pil()
        draw = ImageDraw.Draw(image)
        for key, value in fields.items():
            x = value["x"] * 2.0
            y = (page.height - value["y"]) * 2.0
            draw.text((x, y - 20), f"{key} sample", fill=(200, 0, 0))
            draw.line((x, y, x + value["width"] * 2.0, y), fill=(0, 0, 220), width=1)
        out = ROOT / "target" / "rt-details"
        out.mkdir(parents=True, exist_ok=True)
        target = out / f"{args.form_id}.png"
        image.save(target)
        print(f"  drawn: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
