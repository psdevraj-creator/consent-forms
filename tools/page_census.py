"""Build the mirror-page data for every form and check it against the printed PDF.

The free, deterministic census that runs before any Hydrogen check:
  - every printed tick box has exactly one control on the web page, page by page;
  - every printed write-in rule is matched to a field with a position (a short list of
    known paper labels without a printed rule is allowed: the interpreter booking
    reference).

    python tools/page_census.py [form-id ...]      # default: every form in the catalogue
    # writes prototype/data/<id>.mirror.json and target/page-census.json
"""

from __future__ import annotations

import json
import os
import pathlib
import sys
import warnings

warnings.filterwarnings("ignore")

import pdfplumber

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import mirror_page
from form_page import page_boxes
from visibility import filter_hidden

KNOWN_NO_RULE = ("Interpreter booking reference",)


def main() -> int:
    catalogue = json.loads((ROOT / "assets" / "catalogue.json").read_text(encoding="utf-8"))
    ids = sys.argv[1:] or [entry["id"] for entry in catalogue["forms"]]
    results = []
    for number, form_id in enumerate(ids, start=1):
        record: dict = {"id": form_id}
        try:
            data = mirror_page.build(form_id)
        except Exception as error:  # noqa: BLE001
            record["error"] = f"{type(error).__name__}: {error}"
            results.append(record)
            print(f"{number}/{len(ids)} {form_id}: ERROR {record['error'][:90]}")
            continue
        target = ROOT / "prototype" / "data" / f"{form_id}.mirror.json"
        target.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        with pdfplumber.open(ROOT / "forms" / f"{form_id}.pdf") as pdf:
            printed = [
                len(filter_hidden(form_id, page_number, [], page_boxes(page), page)[1])
                for page_number, page in enumerate(pdf.pages, start=1)
            ]
        web = []
        for page in data["pages"]:
            count = 0
            for block in page["blocks"]:
                if block["kind"] in ("ticks", "choice_row"):
                    count += len(block["items"])
                elif block["kind"] == "matrix":
                    count += sum(
                        1
                        for row in block.get("rows", [])
                        for cell in row.get("cells", [])
                        if cell
                    )
                elif block["kind"] == "bands":
                    count += sum(len(group.get("items", [])) for group in block.get("groups", []))
            web.append(count)
        no_pos = [
            block["label"]
            for page in data["pages"]
            for block in page["blocks"]
            if block["kind"] == "field"
            and not block.get("pos")
            and not any(allowed.lower() in block["label"].lower() for allowed in KNOWN_NO_RULE)
            and not (form_id.startswith("rt-") and block["label"].strip() == "Date:")
        ]
        record.update(
            {
                "printed": printed,
                "web": web,
                "boxes_match": printed == web,
                "no_pos": no_pos,
                "pages": len(data["pages"]),
            }
        )
        results.append(record)
        flag = "ok" if printed == web and not no_pos else "CHECK"
        if flag != "ok":
            print(f"{number}/{len(ids)} {form_id}: {flag} printed={printed} web={web} no_pos={no_pos[:2]}")
        elif number % 25 == 0:
            print(f"{number}/{len(ids)} ... {form_id} ok")

    out = pathlib.Path(
        os.environ.get("PAGE_CENSUS_OUT", str(ROOT / "target" / "page-census.json"))
    )
    out.write_text(json.dumps(results, indent=1) + "\n", encoding="utf-8")
    bad = [r for r in results if r.get("error") or not r.get("boxes_match") or r.get("no_pos")]
    print(f"done: {len(results)} forms, {len(results) - len(bad)} clean, {len(bad)} to check -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
