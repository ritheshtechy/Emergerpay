"""The cleaned-up copy used for a second read of a receipt screenshot."""
import os

import pytest

os.environ.setdefault("KIVY_NO_ARGS", "1")
os.environ.setdefault("KIVY_LOG_MODE", "PYTHON")
Image = pytest.importorskip("PIL.Image")
ImageDraw = pytest.importorskip("PIL.ImageDraw")


def _receipt(mode, bg, ink):
    im = Image.new(mode, (300, 200), bg)
    ImageDraw.Draw(im).rectangle((40, 60, 200, 120), fill=ink)   # stands in for the text
    return im


@pytest.mark.parametrize("mode,bg,ink", [
    ("RGBA", (255, 255, 255, 0), (255, 255, 255, 255)),  # white text on see-through white: looks blank
    ("RGBA", (0, 0, 0, 0), (255, 255, 255, 255)),        # white text on see-through black
    ("RGBA", (255, 255, 255, 0), (20, 20, 20, 255)),     # dark text on see-through
    ("RGB", (18, 18, 18), (240, 240, 240)),              # dark mode
    ("RGB", (255, 255, 255), (10, 10, 10)),              # light mode
])
def test_enhanced_copy_is_dark_text_on_white(tmp_path, mode, bg, ink):
    from emergerpay.core.image_prep import enhanced_copy

    src = tmp_path / "r.png"
    _receipt(mode, bg, ink).save(src)
    out = enhanced_copy(str(src))
    assert out
    with Image.open(out) as g:
        g = g.convert("L")
        w, h = g.size
        text = g.getpixel((int(w * 120 / 300), int(h * 90 / 200)))
        paper = g.getpixel((int(w * 260 / 300), int(h * 20 / 200)))
    assert text < 80 and paper > 180, (text, paper)
