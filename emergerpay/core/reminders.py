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


@dataclass(frozen=True)
class Alarm:
    """A notification for the OS to post at ``when``, even if the app is closed."""

    id: int
    title: str
    body: str
    when: datetime


UNCATEGORIZED_ALARM_ID = 1
PENDING_ALARM_BASE = 1000


def next_alarms(svc: PaymentService) -> list[Alarm]:
    """Alarms to hand to the OS scheduler (Android AlarmManager).

    Always in the future: today's daily reminder moves to tomorrow once its
    time has passed, and an overdue pending re-ask is pushed an hour ahead.
    """
    now = svc.now()
    out: list[Alarm] = []
    for r in due_reminders(svc):
        when = r.when
        if r.key == "uncategorized":
            if when <= now:
                when += timedelta(days=1)
            out.append(Alarm(UNCATEGORIZED_ALARM_ID, r.title, r.body, when))
        else:
            if when <= now + timedelta(minutes=1):
                when = now + timedelta(hours=1)
            pid = int(r.key.split("-", 1)[1])
            out.append(Alarm(PENDING_ALARM_BASE + pid, r.title, r.body, when))
    return out
