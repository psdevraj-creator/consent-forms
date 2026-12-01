"""Check that the RCR table columns sit in the same place on every form."""

from __future__ import annotations

import collections
import json
import pathlib
import sys
import warnings

warnings.filterwarnings("ignore")
sys.path.insert(0, str(pathlib.Path(__file__).parent))

import pdfplumber

ROOT = pathlib.Path(__file__).resolve().parent.parent
RT = ROOT / "sources" / "rt"


def main() -> None:
    index = json.loads((RT / "index.json").read_text(encoding="utf-8"))
    for entry in index["forms"]:
        path = RT / entry["file"]
        box_x: collections.Counter = collections.Counter()
        label_x: collections.Counter = collections.Counter()
        text_x: collections.Counter = collections.Counter()
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages[1:-1]:
                for rect in page.rects:
                    width = rect["x1"] - rect["x0"]
                    height = rect["bottom"] - rect["top"]
                    if 7.0 <= width <= 12.0 and 7.0 <= height <= 12.0:
                        box_x[round(rect["x0"])] += 1
                for word in page.extract_words():
                    if word["x0"] < 120:
                        label_x[round(word["x0"])] += 1
                    elif word["x0"] > 152:
                        text_x[round(word["x0"])] += 1
        boxes = ", ".join(f"{x}:{n}" for x, n in box_x.most_common(2)) or "none"
        labels = ", ".join(f"{x}:{n}" for x, n in label_x.most_common(2)) or "none"
        texts = ", ".join(f"{x}:{n}" for x, n in text_x.most_common(2)) or "none"
        print(f"{entry['id']:34s} boxes[{boxes}]  labels[{labels}]  text[{texts}]")


if __name__ == "__main__":
    main()
