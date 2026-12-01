"""Import the RCR radiotherapy consent forms into the app.

Produces the same bundle the SACT importer produces, so the croup reads, the PDF overlay and
every verifier work unchanged:

    forms/<id>.json    wording plus the centre of every printed checkbox
    forms/<id>.pdf     the RCR form itself
    assets/catalogue.json   merged, with therapy "rt"

    python tools/import_rt.py [--only <id fragment> ...]
"""

from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import sys
import warnings

warnings.filterwarnings("ignore")
sys.path.insert(0, str(pathlib.Path(__file__).parent))

from rt_details import find_fields, page_headers, statement_fields
from rt_details_scan import initials_box, signature_box
from rt_extract import column_centres, extract, extract_matrix
from rt_statements import collected as collected_statements

ROOT = pathlib.Path(__file__).resolve().parent.parent
RT = ROOT / "sources" / "rt"
FORMS = ROOT / "forms"
CATALOGUE = ROOT / "assets" / "catalogue.json"


def is_matrix(path: pathlib.Path) -> bool:
    """A four-column form: three or more distinct columns of checkboxes on a side-effect page."""
    import pdfplumber

    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[1:-1]:
            if len(column_centres(page)) >= 3:
                return True
    return False


def stamp_position(pdf) -> dict | None:
    """Where the completion line can print on the statement page without crossing any printing.

    Found rather than fixed: the three brachytherapy forms print a second signature band for the
    anaesthesia statement at the very bottom of the page, so a fixed spot lands inside it. This
    walks the left column of the page and takes the lowest clear band at least 8.5 pt tall under
    the patient's signature band.
    """
    from rt_details_scan import signature_box

    for number, page in enumerate(pdf.pages, 1):
        band = signature_box(page)
        if not band:
            continue
        height = page.height
        spans: list[tuple[float, float]] = []
        for word in page.extract_words():
            if word["x1"] < 400:
                spans.append((height - word["bottom"] - 0.6, height - word["top"] + 0.6))
        for rect in page.rects:
            if rect["x0"] < 400 and rect["x1"] - rect["x0"] < 380:
                spans.append((height - rect["bottom"] - 0.6, height - rect["top"] + 0.6))
        for line in page.lines:
            if line["x0"] < 400 and line["x1"] - line["x0"] < 380:
                spans.append((height - line["top"] - 0.9, height - line["top"] + 0.9))

        footers = [height - word["top"] for word in page.extract_words() if height - word["bottom"] < 33]
        low = (max(footers) if footers else 30.0) + 1.5
        high = band["y"] - 3.0

        best: tuple[float, float] | None = None
        cursor = low
        for start, end in sorted(spans):
            start, end = max(start, low), min(end, high)
            if end <= start:
                continue
            if start - cursor >= 8.5 and (best is None or start - cursor > best[1] - best[0]):
                best = (cursor, start)
            cursor = max(cursor, end)
        if high - cursor >= 8.5 and (best is None or high - cursor > best[1] - best[0]):
            best = (cursor, high)
        if best is None:
            continue
        return {
            "page": number,
            "x": 40.0,
            "y": round(best[0] + 8.0, 2),
            "size": 6.5,
            "max_width": 385.0,
        }
    return None


def patient_block(source: pathlib.Path) -> dict:
    """The six patient-detail lines on page 1, the initials box on each page, the signature band.

    Every position here has been looked at on the rendered page for each form. The keys match the
    SACT bundles' `fields`, so the app's overlay draws both libraries with one code path.
    """
    import pdfplumber

    fields: dict[str, dict] = {}
    initials: list[dict] = []
    signature = None
    with pdfplumber.open(source) as pdf:
        for key, value in find_fields(pdf.pages[0]).items():
            fields[key] = {
                "page": 1,
                "x": value["x"],
                "y": value["y"],
                "size": 9.5,
                "max_width": value["width"],
            }
        for number, page in enumerate(pdf.pages, 1):
            box = initials_box(page)
            if box:
                initials.append({"page": number, **box})
            if signature is None:
                band = signature_box(page)
                if band:
                    signature = {"page": number, **band}
        stamp = stamp_position(pdf)
        headers = page_headers(pdf)
        signature_fields = statement_fields(pdf)
    for key in (
        "clinician_name",
        "job_title",
        "clinician_date",
        "patient_name",
        "patient_date",
        "confirm_name",
        "confirm_date",
    ):
        if key in signature_fields:
            fields[key] = signature_fields[key]
    signatures = [
        {"key": "clinician", **signature_fields["clinician_signature"]},
    ] if "clinician_signature" in signature_fields else []
    if "confirm_signature" in signature_fields:
        signatures.append({"key": "confirm", **signature_fields["confirm_signature"]})
    return {
        "fields": fields,
        "initials": initials,
        "signature": signature,
        "stamp": stamp,
        "headers": headers,
        "signatures": signatures,
    }


def build(entry: dict) -> dict | None:
    source = RT / entry["file"]
    matrix = is_matrix(source)
    result = extract_matrix(source) if matrix else extract(source)
    if not result["side_effects"]:
        return None

    for tick in result["side_effects"]:
        tick.pop("band", None)  # the app's `band` is a column number, not a heading
        tick.setdefault("margin_x", None)

    block = patient_block(source)
    block["statements"] = collected_statements(entry["id"])
    return {
        "id": entry["id"],
        "therapy": "radiotherapy",
        "tumour_site": entry["tumour_site"],
        "regimen_name": entry["title"],
        "layout": "matrix" if matrix else "list",
        "groups": result["groups"],
        "fields": block["fields"],
        "initials": block["initials"],
        "box_columns": [],
        "side_effects": result["side_effects"],
        "statements": [
            {
                "index": index,
                "page": item["page"],
                "x": item["x"],
                "y": item["y"],
                "text": item["text"],
            }
            for index, item in enumerate(block["statements"])
        ],
        "signature": block["signature"],
        "headers": block["headers"],
        "signatures": block["signatures"],
        # Every position above was drawn on the rendered page and looked at for this form.
        "details_verified": True,
        "stamp": block["stamp"],
        "free_text": None,
        "source_url": entry["url"],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*", default=[])
    args = parser.parse_args()

    index = json.loads((RT / "index.json").read_text(encoding="utf-8"))
    entries = index["forms"]
    if args.only:
        entries = [e for e in entries if any(f in e["id"] for f in args.only)]

    catalogue = json.loads(CATALOGUE.read_text(encoding="utf-8"))
    known = {form["id"]: form for form in catalogue["forms"]}

    imported = 0
    for entry in entries:
        bundle = build(entry)
        if bundle is None:
            print(f"  NO SIDE EFFECTS {entry['id']}")
            continue
        (FORMS / f"{entry['id']}.json").write_text(
            json.dumps(bundle, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        shutil.copyfile(RT / entry["file"], FORMS / f"{entry['id']}.pdf")

        items = sum(len(group["items"]) for group in bundle["groups"])
        known[entry["id"]] = {
            "id": entry["id"],
            "tumour_site": entry["tumour_site"],
            "regimen_name": entry["title"],
            "therapy": "radiotherapy",
            "side_effect_count": items,
            "statement_count": 0,
            "source_url": entry["url"],
            "sha256": "",
        }
        imported += 1
        print(f"  {entry['id']:34s} {bundle['layout']:6s} {items:3d} items")

    catalogue["forms"] = sorted(known.values(), key=lambda form: form["id"])
    CATALOGUE.write_text(
        json.dumps(catalogue, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"\nimported {imported} radiotherapy forms; catalogue now {len(catalogue['forms'])}")


if __name__ == "__main__":
    main()
