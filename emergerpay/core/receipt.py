"""Read a UPI payment receipt (screenshot text or shared text).

Users pay in any UPI app (Google Pay, PhonePe, Paytm, BHIM, bank apps),
tap Share on the success screen and pick EMerger. The screenshot is
read on the phone (OCR) and this module pulls out what we need. Every
field is a best guess: the confirm popup shows them editable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from .upi import VPA_RE, parse_amount

_VPA_ANY = re.compile(r"[A-Za-z0-9][A-Za-z0-9.\-_]{1,255}@[A-Za-z][A-Za-z0-9.\-]{1,63}")
# "rs"/"inr" only as whole words ("Transfers 2" is not Rs 2).
_AMOUNT = re.compile(r"(?:₹|\brs\.?|\binr\b|=)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.I)
# A line that is just an amount, allowing OCR misreads of the big "₹" (F, Z, %, *, =, €, &, ?, R, t)
# and a trailing tick/arrow.
_AMOUNT_LINE = re.compile(
    r"^\s*(?:₹|rs\.?|inr|[fFzZ%*=€&?Rt<¥£])?\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)\s*(?:/-|[>✓✔.]|only)?\s*$", re.I)

# Big, thin amount digits are often read as letters: "₹1" -> "₹I", "₹l", "₹|"; "₹100" -> "₹1OO".
# Only fixed when the line looks like a rupee amount (a ₹-like sign and nothing else).
_RUPEE_LIKE = r"(?:₹|rs\.?|inr|[fFzZ%*=€&?Rt<¥£])"
_LETTER_AMOUNT = re.compile(rf"^\s*({_RUPEE_LIKE})\s*([0-9IlO|oSB!,]{{1,10}}(?:\.[0-9IlOo|]{{1,2}})?)\s*$", re.I)
_OCR_DIGITS = str.maketrans({"I": "1", "l": "1", "|": "1", "!": "1", "O": "0", "o": "0", "S": "5", "B": "8"})
# Masked details on receipts: "••••23-1@okaxis", "+91 ••••• •5923", "XXXX4321".
_MASK_CHARS = "•·*xX«»‧∙●"


def _fix_ocr_amount(line: str) -> str:
    """'₹I' -> '₹1', 'Rs 1OO' -> 'Rs 100' (only for lines that are just a rupee amount)."""
    m = _LETTER_AMOUNT.match(line)
    if not m:
        return line
    body = m.group(2)
    if body[0] in "IlO|oSB!" and not any(ch.isdigit() for ch in body) and len(body) > 3:
        return line                     # a word, not an amount
    return f"{m.group(1)}{body.translate(_OCR_DIGITS)}"


def _masked_line(line: str) -> bool:
    return sum(ch in _MASK_CHARS for ch in line) >= 2 or bool(re.search(r"[xX]{3,}\d", line))
_TIME = re.compile(r"\b\d{1,2}:\d{2}\b")
_KEYWORD_AMOUNT = re.compile(
    r"\b(?:amount|amt|total|paid|sent|debited|transferred)\b(?:\s+(?:paid|sent|of|is|debited))?\s*[:\-]?\s*"
    r"(?:₹|rs\.?|inr)?\s*(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)(?![\d:/])", re.I)
# The phone's clock at the top of a full-screen screenshot ("9:44", "9:44 5G"), not a receipt time.
_STATUS_CLOCK = re.compile(r"^\s*\d{1,2}:\d{2}(?!\s*[ap]\.?m)\b", re.I)
_REF_LABELS = re.compile(
    r"(?:upi\s*(?:transaction|txn|ref(?:erence)?)\s*(?:id|no\.?|number)?|utr(?:\s*no\.?)?|"
    r"upi\s*ref\s*no\.?|reference\s*(?:id|no\.?)|rrn)\s*[:\-]?\s*([0-9]{10,16})", re.I)
_TWELVE = re.compile(r"(?<!\d)(\d{12})(?!\d)")
_PAYEE_SAME_LINE = re.compile(
    r"^\s*(?:paid\s+(?:successfully\s+)?to|sent\s+to|payment\s+to|money\s+sent\s+to|to|paying)\s*[:\-]?\s+(.+)$",
    re.I)
_PAYEE_LABEL_ONLY = re.compile(
    r"^\s*(?:paid\s+(?:successfully\s+)?to|sent\s+to|payment\s+to|banking\s+name|to|paid\s+to)\s*[:\-]?\s*$", re.I)
_FROM = re.compile(r"^\s*(?:from|debited\s+from|paid\s+from|your\s+account)\b", re.I)
_FAILED = re.compile(r"\b(failed|declined|unsuccessful|reversed|refunded)\b", re.I)
_PENDING = re.compile(r"\b(pending|processing|in\s+progress)\b", re.I)
_SUCCESS = re.compile(r"\b(completed|successful|successfully|success|paid|sent|debited)\b", re.I)
_NOISE_NAME = re.compile(
    r"\b(upi|transaction|txn|bank|ref|utr|id\b|share|done|completed|successful|google pay|phonepe|paytm|"
    r"bhim|debited|from|powered|split|view|details|history|help|support|₹|rs\.?)\b", re.I)

_MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec"
_DATE_PATTERNS = [
    # 08:41 pm on 16 Dec 2026
    (re.compile(rf"(\d{{1,2}}):(\d{{2}})\s*([ap]\.?m\.?)?\s*(?:on|,)?\s*(\d{{1,2}})\s+({_MONTHS})[a-z]*,?\s+(\d{{4}})",
                re.I), "tdmy"),
    # 16 Dec 2026, 8:41 pm | 16 December 2026 at 08:41 PM | 16 Dec 2026 08:41
    (re.compile(rf"(\d{{1,2}})\s+({_MONTHS})[a-z]*,?\s+(\d{{4}})(?:,?\s*(?:at)?\s*(\d{{1,2}}):(\d{{2}})\s*([ap]\.?m\.?)?)?",
                re.I), "dmy"),
    # Dec 16, 2026, 8:41 PM
    (re.compile(rf"({_MONTHS})[a-z]*\s+(\d{{1,2}}),?\s+(\d{{4}})(?:,?\s*(?:at)?\s*(\d{{1,2}}):(\d{{2}})\s*([ap]\.?m\.?)?)?",
                re.I), "mdy"),
    # 16/12/2026 08:41 or 16-12-2026
    (re.compile(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})(?:,?\s*(\d{1,2}):(\d{2})\s*([ap]\.?m\.?)?)?", re.I), "nnum"),
]
_MONTH_NUM = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct",
                                          "nov", "dec"], start=1)}


@dataclass
class ReceiptData:
    amount: Decimal | None = None
    payee_name: str = ""
    payee_vpa: str = ""
    upi_ref: str = ""
    when: datetime | None = None
    status: str = "unknown"          # "success", "failed", "pending" or "unknown"
    app: str = ""                    # "Google Pay", "PhonePe", ...
    raw_text: str = ""
    amount_from: str = ""            # "size" (tallest number) or "text" (text rules)
    candidates: list[Decimal] = field(default_factory=list)   # other amounts seen, best first
    notes: list[str] = field(default_factory=list)

    @property
    def usable(self) -> bool:
        return self.amount is not None


def _clean_lines(text: str) -> list[str]:
    lines = []
    for ln in (text or "").replace("\r", "\n").split("\n"):
        ln = " ".join(ln.split())
        if ln:
            lines.append(_fix_ocr_amount(ln))
    return lines


def _to_amount(s: str) -> Decimal | None:
    try:
        return parse_amount(s.replace(",", ""))
    except ValueError:
        return None


def _hour(h: str, ampm: str | None) -> int:
    hour = int(h)
    if ampm:
        pm = ampm.lower().startswith("p")
        hour = hour % 12 + (12 if pm else 0)
    return hour


def parse_when(text: str) -> datetime | None:
    for rx, kind in _DATE_PATTERNS:
        m = rx.search(text)
        if not m:
            continue
        g = m.groups()
        try:
            if kind == "dmy":
                d, mon, y, hh, mm, ap = g
                month = _MONTH_NUM[mon[:3].lower()]
            elif kind == "tdmy":
                hh, mm, ap, d, mon, y = g
                month = _MONTH_NUM[mon[:3].lower()]
            elif kind == "mdy":
                mon, d, y, hh, mm, ap = g
                month = _MONTH_NUM[mon[:3].lower()]
            else:
                d, month, y, hh, mm, ap = g
                month = int(month)
            return datetime(int(y), month, int(d), _hour(hh, ap) if hh else 0, int(mm) if mm else 0)
        except (ValueError, KeyError):
            continue
    return None


def _amount_from_layout(layout: str) -> Decimal | None:
    """The tallest amount-like line: on every UPI receipt the amount is the biggest text."""
    best: tuple[int, Decimal] | None = None
    heights = []
    for row in (layout or "").splitlines():
        h_s, _, line = row.partition("\t")
        try:
            h = int(h_s)
        except ValueError:
            continue
        heights.append(h)
        line = _fix_ocr_amount(line.strip())
        if not line or _TIME.search(line) or _TWELVE.search(line) or _masked_line(line):
            continue
        m = _AMOUNT_LINE.match(line)
        if not m or len(m.group(1).replace(",", "").split(".")[0]) > 7:
            continue
        amt = _to_amount(m.group(1))
        if amt is not None and (best is None or h > best[0]):
            best = (h, amt)
    if best is None or not heights:
        return None
    # Only trust it if it really stands out (bigger than ordinary text).
    typical = sorted(heights)[len(heights) // 2]
    return best[1] if best[0] >= typical * 1.4 else None


def _find_amount(lines: list[str]) -> Decimal | None:
    # 1. An amount written with a currency sign.
    for ln in lines:
        if _FROM.search(ln) or re.search(r"balance", ln, re.I):
            continue
        m = _AMOUNT.search(ln)
        if m:
            amt = _to_amount(m.group(1))
            if amt is not None:
                return amt
    # 2. A number right after a word like "Amount", "Paid", "Total" ("Amount paid 75").
    for ln in lines:
        if _FROM.search(ln) or re.search(r"balance", ln, re.I):
            continue
        m = _KEYWORD_AMOUNT.search(ln)
        if m and len(m.group(1).replace(",", "").split(".")[0]) <= 7:
            amt = _to_amount(m.group(1))
            if amt is not None:
                return amt
    # 3. A line that is just an amount with a misread "₹" in front (F1, Z 250, %40...).
    for ln in lines:
        m = _AMOUNT_LINE.match(ln)
        if m and re.match(r"^\s*[^\d\s]", ln) and not _TWELVE.search(ln) \
                and len(m.group(1).replace(",", "").split(".")[0]) <= 7:
            amt = _to_amount(m.group(1))
            if amt is not None:
                return amt
    # 4. A line holding only a number (OCR dropped the ₹ sign). Skip the phone's
    #    status bar (battery %, signal) at the top of a full-screen screenshot.
    status_bar = {i for i, ln in enumerate(lines[:3]) if _STATUS_CLOCK.match(ln)}
    for i, ln in enumerate(lines):
        m = _AMOUNT_LINE.match(ln)
        if m and status_bar and i <= max(status_bar) + 2 and len(m.group(1)) <= 3:
            continue   # battery % / signal next to the status-bar clock
        if m and not _TWELVE.search(ln) and len(m.group(1).replace(",", "").split(".")[0]) <= 7:
            amt = _to_amount(m.group(1))
            if amt is not None:
                return amt
    return None


def _looks_like_name(s: str) -> bool:
    s = s.strip()
    if not s or len(s) > 60 or _VPA_ANY.search(s) or _NOISE_NAME.search(s):
        return False
    if _AMOUNT.search(s) or re.fullmatch(r"[\d\s,.:+\-/]+", s):
        return False
    return sum(ch.isalpha() for ch in s) >= 2


def _vpa_in(text: str) -> str:
    """A real UPI ID in the text; masked ones ("••••23-1@okaxis") don't count."""
    for m in _VPA_ANY.finditer(text):
        before = text[max(0, m.start() - 1):m.start()]
        if before and (before in _MASK_CHARS or before in "+-."):
            continue
        if _masked_line(text[max(0, m.start() - 6):m.start()]):
            continue
        return m.group(0)
    return ""


