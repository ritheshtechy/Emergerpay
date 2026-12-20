"""Share preview picture for the website (1200x630), from the app's screenshots.

    python tools/make_og_image.py      # after tools/site_screenshots.py
"""
import os

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMG = os.path.join(ROOT, "site", "images")
FONTS = os.path.join(ROOT, "emergerpay", "assets", "fonts")
W, H = 1200, 630


def font(bold, size):
    return ImageFont.truetype(os.path.join(FONTS, "EMergerSans-Bold.ttf" if bold else "EMergerSans-Regular.ttf"), size)


def main():
    top, bottom = (14, 90, 77), (6, 43, 37)
    im = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(im)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
    gold, light = (201, 162, 91), (214, 233, 227)
    icon = Image.open(os.path.join(IMG, "icon-192.png")).convert("RGBA").resize((84, 84))
    im.paste(icon, (70, 70), icon)
    d.text((172, 82), "EMerger", font=font(True, 52), fill="white")
    d.text((70, 200), "Track every UPI", font=font(True, 64), fill="white")
    d.text((70, 276), "payment in one app", font=font(True, 64), fill="white")
    d.text((70, 380), "Share a receipt from Google Pay, PhonePe or Paytm.", font=font(False, 28), fill=light)
    d.text((70, 418), "Amount, payee and time fill in by themselves.", font=font(False, 28), fill=light)
    d.rounded_rectangle((70, 500, 470, 560), radius=30, fill=gold)
    d.text((270, 530), "Free for Android  ·  Works offline", font=font(True, 26), fill=bottom, anchor="mm")
    for i, (name, x, y) in enumerate((("bars", 820, 110), ("home", 930, 60))):
        shot = Image.open(os.path.join(IMG, f"{name}.webp")).convert("RGB").resize((240, 492))
        mask = Image.new("L", shot.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, *shot.size), radius=26, fill=255)
        frame = Image.new("RGB", (shot.width + 16, shot.height + 16), (17, 17, 17))
        fmask = Image.new("L", frame.size, 0)
        ImageDraw.Draw(fmask).rounded_rectangle((0, 0, *frame.size), radius=32, fill=255)
        frame.paste(shot, (8, 8), mask)
        im.paste(frame, (x, y), fmask)
    im.save(os.path.join(IMG, "og-image.png"), optimize=True)


if __name__ == "__main__":
    main()
