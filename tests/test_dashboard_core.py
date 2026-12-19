"""Core pieces of the 0.0.2 design: bar-chart series, overall budget, editing an expense."""
from datetime import datetime
from decimal import Decimal as D

import pytest

from emergerpay.core.insights import compare_bar, monthly_budget, monthly_budget_alert, spend_series

NOW = datetime(2026, 12, 19, 18, 0)        # a Saturday


def spend(svc, amount, when, name="Shop", cash=False):
    if cash:
        return svc.record_cash(amount, None, reason=name, when=when)
    return svc.record_receipt(amount, name, "", "", when)


def test_daily_bars_last_7_days(svc):
    spend(svc, "100", datetime(2026, 12, 19, 9, 0))
    spend(svc, "40", datetime(2026, 12, 19, 10, 0), cash=True)
    spend(svc, "560", datetime(2026, 12, 16, 12, 0))
    spend(svc, "90", datetime(2026, 12, 12, 12, 0))          # the day before the 7 days
    s = spend_series(svc.db, "day", NOW)
    assert s.labels == ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    assert s.values[3] == D("560") and s.values[6] == D("140") and s.total == D("700")
    assert s.full[3] == "Wed, 16 Dec" and s.names[3] == "Wednesday"
    assert s.prev_name == "Saturday" and s.prev_value == D("90")


def test_weekly_and_monthly_bars(svc):
    spend(svc, "200", datetime(2026, 12, 3))
    spend(svc, "300", datetime(2026, 12, 18))
    spend(svc, "50", datetime(2026, 11, 28))
    w = spend_series(svc.db, "week", NOW)
    assert w.labels[:3] == ["Week 1", "Week 2", "Week 3"] and len(w.labels) == 5
    assert w.values[0] == D("200") and w.values[2] == D("300")
    assert w.future == [False, False, False, True, True]
    assert w.prev_value == D("50")
    m = spend_series(svc.db, "month", NOW)
    assert m.labels[-2:] == ["Nov", "Dec"] and m.values[-1] == D("500") and m.values[-2] == D("50")


def test_compare_sentence(svc):
    spend(svc, "560", datetime(2026, 12, 16, 12))
    spend(svc, "90", datetime(2026, 12, 15, 12))
    s = spend_series(svc.db, "day", NOW)
    text, way = compare_bar(s, 3)
    assert way == "up" and text == "Wednesday is higher than Tuesday by ₹470 (522%). Before: ₹90."
    text, way = compare_bar(s, 4)
    assert way == "down" and "Thursday is lower than Wednesday by ₹560" in text
    text, way = compare_bar(s, 1)
    assert way == "" and "is the same as" in text
    w = spend_series(svc.db, "week", NOW)
    assert compare_bar(w, 4) == ("Week 5 has not started yet.", "")


def test_overall_monthly_budget(db):
    assert monthly_budget(db) is None
    db.set_setting("monthly_budget", "1000")
    assert monthly_budget(db) == D("1000")
    assert monthly_budget_alert(db, "2026-12", D("700"), D("850")).startswith("You've used 80%")
    assert monthly_budget_alert(db, "2026-12", D("900"), D("1100")).startswith("You've spent your whole")
    assert monthly_budget_alert(db, "2026-12", D("850"), D("900")) == ""      # already past 80%
    db.set_setting("monthly_budget", "x")
    assert monthly_budget(db) is None


def test_edit_expense(svc, db):
    p = svc.record_receipt("250", "RAJU TEA", "", "6345", datetime(2026, 12, 18, 10, 50))
    food = db.find_category("Food & Dining")
    e = svc.edit_expense(p.id, amount="260", payee_name="Raju Tea Stall", when=datetime(2026, 12, 18, 9, 5),
                         category_id=food.id, note="Breakfast")
    assert e.amount == D("260") and e.payee_name == "Raju Tea Stall"
    assert e.initiated_at == datetime(2026, 12, 18, 9, 5) and e.category_name == "Food & Dining"
    assert db.get_expense(p.id).note == "Breakfast"
    # Only the given fields change.
    e = svc.edit_expense(p.id, note="Tea")
    assert e.amount == D("260") and e.category_name == "Food & Dining" and db.get_expense(p.id).note == "Tea"
    with pytest.raises(ValueError):
        svc.edit_expense(p.id, amount="-5")


def test_edit_keeps_upi_id_and_cash_stays_cash(svc, db):
    p = svc.record_receipt("120", "", "metroauto@okaxis", "", datetime(2026, 12, 18, 9, 50))
    e = svc.edit_expense(p.id, payee_name="Metro Auto")
    assert e.payee_vpa == "metroauto@okaxis" and e.payee_name == "Metro Auto"
    c = svc.record_cash("40", None, reason="Auto")
    e = svc.edit_expense(c.id, payee_name="Ravi")
    assert e.upi_app == "Cash" and e.payee_name == "Ravi"