def _find_payee(lines: list[str]) -> tuple[str, str]:
    name, vpa = "", ""
    from_zone = set()
    for i, ln in enumerate(lines):
        if _FROM.search(ln):
            from_zone.update({i, i + 1, i + 2})

    for i, ln in enumerate(lines):
        if i in from_zone:
            continue
        m = _PAYEE_SAME_LINE.match(ln)
        cand = None
        if m:
            cand = m.group(1)
        elif _PAYEE_LABEL_ONLY.match(ln) and i + 1 < len(lines):
            cand = lines[i + 1]
            nxt = lines[i + 2] if i + 2 < len(lines) else ""
            v = _vpa_in(nxt)
            if v and not vpa:
                vpa = v
        if cand:
            v = _vpa_in(cand)
            if v and not vpa:
                vpa = v
            cand = re.sub(r"\(.*?\)", "", _VPA_ANY.sub("", cand)).strip(" :-·,")
            cand = _AMOUNT.sub("", cand).strip(" :-·,")
            if _looks_like_name(cand) and not name:
                name = cand
        if name and vpa:
            break

    if not vpa:
        for i, ln in enumerate(lines):
            if i in from_zone:
                continue
            v = _vpa_in(ln)
            if v and VPA_RE.match(v):
                vpa = v
                if not name and i > 0 and _looks_like_name(lines[i - 1]):
                    name = lines[i - 1]
                break
    return name.title() if name.isupper() or name.islower() else name, vpa


