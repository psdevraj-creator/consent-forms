"""Find the patient-detail lines on an RCR form and prove where text would go.

Each label ("Patient name:", "Date of birth:", …) sits above a ruled line; the handwriting goes
on that line. This locates the rule under each label and prints the position a typed value would
occupy. `--draw` renders a copy with sample values drawn in, so the positions can be looked at.

    python tools/rt_details.py rt-breast --draw
"""

from __future__ import annotations

import argparse
import pathlib
import sys
import warnings

warnings.filterwarnings("ignore")
sys.path.insert(0, str(pathlib.Path(__file__).parent))

import pdfplumber

ROOT = pathlib.Path(__file__).resolve().parent.parent
RT = ROOT / "sources" / "rt"

# Label as printed -> field key used by the app.
LABELS = {
    "patient name": "name",
    "date of birth": "dob",
    "patient unique identifier": "identifier",
    "name of hospital": "hospital",
    "responsible consultant": "consultant",
    "special requirements": "requirements",
}


def find_fields(page: pdfplumber.page.Page) -> dict[str, dict]:
    words = page.extract_words()
    rules = [
        line for line in page.lines
        if abs(line["bottom"] - line["top"]) < 2.0 and line["x1"] - line["x0"] > 80.0
    ]
    out: dict[str, dict] = {}

    for label, key in LABELS.items():
        hit = None
        for word in words:
            if word["text"].lower().startswith(label.split()[0].lower()):
                line = " ".join(
                    w["text"] for w in words
                    if abs(w["top"] - word["top"]) < 3.0 and w["x0"] >= word["x0"]
                ).lower()
                if line.startswith(label):
                    hit = word
                    break
        if hit is None:
            continue

        # The rule this label belongs to: the nearest horizontal line just below it that starts
        # at the label's own column, so the right-hand fields do not measure the left rule.
        below = [
            line for line in rules
            if line["top"] >= hit["bottom"] - 2.0 and line["top"] - hit["bottom"] < 40.0
        ]
        same_column = [line for line in below if abs(line["x0"] - hit["x0"]) < 25.0]
        candidates = same_column or below
        if not candidates:
            continue
        rule = min(candidates, key=lambda line: line["top"])

        out[key] = {
            "page": None,
            "x": round(hit["x0"], 2),
            "y": round(page.height - rule["top"] + 2.0, 2),
            "width": round(min(rule["x1"], page.width - 40.0) - hit["x0"] - 4.0, 2),
            "size": 9.5,
        }
    return out


def page_headers(pdf) -> list[dict]:
    """The patient name and identifier lines repeated at the top of pages 2 onwards.

    RCR forms repeat them on every continuation page, and a full-version print must not leave
    those blank.
    """
    out: list[dict] = []
    for number, page in enumerate(pdf.pages, 1):
        if number == 1:
            continue
        words = page.extract_words()
        rules = [
            line
            for line in page.lines
            if abs(line["bottom"] - line["top"]) < 2.0 and line["x1"] - line["x0"] > 80.0
        ]
        found: dict[str, dict] = {}
        for label, key in (
            ("patient name", "name"),
            ("patient unique identifier", "identifier"),
        ):
            hit = None
            for word in words:
                line_text = " ".join(
                    w["text"] for w in words
                    if abs(w["top"] - word["top"]) < 3.0 and w["x0"] >= word["x0"]
                ).lower()
                if line_text.startswith(label):
                    hit = word
                    break
            if hit is None:
                continue
            below = [line for line in rules if line["top"] >= hit["bottom"] - 2.0]
            same_column = [line for line in below if abs(line["x0"] - hit["x0"]) < 25.0]
            candidates = same_column or below
            if not candidates:
                continue
            rule = min(candidates, key=lambda line: line["top"])
            if rule["top"] - hit["bottom"] > 40.0:
                continue
            found[key] = {
                "page": number,
                "x": round(hit["x0"], 2),
                "y": round(page.height - rule["top"] + 2.0, 2),
                "size": 9.5,
                "max_width": round(min(rule["x1"], page.width - 40.0) - hit["x0"] - 4.0, 2),
            }
        if found:
            out.append({"page": number, **found})
    return out


