"""Verify the imported radiotherapy forms, the same way the SACT forms are verified.

Five checks, each catching a different fault:

  1 STRUCTURE  the bundle is complete: groups, one tick per side effect, indexes in order
  2 FIDELITY   every side effect's wording is really printed on the form
  3 BOX EXISTS every tick sits on a checkbox the form prints (within 0.6 pt)
  4 BOX TICKED every checkbox in the side-effect table receives a tick
  5 RENDER     handled by tools/verify_renders.py against the same proofs

Usage:
    python tools/verify_rt.py [--only <id fragment> ...]
"""

from __future__ import annotations

import argparse
import csv
import json
import pathlib
import re
import sys
import warnings

warnings.filterwarnings("ignore")
sys.path.insert(0, str(pathlib.Path(__file__).parent))

import pdfplumber

ROOT = pathlib.Path(__file__).resolve().parent.parent
FORMS = ROOT / "forms"
REPORTS = ROOT / "reports"
TOLERANCE = 0.6
FOOTER = 55.0


def norm(text: str) -> str:
    text = text.replace("\u2013", "-").replace("\u2014", "-").replace("\u2019", "'")
    return re.sub(r"[^a-z0-9]", "", text.lower())


def printed_boxes(page: pdfplumber.page.Page) -> list[tuple[float, float]]:
    """Centres of every checkbox the form prints, in both RCR layouts."""
    centres: list[tuple[float, float]] = []
    seen: set[tuple[float, float]] = set()
    for rect in page.rects:
        width = rect["x1"] - rect["x0"]
        height = rect["bottom"] - rect["top"]
        if not (7.0 <= width <= 13.0 and 7.0 <= height <= 13.0):
            continue
        if rect["x0"] < 130.0:
            continue  # the frequency legend, not a checkbox
        if rect["bottom"] > page.height - FOOTER:
            continue
        centre = (
            round((rect["x0"] + rect["x1"]) / 2.0, 1),
            round(page.height - (rect["top"] + rect["bottom"]) / 2.0, 1),
        )
        if centre in seen:
            continue
        seen.add(centre)
        centres.append(centre)
    return centres


def page_text(pdf_path: pathlib.Path) -> dict[int, str]:
    """Each page's wording in the PDF's own text order, with punctuation and spaces removed.

    Sorting the words here would break phrases whose letters are drawn in separate runs (a bold
    initial letter is often positioned a fraction higher), so the content-stream order is kept.
    """
    pages: dict[int, str] = {}
    with pdfplumber.open(pdf_path) as pdf:
        for number, page in enumerate(pdf.pages, 1):
            pages[number] = norm("".join(word["text"] for word in page.extract_words()))
    return pages


