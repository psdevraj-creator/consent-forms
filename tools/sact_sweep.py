"""Signed proof for one SACT form: draw the details, a signature and the stamp, then crop.

Two steps, kept separate so nothing is ever marked verified before it has been looked at:

    python tools/sact_sweep.py --proof sact-breast-ec
    python tools/sact_sweep.py --verify sact-breast-ec     # after looking at the image
    python tools/sact_sweep.py --apply                     # writes stamp + details_verified

`--check` reports which forms are verified and which are not.
"""

from __future__ import annotations

import argparse
import io
import json
import pathlib
import sys

import pdfplumber
from PIL import Image
from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

ROOT = pathlib.Path(__file__).resolve().parent.parent
FORMS = ROOT / "forms"
PROOFS = ROOT / "target" / "sact-proof"
SWEEP = ROOT / "target" / "sact-sweep"
LEDGER = ROOT / "docs" / "sact-details-verified.txt"
SCALE = 2.0

SAMPLE = {
    "name": "Mrs Example Patient",
    "name_print": "Mrs Example Patient",
    "surname": "Patient",
    "given_names": "Example",
    "date_of_birth": "01/01/1970",
    "dob": "01/01/1970",
    "nhs_number": "123 456 7890",
    "identifier": "123 456 7890",
    "hospital": "St Elsewhere's Hospital",
    "consultant": "Dr A Consultant",
    "requirements": "Interpreter - Polish",
}
SIGNED_ON = "01/12/2026 09:30"


def stamp_position(pdf_path: pathlib.Path, signature: dict) -> dict | None:
    """Lowest clear band in the left column under the signature box, on the signature's page."""
    with pdfplumber.open(pdf_path) as pdf:
        page = pdf.pages[signature["page"] - 1]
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
        high = signature["y"] - 3.0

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
            return None
        return {"page": signature["page"], "x": 40.0, "y": round(best[0] + 8.0, 2), "size": 6.5}


def squiggle(box: dict) -> list[list[tuple[float, float]]]:
    x, y, width, height = box["x"], box["y"], box["width"], box["height"]
    first = []
    for index in range(31):
        t = index / 30
        first.append((x + 4 + t * (width - 8), y + height * 0.35 + height * 0.18 * ((index % 5) / 5 - 0.5) * 2))
    second = []
    for index in range(16):
        t = index / 15
        second.append((x + 8 + t * (width * 0.5), y + height * 0.7 - height * 0.3 * t))
    return [first, second]


def build_proof(bundle: dict, pdf_path: pathlib.Path, stamp: dict, target: pathlib.Path) -> None:
    reader = PdfReader(str(pdf_path))
    marks: dict[int, list] = {}

    for key, field in bundle.get("fields", {}).items():
        text = SAMPLE.get(key)
        if key == "consent_date":
            text = SIGNED_ON.split(" ")[0]
        if not text:
            continue

        def draw_text(c, field=field, text=text):
            size = field.get("size") or 9.5
            limit = field.get("max_width") or 0.0
            c.setFont("Helvetica", size)
            while limit and c.stringWidth(text, "Helvetica", size) > limit and size > 5:
                size -= 0.25
                c.setFont("Helvetica", size)
            c.drawString(field["x"] + 1.5, field["y"], text)

        marks.setdefault(field["page"], []).append(draw_text)

    signature = bundle.get("signature")
    if signature:
        def draw_signature(c, box=signature):
            c.setStrokeColorRGB(0.05, 0.05, 0.35)
            c.setLineWidth(1.1)
            for stroke in squiggle(box):
                path = c.beginPath()
                path.moveTo(*stroke[0])
                for point in stroke[1:]:
                    path.lineTo(*point)
                c.drawPath(path)

        marks.setdefault(signature["page"], []).append(draw_signature)

    def draw_stamp(c, stamp=stamp):
        c.setFont("Helvetica", stamp["size"])
        c.drawString(
            stamp["x"],
            stamp["y"],
            f"Completed on this device {SIGNED_ON} · code 0123456789ab · build proof",
        )

    marks.setdefault(stamp["page"], []).append(draw_stamp)

    writer = PdfWriter()
    for number, page in enumerate(reader.pages, 1):
        if number in marks:
            buffer = io.BytesIO()
            c = canvas.Canvas(buffer, pagesize=A4)
            for draw in marks[number]:
                draw(c)
            c.save()
            buffer.seek(0)
            page.merge_page(PdfReader(buffer).pages[0])
        writer.add_page(page)

    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("wb") as handle:
        writer.write(handle)


