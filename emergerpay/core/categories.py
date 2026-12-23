"""Default categories and merchant-category-code mapping (PRD section 8, FR-17)."""

from __future__ import annotations

# (name, icon name, color, business). The first TOP_COUNT, in this order, are shown first when
# picking a category; the rest are under "More". Icon names are from emergerpay/ui/icons.py.
TOP_COUNT = 6
DEFAULT_CATEGORIES: list[tuple[str, str, str, bool]] = [
    ("Grocery", "cart", "#5E9B57", False),
    ("Fuel", "fuel", "#8E4A7B", False),
    ("Food", "food", "#D9663F", False),
    ("Snacks", "cookie", "#C98A2E", False),
    ("Medicine", "pill", "#3A9E86", False),
    ("P2P", "users", "#4C6FBF", False),
    ("Hospital", "hospital", "#C0504D", False),
    ("Transport", "transport", "#3E7CA6", False),
    ("Bills & Utilities", "bolt", "#C9A25B", False),
    ("Rent", "house", "#6A4C93", False),
    ("Shopping", "bag", "#B7503F", False),
    ("Education", "school", "#1D3557", False),
    ("Entertainment", "film", "#C96A92", False),
    ("Travel", "plane", "#118AB2", False),
    ("Business", "brief", "#264653", True),
    ("EMI / Loan", "bank", "#7F5539", False),
    ("Savings & Investment", "piggy", "#2A9D8F", False),
    ("Gifts & Donations", "gift", "#E76F51", False),
    ("Other", "dots", "#6B7280", False),
]

# Names used before 0.0.4 -> today's names (looking up an old name still finds the category).
RENAMED = {"Groceries": "Grocery", "Food & Dining": "Food", "Health": "Hospital"}

# Pictures people can choose for a category (icon names), and colours.
ICON_CHOICES = ["cart", "fuel", "food", "cookie", "pill", "users", "hospital", "transport", "car", "train",
                "bolt", "house", "bag", "shirt", "school", "book", "film", "music", "game", "plane", "brief",
                "bank", "piggy", "gift", "coffee", "phone", "wifi", "baby", "dog", "dumbbell", "scissors",
                "wrench", "heart", "tag", "dots"]
COLOUR_CHOICES = ["#5E9B57", "#D9663F", "#C98A2E", "#3A9E86", "#4C6FBF", "#8E4A7B", "#C0504D", "#3E7CA6",
                  "#6A4C93", "#264653"]

UNCATEGORIZED = "Uncategorized"

# ISO 18245 merchant category codes -> default category name.
_MCC_RANGES: list[tuple[int, int, str]] = [
    (4111, 4131, "Transport"),       # commuter, bus, taxi
    (4121, 4121, "Transport"),
    (4011, 4011, "Travel"),
    (4411, 4411, "Travel"),
    (4511, 4582, "Travel"),          # airlines, airports
    (4722, 4722, "Travel"),          # travel agencies
    (7011, 7012, "Travel"),          # hotels
    (3000, 3350, "Travel"),          # airlines
    (3351, 3500, "Travel"),          # car rental
    (3501, 3999, "Travel"),          # lodging
    (4812, 4816, "Bills & Utilities"),
    (4899, 4900, "Bills & Utilities"),
    (5411, 5411, "Grocery"),
    (5422, 5422, "Grocery"),
    (5441, 5451, "Grocery"),
    (5462, 5462, "Food"),
    (5499, 5499, "Grocery"),
    (5811, 5814, "Food"),
    (5541, 5542, "Fuel"),
    (5983, 5983, "Fuel"),
    (5912, 5912, "Hospital"),
    (8011, 8099, "Hospital"),
    (5122, 5122, "Hospital"),
    (8211, 8299, "Education"),
    (5942, 5943, "Education"),
    (7832, 7841, "Entertainment"),
    (7911, 7999, "Entertainment"),
    (5815, 5818, "Entertainment"),
    (6513, 6513, "Rent"),
    (6011, 6012, "EMI / Loan"),
    (6211, 6211, "Savings & Investment"),
    (6300, 6399, "Savings & Investment"),
    (8398, 8398, "Gifts & Donations"),
    (8661, 8661, "Gifts & Donations"),
    (5992, 5992, "Gifts & Donations"),
    (5200, 5399, "Shopping"),
    (5600, 5699, "Shopping"),
    (5700, 5799, "Shopping"),
    (5900, 5999, "Shopping"),
    (5000, 5199, "Business"),
]


def category_for_mcc(mcc: str | None) -> str | None:
    """Map a 4-digit merchant category code to a default category name."""
    if not mcc or not mcc.isdigit() or len(mcc) != 4:
        return None
    code = int(mcc)
    if code == 0:
        return None
    for lo, hi, name in _MCC_RANGES:
        if lo <= code <= hi:
            return name
    return None
