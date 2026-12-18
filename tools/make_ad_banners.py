"""Draws the built-in myjobhunter.in ads (shown until the online ad file is reachable).

    python tools/make_ad_banners.py      -> emergerpay/assets/ads/{banner,popup}.png
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "emergerpay" / "assets" / "fonts"
OUT = ROOT / "emergerpay" / "assets" / "ads"

NAVY = (17, 42, 84)
BLUE = (37, 99, 235)
ORANGE = (249, 115, 22)
WHITE = (255, 255, 255)
SOFT = (199, 214, 245)


def font(size, bold=False):
    return ImageFont.truetype(str(FONTS / ("EMergerSans-Bold.ttf" if bold else "EMergerSans-Regular.ttf")), size)


def gradient(w, h, top, bottom):
    im = Image.new("RGB", (w, h), top)
    d = ImageDraw.Draw(im)
    for y in range(h):
        t = y / max(1, h - 1)
        d.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
    return im


def briefcase(d, x, y, s, body=ORANGE, line=WHITE):
    """A simple briefcase icon, s = width."""
    h = int(s * 0.72)
    hw, hh = int(s * 0.36), int(s * 0.18)
    d.rounded_rectangle((x + (s - hw) // 2, y, x + (s + hw) // 2, y + hh + s // 10),
                        radius=s // 14, outline=body, width=max(3, s // 16))
    d.rounded_rectangle((x, y + hh, x + s, y + hh + h), radius=s // 9, fill=body)
    band = y + hh + int(h * 0.42)
    d.rectangle((x, band, x + s, band + max(3, s // 22)), fill=line)
    d.rounded_rectangle((x + s // 2 - s // 12, band - s // 18, x + s // 2 + s // 12, band + s // 12),
                        radius=s // 40, fill=line)


def ad_tag(d, x, y, scale=1.0):
    f = font(int(26 * scale), bold=True)
    w = d.textlength("Ad", font=f)
    d.rounded_rectangle((x, y, x + w + 20 * scale, y + 38 * scale), radius=int(8 * scale), fill=(255, 255, 255))
    d.text((x + 10 * scale, y + 4 * scale), "Ad", font=f, fill=NAVY)


def banner():
    w, h = 1080, 156
    im = gradient(w, h, NAVY, (24, 60, 130))
    d = ImageDraw.Draw(im)
    briefcase(d, 34, 30, 92)
    d.text((152, 26), "Looking for a job?", font=font(46, bold=True), fill=WHITE)
    d.text((152, 86), "Browse openings on myjobhunter.in", font=font(32), fill=SOFT)
    bx = 836
    d.rounded_rectangle((bx, 46, bx + 190, 112), radius=33, fill=ORANGE)
    f = font(32, bold=True)
    d.text((bx + (190 - d.textlength("Visit", font=f)) / 2, 58), "Visit", font=f, fill=WHITE)
    ad_tag(d, w - 62, 6, 0.8)
    return im


def popup():
    w, h = 1080, 1350
    im = gradient(w, h, NAVY, BLUE)
    rings = Image.new("RGBA", (w, h), (0, 0, 0, 0))      # faint rings around the icon
    rd = ImageDraw.Draw(rings)
    for r, a in ((240, 40), (205, 70)):
        rd.ellipse((w // 2 - r, 310 - r, w // 2 + r, 310 + r), outline=(255, 255, 255, a), width=4)
    im = Image.alpha_composite(im.convert("RGBA"), rings).convert("RGB")
    d = ImageDraw.Draw(im)
    d.ellipse((w // 2 - 170, 140, w // 2 + 170, 480), fill=WHITE)
    briefcase(d, w // 2 - 110, 210, 220, body=ORANGE, line=WHITE)

    def centred(text, y, f, fill):
        d.text(((w - d.textlength(text, font=f)) / 2, y), text, font=f, fill=fill)

    centred("Looking for your", 560, font(84, bold=True), WHITE)
    centred("next job?", 660, font(84, bold=True), WHITE)
    centred("Search job openings and apply", 810, font(46), SOFT)
    centred("on myjobhunter.in", 870, font(46), SOFT)
    d.rounded_rectangle((170, 1010, w - 170, 1140), radius=65, fill=ORANGE)
    centred("Visit myjobhunter.in", 1045, font(52, bold=True), WHITE)
    centred("Tap to open", 1190, font(36), SOFT)
    ad_tag(d, 40, 40, 1.3)
    return im


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    banner().save(OUT / "banner.png", optimize=True)
    popup().save(OUT / "popup.png", optimize=True)
    print("wrote", OUT / "banner.png", OUT / "popup.png")