def check(path: pathlib.Path) -> dict:
    bundle = json.loads(path.read_text(encoding="utf-8"))
    result = {"id": path.stem, "pass": True, "items": 0, "ticks": 0, "boxes": 0, "errors": []}
    errors: list[str] = result["errors"]

    items = [item for group in bundle.get("groups", []) for item in group["items"]]
    ticks = bundle.get("side_effects", [])
    result["items"] = len(items)
    result["ticks"] = len(ticks)

    if not bundle.get("groups"):
        errors.append("no side-effect groups")
    if len(ticks) != len(items):
        errors.append(f"tick positions {len(ticks)} != side effects {len(items)}")
    if [tick["index"] for tick in ticks] != list(range(len(ticks))):
        errors.append("tick indexes are not 0..n")

    pdf_path = FORMS / f"{path.stem}.pdf"
    if not pdf_path.exists():
        errors.append("missing PDF")
        result["pass"] = False
        return result

    text = page_text(pdf_path)

    with pdfplumber.open(pdf_path) as pdf:
        cache: dict[int, list[tuple[float, float]]] = {}
        band_cache: dict[int, list[tuple[float, float]]] = {}

        for tick in ticks:
            page_number = tick.get("page")
            x, y = tick.get("box_x"), tick.get("box_y")
            if x is None or y is None:
                errors.append(f"item {tick['index']}: no position")
                continue
            if page_number not in cache:
                page = pdf.pages[page_number - 1]
                cache[page_number] = printed_boxes(page)
            centres = cache[page_number]
            if not centres:
                errors.append(f"item {tick['index']}: page {page_number} prints no boxes")
                continue
            nearest = min(abs(cx - x) + abs(cy - y) for cx, cy in centres)
            if nearest > TOLERANCE:
                errors.append(
                    f"item {tick['index']}: {nearest:.1f} pt from a printed box "
                    f"on page {page_number}"
                )

        # Every printed box in the table must be ticked (check 4) — except a blank write-in row,
        # where the form prints boxes for the clinician to use by hand and there is no symptom
        # text beside them.
        ticked = {(t["page"], round(t["box_x"], 1), round(t["box_y"], 1)) for t in ticks}
        for page_number in sorted({t["page"] for t in ticks}):
            page = pdf.pages[page_number - 1]
            if page_number not in band_cache:
                band_cache[page_number] = printed_boxes(page)
            columns = sorted({cx for cx, _ in band_cache[page_number]})
            left_of_boxes = (columns[0] - 60.0) if columns else 0.0
            symptom_words = [
                w for w in page.extract_words()
                if w["x0"] < left_of_boxes and w["top"] > 150.0
            ]
            for cx, cy in band_cache[page_number]:
                row_top = page.height - cy
                has_wording = any(
                    abs((word["top"] + word["bottom"]) / 2.0 - row_top) < 14.0
                    for word in symptom_words
                )
                if not has_wording:
                    continue  # a blank write-in row, not a side effect
                hit = any(
                    abs(cx - tx) < 1.0 and abs(cy - ty) < 1.0
                    for page_id, tx, ty in ticked
                    if page_id == page_number
                )
                if not hit:
                    errors.append(
                        f"page {page_number}: printed box at ({cx:.0f},{cy:.0f}) is not ticked"
                    )
        result["boxes"] = sum(len(cache[p]) for p in cache)

    # Fidelity: the wording must be printed on the form. Line breaks and typographic dashes
    # differ between the extraction and the page, so a short, punctuation-free prefix is
    # compared; anything it cannot find is reported for a human to look at.
    for position, item in enumerate(items):
        needle = norm(item)
        if not needle:
            continue
        head = needle[:25]
        page_number = ticks[position]["page"] if position < len(ticks) else None
        haystack = text.get(page_number, "") if page_number else "".join(text.values())
        if head not in haystack:
            errors.append(f"item {position} not found on the form: {item[:56]}")

    if errors:
        result["pass"] = False
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*", default=[])
    args = parser.parse_args()

    REPORTS.mkdir(exist_ok=True)
    paths = sorted(FORMS.glob("rt-*.json"))
    if args.only:
        paths = [path for path in paths if any(f in path.stem for f in args.only)]

    rows = [check(path) for path in paths]
    with (REPORTS / "rt_verification.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["id", "pass", "items", "ticks", "boxes", "errors"]
        )
        writer.writeheader()
        for row in rows:
            writer.writerow({**row, "errors": " | ".join(row["errors"])})

    failures = [row for row in rows if not row["pass"]]
    print(f"forms checked : {len(rows)}")
    print(f"side effects  : {sum(row['items'] for row in rows)}")
    print(f"ticks         : {sum(row['ticks'] for row in rows)}")
    print(f"printed boxes : {sum(row['boxes'] for row in rows)}")
    print(f"passed        : {len(rows) - len(failures)}")
    print(f"failed        : {len(failures)}")
    for row in failures[:12]:
        print("  ", row["id"], "->", row["errors"][0].encode("ascii", "replace").decode()[:90])


if __name__ == "__main__":
    main()
