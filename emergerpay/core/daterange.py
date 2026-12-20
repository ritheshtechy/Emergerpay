"""Date ranges for Export: calendar weeks, typed dates and quick picks.

A range is (first_day, last_day), both dates included.
"""
from __future__ import annotations

import calendar
import re
from datetime import date, datetime, timedelta

Range = tuple[date, date]


def month_weeks(year: int, month: int) -> list[list[date]]:
    """The calendar of a month as weeks Monday..Sunday (days of the next/previous month fill the edges)."""
    return [list(week) for week in calendar.Calendar(firstweekday=0).monthdatescalendar(year, month)]


def ordered(a: date, b: date) -> Range:
    return (a, b) if a <= b else (b, a)


def week_of(day: date) -> Range:
    start = day - timedelta(days=day.weekday())
    return start, start + timedelta(days=6)


def month_range(year: int, month: int) -> Range:
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def months_range(y1: int, m1: int, y2: int, m2: int) -> Range:
    a, b = month_range(y1, m1), month_range(y2, m2)
    return ordered(min(a[0], b[0]), max(a[1], b[1]))


def year_range(y1: int, y2: int | None = None) -> Range:
    y2 = y1 if y2 is None else y2
    lo, hi = min(y1, y2), max(y1, y2)
    return date(lo, 1, 1), date(hi, 12, 31)


def quick(name: str, today: date) -> Range:
    if name == "this_week":
        return week_of(today)
    if name == "this_month":
        return month_range(today.year, today.month)
    if name == "last_month":
        first = today.replace(day=1) - timedelta(days=1)
        return month_range(first.year, first.month)
    if name == "this_year":
        return year_range(today.year)
    raise ValueError(name)


_TYPED = re.compile(r"^\s*(\d{1,2})\s*[/.\-\s]\s*(\d{1,2})\s*[/.\-\s]\s*(\d{2}|\d{4})\s*$")


def parse_typed(text: str) -> date:
    """'08/12/2026', '8-12-26', '8.12.2026' -> date (day first, as in India). ValueError if not a date."""
    m = _TYPED.match(text or "")
    if not m:
        raise ValueError("Type the date as DD/MM/YYYY")
    d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if y < 100:
        y += 2000
    try:
        return date(y, mo, d)
    except ValueError:
        raise ValueError("That date doesn't exist") from None


def typed(day: date) -> str:
    return f"{day:%d/%m/%Y}"


def describe(r: Range) -> str:
    """'8 – 21 Dec 2026', 'Dec 2026', 'Nov – Dec 2026', '20 Dec 2026'."""
    a, b = r
    if a == b:
        return f"{a.day} {a:%b %Y}"
    if a.day == 1 and b == month_range(b.year, b.month)[1]:
        if (a.year, a.month) == (b.year, b.month):
            return f"{a:%b %Y}"
        if a.month == 1 and b.month == 12:
            return f"{a.year}" if a.year == b.year else f"{a.year} – {b.year}"
        return f"{a:%b} – {b:%b %Y}" if a.year == b.year else f"{a:%b %Y} – {b:%b %Y}"
    if (a.year, a.month) == (b.year, b.month):
        return f"{a.day} – {b.day} {b:%b %Y}"
    if a.year == b.year:
        return f"{a.day} {a:%b} – {b.day} {b:%b %Y}"
    return f"{a.day} {a:%b %Y} – {b.day} {b:%b %Y}"


def bounds(r: Range) -> tuple[datetime, datetime]:
    """Start and end datetimes for a query: [first day 00:00, day after the last 00:00)."""
    a, b = r
    return datetime.combine(a, datetime.min.time()), datetime.combine(b + timedelta(days=1), datetime.min.time())


def file_label(r: Range) -> str:
    a, b = r
    return a.isoformat() if a == b else f"{a.isoformat()}_to_{b.isoformat()}"
