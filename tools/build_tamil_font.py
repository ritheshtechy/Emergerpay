"""Build EMergerSans: Roboto (Latin, ₹) merged with Noto Sans Tamil.

Kivy labels use a single font file without fallback, and Noto Sans Tamil
has no Latin glyphs, so the Tamil UI needs one font that covers both.

    pip install fonttools kivy
    python tools/build_tamil_font.py
"""

import os
import sys
import tempfile
from pathlib import Path

import kivy
from fontTools.merge import Merger
from fontTools.ttLib import TTFont
from fontTools.ttLib.scaleUpem import scale_upem

ROOT = Path(__file__).resolve().parents[1] / "emergerpay" / "assets" / "fonts"
TAMIL = ROOT / "NotoSansTamil-Regular.ttf"


def build(weight: str) -> Path:
    roboto = Path(kivy.__file__).parent / "data" / "fonts" / f"Roboto-{weight}.ttf"
    upem = TTFont(roboto)["head"].unitsPerEm
    ta = TTFont(TAMIL)
    scale_upem(ta, upem)
    tmp = Path(tempfile.mkdtemp()) / "tamil_scaled.ttf"
    ta.save(tmp)
    merged = Merger().merge([str(roboto), str(tmp)])
    for rec in merged["name"].names:
        if rec.nameID in (1, 4, 16):
            rec.string = f"EMergerSans {weight}" if rec.nameID == 4 else "EMergerSans"
        elif rec.nameID == 6:
            rec.string = f"EMergerSans-{weight}"
    out = ROOT / f"EMergerSans-{weight}.ttf"
    merged.save(out)
    return out


if __name__ == "__main__":
    for w in ("Regular", "Bold"):
        print("wrote", build(w))
    sys.exit(0)