def crop(pdf_path: pathlib.Path, page_index: int, low: float, high: float, left: float, right: float) -> Image.Image:
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(str(pdf_path))
    page = document[page_index]
    image = page.render(scale=SCALE).to_pil()
    height = page.get_height()
    return image.crop(
        (int(left * SCALE), int((height - high) * SCALE), int(right * SCALE), int((height - low) * SCALE))
    )


def verified() -> set[str]:
    if not LEDGER.exists():
        return set()
    return {
        line.strip()
        for line in LEDGER.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--proof")
    parser.add_argument("--verify")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    if args.verify:
        form_id = args.verify
        bundle = json.loads((FORMS / f"{form_id}.json").read_text(encoding="utf-8"))
        stamp = stamp_position(FORMS / f"{form_id}.pdf", bundle["signature"])
        if stamp is None:
            print(f"  {form_id}: no clear band for the stamp — do not verify")
            return 1
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        current = verified()
        if form_id not in current:
            current.add(form_id)
            LEDGER.write_text(
                "# SACT forms whose patient details, signature and stamp were looked at\n"
                + "\n".join(sorted(current))
                + "\n",
                encoding="utf-8",
            )
        print(f"  verified: {form_id} ({len(current)} so far)")
        return 0

    if args.apply:
        current = verified()
        changed = 0
        for form_id in sorted(current):
            path = FORMS / f"{form_id}.json"
            if not path.exists():
                continue
            bundle = json.loads(path.read_text(encoding="utf-8"))
            stamp = stamp_position(FORMS / f"{form_id}.pdf", bundle["signature"])
            if stamp is None:
                print(f"  no stamp band: {form_id}")
                continue
            bundle["stamp"] = {**stamp, "max_width": 385.0}
            bundle["details_verified"] = True
            bundle.setdefault("initials", [])
            path.write_text(json.dumps(bundle, ensure_ascii=False) + "\n", encoding="utf-8")
            changed += 1
        print(f"  applied to {changed} browseable forms")
        return 0

    if args.check:
        current = verified()
        all_sact = sorted(p.stem for p in FORMS.glob("*.json") if not p.stem.startswith("rt-"))
        print(f"  verified {len(current)} of {len(all_sact)} SACT forms")
        print(f"  next: {next((f for f in all_sact if f not in current), 'none')}")
        return 0

    if args.proof:
        form_id = args.proof
        bundle = json.loads((FORMS / f"{form_id}.json").read_text(encoding="utf-8"))
        signature = bundle.get("signature")
        if not signature:
            print(f"  {form_id}: no signature box in the bundle")
            return 1
        stamp = stamp_position(FORMS / f"{form_id}.pdf", signature)
        if stamp is None:
            print(f"  {form_id}: no clear band for the stamp")
            return 1
        SWEEP.mkdir(parents=True, exist_ok=True)
        proof = SWEEP / f"{form_id}.pdf"
        build_proof(bundle, FORMS / f"{form_id}.pdf", stamp, proof)

        block = crop(proof, 0, 470.0, 720.0, 30.0, 570.0)
        low = min(stamp["y"] - 9.0, signature["y"] - 18.0)
        high = signature["y"] + signature["height"] + 22.0
        strip = crop(proof, signature["page"] - 1, low, high, 30.0, 570.0)
        width = max(block.width, strip.width)
        combined = Image.new("RGB", (width, block.height + strip.height + 8), "white")
        combined.paste(block, (0, 0))
        combined.paste(strip, (0, block.height + 8))
        combined.thumbnail((820, 900))
        target = SWEEP / f"{form_id}.png"
        combined.save(target)
        print(f"  {target}")
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
