"""Describe the RCR consent form layouts so the extractor can be designed against facts."""

from __future__ import annotations

import json
import pathlib
import re
import sys
import warnings

warnings.filterwarnings("ignore")
sys.path.insert(0, str(pathlib.Path(__file__).parent))

import pdfplumber

from draft_form_fields import box_rectangles, page_rows

ROOT = pathlib.Path(__file__).resolve().parent.parent
RT = ROOT / "sources" / "rt"


def main() -> None:
    index = json.loads((RT / "index.json").read_text(encoding="utf-8"))
    for entry in index["forms"][:6]:
        path = RT / entry["file"]
        with pdfplumber.open(path) as pdf:
            pages = len(pdf.pages)
            first = pdf.pages[0]
            print(f"== {entry['id']}  {pages} pages  {entry['title']}")
            for number, page in enumerate(pdf.pages[:3], 1):
                words = page.extract_words()
                glyphs = sum(
                    1
                    for w in words
                    if len(w["text"]) <= 2
                    and not re.search(r"[A-Za-z0-9]", w["text"].replace("c", ""))
                )
                rects = len(box_rectangles(page.rects))
                text = page.extract_text() or ""
                heads = [
                    line.strip()[:48]
                    for line in text.splitlines()
                    if re.match(r"(?i)^(common|occasional|other|side effects|risks|what)", line.strip())
                ]
                print(
                    f"   p{number}: words={len(words):4d} glyphs={glyphs:3d} squares={rects:3d}"
                    f" heads={heads[:2]}"
                )
        del first


if __name__ == "__main__":
    main()
