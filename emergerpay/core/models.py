"""Data model (PRD section 9)."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal


class PaymentStatus(str, enum.Enum):
    PENDING = "pending"
    PAID_UNVERIFIED = "paid_unverified"
    PAID_VERIFIED = "paid_verified"
    FAILED = "failed"
    UNKNOWN = "unknown"
    REFUNDED = "refunded"

    @property
    def is_paid(self) -> bool:
        return self in (PaymentStatus.PAID_UNVERIFIED, PaymentStatus.PAID_VERIFIED)

    @property
    def is_open(self) -> bool:
        """Still waiting for the user/app to tell us the outcome."""
        return self in (PaymentStatus.PENDING, PaymentStatus.UNKNOWN)

    @property
    def label(self) -> str:
        return {
            "pending": "Pending",
            "paid_unverified": "Paid",
            "paid_verified": "Paid (verified)",
            "failed": "Failed",
            "unknown": "Unknown",
            "refunded": "Refunded",
        }[self.value]


@dataclass
class User:
    id: int | None
    mobile: str
    name: str = ""
    created_at: datetime | None = None
    app_lock_enabled: bool = False
    preferred_upi_app: str = ""
    server_token: str = ""


@dataclass
class Payee:
    id: int | None
    vpa: str
    display_name: str = ""
    mcc: str = ""
    is_favorite: bool = False
    last_category_id: int | None = None
    flagged: bool = False


@dataclass
class Category:
    id: int | None
    name: str
    icon: str = ""
    color: str = "#0f6b5c"
    is_hidden: bool = False
    sort_order: int = 0
    is_default: bool = False
    business: bool = False


@dataclass
class Payment:
    id: int | None
    payee_id: int
    amount: Decimal
    tr_ref: str
    status: PaymentStatus = PaymentStatus.PENDING
    currency: str = "INR"
    note: str = ""
    upi_txn_id: str = ""
    upi_app: str = ""
    response_code: str = ""
    failure_reason: str = ""
    initiated_at: datetime | None = None
    resolved_at: datetime | None = None
    raw_qr_hash: str = ""
    synced: bool = False
    raw_qr: str = ""       # original QR text, so a retry sends exactly the same QR
    sent_tr: str = ""      # the tr we sent to the UPI app ("" when none was sent)
    receipt_path: str = ""  # the receipt screenshot kept with this expense
    # Joined, read-only convenience fields.
    payee_vpa: str = ""
    payee_name: str = ""
    category_id: int | None = None
    category_name: str = ""


@dataclass
class Expense:
    id: int | None
    payment_id: int
    category_id: int | None
    note: str = ""
    tags: list[str] = field(default_factory=list)
    categorized_at: datetime | None = None
    business_flag: bool = False
    is_draft: bool = False


@dataclass
class Budget:
    id: int | None
    category_id: int
    month: str  # "YYYY-MM"
    limit_amount: Decimal
