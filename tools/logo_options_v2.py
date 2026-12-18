"""Second round: simpler, more elegant logos built around the name EMerger.

    python tools/logo_options_v2.py  -> docs/logos/v2/option_A..F (icon + wordmark) + sheet.png

Fonts (all free, OFL / AGPL-with-font-exception): Montserrat, Lato, Comfortaa,
Quicksand, URW C059. On Debian/Ubuntu: apt install fonts-montserrat fonts-lato
fonts-comfortaa fonts-quicksand fonts-urw-base35
"""
import subprocess
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "logos" / "v2"

TEAL = (15, 107, 92)
DEEP = (10, 58, 51)
CREAM = (247, 243, 234)
GOLD = (201, 164, 92)
ORANGE = (255, 140, 50)
WHITE = (255, 255, 255)
INK = (27, 31, 42)
GREY = (110, 118, 130)

S = 2048
U = S / 1024


def fontfile(pattern):
    return subprocess.run(["fc-match", "-f", "%{file}", pattern], capture_output=True, text=True,
                          check=True).stdout


def F(pattern, size):
    return ImageFont.truetype(fontfile(pattern), int(size))


def u(*v):
    return [x * U for x in v]


def canvas(color):
    return Image.new("RGBA", (S, S), color + (255,))


def centred(d, text, f, cx, cy, fill):
    b = d.textbbox((0, 0), text, font=f)
    d.text((cx - (b[2] - b[0]) / 2 - b[0], cy - (b[3] - b[1]) / 2 - b[1]), text, font=f, fill=fill)


# ------------------------------------------------------------------- icons
def icon_a():
    """A. Thin E in a thin ring."""
    im = canvas(DEEP)
    d = ImageDraw.Draw(im)
    d.ellipse(u(222, 222, 802, 802), outline=WHITE, width=int(22 * U))
    centred(d, "E", F("Montserrat:style=Regular", 420 * U), 512 * U, 512 * U, WHITE)
    return im


def icon_b():
    """B. Two rings merging, the shared part in gold."""
    im = canvas(TEAL)
    a = Image.new("L", (S, S), 0)
    b = Image.new("L", (S, S), 0)
    ImageDraw.Draw(a).ellipse(u(222, 302, 642, 722), fill=255)
    ImageDraw.Draw(b).ellipse(u(382, 302, 802, 722), fill=255)
    lens = ImageChops.darker(a, b)          # only where both circles are
    im.paste(GOLD + (255,), (0, 0), lens)
    d = ImageDraw.Draw(im)
    w = int(22 * U)
    d.ellipse(u(222, 302, 642, 722), outline=WHITE, width=w)
    d.ellipse(u(382, 302, 802, 722), outline=WHITE, width=w)
    return im


def icon_c():
    """C. Classic serif E, cream on deep teal."""
    im = canvas(DEEP)
    d = ImageDraw.Draw(im)
    centred(d, "E", F("C059:style=Bold", 560 * U), 512 * U, 500 * U, CREAM)
    d.rectangle(u(392, 790, 632, 798), fill=GOLD)
    return im


def icon_d():
    """D. Soft round lowercase e with a coin dot."""
    im = canvas(TEAL)
    d = ImageDraw.Draw(im)
    centred(d, "e", F("Comfortaa:style=Bold", 620 * U), 500 * U, 470 * U, WHITE)
    d.ellipse(u(650, 640, 740, 730), fill=ORANGE)
    return im


def icon_e():
    """E. EM monogram."""
    im = canvas(CREAM)
    d = ImageDraw.Draw(im)
    f = F("Montserrat:style=SemiBold", 400 * U)
    eb = d.textbbox((0, 0), "E", font=f)
    mb = d.textbbox((0, 0), "M", font=f)
    gap = 18 * U
    total = (eb[2] - eb[0]) + gap + (mb[2] - mb[0])
    x = S / 2 - total / 2
    y = S / 2 - (eb[3] - eb[1]) / 2 - eb[1]
    d.text((x - eb[0], y), "E", font=f, fill=TEAL)
    d.text((x + (eb[2] - eb[0]) + gap - mb[0], y), "M", font=f, fill=INK)
    d.rounded_rectangle(u(250, 730, 774, 752), radius=11 * U, fill=ORANGE)
    return im


def icon_f():
    """F. Three lines: an E without its spine (a list of expenses)."""
    im = canvas(TEAL)
    d = ImageDraw.Draw(im)
    h = 84
    for i, (w, c) in enumerate(((440, WHITE), (300, ORANGE), (440, WHITE))):
        y = 330 + i * 140
        d.rounded_rectangle(u(292, y, 292 + w, y + h), radius=h / 2 * U, fill=c)
    return im


