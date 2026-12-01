"""Draw the patient fields and initials boxes for ONE form, page by page, so they can be looked at.

    python tools/rt_details_one.py rt-anal
"""

from __future__ import annotations

import pathlib
import sys
import warnings

warnings.filterwarnings("ignore")
sys.path.insert(0, str(pathlib.Path(__file__).parent))

import pdfplumber
import pypdfium2 as pdfium
from PIL import ImageDraw
from rt_details import find_fields
from rt_details_scan import initials_box, signature_box

ROOT = pathlib.Path(__file__).resolve().parent.parent
RT = ROOT / "sources" / "rt"
OUT = ROOT / "target" / "rt-details"
SCALE = 2.0


def main() -> int:
    form_id = sys.argv[1]
    path = RT / f"{form_id}.pdf"
    OUT.mkdir(parents=True, exist_ok=True)
    doc = pdfium.PdfDocument(str(path))

    with pdfplumber.open(path) as pdf:
        fields = find_fields(pdf.pages[0])
        for number, page in enumerate(pdf.pages, 1):
            image = doc[number - 1].render(scale=SCALE).to_pil()
            draw = ImageDraw.Draw(image)

            if number == 1:
                for key, value in fields.items():
                    x = value["x"] * SCALE
                    y = (page.height - value["y"]) * SCALE
                    draw.text((x, y - 22), f"{key}", fill=(190, 0, 0))
                    draw.line(
                        (x, y, x + value["width"] * SCALE, y), fill=(0, 0, 210), width=1
                    )

            box = initials_box(page)
            if box:
                x0 = box["x"] * SCALE
                y1 = (page.height - box["y"]) * SCALE
                x1 = (box["x"] + box["width"]) * SCALE
                y0 = y1 - box["height"] * SCALE
                draw.rectangle((x0, y0, x1, y1), outline=(0, 150, 0), width=2)
                draw.text((x0, y0 - 18), "initials", fill=(0, 130, 0))
            else:
                draw.text((40, 40), "NO INITIALS BOX FOUND", fill=(200, 0, 0))

            signature = signature_box(page)
            if signature:
                x0 = signature["x"] * SCALE
                y1 = (page.height - signature["y"]) * SCALE
                x1 = (signature["x"] + signature["width"]) * SCALE
                y0 = y1 - signature["height"] * SCALE
                draw.rectangle((x0, y0, x1, y1), outline=(210, 90, 0), width=2)
                draw.text((x0, y0 - 18), "signature", fill=(190, 70, 0))

            target = OUT / f"{form_id}-p{number}.png"
            image.save(target)
            print(f"  {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
