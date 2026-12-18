"""Draws the EMerger logo options to choose from.

    python tools/logo_options.py   -> docs/logos/option_1.png ... option_6.png + options_sheet.png
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "emergerpay" / "assets" / "fonts"
OUT = ROOT / "docs" / "logos"

TEAL = (15, 107, 92)
TEAL_DARK = (8, 66, 57)
TEAL_LIGHT = (26, 150, 128)
MINT = (167, 236, 214)
ORANGE = (255, 140, 50)
WHITE = (255, 255, 255)
INK = (27, 31, 42)

S = 2048          # drawn at 2x, then shrunk for smooth edges
U = S / 1024      # 1 design unit (designs use a 1024 grid)


def font(size, bold=True):
    return ImageFont.truetype(str(FONTS / ("EMergerSans-Bold.ttf" if bold else "EMergerSans-Regular.ttf")),
                              int(size * U))


def u(*v):
    return [x * U for x in v]


def background(top=TEAL_LIGHT, bottom=TEAL_DARK):
    """Full-bleed square with a diagonal gradient (Android rounds the corners itself)."""
    g = Image.new("RGB", (S, S))
    d = ImageDraw.Draw(g)
    for y in range(S):
        t = y / (S - 1)
        d.line([(0, y), (S, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
    return g.convert("RGBA")


def shadow(im, shape_fn, offset=14, blur=26, alpha=70):
    """Soft drop shadow under whatever shape_fn draws."""
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    shape_fn(ImageDraw.Draw(layer), (0, 0, 0, alpha), dy=offset)
    im.alpha_composite(layer.filter(ImageFilter.GaussianBlur(blur * U)))


def check(d, x, y, s, fill, width):
    d.line(u(x, y + s * 0.5, x + s * 0.36, y + s * 0.86, x + s, y), fill=fill, width=int(width * U),
           joint="curve")
    for px, py in ((x, y + s * 0.5), (x + s, y)):
        r = width / 2
        d.ellipse(u(px - r, py - r, px + r, py + r), fill=fill)


def rupee(d, cx, cy, size, fill):
    f = font(size)
    bbox = d.textbbox((0, 0), "₹", font=f)
    w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    d.text((cx * U - w / 2 - bbox[0], cy * U - h / 2 - bbox[1]), "₹", font=f, fill=fill)


# ------------------------------------------------------------------ designs
def opt_receipt_check():
    """1. Receipt + tick: 'your receipt, recorded'."""
    im = background()

    def receipt(d, fill, dy=0):
        x0, x1, y0, y1 = 292, 732, 200 + dy / U, 820 + dy / U
        d.rounded_rectangle(u(x0, y0, x1, y1 - 40), radius=56 * U, fill=fill)
        teeth, w = 6, (x1 - x0) / 6
        pts = [(x0, y1 - 60)]
        for i in range(teeth):
            pts += [(x0 + w * i + w / 2, y1), (x0 + w * (i + 1), y1 - 60)]
        pts += [(x1, y1 - 100), (x0, y1 - 100)]
        d.polygon([(px * U, py * U) for px, py in pts], fill=fill)

    shadow(im, receipt)
    d = ImageDraw.Draw(im)
    receipt(d, WHITE)
    for i, w in enumerate((300, 220)):
        y = 300 + i * 70
        d.rounded_rectangle(u(362, y, 362 + w, y + 30), radius=15 * U, fill=(205, 228, 222))
    d.ellipse(u(392, 470, 632, 710), fill=TEAL)
    check(d, 448, 545, 128, WHITE, 34)
    return im


def opt_rupee_e():
    """2. Bold E with a rupee coin: 'EMerger = your money'."""
    im = background()
    d = ImageDraw.Draw(im)
    x0, y0 = 270, 230
    bar = 118
    for r in ((x0, y0, x0 + bar, y0 + 564),                    # spine
              (x0, y0, x0 + 420, y0 + bar),                    # top
              (x0, y0 + 223, x0 + 330, y0 + 223 + bar),        # middle
              (x0, y0 + 446, x0 + 420, y0 + 564)):             # bottom
        d.rounded_rectangle(u(*r), radius=40 * U, fill=WHITE)

    def coin(dd, fill, dy=0):
        dd.ellipse(u(560, 540 + dy / U, 800, 780 + dy / U), fill=fill)

    shadow(im, coin)
    d.ellipse(u(560, 540, 800, 780), fill=ORANGE)
    d.ellipse(u(560, 540, 800, 780), outline=WHITE, width=int(16 * U))
    rupee(d, 680, 662, 150, WHITE)
    return im


def bezier(p0, p1, p2, p3, n=60):
    pts = []
    for i in range(n + 1):
        t = i / n
        a, b, c, e = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t ** 2, t ** 3
        pts.append((a * p0[0] + b * p1[0] + c * p2[0] + e * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + e * p3[1]))
    return pts


def opt_merge():
    """3. Two streams merging into one arrow: 'all your UPI apps in one place'."""
    im = background()
    d = ImageDraw.Draw(im)
    w = 96

    def stroke(points, fill):
        # A row of overlapping discs: smooth edges on curves (PIL's line joins are bumpy).
        dense = []
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            steps = max(1, int(((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5 / 2))
            dense += [(x0 + (x1 - x0) * k / steps, y0 + (y1 - y0) * k / steps) for k in range(steps)]
        dense.append(points[-1])
        for px, py in dense:
            d.ellipse(u(px - w / 2, py - w / 2, px + w / 2, py + w / 2), fill=fill)

    meet = (560, 512)
    stroke(bezier((240, 280), (420, 280), (430, 512), meet), MINT)
    stroke(bezier((240, 744), (420, 744), (430, 512), meet), WHITE)
    stroke([meet, (650, 512)], WHITE)
    d.polygon([(p * U) for p in (620, 372, 800, 512, 620, 652)], fill=ORANGE)
    return im


def opt_wallet():
    """4. Wallet with a rupee: 'track your spending'."""
    im = background()

    def body(d, fill, dy=0):
        d.rounded_rectangle(u(220, 330 + dy / U, 804, 770 + dy / U), radius=70 * U, fill=fill)

    shadow(im, body)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle(u(270, 250, 740, 420), radius=50 * U, fill=MINT)           # card peeking out
    d.rounded_rectangle(u(220, 330, 804, 770), radius=70 * U, fill=WHITE)
    d.rounded_rectangle(u(590, 470, 804, 630), radius=60 * U, fill=TEAL)           # clasp
    d.rectangle(u(700, 470, 804, 630), fill=TEAL)
    d.ellipse(u(630, 510, 710, 590), fill=ORANGE)
    rupee(d, 395, 550, 230, TEAL)
    return im


def opt_bars_e():
    """5. An E made of expense bars: 'see where your money goes'."""
    im = background()
    d = ImageDraw.Draw(im)
    x0, h, gap = 262, 130, 87
    for i, (length, color) in enumerate(((500, WHITE), (330, ORANGE), (430, MINT))):
        y = 250 + i * (h + gap)
        d.rounded_rectangle(u(x0, y, x0 + length, y + h), radius=h / 2 * U, fill=color)
    d.rounded_rectangle(u(x0, 250, x0 + 130, 250 + 3 * h + 2 * gap), radius=65 * U, fill=WHITE)
    return im


def opt_chart_ring():
    """6. Spending ring with a rupee: 'insights at a glance'."""
    im = background(TEAL_DARK, (4, 40, 35))
    d = ImageDraw.Draw(im)
    box = u(212, 212, 812, 812)
    width = int(112 * U)
    d.arc(box, -90, 120, fill=WHITE, width=width)
    d.arc(box, 128, 210, fill=ORANGE, width=width)
    d.arc(box, 218, 262, fill=MINT, width=width)
    rupee(d, 512, 520, 330, WHITE)
    return im


OPTIONS = [
    ("Receipt & tick", "Your receipt, recorded", opt_receipt_check),
    ("Rupee E", "Bold E with a rupee coin", opt_rupee_e),
    ("Merge arrow", "All UPI apps into one", opt_merge),
    ("Wallet", "Track your spending", opt_wallet),
    ("Bar-chart E", "E made of expense bars", opt_bars_e),
    ("Spending ring", "Insights at a glance", opt_chart_ring),
]


def rounded(im, size):
    """How it looks as a phone icon (rounded corners)."""
    small = im.resize((size, size), Image.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=size * 0.22, fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(small, (0, 0), mask)
    return out


def sheet(images):
    cols, cell_w, cell_h = 3, 420, 540
    W, H = cols * cell_w + 60, 2 * cell_h + 150
    sh = Image.new("RGB", (W, H), (244, 246, 249))
    d = ImageDraw.Draw(sh)
    title = ImageFont.truetype(str(FONTS / "EMergerSans-Bold.ttf"), 44)
    big = ImageFont.truetype(str(FONTS / "EMergerSans-Bold.ttf"), 30)
    small = ImageFont.truetype(str(FONTS / "EMergerSans-Regular.ttf"), 22)
    d.text((40, 36), "EMerger logo options", font=title, fill=INK)
    for i, ((name, tagline, _), im) in enumerate(zip(OPTIONS, images)):
        cx = 30 + (i % cols) * cell_w
        cy = 120 + (i // cols) * cell_h
        d.rounded_rectangle((cx + 10, cy, cx + cell_w - 10, cy + cell_h - 20), radius=24, fill=WHITE)
        icon = rounded(im, 260)
        sh.paste(icon, (cx + (cell_w - 260) // 2, cy + 24), icon)
        d.text((cx + 30, cy + 300), f"{i + 1}. {name}", font=big, fill=INK)
        d.text((cx + 30, cy + 342), tagline, font=small, fill=(100, 110, 125))
        x = cx + 30
        for sz in (96, 64, 40):                   # real phone sizes
            ic = rounded(im, sz)
            sh.paste(ic, (x, cy + 500 - sz), ic)
            x += sz + 18
    return sh


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    images = []
    for i, (name, _, fn) in enumerate(OPTIONS, 1):
        im = fn().resize((1024, 1024), Image.LANCZOS)
        im.convert("RGB").save(OUT / f"option_{i}.png", optimize=True)
        images.append(im)
    sheet(images).save(OUT / "options_sheet.png", optimize=True)
    print("wrote", OUT)
