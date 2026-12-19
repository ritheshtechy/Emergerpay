"""Colors and sizes, matching the PRD's palette."""

from kivy.metrics import dp, sp
from kivy.utils import get_color_from_hex as hx

BRAND = hx("#0f6b5c")
BRAND_DARK = hx("#0b5246")
BRAND_BG = hx("#e8f5f2")
INK = hx("#1b1f2a")
MUTED = hx("#5b6475")
LINE = hx("#e3e7ee")
BG = hx("#f4f6f9")
WHITE = hx("#ffffff")
WARN = hx("#b45309")
WARN_BG = hx("#fff7ed")
DANGER = hx("#b91c1c")
DANGER_BG = hx("#fde2e2")
OK = hx("#15803d")
OK_BG = hx("#dcfce7")
PENDING = hx("#a16207")
PENDING_BG = hx("#fef3c7")

STATUS_COLORS = {
    "pending": (PENDING, PENDING_BG),
    "unknown": (PENDING, PENDING_BG),
    "paid_unverified": (OK, OK_BG),
    "paid_verified": (OK, OK_BG),
    "failed": (DANGER, DANGER_BG),
    "refunded": (MUTED, LINE),
}

RADIUS = dp(14)
PAD = dp(16)
TAP = dp(52)  # large tap targets (accessibility NFR)
FONT = sp(15)
FONT_SM = sp(13)
FONT_LG = sp(20)
FONT_XL = sp(34)
