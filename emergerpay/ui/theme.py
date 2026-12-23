"""Colours, sizes and category styles: the 0.0.2 design (deep emerald, warm ivory, a touch of gold)."""

from kivy.metrics import dp, sp
from kivy.utils import get_color_from_hex as hx

# Brand and surface
EMERALD = hx("#0E5A4D")
DEEP = hx("#0A4137")
NIGHT = hx("#062B25")
MIST = hx("#E5F0EC")          # soft emerald background
TINT = hx("#F3F8F5")
IVORY = hx("#F8F5EF")         # page background
GOLD = hx("#C9A25B")
INK = hx("#14211E")
INK2 = hx("#5B6A66")          # secondary text
INK3 = hx("#97A19D")          # hints, inactive
LINE = hx("#E8E3D8")          # card outlines
DIVIDER = hx("#F0F4F3")       # between rows
WHITE = hx("#ffffff")
OK = hx("#1E9E6A")            # verified
OK_BG = hx("#E5F5EC")
DANGER = hx("#D8503F")
DANGER_BG = hx("#FBEAE7")
DANGER_LINE = hx("#F1D3CE")
AMBER_BG = hx("#FFF6E4")      # insight / takeaway box
AMBER_INK = hx("#6B4B0E")
SEG_BG = hx("#E6EDEB")
TRACK = hx("#EDF2F0")

# Names the rest of the app already uses
BRAND = EMERALD
BRAND_DARK = DEEP
BRAND_BG = MIST
MUTED = INK2
BG = IVORY
WARN = hx("#A86A12")
WARN_BG = AMBER_BG
PENDING = hx("#A86A12")
PENDING_BG = AMBER_BG

STATUS_COLORS = {
    "pending": (PENDING, PENDING_BG),
    "unknown": (PENDING, PENDING_BG),
    "paid_unverified": (OK, OK_BG),
    "paid_verified": (OK, OK_BG),
    "failed": (DANGER, DANGER_BG),
    "refunded": (INK2, SEG_BG),
}

# Shapes and type
RADIUS = dp(16)               # buttons, fields
CARD_RADIUS = dp(20)
HERO_RADIUS = dp(24)
SHEET_RADIUS = dp(28)
PAD = dp(16)
TAP = dp(52)                  # button height
FONT = sp(15)
FONT_SM = sp(12.5)
FONT_XS = sp(11)
FONT_LG = sp(20)
FONT_TITLE = sp(22)
FONT_XL = sp(34)
FONT_DISPLAY = sp(40)

# Categories: icon, colour, short label (by the default category names).
CATEGORY_STYLE = {
    "Grocery": ("cart", "#5E9B57", "Grocery"),
    "Food": ("food", "#D9663F", "Food"),
    "Snacks": ("cookie", "#C98A2E", "Snacks"),
    "Medicine": ("pill", "#3A9E86", "Medicine"),
    "P2P": ("users", "#4C6FBF", "P2P"),
    "Hospital": ("hospital", "#C0504D", "Hospital"),
    "Food & Dining": ("food", "#D9663F", "Food"),
    "Groceries": ("cart", "#5E9B57", "Grocery"),
    "Transport": ("transport", "#3E7CA6", "Transport"),
    "Fuel": ("fuel", "#8E4A7B", "Fuel"),
    "Bills & Utilities": ("bolt", "#C9A25B", "Bills"),
    "Rent": ("house", "#6A4C93", "Rent"),
    "Shopping": ("bag", "#B7503F", "Shopping"),
    "Health": ("heart", "#3A9E86", "Health"),
    "Education": ("school", "#1D3557", "Education"),
    "Entertainment": ("film", "#C96A92", "Fun"),
    "Travel": ("plane", "#118AB2", "Travel"),
    "Business": ("brief", "#264653", "Business"),
    "EMI / Loan": ("bank", "#7F5539", "EMI / Loan"),
    "Savings & Investment": ("piggy", "#2A9D8F", "Savings"),
    "Gifts & Donations": ("gift", "#E76F51", "Gifts"),
    "Other": ("dots", "#6B7280", "Other"),
}


def cat_style(cat) -> tuple[str, tuple, str]:
    """(icon name, colour, short label) for a category (None = uncategorized).

    A category's own picture and colour (chosen in the app, saved in cat.icon / cat.color) win;
    else the built-in style for its name; else a tag."""
    if cat is None:
        return "tag", INK3, "Uncategorized"
    from .icons import NAMES

    icon_name, colour, short = CATEGORY_STYLE.get(cat.name, ("tag", cat.color or "#6B7280", cat.name))
    if cat.icon in NAMES:
        icon_name = cat.icon
        if cat.color and cat.color.startswith("#") and len(cat.color) == 7:
            colour = cat.color
    if len(short) > 12:
        short = short[:11] + "…"
    return icon_name, hx(colour), short


def soft(colour, alpha: float = 0.12) -> tuple:
    """A pale version of a colour (icon tile backgrounds)."""
    return (colour[0], colour[1], colour[2], alpha)
