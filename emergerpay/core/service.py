"""PaymentService: the scan -> pay -> categorize flow (PRD section 4).

The UI layer calls only this class; it knows nothing about Kivy or Android.
"""

from __future__ import annotations

import enum
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from .categories import category_for_mcc
from .models import Category, Expense, Payee, Payment, PaymentStatus
from .profile import count as usage_count
from .status import NextStep, Resolution, UserAnswer, resolve_upi_result, resolve_user_answer
from .storage import Storage
from .upi import (
    UPIPayload, build_intent_uri, clean_note, is_qr_only_merchant, is_valid_vpa, format_inr, new_tr_ref, parse_amount, parse_upi_qr,
)

DUPLICATE_WINDOW = timedelta(minutes=2)
HIGH_AMOUNT_PERSON = Decimal("10000")
HIGH_AMOUNT_MERCHANT = Decimal("50000")
TOP_CHIPS = 4


class WarningKind(str, enum.Enum):
    DUPLICATE = "duplicate"
    HIGH_AMOUNT = "high_amount"
    FLAGGED_PAYEE = "flagged_payee"
    PERSON_QR = "person_qr"


@dataclass(frozen=True)
class Warning_:
    kind: WarningKind
    message: str
    blocking: bool = False


@dataclass
class ScanResult:
    payload: UPIPayload
    payee: Payee | None
    warnings: list[Warning_] = field(default_factory=list)
    duplicate_of: Payment | None = None


@dataclass
class PaymentIntent:
    payment: Payment
    uri: str


@dataclass
class CategorySuggestion:
    suggested: Category | None
    chips: list[Category]         # top N shown first
    more: list[Category]          # behind "More"
    reason: str = ""


MAX_IMAGE_PIXELS = 40_000_000   # a phone screenshot is ~3 million pixels


