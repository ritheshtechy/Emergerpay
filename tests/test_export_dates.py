"""Export: date picking (weeks, typed dates, quick picks) and the A4 PDF statement."""
import re
from datetime import date, datetime, timedelta

import pytest

from emergerpay.core import daterange as DR
from emergerpay.core.export import export_csv, export_pdf
from emergerpay.core.service import PaymentService
from emergerpay.core.storage import Storage


def test_month_weeks_start_monday_and_cover_the_month():
    weeks = DR.month_weeks(2026, 12)
    assert all(len(w) == 7 and w[0].weekday() == 0 for w in weeks)
    days = [d for w in weeks for d in w if d.month == 12]
    assert days[0] == date(2026, 12, 1) and days[-1] == date(2026, 12, 31) and len(days) == 31
    assert len(weeks) == 5                     # Dec 2026: Mon 30 Nov .. Sun 3 Jan


def test_week_month_year_ranges():
    assert DR.week_of(date(2026, 12, 20)) == (date(2026, 12, 14), date(2026, 12, 20))
    assert DR.month_range(2028, 2) == (date(2028, 2, 1), date(2028, 2, 29))
    assert DR.months_range(2026, 12, 2026, 11) == (date(2026, 11, 1), date(2026, 12, 31))
    assert DR.year_range(2026, 2025) == (date(2025, 1, 1), date(2026, 12, 31))


def test_quick_picks():
    today = date(2026, 1, 10)
    assert DR.quick("this_week", today) == (date(2026, 1, 5), date(2026, 1, 11))
    assert DR.quick("this_month", today) == (date(2026, 1, 1), date(2026, 1, 31))
    assert DR.quick("last_month", today) == (date(2025, 12, 1), date(2025, 12, 31))
    assert DR.quick("this_year", today) == (date(2026, 1, 1), date(2026, 12, 31))


@pytest.mark.parametrize("text,expected", [
    ("08/12/2026", date(2026, 12, 8)), ("8/12/26", date(2026, 12, 8)), ("8-12-2026", date(2026, 12, 8)),
    ("08.12.2026", date(2026, 12, 8)), (" 1 / 1 / 2027 ", date(2027, 1, 1)),
])
def test_typed_dates_day_first(text, expected):
    assert DR.parse_typed(text) == expected


@pytest.mark.parametrize("bad", ["", "2026-12-08x", "31/02/2026", "13/13/2026", "hello", "8/12"])
def test_typed_dates_rejected(bad):
    with pytest.raises(ValueError):
        DR.parse_typed(bad)


def test_describe_and_bounds():
    assert DR.describe((date(2026, 12, 8), date(2026, 12, 21))) == "8 – 21 Dec 2026"
    assert DR.describe(DR.month_range(2026, 12)) == "Dec 2026"
    assert DR.describe(DR.months_range(2026, 11, 2026, 12)) == "Nov – Dec 2026"
    assert DR.describe(DR.year_range(2026)) == "2026"
    assert DR.describe((date(2026, 12, 20), date(2026, 12, 20))) == "20 Dec 2026"
    assert DR.describe((date(2026, 11, 28), date(2026, 12, 3))) == "28 Nov – 3 Dec 2026"
    start, end = DR.bounds((date(2026, 12, 20), date(2026, 12, 20)))
    assert (start, end) == (datetime(2026, 12, 20), datetime(2026, 12, 21))


@pytest.fixture
def filled():
    db = Storage()
    svc = PaymentService(db)
    now = datetime(2026, 12, 20, 18, 0)
    svc.now = lambda: now
    long_name = "Fresh Mart Supermarket Anna Nagar Main Road Branch Number Two"
    for i in range(45):
        svc.record_receipt(str(50 + i), long_name if i % 7 == 0 else f"Shop {i}", f"shop{i}@okaxis",
                           f"75124501{i:04d}", now - timedelta(hours=7 * i), db.find_category("Groceries").id)
    svc.record_cash("40", db.find_category("Transport").id, reason="Auto fare to the railway station")
    return db, now


def _pdf_text_free(pdf: bytes) -> bool:
    """The PDF is page pictures: no hidden text layer with notes or UPI IDs."""
    return b"railway" not in pdf and b"okaxis" not in pdf


def test_pdf_is_a4_portrait_and_pages_as_needed(filled, tmp_path):
    db, now = filled
    pdf = export_pdf(db, datetime(2026, 11, 1), datetime(2027, 1, 1), tmp_path / "s.pdf", who="Priya · Code 56290")
    data = pdf.read_bytes()
    assert data[:4] == b"%PDF" and _pdf_text_free(data)
    boxes = re.findall(rb"/MediaBox \[ ?0 0 ([\d.]+) ([\d.]+) ?\]", data)
    assert boxes and all(float(h) > float(w) for w, h in boxes)                  # portrait
    w, h = (float(x) for x in boxes[0])
    assert abs(w - 595.4) < 2 and abs(h - 842.2) < 2                             # A4 in points
    assert int(re.search(rb"/Count (\d+)", data).group(1)) >= 2


def test_pdf_empty_range(filled, tmp_path):
    db, _ = filled
    pdf = export_pdf(db, datetime(2020, 1, 1), datetime(2020, 2, 1), tmp_path / "e.pdf")
    assert pdf.read_bytes()[:4] == b"%PDF"


def test_pdf_shows_names_only_not_notes(filled, tmp_path):
    """Render page 1 and check the cash row says 'Cash', not the note (by drawing it ourselves)."""
    from emergerpay.core.export import _StatementPdf

    db, _ = filled
    st = _StatementPdf(db, datetime(2026, 11, 1), datetime(2027, 1, 1))
    drawn = []
    orig = st._row

    def spy(p, zebra):
        drawn.append(p.payee_name)
        return orig(p, zebra)
    st._row = spy
    st.save(tmp_path / "x.pdf")
    assert "Cash" in drawn
    assert not any("railway" in (n or "") for n in drawn)


def test_long_names_wrap_instead_of_being_cut(filled, tmp_path):
    from emergerpay.core.export import _StatementPdf

    db, _ = filled
    st = _StatementPdf(db, datetime(2026, 11, 1), datetime(2027, 1, 1))
    st._new_page()
    lines = st._wrap("Fresh Mart Supermarket Anna Nagar Main Road Branch Number Two", st.f_cell,
                     st.cols[1] - 2 * st.pad)
    assert len(lines) >= 2
    assert " ".join(lines) == "Fresh Mart Supermarket Anna Nagar Main Road Branch Number Two"
    assert all(st.d.textlength(ln, font=st.f_cell) <= st.cols[1] - 2 * st.pad for ln in lines)
    word = st._wrap("X" * 200, st.f_cell, 200)
    assert "".join(word) == "X" * 200 and len(word) > 1


def test_csv_uses_the_picked_days_only(filled):
    db, now = filled
    start, end = DR.bounds((date(2026, 12, 20), date(2026, 12, 20)))
    rows = export_csv(db, start, end).strip().splitlines()[1:]
    assert rows and all(r.startswith("2026-12-20") for r in rows)
    assert any("Auto fare to the railway station" in r for r in rows)            # CSV keeps every detail
