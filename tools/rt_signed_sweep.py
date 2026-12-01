"""One image per radiotherapy form: the patient block, then the signature strip and stamp.

Stacked so both can be looked at together, on the real signed two-copy proof.

    python tools/rt_signed_sweep.py rt-anal
    python tools/rt_signed_sweep.py --all
"""

from __future__ import annotations

import json
import pathlib
import sys

import pypdfium2 as pdfium
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
FORMS = ROOT / "forms"
SIGNED = ROOT / "target" / "signed"
OUT = ROOT / "target" / "sweep"
SCALE = 2.0


def crop(pdf: pathlib.Path, page_index: int, top: float, bottom: float, left: float, right: float) -> Image.Image:
    document = pdfium.PdfDocument(str(pdf))
    page = document[page_index]
    image = page.render(scale=SCALE).to_pil()
    width = page.get_width()
    height = page.get_height()
    box = (
        int(left * SCALE),
        int((height - bottom) * SCALE),
        min(int(right * SCALE), int(width * SCALE)),
        int((height - top) * SCALE),
    )
    return image.crop(box)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    if len(sys.argv) > 1 and sys.argv[1] == "--all":
        ids = sorted(p.stem for p in FORMS.glob("rt-*.json"))
    else:
        ids = sys.argv[1:]

    for form_id in ids:
        bundle = json.loads((FORMS / f"{form_id}.json").read_text(encoding="utf-8"))
        proof = SIGNED / f"{form_id}.pdf"
        if not proof.exists():
            print(f"  {form_id}: no signed proof")
            continue

        block = crop(proof, 0, 435.0, 665.0, 30.0, 570.0)
        signature = bundle["signature"]
        stamp = bundle.get("stamp") or {}
        low = min(stamp.get("y", 40.0) - 9.0, signature["y"] - 16.0)
        high = signature["y"] + signature["height"] + 22.0
        strip = crop(proof, signature["page"] - 1, low, high, 30.0, 570.0)

        width = max(block.width, strip.width)
        combined = Image.new("RGB", (width, block.height + strip.height + 8), "white")
        combined.paste(block, (0, 0))
        combined.paste(strip, (0, block.height + 8))
        target = OUT / f"{form_id}.png"
        combined.save(target)
        print(f"  {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
