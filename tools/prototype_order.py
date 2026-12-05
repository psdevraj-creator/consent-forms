"""Build a throwaway prototype page that follows the printed form, section by section.

This is NOT the app. It exists so the order and the wording can be looked at before the
Yew page is rewritten: it reads one PDF, walks it page by page from the top, and emits the
printed headings, the printed paragraphs and one tick row per printed box — in the order
they appear on paper. Boxes the bundle does not yet contain are marked, in red, so the
gap is visible rather than hidden.

    python tools/prototype_order.py breast-abemaciclib rt-breast
    # writes target/prototype/<id>.html and prints the counts
"""

from __future__ import annotations

import html
import json
import pathlib
import sys

import pdfplumber

ROOT = pathlib.Path(__file__).resolve().parent.parent
FORMS = ROOT / "forms"
OUT = ROOT / "target" / "prototype"

ROW_TOLERANCE = 4.0
MIN_HEADING_SIZE = 11.5


def is_bold(font: str) -> bool:
    lowered = font.lower()
    return any(
        marker in lowered
        for marker in ("-b", "bold", "semibold", "medi", "black", "heavy", "demi")
    )


def page_boxes(page) -> list[dict]:
    """Every printed tick box: a Webding glyph (CRUK) or a small rectangle (RCR)."""
    boxes = []
    for word in page.extract_words(extra_attrs=["fontname"]):
        if "webding" in word["fontname"].lower():
            boxes.append(
                {
                    "x0": word["x0"],
                    "x1": word["x1"],
                    "top": word["top"],
                    "bottom": word["bottom"],
                }
            )
    for rect in page.rects:
        width = rect["x1"] - rect["x0"]
        height = rect["bottom"] - rect["top"]
        if 5.0 <= width <= 14.0 and 5.0 <= height <= 14.0:
            boxes.append(
                {
                    "x0": rect["x0"],
                    "x1": rect["x1"],
                    "top": rect["top"],
                    "bottom": rect["bottom"],
                }
            )
    return sorted(boxes, key=lambda box: (box["top"], box["x0"]))


def rows_of(words: list[dict]) -> list[dict]:
    rows: list[dict] = []
    for word in sorted(words, key=lambda item: item["top"]):
        if rows and abs(word["top"] - rows[-1]["top"]) <= ROW_TOLERANCE:
            rows[-1]["words"].append(word)
            rows[-1]["top"] = min(rows[-1]["top"], word["top"])
            rows[-1]["bottom"] = max(rows[-1]["bottom"], word["bottom"])
        else:
            rows.append({"top": word["top"], "bottom": word["bottom"], "words": [word]})
    for row in rows:
        row["words"].sort(key=lambda item: item["x0"])
    return rows


def heading_of(row: dict) -> str | None:
    words = row["words"]
    if not words:
        return None
    bold = [word for word in words if is_bold(word["fontname"])]
    if not bold:
        return None
    size = max(word["size"] for word in bold)
    if size < MIN_HEADING_SIZE:
        return None
    text = " ".join(word["text"] for word in words).strip()
    if not text or len(text) > 90:
        return None
    # A line that starts with a tick box is an option, not a heading.
    if "webding" in words[0]["fontname"].lower():
        return None
    return text


def box_text(page_rows: list[dict], box: dict) -> str:
    """The words belonging to a box: to its right, then the following lines."""
    parts: list[str] = []
    started = False
    for row in page_rows:
        on_box_row = row["top"] - 2.0 <= box["top"] <= row["bottom"] + 2.0
        if not started:
            if not on_box_row:
                continue
            right = [
                word
                for word in row["words"]
                if word["x0"] >= box["x1"] - 1.0 and word["x0"] > box["x0"]
            ]
            if right:
                parts.append(" ".join(word["text"] for word in right))
                started = True
            continue
        # Continuation: stop at the next printed box on this page.
        if any("webding" in word["fontname"].lower() for word in row["words"]):
            break
        if heading_of(row):
            break
        text = " ".join(word["text"] for word in row["words"]).strip()
        if text:
            parts.append(text)
    return " ".join(parts).strip()


