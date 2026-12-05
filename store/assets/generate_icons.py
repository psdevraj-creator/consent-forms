"""Draw the app icon and every size the Microsoft Store and Windows need.

Nothing is downloaded and no outside artwork is used: the mark is drawn here from
geometry, so the whole icon set can be regenerated from this file alone.

    python store/assets/generate_icons.py

Writes into `store/assets/` (package logos) and `store/shell/src-tauri/icons/` (what
the Tauri build reads).
"""

from __future__ import annotations

import pathlib

from PIL import Image, ImageDraw, ImageFont

HERE = pathlib.Path(__file__).resolve().parent
TAURI_ICONS = HERE.parent / "shell" / "src-tauri" / "icons"

# NHS blue, and a darker shade for the gradient.
BLUE_TOP = (0, 94, 184)
BLUE_BOTTOM = (0, 45, 105)
SHEET = (255, 255, 255)
INK = (0, 70, 140)
RULE = (176, 199, 224)

# Everything is drawn at this multiple and shrunk, so curves and diagonals stay clean
# at 16 px without any per-size tweaking.
SS = 8


def _plate(width: int, height: int, radius: int) -> Image.Image:
    """A filled rounded rectangle, used as a mask."""
    layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(layer).rounded_rectangle(
        (0, 0, width - 1, height - 1), radius=radius, fill=(255, 255, 255, 255)
    )
    return layer


def _gradient(width: int, height: int) -> Image.Image:
    strip = Image.new("RGB", (1, height))
    pixels = strip.load()
    for y in range(height):
        t = y / max(1, height - 1)
        pixels[0, y] = tuple(
            round(BLUE_TOP[channel] + (BLUE_BOTTOM[channel] - BLUE_TOP[channel]) * t)
            for channel in range(3)
        )
    return strip.resize((width, height)).convert("RGBA")


