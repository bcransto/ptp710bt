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
    max_width: int | None = None,
) -> Image.Image:
    """Render (possibly multi-line) text to fit a tape ``pins`` dots high.

    Without ``font_size`` the text is scaled to fill the tape height, and
    shrunk further if needed to stay within ``max_width`` dots.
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

    def fits(box):
        return box[3] - box[1] <= pins and (max_width is None or box[2] - box[0] <= max_width)

    if font_size is None:
        size = pins
        f, box = measure(size)
        # Scale to the ink height, then step down until it really fits.
        size = max(6, int(size * pins / max(1, box[3] - box[1])))
        f, box = measure(size)
        if max_width is not None and box[2] - box[0] > max_width:
            size = max(6, int(size * max_width / (box[2] - box[0])))
            f, box = measure(size)
        while not fits(box) and size > 6:
            size -= 1
            f, box = measure(size)
        if not fits(box):
            raise ValueError("text does not fit in that label length, even at the smallest size")
    else:
        f, box = measure(font_size)
        size = font_size
        if box[3] - box[1] > pins:
            raise ValueError(
                f"text is {box[3] - box[1]} px tall at size {font_size}, "
                f"but the tape prints {pins} px"
            )
        if max_width is not None and box[2] - box[0] > max_width:
            raise ValueError(
                f"text is {box[2] - box[0]} px long at size {font_size}, "
                f"but the label length only allows {max_width} px"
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


def fit_to_length(img: Image.Image, width: int, align: str = "center") -> Image.Image:
    """Place ``img`` on a blank label exactly ``width`` dots long."""
    if img.width > width:
        raise ValueError(f"content is {img.width} px long but the label only allows {width} px")
    x = {"left": 0, "right": width - img.width}.get(align, (width - img.width) // 2)
    out = Image.new("L", (width, img.height), 255)
    out.paste(img.convert("L"), (x, 0))
    return out


def load_image(
    path: str,
    pins: int,
    *,
    rotate: int = 0,
    invert: bool = False,
    max_width: int | None = None,
) -> Image.Image:
    """Load an image and scale it so its height matches the tape.

    With ``max_width`` it is scaled down further if needed to fit that length.
    """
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
    scale = pins / img.height
    if max_width is not None:
        scale = min(scale, max_width / img.width)
    size = (max(1, round(img.width * scale)), max(1, min(pins, round(img.height * scale))))
    if size != img.size:
        img = img.resize(size, Image.Resampling.LANCZOS)
    return img