def _find_ref(text: str) -> str:
    m = _REF_LABELS.search(text)
    if m:
        return m.group(1)
    m = _TWELVE.search(text)
    return m.group(1) if m else ""


def _find_status(text: str) -> str:
    if _FAILED.search(text):
        return "failed"
    if _PENDING.search(text):
        return "pending"
    if _SUCCESS.search(text):
        return "success"
    return "unknown"


def _find_app(text: str) -> str:
    low = text.lower()
    for name in ("Google Pay", "PhonePe", "Paytm", "BHIM", "Amazon Pay", "CRED", "WhatsApp", "Navi",
                 "MobiKwik", "Super.money"):
        if name.lower() in low:
            return name
    if "g pay" in low or "gpay" in low:
        return "Google Pay"
    return ""


_NUM_TOKEN = re.compile(
    r"(?<![\w.:/\-])(₹|rs\.?\s?|inr\s?|[FfZz%*=€&?])?\s?(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)"
    r"(?![\d:/\-]|\.\d)", re.I)
_DATE_WORDS = re.compile(rf"\b(?:{_MONTHS})[a-z]*\b|\d{{1,2}}[/\-.]\d{{1,2}}[/\-.]\d{{2,4}}", re.I)


_NOT_AMOUNT_LINE = re.compile(r"\bbank\b|a/c|\baccount\b|\+91|\bmobile\b|\bphone\b|\bid\b|transaction|"
                              r"\butr\b|\bref\b|@", re.I)


