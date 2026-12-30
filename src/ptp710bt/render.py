"""Turn text or image files into label-sized images."""

from __future__ import annotations

import os

from PIL import Image, ImageDraw, ImageFont, ImageOps

FONT_CANDIDATES = (
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "C:\\Windows\\Fonts\\arial.ttf",
)


def _load_font(path: str | None, size: int):
    if path:
        return ImageFont.truetype(path, size)
    for candidate in FONT_CANDIDATES:
        if os.path.exists(candidate):
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default(size)


def render_text(
    text: str,
    pins: int,
    *,
    font: str | None = None,
    font_size: int | None = None,
    align: str = "center",
    padding: int = 0,
) -> Image.Image:
    """Render (possibly multi-line) text to fit a tape ``pins`` dots high.

    Without ``font_size`` the text is scaled to fill the tape height.
    ``padding`` adds blank dots at both ends of the label.
    """
    text = text.replace("\\n", "\n")
    if not text.strip():
        raise ValueError("text is empty")
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))

    def measure(size):
        f = _load_font(font, size)
        box = probe.multiline_textbbox((0, 0), text, font=f, align=align, spacing=size // 8)
        return f, box

    if font_size is None:
        size = pins
        f, box = measure(size)
        # Scale to the ink height, then step down until it really fits.
        size = max(6, int(size * pins / max(1, box[3] - box[1])))
        f, box = measure(size)
        while box[3] - box[1] > pins and size > 6:
            size -= 1
            f, box = measure(size)
    else:
        f, box = measure(font_size)
        size = font_size
        if box[3] - box[1] > pins:
            raise ValueError(
                f"text is {box[3] - box[1]} px tall at size {font_size}, "
                f"but the tape prints {pins} px"
            )

    w, h = box[2] - box[0], box[3] - box[1]
    img = Image.new("L", (w + 2 * padding, pins), 255)
    ImageDraw.Draw(img).multiline_text(
        (padding - box[0], (pins - h) // 2 - box[1]),
        text,
        font=f,
        fill=0,
        align=align,
        spacing=size // 8,
    )
    return img


def load_image(path: str, pins: int, *, rotate: int = 0, invert: bool = False) -> Image.Image:
    """Load an image and scale it so its height matches the tape."""
    img = Image.open(path)
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        rgba = img.convert("RGBA")
        flat = Image.new("RGBA", rgba.size, "white")
        flat.alpha_composite(rgba)
        img = flat
    img = img.convert("L")
    if rotate:
        img = img.rotate(-rotate, expand=True, fillcolor=255)
    if invert:
        img = ImageOps.invert(img)
    if img.height != pins:
        width = max(1, round(img.width * pins / img.height))
        img = img.resize((width, pins), Image.Resampling.LANCZOS)
    return img
