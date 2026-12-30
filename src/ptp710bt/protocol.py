"""Brother P-touch raster protocol for the PT-P710BT.

Pure functions only: nothing in this module touches USB, so it can be tested
without a printer.

The print head has 128 pins at 180 dpi across the tape. A label is sent as a
series of raster lines, one per dot of label length; each line is 16 bytes
(128 bits, MSB first), where the first bit is the top edge of the label and
lines are sent from the left end of the label to the right.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from PIL import Image

HEAD_PINS = 128
LINE_BYTES = HEAD_PINS // 8
DPI = 180

# Tape width as reported in the status block (mm) -> printable pins.
# The printable area is centred on the head; 3.5 mm tape reports itself as 4.
TAPE_PINS = {4: 24, 6: 32, 9: 50, 12: 70, 18: 112, 24: 128}

# --- commands ---------------------------------------------------------------

INVALIDATE = b"\x00" * 100
INITIALIZE = b"\x1b\x40"
STATUS_REQUEST = b"\x1b\x69\x53"
RASTER_MODE = b"\x1b\x69\x61\x01"
STATUS_NOTIFY_ON = b"\x1b\x69\x21\x00"
COMPRESSION_TIFF = b"\x4d\x02"
PRINT_NEXT_PAGE = b"\x0c"
PRINT_AND_FEED = b"\x1a"

STATUS_SIZE = 32

# --- status block -----------------------------------------------------------

ERRORS_1 = {
    0x01: "no tape cassette",
    0x02: "end of tape",
    0x04: "cutter jam",
    0x08: "weak battery",
    0x10: "printer in use",
    0x40: "high-voltage adapter",
}
ERRORS_2 = {
    0x01: "wrong tape for this job",
    0x02: "expansion buffer full",
    0x04: "communication error",
    0x08: "communication buffer full",
    0x10: "cover open",
    0x20: "overheating",
    0x40: "black marking not detected",
    0x80: "system error",
}
MEDIA_TYPES = {
    0x00: "no tape",
    0x01: "laminated",
    0x03: "non-laminated",
    0x04: "fabric",
    0x11: "heat-shrink tube (2:1)",
    0x13: "Fle tape",
    0x14: "flexible ID",
    0x15: "satin",
    0x17: "heat-shrink tube (3:1)",
    0xFF: "incompatible tape",
}
STATUS_TYPES = {
    0x00: "reply to status request",
    0x01: "printing completed",
    0x02: "error",
    0x04: "turned off",
    0x05: "notification",
    0x06: "phase change",
}
TAPE_COLORS = {
    0x01: "white", 0x02: "other", 0x03: "clear", 0x04: "red", 0x05: "blue",
    0x06: "yellow", 0x07: "green", 0x08: "black", 0x09: "clear (white text)",
    0x20: "matte white", 0x21: "matte clear", 0x22: "matte silver",
    0x23: "satin gold", 0x24: "satin silver", 0x30: "blue (D)", 0x31: "red (D)",
    0x40: "fluorescent orange", 0x41: "fluorescent yellow",
    0x50: "berry pink (S)", 0x51: "light gray (S)", 0x52: "lime green (S)",
    0x60: "yellow (F)", 0x61: "pink (F)", 0x62: "blue (F)",
    0x70: "white (heat-shrink)", 0x90: "white (flex ID)", 0x91: "yellow (flex ID)",
    0xF0: "cleaning", 0xF1: "stencil", 0xFF: "incompatible",
}
TEXT_COLORS = {
    0x01: "white", 0x02: "other", 0x04: "red", 0x05: "blue", 0x08: "black",
    0x0A: "gold", 0x62: "blue (F)", 0xF0: "cleaning", 0xF1: "stencil",
    0xFF: "incompatible",
}

STATUS_REPLY = 0x00
STATUS_COMPLETED = 0x01
STATUS_ERROR = 0x02
STATUS_PHASE_CHANGE = 0x06


@dataclass
class Status:
    raw: bytes
    model: int
    tape_mm: int
    media_type: int
    status_type: int
    phase: int
    tape_color: int
    text_color: int
    errors: list[str] = field(default_factory=list)

    @property
    def media_name(self) -> str:
        return MEDIA_TYPES.get(self.media_type, f"unknown (0x{self.media_type:02x})")

    @property
    def status_name(self) -> str:
        return STATUS_TYPES.get(self.status_type, f"unknown (0x{self.status_type:02x})")

    @property
    def tape_color_name(self) -> str:
        return TAPE_COLORS.get(self.tape_color, f"unknown (0x{self.tape_color:02x})")

    @property
    def text_color_name(self) -> str:
        return TEXT_COLORS.get(self.text_color, f"unknown (0x{self.text_color:02x})")

    @property
    def printing(self) -> bool:
        return self.phase == 0x01

    @property
    def pins(self) -> int | None:
        return TAPE_PINS.get(self.tape_mm)


def parse_status(data: bytes) -> Status:
    if len(data) != STATUS_SIZE:
        raise ValueError(f"status block must be {STATUS_SIZE} bytes, got {len(data)}")
    if data[0] != 0x80 or data[1] != 0x20 or data[2] != 0x42:
        raise ValueError(f"not a P-touch status block: {data[:4].hex()}")
    errors = [name for bit, name in ERRORS_1.items() if data[8] & bit]
    errors += [name for bit, name in ERRORS_2.items() if data[9] & bit]
    return Status(
        raw=bytes(data),
        model=data[4],
        tape_mm=data[10],
        media_type=data[11],
        status_type=data[18],
        phase=data[19],
        tape_color=data[24],
        text_color=data[25],
        errors=errors,
    )


# --- raster encoding --------------------------------------------------------


def printable_pins(tape_mm: int) -> int:
    try:
        return TAPE_PINS[tape_mm]
    except KeyError:
        raise ValueError(
            f"unsupported tape width {tape_mm} mm (supported: {sorted(TAPE_PINS)})"
        ) from None


def packbits(data: bytes) -> bytes:
    """TIFF PackBits, the only compression the printer understands."""
    out = bytearray()
    i, n = 0, len(data)
    while i < n:
        j = i
        while j + 1 < n and data[j + 1] == data[i] and j - i < 127:
            j += 1
        run = j - i + 1
        if run >= 2:
            out += bytes((257 - run, data[i]))
            i = j + 1
        else:
            k = i
            while k < n and k - i < 128 and not (k + 1 < n and data[k + 1] == data[k]):
                k += 1
            out.append(k - i - 1)
            out += data[i:k]
            i = k
    return bytes(out)


def image_to_raster(img: Image.Image, tape_mm: int, threshold: int = 128) -> list[bytes]:
    """Turn an image into raster lines.

    The image is read as you would read the label: width runs along the tape,
    height across it. Height may not exceed the tape's printable pins; a
    shorter image is centred. Pixels darker than ``threshold`` are printed.
    """
    pins = printable_pins(tape_mm)
    if img.mode in ("RGBA", "LA", "P"):
        rgba = img.convert("RGBA")
        flat = Image.new("RGBA", rgba.size, "white")
        flat.alpha_composite(rgba)
        img = flat
    ink = img.convert("L").point(lambda v: 255 if v < threshold else 0, mode="1")
    width, height = ink.size
    if height > pins:
        raise ValueError(
            f"image is {height} px tall but {tape_mm} mm tape only prints {pins} px"
        )
    canvas = Image.new("1", (width, HEAD_PINS), 0)
    canvas.paste(ink, (0, (HEAD_PINS - height) // 2))
    # After transposing, each row is one column of the label, top pin first.
    raw = canvas.transpose(Image.Transpose.TRANSPOSE).tobytes()
    return [raw[i : i + LINE_BYTES] for i in range(0, len(raw), LINE_BYTES)]


def build_page(
    lines: list[bytes],
    tape_mm: int,
    *,
    first_page: bool = True,
    last_page: bool = True,
    auto_cut: bool = True,
    half_cut: bool = False,
    chain: bool = False,
    mirror: bool = False,
    margin_dots: int = 14,
) -> bytes:
    """Build the command stream for one label.

    ``chain`` leaves the label in the printer instead of feeding and cutting
    after the last one, which saves the ~25 mm of leader on the next label.
    """
    if not lines:
        raise ValueError("nothing to print")
    if any(len(line) != LINE_BYTES for line in lines):
        raise ValueError(f"every raster line must be {LINE_BYTES} bytes")
    if not 0 <= margin_dots <= 0xFFFF:
        raise ValueError("margin out of range")

    out = bytearray()
    out += RASTER_MODE
    out += STATUS_NOTIFY_ON
    # Print information: tape width is valid (0x04), recover on error (0x80).
    out += b"\x1b\x69\x7a" + bytes((0x84, 0x00, tape_mm, 0x00))
    out += len(lines).to_bytes(4, "little")
    out += bytes((0x00 if first_page else 0x01, 0x00))
    out += b"\x1b\x69\x4d" + bytes(((0x40 if auto_cut else 0) | (0x80 if mirror else 0),))
    out += b"\x1b\x69\x4b" + bytes(((0x04 if half_cut else 0) | (0 if chain else 0x08),))
    out += b"\x1b\x69\x64" + margin_dots.to_bytes(2, "little")
    out += COMPRESSION_TIFF
    for line in lines:
        if not any(line):
            out += b"Z"
        else:
            packed = packbits(line)
            out += b"G" + len(packed).to_bytes(2, "little") + packed
    out += PRINT_AND_FEED if last_page else PRINT_NEXT_PAGE
    return bytes(out)