def amount_candidates(text: str, layout: str = "") -> list[Decimal]:
    """Every number on the receipt that could be the amount, most likely first.

    Leaves out UPI references, phone/account numbers, times, dates and years.
    Ordered by text size when the layout is known (the amount is the biggest
    text), otherwise numbers written with a ₹-like sign come first.
    """
    heights: dict[str, int] = {}
    for row in (layout or "").splitlines():
        h_s, _, line = row.partition("\t")
        if h_s.isdigit():
            key = " ".join(line.split())
            heights[key] = max(heights.get(key, 0), int(h_s))
    found: dict[Decimal, tuple] = {}
    lines = _clean_lines(text)
    for idx, ln in enumerate(lines):
        if _STATUS_CLOCK.match(ln) and idx < 3:
            continue
        if _masked_line(ln) or _NOT_AMOUNT_LINE.search(ln):
            continue                           # masked numbers, bank/account/phone/ID lines
        dated = bool(_DATE_WORDS.search(ln))
        for m in _NUM_TOKEN.finditer(ln):
            prefix, num = m.group(1), m.group(2)
            digits = num.replace(",", "").split(".")[0]
            if len(digits) > 7 or (len(digits) == 4 and 2000 <= int(digits) <= 2099 and not prefix):
                continue                       # references / phone numbers / years
            if dated and not prefix:
                continue                       # day numbers in a date line
            if not prefix and idx < 4 and len(digits) <= 3 and any(
                    _STATUS_CLOCK.match(x) for x in lines[:3]):
                continue                       # battery % near the status-bar clock
            amt = _to_amount(num)
            if amt is None:
                continue
            rank = (-heights.get(ln, 0), 0 if prefix else 1, idx)
            if amt not in found or rank < found[amt]:
                found[amt] = rank
    return [a for a, _ in sorted(found.items(), key=lambda kv: kv[1])][:8]


def parse_receipt(text: str, layout: str = "") -> ReceiptData:
    """Best-effort extraction from receipt text (OCR output or shared text).

    layout (from the phone's text reader) has "height<TAB>line" rows; when
    present the amount is taken from the tallest number on the screenshot.
    """
    text = (text or "")[:20_000]          # untrusted input from other apps: bounded work
    layout = (layout or "")[:40_000]
    lines = _clean_lines(text)
    joined = "\n".join(lines)
    name, vpa = _find_payee(lines)
    amount, source = _amount_from_layout(layout), "size"
    if amount is None:
        amount, source = _find_amount(lines), "text"
    data = ReceiptData(
        amount=amount, amount_from=source if amount is not None else "",
        payee_name=name, payee_vpa=vpa, upi_ref=_find_ref(joined),
        when=parse_when(joined), status=_find_status(joined), app=_find_app(joined), raw_text=text or "",
    )
    data.candidates = [a for a in amount_candidates(text, layout) if a != data.amount]
    if not lines:
        data.notes.append("No text could be read from this image. Is it a payment receipt?")
    if data.status == "failed":
        data.notes.append("This receipt looks like a failed payment.")
    elif data.status == "pending":
        data.notes.append("This receipt looks like a pending payment.")
    return data
