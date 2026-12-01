"""Move a patient field back onto its own printed line.

Some SACT bundles place a value in the right-hand column when its label sits on the left, so the
name prints under the wrong heading. This puts it back beside its own label and caps the width to
the page.

    python tools/fix_field_positions.py --check
    python tools/fix_field_positions.py --apply
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
import warnings

warnings.filterwarnings("ignore")

import pdfplumber

ROOT = pathlib.Path(__file__).resolve().parent.parent
FORMS = ROOT / "forms"

# Only the consultant line shows this defect: the value lands in the right-hand column. The other
# fields sit immediately after their label and must not be touched.
LABELS = {
    "consultant": ("consultant",),
}
TOLERANCE = 100.0


def label_right(page, field: dict, needles: tuple[str, ...]) -> float | None:
    height = page.height
    words = page.extract_words()
    hits = [
        word
        for word in words
        if any(needle in word["text"].lower() for needle in needles)
        and abs((height - word["top"]) - field["y"]) < 40.0
    ]
    if not hits:
        return None
    return max(word["x1"] for word in hits)


def clamp_signature(page, signature: dict) -> bool:
    """Keep the signature from running over a "Date:" printed on the same line."""
    height = page.height
    words = page.extract_words()
    labels = [
        word
        for word in words
        if word["text"].lower().strip() in {"date:", "date"}
        and abs((height - word["top"]) - signature["y"]) < 12.0
        and word["x0"] > signature["x"] + 40.0
    ]
    if not labels:
        return False
    limit = min(word["x0"] for word in labels) - 8.0
    width = limit - signature["x"]
    if width <= 20.0 or width >= signature["width"]:
        return False
    signature["width"] = round(width, 2)
    return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    moved: list[tuple[str, str, float, float]] = []
    clamped: list[tuple[str, float]] = []
    for path in sorted(FORMS.glob("*.json")):
        if path.stem.startswith("rt-"):
            continue
        bundle = json.loads(path.read_text(encoding="utf-8"))
        fields = bundle.get("fields", {})
        changed = False
        with pdfplumber.open(FORMS / f"{path.stem}.pdf") as pdf:
            signature = bundle.get("signature")
            if signature:
                page = pdf.pages[signature["page"] - 1]
                if clamp_signature(page, signature):
                    clamped.append((path.stem, signature["width"]))
                    changed = True
            for key, needles in LABELS.items():
                field = fields.get(key)
                if not field:
                    continue
                page = pdf.pages[field["page"] - 1]
                right = label_right(page, field, needles)
                if right is None:
                    continue
                if field["x"] > right + TOLERANCE:
                    moved.append((path.stem, key, field["x"], right + 4.0))
                    field["x"] = round(right + 4.0, 2)
                    field["max_width"] = round(page.width - 40.0 - field["x"], 2)
                    changed = True
        if changed and args.apply:
            path.write_text(json.dumps(bundle, ensure_ascii=False) + "\n", encoding="utf-8")

    print("fields off their label:", len(moved))
    for row in moved[:15]:
        print("   {:<46} {:<14} x {:.0f} -> {:.0f}".format(*row))
    print("signatures clamped before a date:", len(clamped))
    for row in clamped[:10]:
        print("   {:<46} width -> {:.0f}".format(*row))
    if args.apply:
        print("applied")
    return 0


if __name__ == "__main__":
    sys.exit(main())
