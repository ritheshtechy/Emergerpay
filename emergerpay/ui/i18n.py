"""English and Tamil strings (PRD NFR: English and Tamil at launch)."""

from __future__ import annotations

LANGUAGES = {"en": "English", "ta": "தமிழ்"}
# Languages users can pick now. Tamil isn't fully translated yet: it shows as "Coming soon".
# To turn it on later, add "ta" here.
AVAILABLE = {"en"}

_TA = {
    "Scan & Pay": "ஸ்கேன் செய்து செலுத்து",
    "This month": "இந்த மாதம்",
    "Recent payments": "சமீபத்திய கட்டணங்கள்",
    "Uncategorized": "வகைப்படுத்தப்படாதவை",
    "Home": "முகப்பு",
    "History": "வரலாறு",
    "Insights": "பகுப்பாய்வு",
    "Settings": "அமைப்புகள்",
    "Payees": "பெறுநர்கள்",
    "Enter amount": "தொகையை உள்ளிடவும்",
    "Note (optional)": "குறிப்பு (விருப்பம்)",
    "Continue": "தொடரவும்",
    "Confirm payment": "கட்டணத்தை உறுதிப்படுத்தவும்",
    "Pay with UPI app": "UPI செயலி மூலம் செலுத்து",
    "Did your payment go through?": "உங்கள் கட்டணம் வெற்றிகரமாக நடந்ததா?",
    "Yes, paid": "ஆம், செலுத்தப்பட்டது",
    "No, failed": "இல்லை, தோல்வி",
    "Not sure": "உறுதியாக தெரியவில்லை",
    "What was this for?": "இது எதற்காக?",
    "Save": "சேமி",
    "Skip": "தவிர்",
    "More": "மேலும்",
    "Retry": "மீண்டும் முயற்சி",
    "Done": "முடிந்தது",
    "Paid": "செலுத்தப்பட்டது",
    "Failed": "தோல்வி",
    "Pending": "நிலுவையில்",
    "Search": "தேடு",
    "Language": "மொழி",
    "Categories": "வகைகள்",
    "Export": "ஏற்றுமதி",
    "Budgets": "வரவு செலவு திட்டங்கள்",
    "Total spent": "மொத்த செலவு",
    "All time": "இதுவரை மொத்தம்",
    "Top payees": "முக்கிய பெறுநர்கள்",
}

_lang = "en"


def set_language(code: str) -> None:
    global _lang
    _lang = code if code in AVAILABLE else "en"


def get_language() -> str:
    return _lang


def _(text: str) -> str:
    if _lang == "ta":
        return _TA.get(text, text)
    return text
