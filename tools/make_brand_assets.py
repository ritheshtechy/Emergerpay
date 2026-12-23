"""Makes every logo size from the one source picture, docs/brand/emerger-logo.png (square).

    python tools/make_brand_assets.py

Writes: the Android app icon (emergerpay/assets/icon.png), the in-app logo with rounded corners
(emergerpay/assets/logo.png), and the website's icons (site/images/icon-192.png,
apple-touch-icon.png, site/favicon.ico). Then run tools/make_presplash.py (opening screen) and
tools/make_og_image.py (website share picture), which use them.
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "brand" / "emerger-logo.png"


def rounded(im: Image.Image, radius_frac: float = 0.24) -> Image.Image:
    """The picture with transparent rounded corners (drawn big, then shrunk: smooth edges)."""
    w, h = im.size
    big = 4
    mask = Image.new("L", (w * big, h * big), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * big - 1, h * big - 1), radius=int(w * big * radius_frac),
                                           fill=255)
    out = im.convert("RGBA")
    out.putalpha(mask.resize((w, h), Image.LANCZOS))
    return out


def main() -> None:
    src = Image.open(SOURCE).convert("RGB")
    assets = ROOT / "emergerpay" / "assets"
    src.resize((512, 512), Image.LANCZOS).save(assets / "icon.png", optimize=True)        # launcher masks it
    rounded(src.resize((256, 256), Image.LANCZOS)).save(assets / "logo.png", optimize=True)
    img = ROOT / "site" / "images"
    rounded(src.resize((192, 192), Image.LANCZOS), 0.22).save(img / "icon-192.png", optimize=True)
    src.resize((180, 180), Image.LANCZOS).save(img / "apple-touch-icon.png", optimize=True)   # iOS rounds it
    src.resize((48, 48), Image.LANCZOS).save(ROOT / "site" / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])
    print("wrote icon.png, logo.png, icon-192.png, apple-touch-icon.png, favicon.ico")


if __name__ == "__main__":
    main()
