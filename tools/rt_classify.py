"""Classify each RCR form's side-effect pages: simple list or four-column matrix."""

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


def box_columns(page: pdfplumber.page.Page) -> list[float]:
    xs: list[float] = []
    for rect in page.rects:
        width = rect["x1"] - rect["x0"]
        height = rect["bottom"] - rect["top"]
        if 7.0 <= width <= 13.0 and 7.0 <= height <= 13.0:
            xs.append(round(rect["x0"] / 5) * 5)
    return [x for x, count in collections.Counter(xs).most_common() if count >= 3]


def main() -> None:
    index = json.loads((RT / "index.json").read_text(encoding="utf-8"))
    for entry in index["forms"]:
        path = RT / entry["file"]
        with pdfplumber.open(path) as pdf:
            columns = set()
            for page in pdf.pages[1:-1]:
                columns |= set(box_columns(page))
            kind = "MATRIX" if len(columns) >= 3 else "list"
            print(f"{entry['id']:34s} {kind:7s} columns={sorted(columns)}")


if __name__ == "__main__":
    main()
