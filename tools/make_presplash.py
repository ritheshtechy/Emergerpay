"""Draws the opening screen (Android presplash) from the 0.0.2 design, with the app version.

    python tools/make_presplash.py      -> emergerpay/assets/presplash.png
(tools/build_release.sh runs this before every release build.)
"""
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "emergerpay" / "assets" / "fonts"
EMERALD, NIGHT, GOLD = (14, 90, 77), (6, 43, 37), (201, 162, 91)


def version() -> str:
    text = (ROOT / "emergerpay" / "__init__.py").read_text()
    return re.search(r'__version__ = "([^"]+)"', text).group(1)


def main() -> None:
    w, h = 1080, 2400                      # 20:9, most phones today
    img = Image.new("RGB", (w, h))
    px = img.load()
    for y in range(h):
        for x in range(w):
            t = min(1.0, max(0.0, 0.88 * y / h + 0.12 * x / w))
            c = [EMERALD[i] + (NIGHT[i] - EMERALD[i]) * t for i in range(3)]
            d = (((w - x) / w) ** 2 + (y / (h * 0.6)) ** 2) ** 0.5       # gold glow, top right
            a = max(0.0, 1 - d / 0.9) * 0.30
            px[x, y] = tuple(int(c[i] * (1 - a) + GOLD[i] * a) for i in range(3))
    d = ImageDraw.Draw(img)
    def font(size, b=True):
        return ImageFont.truetype(str(FONTS / ("EMergerSans-Bold.ttf" if b else "EMergerSans-Regular.ttf")), size)

    cx, cy = w // 2, int(h * 0.44)
    s = 276
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((cx - s // 2, cy - s // 2 + 40, cx + s // 2, cy + s // 2 + 40),
                                             radius=90, fill=(0, 0, 0, 110))
    img.paste(Image.new("RGB", (w, h), (0, 0, 0)), (0, 0), shadow.filter(ImageFilter.GaussianBlur(40)).split()[3])
    d = ImageDraw.Draw(img)
    logo = Image.open(ROOT / "docs" / "brand" / "emerger-logo.png").convert("RGB").resize((s, s), Image.LANCZOS)
    mask = Image.new("L", (s * 4, s * 4), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, s * 4 - 1, s * 4 - 1), radius=s * 4 * 0.24, fill=255)
    img.paste(logo, (cx - s // 2, cy - s // 2), mask.resize((s, s), Image.LANCZOS))
    d = ImageDraw.Draw(img)

    def centred(text, y, fnt, fill):
        b = d.textbbox((0, 0), text, font=fnt)
        d.text((cx - (b[2] - b[0]) / 2 - b[0], y), text, font=fnt, fill=fill)

    centred("EMerger", cy + s // 2 + 70, font(96), (255, 255, 255))
    centred("Track every UPI payment", cy + s // 2 + 210, font(42, False), (214, 232, 226))
    centred("in one simple app", cy + s // 2 + 268, font(42, False), (214, 232, 226))
    centred(f"Version {version()}", h - 190, font(40), GOLD)
    out = ROOT / "emergerpay" / "assets" / "presplash.png"
    img.save(out, optimize=True)
    print(f"wrote {out} (version {version()})")


if __name__ == "__main__":
    sys.exit(main())
