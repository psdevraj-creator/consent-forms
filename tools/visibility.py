"""Detect PDF words/boxes that are present in the content stream but invisible on the
rendered page (hidden layers, white shapes, or text hidden by a printed rule), and drop
them."""
from __future__ import annotations

import pathlib
import warnings

warnings.filterwarnings("ignore")

import pypdfium2 as pdfium
from PIL import ImageDraw

ROOT = pathlib.Path(__file__).resolve().parent.parent
FORMS = ROOT / "forms"
SCALE = 2.0

_CACHE_FORM: str | None = None
_CACHE_PAGES: dict[int, object] = {}


def _page_image(form_id: str, page_number: int):
    global _CACHE_FORM
    if _CACHE_FORM != form_id:
        _CACHE_FORM = form_id
        _CACHE_PAGES.clear()
    if page_number not in _CACHE_PAGES:
        doc = pdfium.PdfDocument(str(FORMS / f"{form_id}.pdf"))
        try:
            image = doc[page_number - 1].render(scale=SCALE).to_pil().convert("L")
        finally:
            del doc
        _CACHE_PAGES[page_number] = image
    return _CACHE_PAGES[page_number]


def _rule_boxes(page) -> list[tuple[float, float, float, float]]:
    """Long thin drawn rules (separator lines, table lines) that can be mistaken for
    ink from a nearby word when checking its crop."""
    if page is None:
        return []
    boxes: list[tuple[float, float, float, float]] = []
    for obj in list(page.rects) + list(page.lines) + list(page.curves):
        width = obj["x1"] - obj["x0"]
        height = obj["bottom"] - obj["top"]
        if (width > 20 and height <= 3) or (height > 20 and width <= 3):
            boxes.append((obj["x0"], obj["x1"], obj["top"], obj["bottom"]))
    return boxes


def _crop_visible(
    image,
    sx: float,
    sy: float,
    x0: float,
    x1: float,
    top: float,
    bottom: float,
    rules: list[tuple[float, float, float, float]] = (),
) -> bool:
    left = max(0, int(x0 * sx))
    right = min(image.width, int(x1 * sx) + 1)
    upper = max(0, int(top * sy))
    lower = min(image.height, int(bottom * sy) + 1)
    if right <= left or lower <= upper:
        return True
    crop = image.crop((left, upper, right, lower))
    if rules:
        draw = None
        for rx0, rx1, rt, rb in rules:
            ex0, ex1, et, eb = rx0 - 1.5, rx1 + 1.5, rt - 1.5, rb + 1.5
            if ex1 <= x0 or ex0 >= x1 or eb <= top or et >= bottom:
                continue
            cl = max(0, int(ex0 * sx) - left)
            cr = min(crop.width, int(ex1 * sx) - left + 1)
            cu = max(0, int(et * sy) - upper)
            cd = min(crop.height, int(eb * sy) - upper + 1)
            if cr > cl and cd > cu:
                if draw is None:
                    draw = ImageDraw.Draw(crop)
                draw.rectangle((cl, cu, cr - 1, cd - 1), fill=255)
    return crop.getextrema()[0] < 225


def filter_hidden(
    form_id: str,
    page_number: int,
    words: list[dict],
    boxes: list[dict],
    page=None,
) -> tuple[list[dict], list[dict]]:
    """Return words/boxes that are actually visible on the rendered page."""
    image = _page_image(form_id, page_number)
    page_width = page.width if page is not None else 595.2
    page_height = page.height if page is not None else 841.92
    sx = image.width / page_width
    sy = image.height / page_height
    rules = _rule_boxes(page)
    visible_boxes = [
        box
        for box in boxes
        if _crop_visible(
            image, sx, sy, box["x0"], box["x1"], box["top"], box["bottom"]
        )
    ]
    visible_words = []
    for word in words:
        width = word["x1"] - word["x0"]
        height = word["bottom"] - word["top"]
        inset_x = min(0.3, width * 0.1)
        inset_y = min(0.3, height * 0.1)
        # Drawn-rule substitutes (GraphicRule) ARE the rule itself, so never mask rules
        # out when checking them; text words are checked with rules masked so a nearby
        # printed rule cannot make hidden text look visible.
        word_rules = () if word.get("fontname") == "GraphicRule" else rules
        if word.get("fontname") == "GraphicRule":
            inset_x = 0.0
            inset_y = 0.0
        text = word["text"].strip()
        if any(ch.isalnum() for ch in text):
            # Check the upper/middle body of the glyphs: a hidden line of text can have
            # its bounding box overlapped by the top of the next printed line or a rule.
            top_check = word["top"] + height * 0.15
            bottom_check = word["top"] + height * 0.65
        else:
            top_check = word["top"] + inset_y
            bottom_check = word["bottom"] - inset_y
        if _crop_visible(
            image,
            sx,
            sy,
            word["x0"] + inset_x,
            word["x1"] - inset_x,
            top_check,
            bottom_check,
            word_rules,
        ):
            visible_words.append(word)
    return visible_words, visible_boxes
