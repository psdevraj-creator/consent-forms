"""Build side-by-side paper/web page images for visual checking.

    python tools/make_pairs.py <form-id> [<form-id> ...]

Writes target/visual-check/<id>/paper-pN.jpg and pair-pN.jpg (paper left, web right).
Web screenshots (web-pN.png) must already exist from shoot-all.cjs.
"""

from __future__ import annotations

import pathlib
import sys
import warnings

warnings.filterwarnings("ignore")

import pypdfium2 as pdfium
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
FORMS = ROOT / "forms"
OUT = ROOT / "target" / "visual-check"
MAX_HEIGHT = 1400
GAP = 18


def render_paper(form_id: str) -> int:
    doc = pdfium.PdfDocument(str(FORMS / f"{form_id}.pdf"))
    out_dir = OUT / form_id
    out_dir.mkdir(parents=True, exist_ok=True)
    for page_index in range(len(doc)):
        number = page_index + 1
        image = doc[page_index].render(scale=1.6).to_pil().convert("RGB")
        image.save(out_dir / f"paper-p{number}.jpg", quality=85)
    return len(doc)


def make_pairs(form_id: str, pages: int) -> None:
    out_dir = OUT / form_id
    for number in range(1, pages + 1):
        paper_path = out_dir / f"paper-p{number}.jpg"
        web_path = out_dir / f"web-p{number}.png"
        if not paper_path.exists() or not web_path.exists():
            continue
        paper = Image.open(paper_path).convert("RGB")
        web = Image.open(web_path).convert("RGB")
        scale = min(1.0, MAX_HEIGHT / max(paper.height, web.height))
        paper = paper.resize(
            (max(1, round(paper.width * scale)), max(1, round(paper.height * scale))),
            Image.LANCZOS,
        )
        web = web.resize(
            (max(1, round(web.width * scale)), max(1, round(web.height * scale))),
            Image.LANCZOS,
        )
        height = max(paper.height, web.height)
        canvas = Image.new("RGB", (paper.width + GAP + web.width, height), (235, 238, 242))
        canvas.paste(paper, (0, 0))
        canvas.paste(web, (paper.width + GAP, 0))
        canvas.save(out_dir / f"pair-p{number}.jpg", quality=82)


def main() -> int:
    ids = sys.argv[1:]
    if "--all" in ids:
        import json

        catalogue = json.loads((ROOT / "assets" / "catalogue.json").read_text(encoding="utf-8"))
        ids = [entry["id"] for entry in catalogue["forms"]]
    if not ids:
        print(__doc__)
        return 1
    for form_id in ids:
        pages = render_paper(form_id)
        make_pairs(form_id, pages)
        print(f"  {form_id}: {pages} pages")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
