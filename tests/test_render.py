import pytest
from PIL import Image

from ptp710bt import render


def ink_bounds(img):
    return img.point(lambda v: 255 if v < 128 else 0).getbbox()


def test_text_fills_tape_height_by_default():
    img = render.render_text("Hg", 70)
    assert img.height == 70
    box = ink_bounds(img)
    assert box[3] - box[1] >= 64


def test_text_shrinks_to_max_width():
    free = render.render_text("A fairly long label", 70)
    img = render.render_text("A fairly long label", 70, max_width=200)
    assert free.width > 200
    assert img.width <= 200 and img.height == 70


def test_text_with_fixed_size_too_long_is_an_error():
    with pytest.raises(ValueError):
        render.render_text("A fairly long label", 70, font_size=60, max_width=100)


@pytest.mark.parametrize("align,expected_x", [("left", 0), ("center", 45), ("right", 90)])
def test_fit_to_length_pads_and_aligns(align, expected_x):
    img = Image.new("L", (10, 70), 0)
    out = render.fit_to_length(img, 100, align)
    assert out.size == (100, 70)
    assert ink_bounds(out)[0] == expected_x


def test_fit_to_length_rejects_oversize():
    with pytest.raises(ValueError):
        render.fit_to_length(Image.new("L", (101, 70), 0), 100)


def test_image_scales_down_to_max_width(tmp_path):
    path = tmp_path / "wide.png"
    Image.new("L", (400, 100), 0).save(path)
    assert render.load_image(str(path), 70).size == (280, 70)
    assert render.load_image(str(path), 70, max_width=140).size == (140, 35)
