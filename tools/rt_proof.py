"""Draw sample patient details, a signature and initials into ONE form's PDF, to be looked at.

This is the reference for the Rust overlay: Helvetica at the form's own body size, baseline on the
printed rule, signature and initials as stroked vector paths inside their printed boxes.

    python tools/rt_proof.py rt-anal
"""

from __future__ import annotations

import io
import json
import pathlib
import sys

from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

ROOT = pathlib.Path(__file__).resolve().parent.parent
FORMS = ROOT / "forms"
OUT = ROOT / "target" / "rt-proof"

SAMPLE = {
    "name": "Mrs Example Patient",
    "dob": "01/01/1970",
    "identifier": "123 456 7890",
    "hospital": "St Elsewhere's Hospital",
    "consultant": "Dr A Consultant",
    "requirements": "Interpreter needed - Polish",
}


def squiggle(box: dict, scale: float = 1.0) -> list[list[tuple[float, float]]]:
    """Two crossing strokes that look like a signature, fitted inside the box."""
    x, y, w, h = box["x"], box["y"], box["width"], box["height"]
    strokes = []
    points = []
    steps = 40
    for i in range(steps + 1):
        t = i / steps
        points.append((x + 4 + t * (w - 8), y + h * 0.32 + (h * 0.22) * ((i % 7) / 7 - 0.5) * 2))
    strokes.append(points)
    points = []
    for i in range(21):
        t = i / 20
        points.append((x + 6 + t * (w * 0.55), y + h * 0.62 - (h * 0.3) * t + (h * 0.05) * ((i % 5) / 5)))
    strokes.append(points)
    return strokes


def initials_strokes(box: dict) -> list[list[tuple[float, float]]]:
    """Two letters, roughly, inside the small initials box."""
    x, y, h = box["x"], box["y"], box["height"]
    strokes = [
        [(x + 6, y + 4), (x + 11, y + h - 5), (x + 16, y + 4)],
        [(x + 22, y + h - 5), (x + 22, y + 4), (x + 30, y + 4)],
        [(x + 22, y + h / 2), (x + 28, y + h / 2)],
        [(x + 22, y + 4), (x + 31, y + 4)],
    ]
    return strokes


def main() -> int:
    form_id = sys.argv[1]
    bundle = json.loads((FORMS / f"{form_id}.json").read_text(encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)

    reader = PdfReader(str(FORMS / f"{form_id}.pdf"))
    pages = {number: page for number, page in enumerate(reader.pages, 1)}

    by_page: dict[int, list] = {}

    def mark(page: int, draw) -> None:
        by_page.setdefault(page, []).append(draw)

    for key, field in bundle["fields"].items():
        text = SAMPLE.get(key)
        if not text:
            continue

        def draw(c, field=field, text=text):
            size = field["size"]
            c.setFont("Helvetica", size)
            while c.stringWidth(text, "Helvetica", size) > field["max_width"] and size > 5:
                size -= 0.25
                c.setFont("Helvetica", size)
            c.drawString(field["x"] + 1.5, field["y"], text)

        mark(field["page"], draw)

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

        mark(signature["page"], draw_signature)

    for box in bundle.get("initials", []):
        def draw_initials(c, box=box):
            c.setStrokeColorRGB(0.05, 0.05, 0.35)
            c.setLineWidth(1.0)
            for stroke in initials_strokes(box):
                path = c.beginPath()
                path.moveTo(*stroke[0])
                for point in stroke[1:]:
                    path.lineTo(*point)
                c.drawPath(path)

        mark(box["page"], draw_initials)

    writer = PdfWriter()
    for number, page in pages.items():
        if number in by_page:
            buffer = io.BytesIO()
            c = canvas.Canvas(buffer, pagesize=A4)
            for draw in by_page[number]:
                draw(c)
            c.save()
            buffer.seek(0)
            overlay = PdfReader(buffer).pages[0]
            page.merge_page(overlay)
        writer.add_page(page)

    target = OUT / f"{form_id}.pdf"
    with target.open("wb") as handle:
        writer.write(handle)
    print(f"  {target}")
    print(f"  pages with marks: {sorted(by_page)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
