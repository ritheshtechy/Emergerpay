"""Line icons (Lucide, ISC licence) drawn with a small icon font: emergerpay/assets/fonts/EMergerIcons.ttf.

    icon("search")  -> the character to put in a Label with font_name=ICON_FONT

Add an icon: put it in NAMES (app name -> Lucide name), then run tools/make_icon_font.py.
"""
from __future__ import annotations

from pathlib import Path

ICON_FONT = str(Path(__file__).resolve().parents[1] / "assets" / "fonts" / "EMergerIcons.ttf")

NAMES = {
    # navigation and actions
    "home": "house", "history": "history", "insights": "chart-no-axes-column",
    "settings": "sliders-horizontal", "plus": "plus", "scan": "scan-line", "cash": "banknote",
    "search": "search", "filter": "list-filter", "check": "check", "left": "chevron-left",
    "right": "chevron-right", "x": "x", "backspace": "delete", "export": "download", "share": "share",
    "trend_up": "trending-up", "trend_down": "trending-down", "info": "info", "bulb": "lightbulb",
    "lock": "lock", "shield": "shield-check", "fingerprint": "fingerprint", "eye_off": "eye-off",
    "globe": "globe", "target": "target", "grid": "layout-grid", "bell": "bell", "users": "users",
    "file": "file-text", "trash": "trash-2", "pencil": "pencil", "image": "image", "calendar": "calendar",
    "clock": "clock", "alert": "circle-alert", "refresh": "refresh-cw", "brief": "briefcase",
    "wallet": "wallet", "receipt": "receipt", "rupee": "indian-rupee", "sparkles": "sparkles",
    "phone": "smartphone", "user": "user-round", "mail": "mail", "book": "book-open", "help": "circle-help",
    "hand": "pointer", "party": "party-popper", "copy": "copy", "send": "send", "star": "star",
    "grip": "grip-vertical", "up": "chevron-up", "down": "chevron-down",
    # categories
    "food": "utensils", "transport": "bus", "cart": "shopping-cart", "fuel": "fuel", "bolt": "zap",
    "bag": "shopping-bag", "film": "clapperboard", "heart": "heart", "dots": "ellipsis",
    "house": "house", "school": "graduation-cap", "plane": "plane", "bank": "landmark",
    "piggy": "piggy-bank", "gift": "gift", "tag": "tag", "cookie": "cookie", "pill": "pill",
    "hospital": "hospital", "car": "car", "train": "train-front", "shirt": "shirt",
    "music": "music", "game": "gamepad-2", "coffee": "coffee", "wifi": "wifi", "baby": "baby", "dog": "dog",
    "dumbbell": "dumbbell", "scissors": "scissors", "wrench": "wrench",
}

try:
    from .icon_codes import CODES
except ImportError:          # font not built yet
    CODES = {}


def icon(name: str) -> str:
    code = CODES.get(name)
    return chr(code) if code else ""
