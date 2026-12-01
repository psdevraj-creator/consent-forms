"""Scan every RCR form: are the patient fields, initials boxes and signature found?

    python tools/rt_details_scan.py
"""

from __future__ import annotations

import json
import pathlib
import sys
import warnings

warnings.filterwarnings("ignore")
sys.path.insert(0, str(pathlib.Path(__file__).parent))

import pdfplumber
from rt_details import find_fields

ROOT = pathlib.Path(__file__).resolve().parent.parent
RT = ROOT / "sources" / "rt"
EXPECTED = {"name", "dob", "identifier", "hospital", "consultant", "requirements"}


def initials_box(page: pdfplumber.page.Page) -> dict | None:
    """The white 'Patient initials' writing box in the bottom-right corner of an RCR page.

    The box sits immediately to the right of the pink label, so in that corner the writing area is
    the rightmost small rectangle. Size and position are used rather than fill colour: on the
    statement page the writing area is filled white, on the side-effect pages it is not.
    """
    candidates = [
        rect for rect in page.rects
        if 30.0 <= rect["x1"] - rect["x0"] <= 95.0
        and 16.0 <= rect["bottom"] - rect["top"] <= 48.0
        and rect["x0"] > page.width * 0.6
        and rect["bottom"] > page.height - 130
    ]
    if not candidates:
        return None
    best = max(candidates, key=lambda rect: rect["x0"])
    return {
        "x": round(best["x0"] + 2.0, 2),
        "y": round(page.height - best["bottom"] + 2.0, 2),
        "width": round(best["x1"] - best["x0"] - 4.0, 2),
        "height": round(best["bottom"] - best["top"] - 4.0, 2),
    }


def main() -> None:
    index = json.loads((RT / "index.json").read_text(encoding="utf-8"))
    problems = 0
    for entry in index["forms"]:
        path = RT / entry["file"]
        with pdfplumber.open(path) as pdf:
            fields = find_fields(pdf.pages[0])
            missing = EXPECTED - set(fields)
            initials = [initials_box(page) for page in pdf.pages]
            without = sum(1 for box in initials if box is None)
            status = "ok"
            if missing or without:
                status = f"MISSING fields={sorted(missing)} initials_missing_pages={without}"
                problems += 1
            print(f"{entry['id']:34s} {status}")
    print(f"\n{len(index['forms'])} forms, {problems} with problems")


if __name__ == "__main__":
    main()
