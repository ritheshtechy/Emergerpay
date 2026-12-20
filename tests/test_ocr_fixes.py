"""OCR fixes (0.0.2): the big "₹" read as a "2", and misread small-font times."""
from datetime import datetime
from decimal import Decimal as D

import pytest

from emergerpay.core.receipt import parse_receipt, parse_when_checked, rupee_read_as_two, settle_when

NOW = datetime(2026, 12, 18, 21, 0)


def gpay(big: str, extra: str = "", when: str = "18 Dec 2026, 8:29 pm") -> tuple[str, str]:
    """A Google Pay receipt as the text reader returns it: (text, layout with line heights)."""
    lines = [(28, "To RAJU TEA STALL"), (120, big), (30, "Completed"), (26, when),
             (24, "UPI transaction ID"), (24, "634598712004"), (24, "To: RAJU TEA STALL"),
             (24, "rajutea@okaxis")]
    if extra:
        lines.append((24, extra))
    return "\n".join(t for _, t in lines), "\n".join(f"{h}\t{t}" for h, t in lines)


# ------------------------------------------------------------- ₹ read as "2"
@pytest.mark.parametrize("big,amount,alt,unsure", [
    ("2150", "150", "2150", False),        # ₹2,150 would have a comma, so the 2 is the ₹
    ("2150.00", "150.00", "2150.00", False),
    ("21500", "1500", "21500", True),      # neither is written like a real amount: ask
    ("2 150", "150", "2150", False),       # a separate "2" before the amount is the ₹
    ("2 1,250", "1250", "21250", False),
    ("21", "1", "21", True),               # ₹1 or ₹21? can't tell: pick ₹1 and ask
    ("250", "50", "250", True),
    ("22,150", "2150", "22150", True),
])
def test_leading_two_read_for_the_rupee_sign(big, amount, alt, unsure):
    text, layout = gpay(big)
    r = parse_receipt(text, layout, now=NOW)
    assert r.amount == D(amount)
    assert r.candidates[0] == D(alt), r.candidates
    assert r.amount_unsure is unsure
    assert any("₹ sign may have been read as a 2" in n for n in r.notes) is unsure


@pytest.mark.parametrize("big,amount", [
    ("₹150", "150"),            # read correctly: untouched
    ("₹2,150", "2150"),
    ("2,150", "2150"),          # a correct comma after the 2: it's a real 2
    ("Z150", "150"),            # other ₹ misreads still work
    ("₹21", "21"),
])
def test_correct_amounts_are_not_changed(big, amount):
    text, layout = gpay(big)
    r = parse_receipt(text, layout, now=NOW)
    assert r.amount == D(amount) and not r.amount_unsure
    assert not any("read as a 2" in n for n in r.notes)


def test_amount_written_elsewhere_decides():
    # PhonePe also shows "Debited from ... ₹50": so "250" is ₹50.
    text, layout = gpay("250", extra="Debited from XXXX4321 ₹50")
    r = parse_receipt(text, layout, now=NOW)
    assert r.amount == D("50") and not r.amount_unsure
    # ...and when the other mention is ₹250, it's really 250.
    text, layout = gpay("250", extra="Paid ₹250 to RAJU TEA STALL")
    r = parse_receipt(text, layout, now=NOW)
    assert r.amount == D("250") and not r.amount_unsure


def test_without_layout_a_plain_number_line_is_checked_too():
    text = "Payment successful\n2150\nTo: RAJU TEA STALL\nrajutea@okaxis\n18 Dec 2026, 8:29 pm"
    r = parse_receipt(text, "", now=NOW)
    assert r.amount == D("150")


def test_rupee_read_as_two_unit():
    assert rupee_read_as_two("₹150") is None
    assert rupee_read_as_two("150") is None
    assert rupee_read_as_two("2") is None
    assert rupee_read_as_two("2.50") is None
    assert rupee_read_as_two("2,150") is None          # a comma right after the 2: leave it
    assert rupee_read_as_two("2150", {D("2150")}) == (D("2150"), D("150"), False, "2")
    assert rupee_read_as_two("7150") == (D("150"), D("7150"), False, "7")   # ₹7,150 would have a comma
    assert rupee_read_as_two("7 52") == (D("52"), D("752"), False, "7")


# -------------------------------------------------- PhonePe dark: "₹" read as "7"
PHONEPE_DARK = """Transaction Successful
11:09 am on 20 Dec 2026
Paid to
GOPAL MALIGAI
{a}
Q265638257@ybl
Payment Details
PhonePe Transaction ID
T2612201109176844443815
Debited from
XXXXXXXXXXX7471
{b}
UTR: 751245010412
Share Receipt"""