def build(form_id: str) -> dict:
    bundle_path = FORMS / f"{form_id}.json"
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    statement_by_position = {
        (statement["page"], round(statement["y"])): statement["index"]
        for statement in bundle.get("statements", [])
    }
    side_effect_by_position = {
        (tick["page"], round(tick.get("box_y", tick.get("y", 0.0)))): tick["index"]
        for tick in bundle.get("side_effects", [])
    }

    def nearest(mapping: dict, page: int, y: float, tolerance: float = 3.0) -> int | None:
        best: int | None = None
        best_gap: float | None = None
        for (other_page, other_y), index in mapping.items():
            if other_page != page:
                continue
            gap = abs(other_y - y)
            if gap <= tolerance and (best_gap is None or gap < best_gap):
                best, best_gap = index, gap
        return best

    pages = []
    unmatched = 0
    with pdfplumber.open(FORMS / f"{form_id}.pdf") as pdf:
        for number, page in enumerate(pdf.pages, start=1):
            words = page.extract_words(extra_attrs=["fontname", "size"])
            rows = rows_of(words)
            boxes = page_boxes(page)
            items: list[dict] = []

            for box in boxes:
                text = box_text(rows, box)
                y = page.height - (box["top"] + box["bottom"]) / 2.0
                index = nearest(statement_by_position, number, y)
                if index is None:
                    index = nearest(side_effect_by_position, number, y)
                if index is None:
                    unmatched += 1
                items.append(
                    {
                        "kind": "box",
                        "y": y,
                        "text": text,
                        "index": index,
                    }
                )

            for row in rows:
                title = heading_of(row)
                if title:
                    items.append(
                        {
                            "kind": "heading",
                            "y": page.height - row["top"],
                            "text": title,
                        }
                    )

            items.sort(key=lambda item: (-item["y"], item["kind"]))
            pages.append({"number": number, "items": items})

    return {
        "id": form_id,
        "name": bundle.get("regimen_name") or form_id,
        "unmatched": unmatched,
        "pages": pages,
    }


PAGE = """<!doctype html>
<html lang="en-GB">
  <head>
    <meta charset="utf-8" />
    <title>{name} - printed order</title>
    <style>
      :root {{ --ink:#15243b; --muted:#5b6b82; --line:#d7dee8; --blue:#005eb8; }}
      * {{ box-sizing: border-box; }}
      body {{ margin:0; background:#eef1f5; color:var(--ink);
             font-family:"Segoe UI",Inter,system-ui,sans-serif; }}
      header {{ background:#005eb8; color:#fff; padding:14px 24px; }}
      header h1 {{ margin:0; font-size:18px; font-weight:600; }}
      header p {{ margin:4px 0 0; font-size:13px; opacity:.9; }}
      main {{ max-width:900px; margin:24px auto 60px; }}
      .page {{ background:#fff; border:1px solid var(--line); border-radius:6px;
               padding:22px 28px; margin-bottom:18px; }}
      .page > h2 {{ margin:0 0 14px; font-size:12px; letter-spacing:.08em;
                    text-transform:uppercase; color:var(--muted); }}
      h3 {{ margin:20px 0 8px; font-size:15px; line-height:1.3; }}
      .box {{ display:flex; gap:10px; align-items:flex-start; padding:3px 0;
              font-size:14px; line-height:1.45; }}
      .box input {{ margin-top:3px; width:15px; height:15px; accent-color:var(--blue); }}
      .box.missing input {{ outline:2px solid #c0392b; }}
      .missing-note {{ color:#c0392b; font-size:11px; margin-left:6px; }}
      footer {{ max-width:900px; margin:0 auto 40px; color:var(--muted); font-size:12px; }}
    </style>
  </head>
  <body>
    <header>
      <h1>{name}</h1>
      <p>Prototype: every printed heading and every printed box, in the order the paper prints them.</p>
    </header>
    <main>
{body}
    </main>
    <footer>
      {unmatched} printed boxes on this form are not yet in the bundle (outlined in red).
      Nothing on this page was typed by hand: it is read from the PDF itself.
    </footer>
  </body>
</html>
"""


def render(page_data: dict) -> str:
    out: list[str] = []
    for page in page_data["pages"]:
        out.append('      <section class="page">')
        out.append(f"        <h2>Page {page['number']}</h2>")
        for item in page["items"]:
            text = html.escape(item["text"] or "")
            if item["kind"] == "heading":
                out.append(f"        <h3>{text}</h3>")
            else:
                missing = item["index"] is None
                klass = "box missing" if missing else "box"
                note = '<span class="missing-note">not yet in the bundle</span>' if missing else ""
                out.append(
                    f'        <label class="{klass}"><input type="checkbox" />'
                    f"<span>{text}{note}</span></label>"
                )
        out.append("      </section>")
    return "\n".join(out)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for form_id in sys.argv[1:]:
        page_data = build(form_id)
        document = PAGE.format(
            name=html.escape(page_data["name"]),
            body=render(page_data),
            unmatched=page_data["unmatched"],
        )
        target = OUT / f"{form_id}.html"
        target.write_text(document, encoding="utf-8")
        print(f"  {target}  pages={len(page_data['pages'])} unmatched boxes={page_data['unmatched']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