# --------------------------------------------------------------- wordmarks
def wordmark(parts, f, tracking=0.0, height=200):
    """parts = [(text, colour), ...] drawn on a transparent strip."""
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    chars = [(ch, col) for text, col in parts for ch in text]
    widths = [probe.textlength(ch, font=f) for ch, _ in chars]
    sp = tracking * f.size
    width = int(sum(widths) + sp * (len(chars) - 1) + 40)
    asc, desc = f.getmetrics()
    im = Image.new("RGBA", (width, asc + desc + 20), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x = 20
    for (ch, col), w in zip(chars, widths):
        d.text((x, 10), ch, font=f, fill=col)
        x += w + sp
    bbox = im.getbbox()
    im = im.crop(bbox)
    return im.resize((int(im.width * height / im.height), height), Image.LANCZOS)


def words(dark=False):
    ink = WHITE if dark else INK
    teal = (120, 220, 196) if dark else TEAL
    return {
        "A": wordmark([("E", teal), ("MERGER", ink)], F("Montserrat:style=Light", 200), 0.22),
        "B": wordmark([("emerger", ink)], F("Lato:style=Light", 220), 0.08),
        "C": wordmark([("E", GOLD if dark else TEAL), ("Merger", ink)], F("C059:style=Roman", 220), 0.02),
        "D": wordmark([("e", teal), ("merger", ink)], F("Comfortaa:style=Bold", 210), 0.0),
        "E": wordmark([("EM", teal), ("erger", ink)], F("Montserrat:style=SemiBold", 210), 0.0),
        "F": wordmark([("EMerger", ink)], F("Quicksand:style=Bold", 220), 0.01),
    }


OPTIONS = [
    ("A", "Thin ring", "Light, modern, premium", icon_a),
    ("B", "Merging rings", "Two become one: EMerger", icon_b),
    ("C", "Classic serif", "Elegant, like a bank", icon_c),
    ("D", "Soft e", "Friendly and round", icon_d),
    ("E", "EM monogram", "Clean letters on cream", icon_e),
    ("F", "Three lines", "Minimal: a list of expenses", icon_f),
]


def rounded(im, size):
    small = im.resize((size, size), Image.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=size * 0.22, fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(small, (0, 0), mask)
    return out


def fit(im, max_w, max_h):
    k = min(max_w / im.width, max_h / im.height)
    return im.resize((int(im.width * k), int(im.height * k)), Image.LANCZOS)


def sheet(icons, light, dark):
    cols, cw, ch = 2, 660, 330
    W, H = cols * cw + 60, 3 * ch + 140
    sh = Image.new("RGB", (W, H), (244, 246, 249))
    d = ImageDraw.Draw(sh)
    d.text((40, 34), "EMerger logos: round 2", font=F("Montserrat:style=SemiBold", 44), fill=INK)
    note = F("Lato:style=Regular", 22)
    for i, (key, name, tagline, _) in enumerate(OPTIONS):
        x0 = 30 + (i % cols) * cw
        y0 = 110 + (i // cols) * ch
        d.rounded_rectangle((x0 + 10, y0, x0 + cw - 10, y0 + ch - 20), radius=24, fill=WHITE)
        ic = rounded(icons[key], 150)
        sh.paste(ic, (x0 + 34, y0 + 26), ic)
        wm = fit(light[key], 400, 70)
        sh.paste(wm, (x0 + 210, y0 + 26 + (150 - wm.height) // 2), wm)
        # On a dark strip, as on a splash screen.
        d.rounded_rectangle((x0 + 34, y0 + 196, x0 + 370, y0 + 290), radius=16, fill=DEEP)
        wd = fit(dark[key], 290, 46)
        sh.paste(wd, (x0 + 34 + (336 - wd.width) // 2, y0 + 243 - wd.height // 2), wd)
        for sz, xx in ((64, x0 + 400), (40, x0 + 480)):
            s_ic = rounded(icons[key], sz)
            sh.paste(s_ic, (xx, y0 + 276 - sz), s_ic)
        d.text((x0 + 540, y0 + 212), f"{key}", font=F("Montserrat:style=Bold", 64), fill=TEAL)
        d.text((x0 + 210, y0 + 146), f"{name}  ·  {tagline}", font=note, fill=GREY)
    return sh


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    icons, light, dark = {}, words(False), words(True)
    for key, name, _, fn in OPTIONS:
        im = fn().resize((1024, 1024), Image.LANCZOS)
        im.convert("RGB").save(OUT / f"option_{key}_icon.png", optimize=True)
        light[key].save(OUT / f"option_{key}_name.png", optimize=True)
        icons[key] = im
    sheet(icons, light, dark).save(OUT / "sheet.png", optimize=True)
    print("wrote", OUT)
