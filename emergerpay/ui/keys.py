"""Keypad input rules (no Kivy imports, so they can be unit-tested)."""


def keypad_append(value: str, key: str, *, decimals: bool = True, max_len: int = 9) -> str:
    """Apply one key press ("0"-"9", ".", "<" for delete) to the typed value.

    Amounts (decimals=True) allow one "." and two decimal places and drop a
    leading zero ("07" -> "7"). PINs (decimals=False) keep every digit, so a
    PIN that starts with 0 can be typed.
    """
    if key == "<":
        return value[:-1]
    if key == "":
        return value
    if key == ".":
        if not decimals or "." in value:
            return value
        return (value or "0") + "."
    if "." in value and len(value.split(".")[1]) >= 2:
        return value
    if len(value.replace(".", "")) >= max_len:
        return value
    return key if (decimals and value == "0") else value + key
