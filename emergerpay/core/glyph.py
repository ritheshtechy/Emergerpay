"""Looking at the picture of the big amount: was its first character the ₹ sign or a real digit?

The text reader sometimes reads the big "₹" as "2" or "7" (PhonePe's dark receipt: ₹52 read as
"752"), and sometimes drops it (Google Pay: ₹72 read as "72"). From the text alone the two cases
look the same, so this module checks the screenshot itself:

1. Cut out the amount line (its box comes from the text reader), turn it into ink / no ink, and
   split it into characters at the empty columns between them.
2. Count the big characters. One more than the digits read means a ₹ the reader dropped sat in
   front: the first digit read is a real digit.
3. Otherwise look at the first character: ₹ has two bars across the top and a leg slanting down
   to the RIGHT; 7 has one bar and a stroke slanting down to the LEFT; 2 ends in a flat bar.

Only Pillow is used (it is in the Android build). Every function returns "unknown" rather than
guess when the picture isn't clear; the app then keeps asking.
"""
from __future__ import annotations

RUPEE, DIGIT, UNKNOWN = "rupee", "digit", "unknown"


def _ink(img, box):
    """The amount line as rows of booleans (True = ink), whatever the colours (dark or light theme)."""
    from PIL import ImageOps

    W, H = img.size
    left, top, right, bottom = box
    h = max(1, bottom - top)
    # a little room around the box: thin strokes at its edge must not be cut
    left, right = max(0, int(left - 0.15 * h)), min(W, int(right + 0.15 * h))
    top, bottom = max(0, int(top - 0.12 * h)), min(H, int(bottom + 0.12 * h))
    if right - left < 4 or bottom - top < 6:
        return None
    crop = ImageOps.grayscale(img.crop((left, top, right, bottom)).convert("RGB"))
    scale = 64 / crop.height if crop.height > 64 else 1
    if scale != 1:
        crop = crop.resize((max(4, int(crop.width * scale)), 64))
    px = list(crop.tobytes())                       # grey: one byte per pixel (any Pillow version)
    w, hh = crop.size
    # background = the most common brightness along the border; ink = clearly different from it
    border = [px[x] for x in range(w)] + [px[(hh - 1) * w + x] for x in range(w)] + \
             [px[y * w] for y in range(hh)] + [px[y * w + w - 1] for y in range(hh)]
    bg = sorted(border)[len(border) // 2]
    lo, hi = min(px), max(px)
    if hi - lo < 60:
        return None                                   # no contrast: nothing to look at
    cut = (bg + (lo if bg - lo > hi - bg else hi)) / 2
    dark_ink = bg > cut
    return [[(p < cut) if dark_ink else (p > cut) for p in px[y * w:(y + 1) * w]] for y in range(hh)]


def _glyphs(grid):
    """Split the line into characters at empty columns: [(x0, x1, y0, y1)], left to right."""
    h, w = len(grid), len(grid[0])
    cols = [any(grid[y][x] for y in range(h)) for x in range(w)]
    out, x = [], 0
    while x < w:
        if not cols[x]:
            x += 1
            continue
        x0 = x
        while x < w and cols[x]:
            x += 1
        ys = [y for y in range(h) if any(grid[y][xx] for xx in range(x0, x))]
        out.append((x0, x, ys[0], ys[-1] + 1))
    # a character cut by the edge of the cut-out is a neighbour (often a ₹ the reader left out
    # of the line): not part of this line
    out = [g for g in out if g[0] > 0 and g[1] < w]
    if not out:
        return []
    tallest = max(y1 - y0 for _, _, y0, y1 in out)
    top = min(y0 for _, _, y0, _ in out)
    # drop commas, dots and specks: much shorter than the digits, or starting low down
    return [g for g in out if (g[3] - g[2]) >= 0.45 * tallest and (g[1] - g[0]) >= 2
            and g[2] < top + 0.4 * tallest]


def _shape(grid, g) -> str:
    """'rupee', '7', '2' or '?' for one character."""
    x0, x1, y0, y1 = g
    rows = [[grid[y][x] for x in range(x0, x1)] for y in range(y0, y1)]
    h, w = len(rows), x1 - x0
    if h < 8 or w < 3:
        return "?"
    fill = [sum(r) / w for r in rows]
    # bars across the top part: runs of nearly-full rows
    bars, inside = 0, False
    for f in fill[: int(h * 0.5)]:
        if f >= 0.62 and not inside:
            bars, inside = bars + 1, True
        elif f < 0.45:
            inside = False
    # which way the stroke runs in the lower part: centre of the ink per row
    xs, ys = [], []
    for i in range(int(h * 0.55), h):
        cells = [x for x, v in enumerate(rows[i]) if v]
        if cells:
            xs.append(sum(cells) / len(cells))
            ys.append(i)
    slope = 0.0
    if len(xs) >= 3:
        my, mx = sum(ys) / len(ys), sum(xs) / len(xs)
        den = sum((y - my) ** 2 for y in ys) or 1
        slope = sum((y - my) * (x - mx) for x, y in zip(xs, ys)) / den    # >0: down to the right
    bottom_bar = max(fill[-max(2, h // 8):]) >= 0.7
    if bars >= 2 and slope > 0.15:
        return "rupee"
    if bottom_bar and fill[0] < 0.85:
        return "2"
    if bars >= 1 and slope < -0.15:
        return "7"
    return "?"


def first_char_kind(img, box, digits_read: str) -> str:
    """Is the first character read on the amount line ("752", "72", "2150") a ₹ or a digit?

    img: the screenshot (PIL image); box: the amount line's (left, top, right, bottom) in pixels;
    digits_read: the amount as read. Returns RUPEE, DIGIT or UNKNOWN.
    """
    digits = [c for c in digits_read if c.isdigit()]
    if len(digits) < 2:
        return UNKNOWN
    try:
        grid = _ink(img, box)
    except Exception:
        return UNKNOWN
    if not grid:
        return UNKNOWN
    glyphs = _glyphs(grid)
    if not glyphs:
        return UNKNOWN
    if len(glyphs) == len(digits) + 1:
        # A ₹ the reader left out stands in front, so the first digit read is real...
        # unless that extra mark is not a ₹ (then we can't tell).
        return DIGIT if _shape(grid, glyphs[0]) == "rupee" else UNKNOWN
    if len(glyphs) != len(digits):
        return UNKNOWN
    kind = _shape(grid, glyphs[0])
    if kind == "rupee":
        return RUPEE
    if kind == digits[0] or (kind in ("2", "7") and kind == digits[0]):
        return DIGIT
    return UNKNOWN


def first_char_kind_at(path: str, box_norm, digits_read: str) -> str:
    """first_char_kind for a screenshot file and a box given as fractions (0..1) of its size."""
    try:
        from PIL import Image

        with Image.open(path) as im:
            im.load()
            W, H = im.size
            left, top, right, bottom = box_norm
            box = (left * W, top * H, right * W, bottom * H)
            return first_char_kind(im, box, digits_read)
    except Exception:
        return UNKNOWN
