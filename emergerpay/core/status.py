"""Payment status resolution rules (PRD section 5, "Status resolution rules").

Pure functions: given what the UPI app handed back (if anything), decide the
payment status and what the UI must do next.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

from .models import PaymentStatus
from .upi import parse_upi_response

SUCCESS_WORDS = {"success", "successful", "submitted_success"}
FAILURE_WORDS = {"failure", "failed", "fail", "declined", "rejected"}
CANCEL_WORDS = {"cancel", "cancelled", "canceled", "user_cancelled", "user_canceled", "back_pressed"}
SUBMITTED_WORDS = {"submitted", "pending", "in_progress"}


class NextStep(str, enum.Enum):
    CATEGORIZE = "categorize"      # paid -> show expense sheet
    SHOW_FAILED = "show_failed"    # failed -> offer retry, no category
    ASK_USER = "ask_user"          # "Did your payment go through?"


@dataclass(frozen=True)
class Resolution:
    status: PaymentStatus
    next_step: NextStep
    upi_txn_id: str = ""
    response_code: str = ""
    reason: str = ""


def resolve_upi_result(
    response: str | dict[str, str] | None,
    *,
    expected_tr_ref: str = "",
    platform: str = "android",
    activity_cancelled: bool = False,
) -> Resolution:
    """Apply the PRD rules to a UPI app response.

    1. SUCCESS with a txn id -> Paid (unverified), categorize.
    2. FAILURE or user cancelled -> Failed, offer retry.
    3. No response / unknown / iOS -> ask the user.
    """
    if platform == "ios":
        return Resolution(PaymentStatus.UNKNOWN, NextStep.ASK_USER, reason="iOS returns no payment result")

    data = parse_upi_response(response) if isinstance(response, str) else {
        k.lower(): (v or "").strip() for k, v in (response or {}).items()
    }

    if not data:
        # Includes RESULT_CANCELED with no data (activity_cancelled): some apps
        # return that even after a successful payment, so we cannot be sure.
        return Resolution(PaymentStatus.UNKNOWN, NextStep.ASK_USER, reason="No response from UPI app")

    status_word = (data.get("status") or "").strip().lower()
    txn_id = data.get("txnid") or data.get("txn_id") or data.get("approvalrefno") or ""
    code = data.get("responsecode") or data.get("response_code") or ""
    txn_ref = data.get("txnref") or data.get("txn_ref") or ""

    if expected_tr_ref and txn_ref and txn_ref != expected_tr_ref:
        return Resolution(
            PaymentStatus.UNKNOWN, NextStep.ASK_USER, txn_id, code,
            reason="UPI app returned a different transaction reference",
        )

    if status_word in SUCCESS_WORDS:
        if txn_id:
            return Resolution(PaymentStatus.PAID_UNVERIFIED, NextStep.CATEGORIZE, txn_id, code)
        return Resolution(
            PaymentStatus.UNKNOWN, NextStep.ASK_USER, txn_id, code,
            reason="UPI app reported success without a transaction id",
        )
    if status_word in CANCEL_WORDS:
        return Resolution(PaymentStatus.FAILED, NextStep.SHOW_FAILED, txn_id, code, reason="Cancelled by user")
    if status_word in FAILURE_WORDS:
        return Resolution(PaymentStatus.FAILED, NextStep.SHOW_FAILED, txn_id, code,
                          reason=f"Payment failed{f' (code {code})' if code else ''}")
    return Resolution(PaymentStatus.UNKNOWN, NextStep.ASK_USER, txn_id, code,
                      reason=f"Unrecognised status '{status_word or 'none'}'")


class UserAnswer(str, enum.Enum):
    PAID = "paid"
    FAILED = "failed"
    NOT_SURE = "not_sure"


def resolve_user_answer(answer: UserAnswer) -> Resolution:
    if answer is UserAnswer.PAID:
        return Resolution(PaymentStatus.PAID_UNVERIFIED, NextStep.CATEGORIZE, reason="Confirmed by user")
    if answer is UserAnswer.FAILED:
        return Resolution(PaymentStatus.FAILED, NextStep.SHOW_FAILED, reason="Marked failed by user")
    return Resolution(PaymentStatus.PENDING, NextStep.ASK_USER, reason="User not sure; will ask again")
