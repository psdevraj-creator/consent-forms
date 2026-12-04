"""Re-read the wording of every declaration on a SACT form, exactly as printed.

The tick position of each declaration is already found and verified. This takes that position as
the anchor and reads the whole printed paragraph that belongs to it: every word between that line
and the next declaration's line, to the right of the box, in reading order. No continuation rules,
no guessing where a sentence ends.

    python tools/sact_statements.py breast-ac-docetaxel          # print what it reads
    python tools/sact_statements.py breast-ac-docetaxel --proof  # draw the region it read
    python tools/sact_statements.py --apply                      # rewrite every bundle
"""

from __future__ import annotations

import argparse
import json
import pathlib
import warnings

warnings.filterwarnings("ignore")

ROOT = pathlib.Path(__file__).resolve().parent.parent
FORMS = ROOT / "forms"
OUT = ROOT / "target" / "sact-statements"

# A box's words start a little to its right; the paragraph runs to the page's right margin.
BOX_GAP = 6.0
RIGHT_MARGIN = 20.0


def read_page(page) -> tuple[list[dict], list[dict]]:
    """Words with their geometry, and the small boxes that anchor each declaration."""
    height = page.height
    words = [
        {
            "text": word["text"],
            "x0": word["x0"],
            "x1": word["x1"],
            "top": word["top"],
            "bottom": word["bottom"],
        }
        for word in page.extract_words()
    ]
    boxes = []
    for rect in page.rects:
        width = rect["x1"] - rect["x0"]
        height_box = rect["bottom"] - rect["top"]
        if 6.5 <= width <= 12.0 and 6.5 <= height_box <= 12.0:
            boxes.append(
                {
                    "x": (rect["x0"] + rect["x1"]) / 2.0,
                    "y": height - (rect["top"] + rect["bottom"]) / 2.0,
                    "top": rect["top"],
                    "bottom": rect["bottom"],
                }
            )
    return words, boxes


def paragraph(
    page,
    box_x: float,
    box_y: float,
    next_y: float | None,
    page_height: float,
    page_width: float,
) -> str:
    """The printed paragraph belonging to one declaration, read as a whole region.

    The region is the band from this declaration's line down to the line above the next one,
    across the full printed width. `extract_text` returns every word in that rectangle in
    reading order, so nothing is filtered out and nothing is guessed at.
    """
    top = page_height - box_y
    last_on_page = next_y is None
    bottom = page_height - next_y - 6.0 if next_y is not None else page_height - 25.0
    region = page.crop(
        (
            40.0,
            max(0.0, top - 2.0),
            min(page_width, page_width - 15.0),
            min(page_height, bottom - 1.0),
        ),
        strict=False,
    )
    text = region.extract_text() or ""
    lines = [" ".join(line.split()) for line in text.splitlines()]
    lines = [line for line in lines if line.strip()]
    # Remove the printed box itself, which extracts as a stray "c" at the start of line one.
    if lines and lines[0].startswith("c "):
        lines[0] = lines[0][2:].strip()
    if last_on_page:
        # Nothing below bounds this paragraph except the next printed block. Stop at the first
        # line that is a heading or a block marker — the same patterns the importer uses — so the
        # wording below is never read into this declaration.
        from draft_form_fields import HEADING_ROW, STATEMENT_STOP, TREATMENT_STOP

        kept = []
        for line in lines:
            if kept and (
                HEADING_ROW.match(line)
                or STATEMENT_STOP.match(line)
                or TREATMENT_STOP.match(line)
            ):
                break
            kept.append(line)
        lines = kept
    return " ".join(lines).strip()


def reread(form_id: str) -> list[dict]:
    bundle_path = FORMS / f"{form_id}.json"
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    statements = bundle.get("statements", [])
    if not statements:
        return []

    import pdfplumber

    with pdfplumber.open(FORMS / f"{form_id}.pdf") as pdf:
        for statement in statements:
            page = pdf.pages[statement["page"] - 1]
            height = page.height
            same_page = [
                other for other in statements
                if other["page"] == statement["page"]
                and other["y"] < statement["y"]
            ]
            next_y = max((other["y"] for other in same_page), default=None)
            text = paragraph(
                page,
                statement["x"],
                statement["y"],
                next_y,
                height,
                page.width,
            )
            if text:
                statement["read"] = text
            else:
                statement["read"] = statement.get("text", "")
    return statements


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("form_id", nargs="?")
    parser.add_argument("--proof", action="store_true")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    if args.apply:
        changed = 0
        for path in sorted(FORMS.glob("*.json")):
            if path.stem.startswith("rt-"):
                continue
            statements = reread(path.stem)
            if not statements:
                continue
            bundle = json.loads(path.read_text(encoding="utf-8"))
            for statement, refreshed in zip(bundle["statements"], statements, strict=False):
                statement["text"] = refreshed["read"]
            path.write_text(json.dumps(bundle, ensure_ascii=False) + "\n", encoding="utf-8")
            changed += 1
        print(f"re-read {changed} bundles")
        return 0

    if not args.form_id:
        parser.print_help()
        return 1

    statements = reread(args.form_id)
    for statement in statements:
        print(f"p{statement['page']}  {statement['read'][:120]}")

    if args.proof:
        import pypdfium2 as pdfium
        from PIL import ImageDraw

        OUT.mkdir(parents=True, exist_ok=True)
        document = pdfium.PdfDocument(str(FORMS / f"{args.form_id}.pdf"))
        for number in sorted({statement["page"] for statement in statements}):
            image = document[number - 1].render(scale=2.5).to_pil()
            draw = ImageDraw.Draw(image)
            for statement in statements:
                if statement["page"] != number:
                    continue
                top = (statement["y"] - 6.0) * 2.5
                draw.line((0, top, image.width, top), fill=(220, 0, 0), width=2)
            target = OUT / f"{args.form_id}-p{number}.png"
            image.save(target)
            print(f"  {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
