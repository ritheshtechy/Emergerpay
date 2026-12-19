"""Default categories and merchant-category-code mapping (PRD section 8, FR-17)."""

from __future__ import annotations

# (name, icon glyph, color, business)
DEFAULT_CATEGORIES: list[tuple[str, str, str, bool]] = [
    ("Food & Dining", "🍽", "#e4572e", False),
    ("Groceries", "🛒", "#4c9f38", False),
    ("Transport", "🛺", "#2e86ab", False),
    ("Fuel", "⛽", "#a23b72", False),
    ("Bills & Utilities", "💡", "#f18f01", False),
    ("Rent", "🏠", "#6a4c93", False),
    ("Shopping", "🛍", "#c73e1d", False),
    ("Health", "💊", "#3bb273", False),
    ("Education", "🎓", "#1d3557", False),
    ("Entertainment", "🎬", "#e15a97", False),
    ("Travel", "✈", "#118ab2", False),
    ("Business", "💼", "#264653", True),
    ("EMI / Loan", "🏦", "#7f5539", False),
    ("Savings & Investment", "📈", "#2a9d8f", False),
    ("Gifts & Donations", "🎁", "#e76f51", False),
    ("Other", "•", "#6c757d", False),
]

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
    (5411, 5411, "Groceries"),
    (5422, 5422, "Groceries"),
    (5441, 5451, "Groceries"),
    (5462, 5462, "Food & Dining"),
    (5499, 5499, "Groceries"),
    (5811, 5814, "Food & Dining"),
    (5541, 5542, "Fuel"),
    (5983, 5983, "Fuel"),
    (5912, 5912, "Health"),
    (8011, 8099, "Health"),
    (5122, 5122, "Health"),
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
