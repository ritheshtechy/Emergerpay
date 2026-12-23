"""'Add your spends' reminders and the update notification text (0.0.6)."""
from datetime import datetime, time

from emergerpay.core import nudges as N


def test_three_hours_after_leaving_then_three_evenings():
    out = N.nudges(datetime(2026, 12, 23, 10, 0))
    assert [n.when for n in out] == [datetime(2026, 12, 23, 13, 0), datetime(2026, 12, 24, 20, 0),
                                     datetime(2026, 12, 25, 20, 0), datetime(2026, 12, 26, 20, 0)]
    assert [n.id for n in out] == [10, 11, 12, 13]
    assert len({n.title for n in out}) >= 2                     # the lines change


def test_never_in_quiet_hours():
    for left in (datetime(2026, 12, 23, 20, 30), datetime(2026, 12, 24, 2, 0), datetime(2026, 12, 23, 23, 59)):
        for n in N.nudges(left):
            assert not (n.when.time() >= time(22, 0) or n.when.time() < time(8, 0)), (left, n.when)
    assert N.nudges(datetime(2026, 12, 23, 20, 30))[0].when == datetime(2026, 12, 24, 9, 0)
    assert N.nudges(datetime(2026, 12, 24, 2, 0))[0].when == datetime(2026, 12, 24, 9, 0)
    assert N.nudges(datetime(2026, 12, 23, 18, 59))[0].when == datetime(2026, 12, 23, 21, 59)


def test_one_a_day_at_most():
    for h in range(24):
        days = [n.when.date() for n in N.nudges(datetime(2026, 12, 23, h, 15))]
        assert len(days) == len(set(days)) == 4


def test_language_follows_the_app():
    en = N.nudges(datetime(2026, 12, 23, 10, 0), "en")
    ta = N.nudges(datetime(2026, 12, 23, 10, 0), "ta")
    assert all(n.title.isascii() or "₹" in n.title or any(ord(c) > 0x1F000 for c in n.title) for n in en)
    assert all(any("\u0b80" <= c <= "\u0bff" for c in n.title + n.body) for n in ta)
    assert N.nudges(datetime(2026, 12, 23, 10, 0), "xx")[0].title == en[0].title     # unknown -> English
    assert len(N.LINES["en"]) == len(N.LINES["ta"])


def test_update_text():
    assert N.update_text("en", "0.0.7")[0] == "EMerger 0.0.7 is ready"
    assert "0.0.7" in N.update_text("ta", "0.0.7")[0]
    assert N.update_text("en", "{version}")[0] == "EMerger {version} is ready"   # template for Android
