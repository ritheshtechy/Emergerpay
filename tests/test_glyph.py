"""The first character of the big amount, judged from the picture: ₹ or a real digit.

Receipts are drawn here with several fonts, sizes, light and dark themes, and JPEG blur.
"""
import io
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from emergerpay.core.glyph import DIGIT, RUPEE, UNKNOWN, first_char_kind, first_char_kind_at

ROOT = Path(__file__).resolve().parents[1]
FONTS = [p for p in (
    ROOT / "emergerpay/assets/fonts/EMergerSans-Bold.ttf",
    ROOT / "emergerpay/assets/fonts/EMergerSans-Regular.ttf",
    Path("/usr/share/fonts/opentype/inter/Inter-Bold.otf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    Path("/usr/share/fonts/opentype/montserrat/Montserrat-Bold.otf"),
) if p.exists()]

# (drawn on the receipt, what the text reader returned, does the reader's box include the ₹?, answer)
CASES = [
    ("₹52", "752", True, RUPEE),      # PhonePe dark: ₹ read as 7
    ("₹72", "72", False, DIGIT),      # Google Pay: ₹ dropped, 72 is right
    ("₹72", "72", True, DIGIT),       # ₹ inside the box but not read: still 72
    ("752", "752", True, DIGIT),      # a real 752
    ("₹250", "2250", True, RUPEE),    # ₹ read as 2
    ("250", "250", True, DIGIT),
    ("₹2,150", "22,150", True, RUPEE),
    ("₹7", "77", True, RUPEE),
]


def receipt(drawn, font_path, size, dark, cover, jpeg=False):
    font = ImageFont.truetype(str(font_path), size)
    bg, fg = ((18, 18, 18), (238, 238, 238)) if dark else ((255, 255, 255), (22, 22, 22))
    im = Image.new("RGB", (900, size * 3), bg)
    d = ImageDraw.Draw(im)
    d.text((40, size), drawn, font=font, fill=fg)
    left, top, right, bottom = d.textbbox((40, size), drawn, font=font)
    if not cover and drawn.startswith("₹"):
        left += d.textlength("₹", font=font)
    if jpeg:
        buf = io.BytesIO()
        im.filter(ImageFilter.GaussianBlur(0.8)).save(buf, "JPEG", quality=55)
        im = Image.open(io.BytesIO(buf.getvalue()))
    return im, (left, top, right, bottom)


@pytest.mark.skipif(not FONTS, reason="no fonts")
@pytest.mark.parametrize("font_path", FONTS, ids=lambda p: p.stem)
@pytest.mark.parametrize("size", [34, 72, 120])
@pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
@pytest.mark.parametrize("jpeg", [False, True], ids=["png", "jpeg"])
def test_first_character_from_the_picture(font_path, size, dark, jpeg):
    misses = []
    for drawn, read, cover, want in CASES:
        im, box = receipt(drawn, font_path, size, dark, cover, jpeg)
        got = first_char_kind(im, box, read)
        if got != want:
            misses.append((drawn, read, cover, got))
    assert not misses, misses


def test_unclear_pictures_answer_unknown():
    blank = Image.new("RGB", (300, 100), (250, 250, 250))
    assert first_char_kind(blank, (10, 10, 200, 80), "752") == UNKNOWN          # no contrast
    im, box = receipt("₹52", FONTS[0], 72, False, True) if FONTS else (blank, (0, 0, 1, 1))
    assert first_char_kind(im, box, "5") == UNKNOWN                               # too few digits
    assert first_char_kind(im, box, "1752") == UNKNOWN                            # counts disagree


def test_from_a_file_with_a_box_in_fractions(tmp_path):
    if not FONTS:
        pytest.skip("no fonts")
    im, (l, t, r, b) = receipt("₹52", FONTS[0], 90, True, True)
    path = tmp_path / "r.png"
    im.save(path)
    W, H = im.size
    assert first_char_kind_at(str(path), (l / W, t / H, r / W, b / H), "752") == RUPEE
    assert first_char_kind_at(str(tmp_path / "missing.png"), (0, 0, 1, 1), "752") == UNKNOWN