def test_rupee_read_as_seven_on_phonepe_dark():
    """The real case: paid ₹52, both ₹ signs read as 7, app saved ₹752 without a word."""
    r = parse_receipt(PHONEPE_DARK.format(a="752", b="752"), now=datetime(2026, 12, 20, 12, 0))
    assert r.amount == D("52") and r.amount_unsure
    assert r.candidates[0] == D("752")
    assert any("read as a 7" in n for n in r.notes)


def test_seven_checked_against_the_other_amount():
    r = parse_receipt(PHONEPE_DARK.format(a="752", b="₹52"), now=datetime(2026, 12, 20, 12, 0))
    assert r.amount == D("52") and not r.amount_unsure


def test_real_amount_starting_with_7_kept_when_signs_are_read():
    """₹ signs were read elsewhere, only the big amount lost it: keep 75, but ask (₹5 offered)."""
    assert rupee_read_as_two("75", sign_seen=True) == (D("75"), D("5"), True, "7")
    assert rupee_read_as_two("75", sign_seen=False) == (D("5"), D("75"), True, "7")


def test_seven_with_rupee_sign_untouched():
    r = parse_receipt(PHONEPE_DARK.format(a="₹752", b="₹752"), now=datetime(2026, 12, 20, 12, 0))
    assert r.amount == D("752") and not r.amount_unsure


# -------------------------------------------------------------- small-font time
@pytest.mark.parametrize("when,expected", [
    ("18 Dec 2026, 8:29 pm", (20, 29)),
    ("18 Dec 2026, 8.29 pm", (20, 29)),     # ":" read as "."
    ("18 Dec 2026, 8;29 pm", (20, 29)),
    ("18 Dec 2026, 829 pm", (20, 29)),      # ":" lost (am/pm still says it's a time)
    ("18 Dec 2026, B:2g pm", (20, 29)),     # letters for digits
    ("18 Dec 2026, 8:29 prn", (20, 29)),    # "rn" for "m"
    ("18 Dec 2026, 8:29 p.m.", (20, 29)),
    ("18 Dec 2026, O8:29 PM", (20, 29)),
    ("08:41 pm on 18 Dec 2026", (20, 41)),  # PhonePe order
    ("08.41 pn on 18 Dec 2026", (20, 41)),
    ("Dec 18, 2026, 8:29 PM", (20, 29)),
    ("18 Dec 2026 20:29", (20, 29)),        # 24-hour
])
def test_time_misreads_are_understood(when, expected):
    dt, ok = parse_when_checked(when)
    assert ok and (dt.hour, dt.minute) == expected and dt.date() == datetime(2026, 12, 18).date()


@pytest.mark.parametrize("when", [
    "18 Dec 2026, 8:75 pm",      # impossible minute
    "18 Dec 2026, 14:05 pm",     # 14 with pm
    "18 Dec 2026, 29:10",        # impossible hour
    "18 Dec 2026",               # no time at all
])
def test_impossible_or_missing_time_is_not_trusted(when):
    dt, ok = parse_when_checked(when)
    assert dt.date() == datetime(2026, 12, 18).date() and not ok


def test_first_believable_time_wins_across_two_reads():
    # First read garbled the small text, the enlarged second read got it.
    dt, ok = parse_when_checked("18 Dec 2026, 8:7 pm\n...\n18 Dec 2026, 8:29 pm")
    assert ok and (dt.hour, dt.minute) == (20, 29)


def test_time_later_than_now():
    now = datetime(2026, 12, 18, 9, 0)
    # "pm" read for "am": 8:29 pm is still to come, 8:29 am fits.
    assert settle_when(datetime(2026, 12, 18, 20, 29), True, now) == (datetime(2026, 12, 18, 8, 29), "")
    # A time that can't have happened yet and isn't an am/pm swap: use now, and say so.
    when, note = settle_when(datetime(2026, 12, 18, 11, 50), True, now)
    assert when == now and "Couldn't read the time" in note


def test_unreadable_time_today_uses_now_with_a_note():
    text, layout = gpay("₹150", when="18 Dec 2026, 8:75 pm")
    r = parse_receipt(text, layout, now=NOW)
    assert r.when == NOW and not r.time_read
    assert any("Couldn't read the time" in n for n in r.notes)


def test_unreadable_time_other_day_keeps_the_date():
    text, layout = gpay("₹150", when="15 Dec 2026, 8:75 pm")
    r = parse_receipt(text, layout, now=NOW)
    assert r.when == datetime(2026, 12, 15, 12, 0) and not r.time_read
    assert any("check the date and time" in n for n in r.notes)


def test_good_receipt_has_no_notes():
    text, layout = gpay("₹150")
    r = parse_receipt(text, layout, now=NOW)
    assert r.amount == D("150") and r.when == datetime(2026, 12, 18, 20, 29) and r.time_read
    assert r.notes == []


def test_reference_numbers_are_not_read_as_times():
    dt, ok = parse_when_checked("UPI transaction ID 634598712004\n18 Dec 2026, 8:29 pm")
    assert ok and (dt.hour, dt.minute) == (20, 29)