def save_receipt_image(src: str, receipts_dir, name: str) -> str:
    """Keep a compressed copy of the receipt screenshot; returns its path ("" on failure)."""
    from pathlib import Path

    try:
        from PIL import Image, ImageOps

        Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS   # refuse decompression bombs
        out_dir = Path(receipts_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        out = out_dir / f"{name}.jpg"
        with Image.open(src) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((1080, 2400))
            im.save(out, "JPEG", quality=85, optimize=True)
        return str(out)
    except Exception:
        return ""


class DuplicateReceipt(ValueError):
    """This receipt (same UPI reference) was already added."""

    def __init__(self, payment: Payment):
        super().__init__("This payment is already in your expenses.")
        self.payment = payment


RECEIPT_MATCH_WINDOW = timedelta(days=3)


class PaymentService:
    def __init__(self, storage: Storage, flagged_vpas: set[str] | None = None,
                 clock=datetime.now):
        self.db = storage
        self.flagged_vpas = {v.lower() for v in (flagged_vpas or set())}
        self.now = clock

    # ---------------------------------------------------------- 1-2: scan
    def scan(self, qr_data: str) -> ScanResult:
        """Parse a QR; raises QRParseError for non-UPI / malformed QRs."""
        payload = parse_upi_qr(qr_data)
        payee = self.db.find_payee(payload.pa)
        result = ScanResult(payload=payload, payee=payee)

        dup = self.db.recent_payment_for_qr(payload.raw_hash, self.now() - DUPLICATE_WINDOW)
        if dup:
            result.duplicate_of = dup
            result.warnings.append(Warning_(
                WarningKind.DUPLICATE,
                f"You scanned this QR {self._ago(dup.initiated_at)} and a payment of "
                f"{format_inr(dup.amount)} is {dup.status.label.lower()}. Pay again?",
            ))
        if self.is_flagged(payload.pa):
            result.warnings.append(Warning_(
                WarningKind.FLAGGED_PAYEE,
                "This UPI ID has been reported by other users as suspicious. Check before paying.",
            ))
        if not payload.is_merchant:
            result.warnings.append(Warning_(
                WarningKind.PERSON_QR,
                "This is a personal UPI ID. You'll pay inside your UPI app (Google Pay and PhonePe usually "
                "block person-to-person payments started from other apps) and we'll record it here.",
            ))
        return result

    # ------------------------------------------- automatic hand-off or not
    def direct_payment_reason(self, payload: UPIPayload) -> str | None:
        """Why this payee should be paid inside the UPI app instead of by hand-off.

        ``"person"``: Google Pay / PhonePe usually decline P2P payments from other apps.
        ``"qr_only"``: small merchant that UPI rules allow to be paid only by QR scan.
        ``"declined_before"``: an automatic hand-off to this payee failed before.
        ``None``: try the automatic hand-off.
        """
        if not payload.is_merchant:
            return "person"
        if is_qr_only_merchant(payload.pa):
            return "qr_only"
        if payload.pa.lower() in self._declined_vpas():
            return "declined_before"
        return None

    def _declined_vpas(self) -> set[str]:
        import json

        try:
            return set(json.loads(self.db.get_setting("handoff_declined", "[]") or "[]"))
        except ValueError:
            return set()

    def _remember_declined(self, vpa: str) -> None:
        import json

        vpas = self._declined_vpas() | {vpa.lower()}
        self.db.set_setting("handoff_declined", json.dumps(sorted(vpas)))

    def is_flagged(self, vpa: str) -> bool:
        if vpa.lower() in self.flagged_vpas:
            return True
        p = self.db.find_payee(vpa)
        return bool(p and p.flagged)

    def amount_warnings(self, payload: UPIPayload, amount: Decimal) -> list[Warning_]:
        """FR-7: suspicious amount checks run before confirm."""
        out: list[Warning_] = []
        if payload.amount_locked and amount != payload.am:
            out.append(Warning_(WarningKind.HIGH_AMOUNT,
                                "This QR has a fixed amount and it cannot be changed.", blocking=True))
        limit = HIGH_AMOUNT_MERCHANT if payload.is_merchant else HIGH_AMOUNT_PERSON
        if amount >= limit:
            out.append(Warning_(WarningKind.HIGH_AMOUNT,
                                f"{format_inr(amount)} is a large amount. Double-check the payee and amount."))
        return out

    # ------------------------------------------------- 3-5: confirm + intent
    def create_pending(self, payload: UPIPayload, amount: str | Decimal, note: str = "",
                       upi_app: str = "") -> PaymentIntent:
        """FR-11: write the Pending record locally *before* launching the UPI app."""
        amt = payload.am if payload.amount_locked else parse_amount(amount)
        assert amt is not None
        blocking = [w for w in self.amount_warnings(payload, amt) if w.blocking]
        if blocking:
            raise ValueError(blocking[0].message)
        payee = self.db.upsert_payee(payload.pa, payload.pn, payload.mc)
        note = clean_note(note) or payload.tn
        tr_ref = new_tr_ref()
        uri, sent_tr = build_intent_uri(payload, amt)
        payment = self.db.create_payment(Payment(
            id=None, payee_id=payee.id, amount=amt, tr_ref=tr_ref, note=note,  # type: ignore[arg-type]
            upi_app=upi_app, raw_qr_hash=payload.raw_hash, initiated_at=self.now(),
            raw_qr=payload.raw if payload.raw.lower().startswith("upi:") else "", sent_tr=sent_tr,
        ))
        return PaymentIntent(payment=payment, uri=uri)

    def pay_payee(self, payee_id: int, amount: str | Decimal, note: str = "", upi_app: str = "") -> PaymentIntent:
        """FR-24: pay a saved payee without scanning."""
        payee = self.db.get_payee(payee_id)
        if payee is None:
            raise ValueError("Unknown payee")
        payload = UPIPayload(pa=payee.vpa, pn=payee.display_name, mc=payee.mcc,
                             raw=f"upi://pay?pa={payee.vpa}")
        return self.create_pending(payload, amount, note, upi_app)

    def retry(self, payment_id: int, upi_app: str = "") -> PaymentIntent:
        """FR-15: retry a failed payment with the same payee and amount."""
        old = self._get(payment_id)
        if old.status is not PaymentStatus.FAILED:
            raise ValueError("Only failed payments can be retried")
        return self.create_pending(self.retry_payload(old), old.amount, old.note, upi_app or old.upi_app)

    def retry_payload(self, old: Payment) -> UPIPayload:
        """The payload to pay again: the original QR when we have it, else the payee."""
        if old.raw_qr:
            try:
                return parse_upi_qr(old.raw_qr)
            except ValueError:
                pass
        payee = self.db.get_payee(old.payee_id)
        assert payee is not None
        return UPIPayload(pa=payee.vpa, pn=payee.display_name, mc=payee.mcc, am=old.amount,
                          raw=f"retry:{old.tr_ref}")

    # --------------------------------------------- receipts from any UPI app
    def record_receipt(self, amount, payee_name: str = "", payee_vpa: str = "", upi_ref: str = "",
                       when: datetime | None = None, category_id: int | None = None, note: str = "",
                       tags: list[str] | None = None, app: str = "", status: str = "success",
                       receipt_image: str | None = None, receipts_dir=None) -> Payment:
        """Add a payment made in another UPI app, from its shared receipt.

        * Same UPI reference already saved -> DuplicateReceipt.
        * A pending "pay in your UPI app" payment with the same amount and
          payee is completed instead of adding a second entry.
        * Otherwise a new paid entry is created and tagged.
        """
        amt = parse_amount(amount)
        if status == "failed":
            raise ValueError("This receipt shows a failed payment, so no money was spent.")
        payee_name = " ".join((payee_name or "").split())[:99]
        payee_vpa = (payee_vpa or "").strip()
        if not payee_name and not payee_vpa:
            raise ValueError("Enter who you paid")
        dup = self.db.find_payment_by_txn(upi_ref)
        if dup:
            raise DuplicateReceipt(dup)
        paid = status != "pending"

        match = self._match_open_payment(amt, payee_name, payee_vpa, when)
        if match is not None:
            match.upi_txn_id = upi_ref or match.upi_txn_id
            self.db.update_payment(match)
            if paid:
                self._apply(match, Resolution(PaymentStatus.PAID_VERIFIED, NextStep.CATEGORIZE, upi_ref,
                                              reason="Receipt"))
            p = self._get(match.id)  # type: ignore[arg-type]
        else:
            key = payee_vpa if is_valid_vpa(payee_vpa) else f"receipt:{payee_name.lower()}"
            existing = self.db.find_payee(key)
            payee = self.db.upsert_payee(key, payee_name or (existing.display_name if existing else payee_vpa))
            p = self.db.create_payment(Payment(
                id=None, payee_id=payee.id, amount=amt, tr_ref=new_tr_ref("RCP"),  # type: ignore[arg-type]
                note="", upi_app=app or "receipt", initiated_at=when or self.now(),
                status=PaymentStatus.PAID_VERIFIED if paid else PaymentStatus.PENDING,
            ))
            p.upi_txn_id = upi_ref
            p.resolved_at = self.now() if paid else None
            p = self.db.update_payment(p)
            usage_count(self.db, "entries", self.now())
        if category_id is not None or note or tags:
            self.categorize(p.id, category_id, note=note, tags=tags)  # type: ignore[arg-type]
        if receipt_image and receipts_dir:
            saved = save_receipt_image(receipt_image, receipts_dir, p.tr_ref)
            if saved:
                self.db.set_receipt_path(p.id, saved)  # type: ignore[arg-type]
        return self._get(p.id)  # type: ignore[arg-type]

    def record_cash(self, amount, category_id: int | None = None, reason: str = "",
                    paid_to: str = "", when: datetime | None = None) -> Payment:
        """Add money spent in cash: amount, what it was for (category + reason)."""
        amt = parse_amount(amount)
        paid_to = " ".join((paid_to or "").split())[:99]
        key = f"cash:{paid_to.lower()}" if paid_to else "cash"
        payee = self.db.upsert_payee(key, paid_to or "Cash")
        p = self.db.create_payment(Payment(
            id=None, payee_id=payee.id, amount=amt, tr_ref=new_tr_ref("CSH"),  # type: ignore[arg-type]
            note="", upi_app="Cash", initiated_at=when or self.now(), status=PaymentStatus.PAID_VERIFIED,
        ))
        p.resolved_at = self.now()
        p = self.db.update_payment(p)
        usage_count(self.db, "entries", self.now())
        reason = " ".join((reason or "").split())[:50]
        if category_id is not None or reason:
            self.categorize(p.id, category_id, note=reason)  # type: ignore[arg-type]
        return self._get(p.id)  # type: ignore[arg-type]

    # ------------------------------------------------------------ categories
    CATEGORY_COLORS = ("#0f6b5c", "#2563eb", "#9333ea", "#db2777", "#ea580c", "#ca8a04", "#16a34a", "#0891b2")

    def add_category(self, name: str, icon: str = "", color: str | None = None,
                     business: bool = False) -> Category:
        """Add a category (with a picture and colour); a removed one with the same name comes back instead."""
        name = self._category_name(name)
        old = self.db.find_category(name)
        if old is not None:
            if not old.is_hidden:
                raise ValueError(f"'{old.name}' is already a category")
            old.is_hidden = False
            old.icon, old.color, old.business = icon or old.icon, color or old.color, business
            self.db.update_category(old)
            return old
        if color is None:
            color = self.CATEGORY_COLORS[len(self.db.list_categories(include_hidden=True)) % len(self.CATEGORY_COLORS)]
        return self.db.add_category(name, icon=icon, color=color, business=business)

    def edit_category(self, category_id: int, name: str, icon: str | None = None, color: str | None = None,
                      business: bool | None = None) -> Category:
        cat = self.db.get_category(category_id)
        if cat is None:
            raise ValueError("That category no longer exists")
        cat.name = self._category_name(name)
        if icon is not None:
            cat.icon = icon
        if color is not None:
            cat.color = color
        if business is not None:
            cat.business = business
        self.db.update_category(cat)
        return cat

    @staticmethod
    def _category_name(name: str) -> str:
        name = " ".join((name or "").split())
        if not name:
            raise ValueError("Type a name for the category")
        if len(name) > 30:
            raise ValueError("Keep the name under 30 characters")
        return name

    def remove_category(self, category_id: int) -> None:
        """Take a category off the list. Past expenses keep it; adding the name again restores it."""
        cat = self.db.get_category(category_id)
        if cat is None:
            raise ValueError("That category no longer exists")
        if len(self.db.list_categories()) <= 1:
            raise ValueError("Keep at least one category")
        cat.is_hidden = True
        self.db.update_category(cat)

    _KEEP = object()

    def edit_expense(self, payment_id: int, *, amount=None, payee_name: str | None = None,
                     when: datetime | None = None, category_id=_KEEP, note: str | None = None) -> Payment:
        """Correct an expense (Edit in its details): only the given fields change."""
        p = self._get(payment_id)
        amt = parse_amount(amount) if amount is not None else p.amount
        payee_id = p.payee_id
        if payee_name is not None:
            name = " ".join(payee_name.split())[:99]
            if not name and not is_valid_vpa(p.payee_vpa):
                raise ValueError("Enter who you paid")
            if name and name != (p.payee_name or ""):
                if is_valid_vpa(p.payee_vpa):
                    self.db.upsert_payee(p.payee_vpa, name)        # same UPI ID, better name
                else:
                    key = f"cash:{name.lower()}" if p.upi_app == "Cash" else f"receipt:{name.lower()}"
                    payee_id = self.db.upsert_payee(key, name).id  # type: ignore[assignment]
        self.db.edit_payment(p.id, amt, payee_id, when or p.initiated_at)  # type: ignore[arg-type]
        if category_id is not self._KEEP or note is not None:
            exp = self.db.get_expense(p.id)  # type: ignore[arg-type]
            cid = (exp.category_id if exp else None) if category_id is self._KEEP else category_id
            self.categorize(p.id, cid, note=(exp.note if exp else "") if note is None else note,  # type: ignore[arg-type]
                            tags=exp.tags if exp else None)
        return self._get(p.id)  # type: ignore[arg-type]

    def delete_expense(self, payment_id: int) -> None:
        """Remove an expense added by mistake, with its receipt screenshot."""
        import os

        p = self._get(payment_id)
        if p.receipt_path:
            try:
                os.remove(p.receipt_path)
            except OSError:
                pass
        self.db.delete_payment(payment_id)

    def _match_open_payment(self, amount: Decimal, name: str, vpa: str,
                            when: datetime | None) -> Payment | None:
        ref_time = when or self.now()
        for p in self.open_payments():
            if p.amount != amount or not p.initiated_at:
                continue
            if abs(p.initiated_at - ref_time) > RECEIPT_MATCH_WINDOW:
                continue
            same_vpa = vpa and p.payee_vpa.lower() == vpa.lower()
            same_name = name and (p.payee_name or "").strip().lower() == name.strip().lower()
            if same_vpa or same_name:
                return p
        return None

    def receipt_suggestion(self, payee_name: str, payee_vpa: str) -> Category | None:
        """Category for a receipt: same payee before, else the merchant-code mapping."""
        payee = self.db.find_payee(payee_vpa) if payee_vpa else None
        if payee is None and payee_name:
            payee = self.db.find_payee(f"receipt:{payee_name.lower()}")
        if payee and payee.last_category_id:
            cat = self.db.get_category(payee.last_category_id)
            if cat and not cat.is_hidden:
                return cat
        if payee and payee.mcc:
            name = category_for_mcc(payee.mcc)
            return self.db.find_category(name) if name else None
        return None

    # ---------------------------------------------------------- 6: return
    def handle_upi_result(self, payment_id: int, response, *, platform: str = "android",
                          activity_cancelled: bool = False) -> Resolution:
        p = self._get(payment_id)
        res = resolve_upi_result(response, expected_tr_ref=p.sent_tr, platform=platform,
                                 activity_cancelled=activity_cancelled)
        if res.status is PaymentStatus.UNKNOWN:
            # Keep it open but remember what the app told us.
            p.upi_txn_id = res.upi_txn_id or p.upi_txn_id
            p.response_code = res.response_code
            p.status = PaymentStatus.UNKNOWN
            self.db.update_payment(p)
            return res
        self._apply(p, res)
        if res.status is PaymentStatus.FAILED and p.payee_vpa:
            # The UPI app refused (or the user backed out of) the hand-off:
            # next time, offer paying inside the UPI app first.
            self._remember_declined(p.payee_vpa)
        return res

    def user_answer(self, payment_id: int, answer: UserAnswer | str) -> Resolution:
        """Answer to "Did your payment go through?"."""
        res = resolve_user_answer(UserAnswer(answer))
        p = self._get(payment_id)
        if res.status is PaymentStatus.PENDING:
            p.status = PaymentStatus.PENDING
            self.db.update_payment(p)
            return res
        self._apply(p, res)
        return res

    def _apply(self, p: Payment, res: Resolution) -> None:
        p.status = res.status
        p.upi_txn_id = res.upi_txn_id or p.upi_txn_id
        p.response_code = res.response_code or p.response_code
        p.failure_reason = res.reason if res.status is PaymentStatus.FAILED else ""
        p.resolved_at = self.now()
        self.db.update_payment(p)
        # Edge case: a category chosen before the status was verified is a draft.
        draft = self.db.get_expense(p.id)  # type: ignore[arg-type]
        if draft and draft.is_draft:
            if res.status.is_paid:
                draft.is_draft = False
                self.db.save_expense(draft)
                self.db.set_payee_last_category(p.payee_id, draft.category_id)
            elif res.status is PaymentStatus.FAILED:
                self.db.delete_expense(p.id)  # type: ignore[arg-type]

    def open_payments(self) -> list[Payment]:
        """FR-14: payments still waiting for an outcome (restored on next open)."""
        return self.db.list_payments(statuses=[PaymentStatus.PENDING, PaymentStatus.UNKNOWN])

    def stale_open_payments(self, older_than: timedelta = timedelta(hours=24)) -> list[Payment]:
        cutoff = self.now() - older_than
        return [p for p in self.open_payments() if p.initiated_at and p.initiated_at < cutoff]

    def mark_refunded(self, payment_id: int) -> Payment:
        p = self._get(payment_id)
        if not p.status.is_paid:
            raise ValueError("Only paid payments can be marked refunded")
        p.status = PaymentStatus.REFUNDED
        return self.db.update_payment(p)

    def mark_verified(self, payment_id: int, txn_id: str = "") -> Payment:
        p = self._get(payment_id)
        if p.status in (PaymentStatus.FAILED, PaymentStatus.REFUNDED):
            raise ValueError("Cannot verify a failed or refunded payment")
        was_open = p.status.is_open
        p.status = PaymentStatus.PAID_VERIFIED
        p.upi_txn_id = txn_id or p.upi_txn_id
        p.resolved_at = p.resolved_at or self.now()
        if was_open:
            self._apply(p, Resolution(PaymentStatus.PAID_VERIFIED, NextStep.CATEGORIZE, p.upi_txn_id))
            return self._get(payment_id)
        return self.db.update_payment(p)

    # ---------------------------------------------------- 7: categorize
    def suggest_categories(self, payment_id: int) -> CategorySuggestion:
        """Section 8 order: same payee before -> MCC mapping -> most frequent."""
        p = self._get(payment_id)
        payee = self.db.get_payee(p.payee_id)
        cats = self.db.list_categories()
        by_id = {c.id: c for c in cats}
        usage = self.db.category_usage()

        suggested, reason = None, ""
        if payee and payee.last_category_id in by_id:
            suggested, reason = by_id[payee.last_category_id], "Used before for this payee"
        if suggested is None and payee and payee.mcc:
            name = category_for_mcc(payee.mcc)
            cat = next((c for c in cats if c.name == name), None)
            if cat:
                suggested, reason = cat, "Based on merchant type"
        if suggested is None and usage:
            top = max((cid for cid in usage if cid in by_id), key=lambda cid: usage[cid], default=None)
            if top is not None:
                suggested, reason = by_id[top], "Your most used category"

        ranked = sorted(cats, key=lambda c: (-usage.get(c.id, 0), c.sort_order))  # type: ignore[arg-type]
        chips = ranked[:TOP_CHIPS]
        if suggested and suggested not in chips:
            chips = [suggested] + chips[: TOP_CHIPS - 1]
        more = [c for c in cats if c not in chips]
        return CategorySuggestion(suggested, chips, more, reason)

    def categorize(self, payment_id: int, category_id: int | None, note: str = "",
                   tags: list[str] | None = None, business: bool | None = None) -> Expense:
        p = self._get(payment_id)
        if p.status is PaymentStatus.FAILED:
            raise ValueError("Failed payments cannot be categorized")
        cat = self.db.get_category(category_id)
        if category_id is not None and cat is None:
            raise ValueError("Unknown category")
        is_draft = p.status.is_open
        exp = self.db.save_expense(Expense(
            id=None, payment_id=p.id, category_id=category_id, note=clean_note(note) if note else "",  # type: ignore[arg-type]
            tags=tags or [], business_flag=bool(cat and cat.business) if business is None else business,
            is_draft=is_draft,
        ))
        if not is_draft and category_id is not None:
            self.db.set_payee_last_category(p.payee_id, category_id)
        return exp

    def skip_category(self, payment_id: int) -> None:
        """FR-18: skipping leaves the payment Uncategorized."""
        self._get(payment_id)

    def uncategorized(self) -> list[Payment]:
        return self.db.list_payments(uncategorized=True)

    # ----------------------------------------------------------- helpers
    def _get(self, payment_id: int) -> Payment:
        p = self.db.get_payment(payment_id)
        if p is None:
            raise ValueError(f"Payment {payment_id} not found")
        return p

    def _ago(self, when: datetime | None) -> str:
        if not when:
            return "recently"
        secs = int((self.now() - when).total_seconds())
        return "just now" if secs < 60 else f"{secs // 60} min ago"

    def most_used_categories(self, n: int = TOP_CHIPS) -> list[Category]:
        usage = Counter(self.db.category_usage())
        return [c for c in (self.db.get_category(cid) for cid, _ in usage.most_common(n)) if c]
