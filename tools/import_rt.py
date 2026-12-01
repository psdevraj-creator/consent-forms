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

from rt_extract import column_centres, extract, extract_matrix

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


def build(entry: dict) -> dict | None:
    source = RT / entry["file"]
    matrix = is_matrix(source)
    result = extract_matrix(source) if matrix else extract(source)
    if not result["side_effects"]:
        return None

    for tick in result["side_effects"]:
        tick.pop("band", None)  # the app's `band` is a column number, not a heading
        tick.setdefault("margin_x", None)

    return {
        "id": entry["id"],
        "therapy": "radiotherapy",
        "tumour_site": entry["tumour_site"],
        "regimen_name": entry["title"],
        "layout": "matrix" if matrix else "list",
        "groups": result["groups"],
        "fields": {},
        "box_columns": [],
        "side_effects": result["side_effects"],
        "statements": [],
        "signature": None,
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
