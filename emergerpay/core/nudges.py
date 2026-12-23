"""'Haven't added your spends?' reminders and the update notification text.

When the person leaves EMerger, the app asks Android for:
  * one reminder 3 hours later, and
  * one at 8 PM on each of the 3 days after that,
each with a different short line. Opening EMerger again cancels them all (they're only scheduled
on leaving). Nothing between 10 PM and 8 AM: a reminder due then waits until the morning.
Settings › Reminders turns them off together with the daily reminder.

Texts follow the app's language (English by default).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, time, timedelta

AFTER = timedelta(hours=3)
EVENING = time(20, 0)
FOLLOW_UP_DAYS = 3
QUIET_FROM, QUIET_TO = time(22, 0), time(8, 0)
MORNING = time(9, 0)                      # where a reminder due in quiet hours moves to

NUDGE_ALARM_BASE = 10                     # Android notification ids 10..13 (1: daily reminder, 2: alerts)

LINES = {
    "en": [
        ("Chai, auto, snacks? 🫖", "Add today's spends in 5 seconds."),
        ("Paid someone on UPI?", "Share the receipt to EMerger and it's saved."),
        ("Where did the money go? 🤔", "Note your spends now, know it later."),
        ("Small spends add up 💸", "Keep them in EMerger before you forget."),
        ("Quick check-in ✅", "Any cash or UPI spends to add today?"),
        ("Your month, at a glance 📊", "Add your latest spends to keep it right."),
        ("2 taps, done 👍", "Open EMerger and add what you spent."),
        ("Don't lose track 🧾", "That ₹ you spent today belongs in EMerger."),
    ],
    "ta": [
        ("டீ, ஆட்டோ, ஸ்நாக்ஸ்? 🫖", "இன்றைய செலவுகளை 5 விநாடிகளில் சேர்க்கவும்."),
        ("UPI-யில் பணம் அனுப்பினீர்களா?", "ரசீதை EMerger-க்கு பகிருங்கள், சேமிக்கப்படும்."),
        ("பணம் எங்கே போனது? 🤔", "இப்போதே செலவுகளை குறித்துக்கொள்ளுங்கள்."),
        ("சிறு செலவுகள் பெரிதாகும் 💸", "மறக்கும் முன் EMerger-இல் சேர்க்கவும்."),
        ("ஒரு சிறு நினைவூட்டல் ✅", "இன்று சேர்க்க வேண்டிய ரொக்கம் அல்லது UPI செலவு உள்ளதா?"),
        ("உங்கள் மாதம் ஒரே பார்வையில் 📊", "சமீபத்திய செலவுகளைச் சேர்த்து சரியாக வைத்திருங்கள்."),
        ("2 தட்டல்களில் முடிந்தது 👍", "EMerger-ஐத் திறந்து செலவைச் சேர்க்கவும்."),
        ("கணக்கை விடாதீர்கள் 🧾", "இன்று செலவழித்த ₹ EMerger-இல் இருக்கட்டும்."),
    ],
}

UPDATE_TEXT = {
    "en": ("EMerger {version} is ready", "Tap to update: two taps, and your expenses stay as they are."),
    "ta": ("EMerger {version} தயார்", "புதுப்பிக்கத் தட்டவும்: இரண்டு தட்டல்கள், உங்கள் செலவுகள் அப்படியே இருக்கும்."),
}


@dataclass(frozen=True)
class Nudge:
    id: int
    title: str
    body: str
    when: datetime


def _quiet(t: time) -> bool:
    return t >= QUIET_FROM or t < QUIET_TO


def out_of_quiet_hours(when: datetime) -> datetime:
    """Move a time in 10 PM–8 AM to 9 AM (the next morning if it's evening)."""
    if not _quiet(when.time()):
        return when
    day = when.date() if when.time() < QUIET_TO else when.date() + timedelta(days=1)
    return datetime.combine(day, MORNING)


def pick_line(lang: str, seed: str) -> tuple[str, str]:
    """A line for this reminder: different ones on different days, the same for the same seed."""
    lines = LINES.get(lang) or LINES["en"]
    i = int(hashlib.sha256(seed.encode()).hexdigest(), 16) % len(lines)
    return lines[i]


def nudges(left_at: datetime, lang: str = "en") -> list[Nudge]:
    """The reminders to schedule when the person leaves the app at left_at."""
    out: list[Nudge] = []
    first = out_of_quiet_hours(left_at + AFTER)
    title, body = pick_line(lang, f"{left_at:%Y%m%d%H}-0")
    out.append(Nudge(NUDGE_ALARM_BASE, title, body, first))
    for k in range(1, FOLLOW_UP_DAYS + 1):       # 8 PM on each of the next days: one a day at most
        title, body = pick_line(lang, f"{left_at:%Y%m%d%H}-{k}")
        out.append(Nudge(NUDGE_ALARM_BASE + k, title, body,
                         datetime.combine(first.date() + timedelta(days=k), EVENING)))
    return out


def update_text(lang: str, version: str) -> tuple[str, str]:
    title, body = UPDATE_TEXT.get(lang) or UPDATE_TEXT["en"]
    return title.format(version=version), body