def mark(size: int, padded: bool, plate: bool = True) -> Image.Image:
    """The mark: blue plate, white sheet, blue tick.

    `padded` leaves a transparent margin and rounds the corners — the form Windows
    draws in lists, on the taskbar and in the Store. Tiles are full-bleed and square.
    `plate=False` draws only the sheet and tick, to sit on a coloured tile.
    """
    box = size * SS
    if not plate:
        canvas = Image.new("RGBA", (box, box), (0, 0, 0, 0))
    elif padded:
        inset = box * 2 // 100
        inner = box - inset * 2
        plate = _gradient(inner, inner)
        plate.putalpha(_plate(inner, inner, inner * 22 // 100).getchannel("A"))
        canvas = Image.new("RGBA", (box, box), (0, 0, 0, 0))
        canvas.paste(plate, (inset, inset), plate)
    else:
        canvas = _gradient(box, box)

    draw = ImageDraw.Draw(canvas)

    # The sheet: a portrait page with the top-right corner folded over.
    left, right = box * 30 // 100, box * 70 // 100
    top, bottom = box * 21 // 100, box * 79 // 100
    fold = box * 11 // 100
    draw.polygon(
        [
            (left, top),
            (right - fold, top),
            (right, top + fold),
            (right, bottom),
            (left, bottom),
        ],
        fill=SHEET,
    )
    draw.polygon(
        [(right - fold, top), (right - fold, top + fold), (right, top + fold)],
        fill=RULE,
    )

    # Two ruled lines inside the sheet, then the tick. At 44 px the tick and the sheet
    # carry the shape; the lines keep the small sizes reading as a document.
    line_width = max(2, box // 46)
    for index, length in enumerate((0.26, 0.19)):
        y = top + box * (15 + index * 10) // 100
        draw.line(
            (left + box * 5 // 100, y, left + box * (5 + int(length * 100)) // 100, y),
            fill=RULE,
            width=line_width,
        )

    draw.line(
        [
            (left + box * 7 // 100, box * 52 // 100),
            (left + box * 16 // 100, box * 63 // 100),
            (right - box * 7 // 100, box * 41 // 100),
        ],
        fill=INK,
        width=max(3, box // 15),
        joint="curve",
    )
    return canvas.resize((size, size), Image.LANCZOS)


def wide_tile(width: int = 310, height: int = 150) -> Image.Image:
    box = (width * SS, height * SS)
    canvas = _gradient(*box)

    mark_size = height * 56 // 100
    logo = mark(mark_size * SS, padded=False, plate=False)
    logo_x = width * 7 // 100
    canvas.paste(logo, (logo_x * SS, (height - mark_size) // 2 * SS), logo)

    draw = ImageDraw.Draw(canvas)
    text_x = logo_x + mark_size + width * 5 // 100
    available = width - text_x - width * 5 // 100
    title, title_size = _fit(draw, "Consent Forms", int(height * 0.20), available)
    subtitle, sub_size = _fit(draw, "SACT and radiotherapy", int(title_size * 0.62), available)
    block = title_size + sub_size * 1.5
    y = (height - block) / 2
    draw.text((text_x * SS, y * SS), title, font=_font(title_size * SS), fill=SHEET)
    draw.text(
        (text_x * SS, (y + title_size * 1.28) * SS),
        subtitle,
        font=_font(sub_size * SS),
        fill=(205, 223, 244),
    )
    return canvas.resize((width, height), Image.LANCZOS)


def splash(width: int = 620, height: int = 300) -> Image.Image:
    box = (width * SS, height * SS)
    canvas = _gradient(*box)

    mark_size = height * 44 // 100
    logo = mark(mark_size * SS, padded=False, plate=False)
    canvas.paste(logo, ((width - mark_size) // 2 * SS, height * 11 // 100 * SS), logo)

    draw = ImageDraw.Draw(canvas)
    title, title_size = _fit(draw, "Consent Forms", int(height * 0.15), width - 80)
    subtitle, sub_size = _fit(draw, "SACT and radiotherapy", int(title_size * 0.56), width - 80)
    y = height * 62 // 100
    draw.text(
        ((width - draw.textlength(title, font=_font(title_size * SS)) / SS) / 2 * SS, y * SS),
        title,
        font=_font(title_size * SS),
        fill=SHEET,
    )
    draw.text(
        ((width - draw.textlength(subtitle, font=_font(sub_size * SS)) / SS) / 2 * SS,
         (y + title_size * 1.3) * SS),
        subtitle,
        font=_font(sub_size * SS),
        fill=(205, 223, 244),
    )
    return canvas.resize((width, height), Image.LANCZOS)


def _fit(draw: ImageDraw.ImageDraw, text: str, size: int, available: int) -> tuple[str, int]:
    """Shrink the type until the line fits, rather than letting it run off the tile."""
    while size > 8 and draw.textlength(text, font=_font(size * SS)) / SS > available:
        size -= 1
    return text, size


def _font(size: int) -> ImageFont.FreeTypeFont | None:
    for candidate in (
        pathlib.Path("C:/Windows/Fonts/seguisb.ttf"),
        pathlib.Path("C:/Windows/Fonts/segoeuib.ttf"),
    ):
        if candidate.exists():
            return ImageFont.truetype(str(candidate), size)
    return None


# (file name, pixels, padded) — the names and sizes Microsoft requires in an MSIX.
PACKAGE_LOGOS = [
    ("Square44x44Logo.png", 44, True),
    ("Square150x150Logo.png", 150, False),
    ("Square310x310Logo.png", 310, False),
    ("StoreLogo.png", 50, True),
    ("Square71x71Logo.png", 71, False),
    ("Square89x89Logo.png", 89, False),
    ("Square107x107Logo.png", 107, False),
    ("Square142x142Logo.png", 142, False),
    ("Square284x284Logo.png", 284, False),
]

# Windows asks for the small logo at each scale it may draw it.
TARGET_SIZES = (16, 20, 24, 30, 32, 40, 48, 60, 64, 72, 80, 96, 128, 256)


def main() -> None:
    HERE.mkdir(parents=True, exist_ok=True)
    TAURI_ICONS.mkdir(parents=True, exist_ok=True)

    mark(1024, padded=False).save(HERE / "icon-source.png")

    for name, size, padded in PACKAGE_LOGOS:
        mark(size, padded).save(HERE / name)

    for size in TARGET_SIZES:
        mark(size, padded=True).save(HERE / f"Square44x44Logo.targetsize-{size}.png")
        mark(size, padded=True).save(
            HERE / f"Square44x44Logo.altform-unplated_targetsize-{size}.png"
        )

    wide_tile().save(HERE / "Wide310x150Logo.png")
    splash().save(HERE / "SplashScreen.png")

    # What the Tauri build reads. Same artwork, different names.
    for name, size, padded in (
        ("32x32.png", 32, True),
        ("128x128.png", 128, True),
        ("128x128@2x.png", 256, True),
        ("icon.png", 512, True),
        ("StoreLogo.png", 50, True),
        ("Square30x30Logo.png", 30, True),
        ("Square44x44Logo.png", 44, True),
        ("Square71x71Logo.png", 71, False),
        ("Square89x89Logo.png", 89, False),
        ("Square107x107Logo.png", 107, False),
        ("Square142x142Logo.png", 142, False),
        ("Square150x150Logo.png", 150, False),
        ("Square284x284Logo.png", 284, False),
        ("Square310x310Logo.png", 310, False),
    ):
        mark(size, padded).save(TAURI_ICONS / name)

    mark(512, padded=True).save(
        TAURI_ICONS / "icon.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 256)]
    )

    print(f"{len(PACKAGE_LOGOS) + len(TARGET_SIZES) * 2 + 3} package images in {HERE}")
    print(f"Tauri icons in {TAURI_ICONS}")


if __name__ == "__main__":
    main()
