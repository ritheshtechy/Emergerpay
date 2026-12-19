"""UPI QR parsing, validation and intent-URI building (PRD FR-5, FR-6, FR-8, FR-9).

A UPI QR carries a URI such as::

    upi://pay?pa=shop@okaxis&pn=Tea%20Stall&am=20.00&cu=INR&mc=5814&tr=ABC

We never perform a payment here: we only read the QR and build the deep link
that the user's own UPI app executes.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import time
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from urllib.parse import parse_qsl, quote, unquote, urlsplit

VPA_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-_]{1,255}@[A-Za-z][A-Za-z0-9.\-]{1,63}$")
MCC_RE = re.compile(r"^\d{4}$")
MAX_NOTE_LEN = 50
# Hard ceiling used only for input sanity; banks enforce the real limits.
MAX_AMOUNT = Decimal("1000000.00")
# Codes used by persons (not merchants) in UPI QRs.
PERSON_MCCS = {"0000"}


class QRParseError(ValueError):
    """Raised when a QR payload is not a usable UPI payment QR."""


@dataclass(frozen=True)
class UPIPayload:
    pa: str                      # payee VPA
    pn: str = ""                 # payee name
    am: Decimal | None = None    # fixed amount, if any
    cu: str = "INR"
    tn: str = ""                 # note
    mc: str = ""                 # merchant category code
    tr: str = ""                 # transaction reference from the QR
    url: str = ""
    mode: str = ""
    extra: dict[str, str] = field(default_factory=dict)
    raw: str = ""

    @property
    def amount_locked(self) -> bool:
        """FR-8: a QR that carries an amount locks the amount field."""
        return self.am is not None and self.am > 0

    @property
    def is_merchant(self) -> bool:
        return bool(self.mc) and self.mc not in PERSON_MCCS

    @property
    def display_name(self) -> str:
        return self.pn or self.pa

    @property
    def raw_hash(self) -> str:
        return qr_hash(self.raw or self.pa)


def qr_hash(raw: str) -> str:
    return hashlib.sha256(raw.strip().encode("utf-8")).hexdigest()


def is_valid_vpa(vpa: str) -> bool:
    return bool(vpa) and bool(VPA_RE.match(vpa.strip()))


def parse_amount(value: str | Decimal | float | int | None) -> Decimal:
    """Parse a user/QR amount into INR with exactly 2 decimals.

    Raises ValueError for empty, non-numeric, negative, zero, >2 decimals,
    or amounts above MAX_AMOUNT.
    """
    if value is None:
        raise ValueError("Amount is required")
    text = str(value).strip().replace(",", "")
    if not text:
        raise ValueError("Amount is required")
    try:
        amt = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError("Amount must be a number") from exc
    if not amt.is_finite():
        raise ValueError("Amount must be a number")
    if amt.as_tuple().exponent < -2:  # type: ignore[operator]
        raise ValueError("Amount can have at most 2 decimals")
    if amt <= 0:
        raise ValueError("Amount must be greater than zero")
    if amt > MAX_AMOUNT:
        raise ValueError("Amount is too large")
    return amt.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def format_inr(amount: Decimal | float | int | None) -> str:
    """Format using Indian digit grouping: 1,23,456.78."""
    if amount is None:
        return "₹0.00"
    amt = Decimal(str(amount)).quantize(Decimal("0.01"))
    sign = "-" if amt < 0 else ""
    whole, frac = f"{abs(amt):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return f"{sign}₹{whole}.{frac}"


def clean_note(note: str | None) -> str:
    """FR-9: notes are up to 50 characters and single-line."""
    if not note:
        return ""
    note = " ".join(note.split())
    return note[:MAX_NOTE_LEN]


def parse_upi_qr(data: str) -> UPIPayload:
    """Parse a scanned QR string into a UPIPayload (FR-5, FR-6).

    Rejects non-UPI and malformed QRs with a user-readable message.
    """
    if data is None:
        raise QRParseError("Empty QR code")
    raw = data.strip()
    if not raw:
        raise QRParseError("Empty QR code")
    parts = urlsplit(raw)
    if parts.scheme.lower() != "upi":
        raise QRParseError("This is not a UPI payment QR code")
    action = (parts.netloc or parts.path.strip("/")).lower()
    if action not in ("pay", "mandate"):
        raise QRParseError("Unsupported UPI QR (expected a payment QR)")
    if action == "mandate":
        raise QRParseError("UPI AutoPay / mandate QRs are not supported")

    params: dict[str, str] = {}
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        params.setdefault(key.lower(), value.strip())

    pa = params.pop("pa", "")
    if not pa:
        raise QRParseError("QR is missing the payee UPI ID")
    if not is_valid_vpa(pa):
        raise QRParseError(f"Invalid UPI ID in QR: {pa}")

    cu = (params.pop("cu", "") or "INR").upper()
    if cu != "INR":
        raise QRParseError(f"Unsupported currency {cu}; only INR is supported")

    am_raw = params.pop("am", "")
    am: Decimal | None = None
    if am_raw:
        try:
            am = parse_amount(am_raw)
        except ValueError as exc:
            raise QRParseError(f"QR has an invalid amount: {am_raw}") from exc

    mc = params.pop("mc", "")
    if mc and not MCC_RE.match(mc):
        mc = ""

    return UPIPayload(
        pa=pa,
        pn=params.pop("pn", "")[:99],
        am=am,
        cu=cu,
        tn=clean_note(params.pop("tn", "")),
        mc=mc,
        tr=params.pop("tr", ""),
        url=params.pop("url", ""),
        mode=params.pop("mode", ""),
        extra=params,
        raw=raw,
    )


def new_tr_ref(prefix: str = "EMP") -> str:
    """Unique transaction reference (FR-11), max 35 chars, alnum only."""
    stamp = time.strftime("%y%m%d%H%M%S")
    return f"{prefix}{stamp}{secrets.token_hex(5).upper()}"


def build_pay_uri(
    pa: str,
    pn: str,
    amount: Decimal,
    tr: str,
    note: str = "",
    mc: str = "",
    scheme: str = "upi",
    url: str = "",
) -> str:
    """Build the intent / deep-link URI that the UPI app will execute."""
    if not is_valid_vpa(pa):
        raise ValueError("Invalid UPI ID")
    amount = parse_amount(amount)
    params = [
        ("pa", pa),
        ("pn", pn or pa),
        ("am", f"{amount:.2f}"),
        ("cu", "INR"),
        ("tr", tr),
    ]
    if note:
        params.append(("tn", clean_note(note)))
    if mc:
        params.append(("mc", mc))
    if url:
        params.append(("url", url))
    query = "&".join(f"{k}={quote(v, safe='@.-_')}" for k, v in params)
    if scheme == "upi":
        return f"upi://pay?{query}"
    # App-specific schemes used on iOS (PRD section 5).
    return f"{scheme}://upi/pay?{query}" if scheme in ("gpay", "tez") else f"{scheme}://pay?{query}"


def _raw_segments(raw: str) -> list[tuple[str, str]]:
    """Query params of a upi:// URI exactly as written (still URL-encoded).

    Values are kept verbatim: re-encoding would corrupt signatures (a ``+``
    in base64 would turn into a space).
    """
    if not raw or not raw.strip().lower().startswith("upi:"):
        return []
    out = []
    for seg in urlsplit(raw.strip()).query.split("&"):
        if seg:
            k, _, v = seg.partition("=")
            out.append((k, v))
    return out


def _enc(v: str) -> str:
    return quote(v, safe="@.-_")


# UPI IDs of small "QR-only" merchants. NPCI rules let these be paid only by
# scanning their QR inside a UPI app; a payment link from another app is
# refused ("payment through a link is not allowed for this merchant").
QR_ONLY_PATTERNS = [
    re.compile(r"^q\d{6,}@ybl$", re.I),               # PhonePe small merchants (Q338515422@ybl)
    re.compile(r"^paytmqr[\w.\-]*@paytm$", re.I),      # Paytm QR merchants
    re.compile(r"^bharatpe[\w.\-]*@[\w.]+$", re.I),     # BharatPe merchants
]


def is_qr_only_merchant(vpa: str) -> bool:
    """True for UPI IDs that, by their format, belong to QR-only small merchants."""
    return any(p.match((vpa or "").strip()) for p in QR_ONLY_PATTERNS)


def build_intent_uri(payload: UPIPayload, amount: Decimal | str) -> tuple[str, str]:
    """Build the deep link handed to the UPI app; returns ``(uri, tr_sent)``.

    A scanned QR is sent exactly as scanned, byte for byte. The only change
    is adding ``am`` when the QR has no amount. UPI apps (Google Pay's "limit
    exceeded", PhonePe's "declined for security reasons") reject payment
    links that a third-party app has altered, so no reference, note or
    currency is added, and signatures and merchant fields stay intact.

    Without a scanned QR (a saved payee) the link has only the payee,
    the merchant code if any, the amount and the currency.
    """
    amt = f"{parse_amount(amount):.2f}"
    segs = _raw_segments(payload.raw)
    if segs:
        low = {k.lower(): v for k, v in segs}
        if not low.get("am"):
            segs = [(k, v) for k, v in segs if k.lower() != "am"] + [("am", amt)]
    else:
        segs = [("pa", _enc(payload.pa)), ("pn", _enc(payload.pn or payload.pa))]
        if payload.is_merchant:
            segs.append(("mc", _enc(payload.mc)))
        segs += [("am", amt), ("cu", "INR")]
    tr_sent = unquote(next((v for k, v in segs if k.lower() == "tr"), ""))
    return "upi://pay?" + "&".join(f"{k}={v}" for k, v in segs), tr_sent


def parse_upi_response(response: str | None) -> dict[str, str]:
    """Parse the response string UPI apps return to the calling activity.

    Format (NPCI spec, loosely followed by apps)::

        txnId=...&responseCode=00&Status=SUCCESS&txnRef=...
    """
    if not response:
        return {}
    out: dict[str, str] = {}
    for chunk in response.replace("?", "&").split("&"):
        if "=" in chunk:
            k, v = chunk.split("=", 1)
            out[k.strip().lower()] = v.strip()
    return out
