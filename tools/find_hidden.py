"""Find text/boxes in PDFs that are present in the content stream but invisible in the
rendered page (covered by white shapes). Scans all or given forms."""
from __future__ import annotations

import json
import pathlib
import sys
import warnings

warnings.filterwarnings("ignore")

import pdfplumber
import pypdfium2 as pdfium

ROOT = pathlib.Path(__file__).resolve().parent.parent
FORMS = ROOT / "forms"


def main() -> int:
    ids = sys.argv[1:]
    if not ids:
        cat = json.loads((ROOT / "assets" / "catalogue.json").read_text(encoding="utf-8"))
        ids = [entry["id"] for entry in cat["forms"]]
    hits = []
    for form_id in ids:
        doc = pdfium.PdfDocument(str(FORMS / f"{form_id}.pdf"))
        with pdfplumber.open(FORMS / f"{form_id}.pdf") as pdf:
            for page_index, page in enumerate(pdf.pages):
                img = doc[page_index].render(scale=1.0).to_pil().convert("L")
                width, height = img.size
                hidden_words = []
                for word in page.extract_words():
                    x0 = max(0, int(word["x0"]) - 1)
                    x1 = min(width, int(word["x1"]) + 1)
                    y0 = max(0, int(word["top"]) - 1)
                    y1 = min(height, int(word["bottom"]) + 1)
                    if x1 <= x0 or y1 <= y0:
                        continue
                    minimum = img.crop((x0, y0, x1, y1)).getextrema()[0]
                    if minimum >= 225:
                        hidden_words.append(word["text"])
                if hidden_words:
                    hits.append((form_id, page_index + 1, hidden_words[:8]))
    for form_id, page, words in hits:
        print(f"{form_id} p{page}: {words}")
    print("forms with hidden words:", len({h[0] for h in hits}), "pages:", len(hits))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