def statement_fields(pdf) -> dict:
    """The health professional's and the patient's lines on the statement page.

    Keys: clinician_signature (a box), clinician_name, job_title, clinician_date,
    patient_name, patient_date, confirm_signature, confirm_name, confirm_date.
    """
    out: dict = {}
    for number, page in enumerate(pdf.pages, 1):
        words = page.extract_words()
        rules = [
            line
            for line in page.lines
            if abs(line["bottom"] - line["top"]) < 2.0 and line["x1"] - line["x0"] > 60.0
        ]

        def label_at(text: str, _words=words) -> list[dict]:
            return [w for w in _words if w["text"].lower().strip() == text]

        def line_below(hit: dict, width_floor: float = 60.0, _rules=rules) -> dict | None:
            below = [
                line for line in _rules
                if line["top"] >= hit["bottom"] - 2.0 and line["top"] - hit["bottom"] < 40.0
            ]
            same_column = [line for line in below if abs(line["x0"] - hit["x0"]) < 25.0]
            candidates = same_column or below
            if not candidates:
                return None
            rule = min(candidates, key=lambda line: line["top"])
            if rule["x1"] - rule["x0"] < width_floor:
                return None
            return rule

        def as_field(hit: dict, _page=page, _number=number) -> dict | None:
            rule = line_below(hit)
            if rule is None:
                # Some panels print a white box rather than a rule; write just below the label.
                baseline = _page.height - hit["bottom"] - 11.0
                if baseline < 25.0:
                    return None
                return {
                    "page": _number,
                    "x": round(hit["x0"] + 1.0, 2),
                    "y": round(baseline, 2),
                    "size": 9.5,
                    "max_width": 110.0,
                }
            return {
                "page": _number,
                "x": round(hit["x0"], 2),
                "y": round(_page.height - rule["top"] + 2.0, 2),
                "size": 9.5,
                "max_width": round(min(rule["x1"], _page.width - 30.0) - hit["x0"] - 4.0, 2),
            }

        def as_box(hit: dict, height: float = 16.0, _page=page, _number=number) -> dict | None:
            rule = line_below(hit, width_floor=80.0)
            if rule is None:
                return None
            return {
                "page": _number,
                "x": round(hit["x0"], 2),
                "y": round(_page.height - rule["top"] + 2.0, 2),
                "width": round(min(rule["x1"], _page.width - 30.0) - hit["x0"] - 4.0, 2),
                "height": height,
            }

        signatures = [w for w in label_at("signature:") if w["x0"] < 430.0]
        right_signatures = [w for w in label_at("signature:") if w["x0"] >= 430.0]
        dates = label_at("date:")
        names = label_at("name:")

        if signatures:
            # Anchor on the "Statement of patient" heading: the health professional signs above
            # it, the patient below it. Some forms print a second, unrelated signature band
            # further down (brachytherapy's anaesthesia statement), which must not be taken as
            # the patient's.
            heading = None
            for word in words:
                if word["text"].lower() == "statement" and word["x0"] < 200.0:
                    same_line = [
                        w for w in words
                        if abs(w["top"] - word["top"]) < 3.0 and w["x0"] > word["x0"]
                    ]
                    if any(w["text"].lower().startswith("patient") for w in same_line):
                        heading = word
                        break

            if heading is not None:
                above = [s for s in signatures if s["top"] < heading["top"] - 2.0]
                below = [s for s in signatures if s["top"] > heading["top"] + 2.0]
                hp = min(above, key=lambda s: s["top"]) if above else max(signatures, key=lambda s: s["top"])
                patient = min(below, key=lambda s: s["top"]) if below else min(signatures, key=lambda s: s["top"])
            else:
                hp = min(signatures, key=lambda s: s["top"])
                patient = max(signatures, key=lambda s: s["top"])
            if box := as_box(hp):
                out.setdefault("clinician_signature", box)
            if box := as_box(patient):
                out.setdefault("patient_statement_signature", box)

            near_hp_date = min(
                (d for d in dates if d["x0"] > 250.0 and abs(d["top"] - hp["top"]) < 40.0),
                key=lambda d: abs(d["top"] - hp["top"]),
                default=None,
            )
            if near_hp_date and (field := as_field(near_hp_date)):
                out.setdefault("clinician_date", field)

            below_names = [n for n in names if n["x0"] < 430.0 and n["top"] > hp["top"]]
            if below_names:
                hp_name = min(below_names, key=lambda n: n["top"])
                if field := as_field(hp_name):
                    out.setdefault("clinician_name", field)
                job = min(
                    (w for w in words if w["text"].lower() == "job"),
                    key=lambda w: abs(w["top"] - hp_name["top"]),
                    default=None,
                )
                if job is not None and (field := as_field(job)):
                    out.setdefault("job_title", field)

            patient_names = [n for n in names if n["x0"] < 430.0 and n["top"] > patient["top"]]
            if patient_names:
                patient_name = min(patient_names, key=lambda n: n["top"])
                if field := as_field(patient_name):
                    out.setdefault("patient_name", field)
                near_patient_date = min(
                    (d for d in dates if abs(d["top"] - patient_name["top"]) < 12.0),
                    key=lambda d: abs(d["top"] - patient_name["top"]),
                    default=None,
                )
                if near_patient_date and (field := as_field(near_patient_date)):
                    out.setdefault("patient_date", field)

        if right_signatures:
            # The panel above the confirmation box is the interpreter's or witness's statement.
            # It must stay blank unless someone actually signs it, so nothing is drawn there.
            initials = [
                w for w in words
                if w["text"].lower() == "initials" and w["x0"] >= 430.0
            ]
            if initials:
                marker = initials[0]
                below = [
                    d for d in dates
                    if d["x0"] >= 430.0 and d["top"] > marker["top"]
                ]
                if below:
                    closest = min(below, key=lambda d: d["top"])
                    if field := as_field(closest):
                        out.setdefault("confirm_date", field)
            if "confirm_date" not in out:
                # Fall back to the lowest "Date:" in the right-hand column.
                right_dates = [d for d in dates if d["x0"] >= 430.0]
                if right_dates:
                    lowest = max(right_dates, key=lambda d: d["top"])
                    if field := as_field(lowest):
                        out.setdefault("confirm_date", field)
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("form_id")
    parser.add_argument("--draw", action="store_true")
    args = parser.parse_args()

    path = RT / f"{args.form_id}.pdf"
    with pdfplumber.open(path) as pdf:
        page = pdf.pages[0]
        fields = find_fields(page)
        for key, value in fields.items():
            print(f"  {key:12s} x={value['x']:6.1f} y={value['y']:6.1f} w={value['width']:6.1f}")

    if args.draw and fields:
        import pypdfium2 as pdfium
        from PIL import ImageDraw

        image = pdfium.PdfDocument(str(path))[0].render(scale=2.0).to_pil()
        draw = ImageDraw.Draw(image)
        for key, value in fields.items():
            x = value["x"] * 2.0
            y = (page.height - value["y"]) * 2.0
            draw.text((x, y - 20), f"{key} sample", fill=(200, 0, 0))
            draw.line((x, y, x + value["width"] * 2.0, y), fill=(0, 0, 220), width=1)
        out = ROOT / "target" / "rt-details"
        out.mkdir(parents=True, exist_ok=True)
        target = out / f"{args.form_id}.png"
        image.save(target)
        print(f"  drawn: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
