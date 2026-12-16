"""Reminder scheduling logic (FR-18 daily uncategorized reminder, pending re-asks).

The platform layer turns these into local notifications.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta

from .service import PaymentService
from .upi import format_inr

DEFAULT_REMINDER_TIME = time(21, 0)
PENDING_REASK_AFTER = timedelta(minutes=30)


@dataclass(frozen=True)
class Reminder:
    key: str
    title: str
    body: str
    when: datetime


def reminder_settings(svc: PaymentService) -> tuple[bool, time]:
    on = svc.db.get_setting("reminder_enabled", "1") == "1"
    hh, mm = (svc.db.get_setting("reminder_time", "21:00") or "21:00").split(":")
    return on, time(int(hh), int(mm))


def due_reminders(svc: PaymentService) -> list[Reminder]:
    now = svc.now()
    out: list[Reminder] = []
    on, at = reminder_settings(svc)
    unc = svc.uncategorized()
    if on and unc:
        # Today's slot; callers fire it once it is in the past (once per day).
        when = datetime.combine(now.date(), at)
        out.append(Reminder("uncategorized", "Tag your spends",
                            f"{len(unc)} payment{'s' if len(unc) > 1 else ''} still need a category.", when))
    for p in svc.open_payments():
        start = p.initiated_at or now
        when = max(now, start + PENDING_REASK_AFTER)
        out.append(Reminder(f"pending-{p.id}", "Did your payment go through?",
                            f"{format_inr(p.amount)} to {p.payee_name or p.payee_vpa} is still pending.", when))
    return out
