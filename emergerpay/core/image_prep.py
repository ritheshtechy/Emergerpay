"""A cleaned-up copy of a receipt screenshot for a second text read (no UI code here)."""

from __future__ import annotations

import time
from pathlib import Path


def enhanced_copy(path: str) -> str | None:
    """A copy that's easier to read: grayscale, dark mode inverted, contrast boosted, enlarged."""
    try:
        from PIL import Image as PILImage, ImageOps, ImageStat

        from .service import MAX_IMAGE_PIXELS

        PILImage.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
        with PILImage.open(path) as im:
            im = ImageOps.exif_transpose(im)
            dark = None
            if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
                # See-through background (shared receipts can be transparent PNGs):
                # put it on a colour the text stands out from.
                rgba = im.convert("RGBA")
                alpha = rgba.getchannel("A")
                clear = sum(alpha.histogram()[:128]) / max(1, alpha.width * alpha.height)
                ink = ImageStat.Stat(rgba.convert("L"), alpha.point(lambda v: 255 if v >= 128 else 0)).mean
                if clear > 0.5 and ink:
                    dark = ink[0] > 128
                base = PILImage.new("RGBA", rgba.size, (0, 0, 0, 255) if dark else (255, 255, 255, 255))
                im = PILImage.alpha_composite(base, rgba)
            g = im.convert("L")
        if dark if dark is not None else ImageStat.Stat(g).mean[0] < 110:
            g = ImageOps.invert(g)                # dark theme: make it dark text on white
        g = ImageOps.autocontrast(g, cutoff=1)
        if g.width < 1400:
            scale = min(2.0, 2400 / g.width)
            g = g.resize((int(g.width * scale), int(g.height * scale)), PILImage.LANCZOS)
        out = Path(path).with_name(f"enhanced_{int(time.time() * 1000)}.png")
        for old in Path(path).parent.glob("enhanced_*.png"):
            old.unlink(missing_ok=True)
        g.save(out)
        return str(out)
    except Exception:
        return None
