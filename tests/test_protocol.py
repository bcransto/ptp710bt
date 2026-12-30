import pytest
from PIL import Image

from ptp710bt import protocol


def unpackbits(data: bytes) -> bytes:
    out = bytearray()
    i = 0
    while i < len(data):
        n = data[i]
        i += 1
        if n < 128:
            out += data[i : i + n + 1]
            i += n + 1
        elif n > 128:
            out += bytes([data[i]]) * (257 - n)
            i += 1
    return bytes(out)


@pytest.mark.parametrize(
    "line",
    [
        bytes(16),
        b"\xff" * 16,
        bytes(range(16)),
        b"\x00\x00\x01\x02\x02\x02\x03\x04\x05\x05\x00\x00\x00\x00\x00\x07",
        b"\xaa" * 15 + b"\x01",
        b"\x01" + b"\xaa" * 15,
    ],
)
def test_packbits_roundtrip(line):
    assert unpackbits(protocol.packbits(line)) == line


def test_packbits_solid_line_is_two_bytes():
    assert protocol.packbits(b"\xff" * 16) == b"\xf1\xff"


def test_raster_orientation_and_centering():
    # 12 mm tape: 70 printable pins, so 29 unused pins either side.
    img = Image.new("L", (3, 70), 255)
    img.putpixel((0, 0), 0)  # top-left
    img.putpixel((2, 69), 0)  # bottom-right
    lines = protocol.image_to_raster(img, 12)
    assert len(lines) == 3 and all(len(l) == 16 for l in lines)

    def bits(line):
        return [i for i in range(128) if line[i // 8] & (0x80 >> (i % 8))]

    assert bits(lines[0]) == [29]  # top of label is the first pin after the margin
    assert bits(lines[1]) == []
    assert bits(lines[2]) == [29 + 69]


def test_raster_rejects_oversize_image():
    with pytest.raises(ValueError):
        protocol.image_to_raster(Image.new("L", (10, 71), 0), 12)


def test_build_page_layout():
    lines = [bytes(16), b"\xff" * 16]
    page = protocol.build_page(lines, 12)
    assert page.startswith(b"\x1b\x69\x61\x01\x1b\x69\x21\x00")
    info = page[page.index(b"\x1b\x69\x7a") :][:13]
    assert info == b"\x1b\x69\x7a\x84\x00\x0c\x00\x02\x00\x00\x00\x00\x00"
    assert b"\x1b\x69\x4d\x40" in page  # auto cut
    assert b"\x1b\x69\x4b\x08" in page  # no chain printing
    assert b"\x1b\x69\x64\x0e\x00" in page  # 14 dot margin
    assert page.endswith(b"\x4d\x02" + b"Z" + b"G\x02\x00\xf1\xff" + b"\x1a")


def test_build_page_middle_of_job():
    page = protocol.build_page([b"\x01" * 16], 24, first_page=False, last_page=False)
    assert page[page.index(b"\x1b\x69\x7a") + 11] == 0x01
    assert page.endswith(b"\x0c")


def test_parse_status():
    raw = bytearray(32)
    raw[0:4] = b"\x80\x20\x42\x30"
    raw[4] = 0x76
    raw[9] = 0x10  # cover open
    raw[10], raw[11] = 12, 0x01
    raw[24], raw[25] = 0x01, 0x08
    st = protocol.parse_status(bytes(raw))
    assert st.tape_mm == 12 and st.pins == 70
    assert st.media_name == "laminated"
    assert st.errors == ["cover open"]
    assert (st.text_color_name, st.tape_color_name) == ("black", "white")


def test_parse_status_rejects_garbage():
    with pytest.raises(ValueError):
        protocol.parse_status(bytes(32))
