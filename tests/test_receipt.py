"""Receipt reading: text as OCR returns it from UPI app success screens."""
from datetime import datetime
from decimal import Decimal

from emergerpay.core.receipt import parse_receipt, parse_when

PHONEPE = """8:41 4G 82
Transaction Successful
08:41 pm on 17 Dec 2026
Paid to
Asma briyani king
Q338515422@ybl
₹1
Banking Name : ASMA BRIYANI KING
Transfer Details
Transaction ID
T2612172041355234567890
Debited from
XXXXXXXX4321
₹1
UTR: 634512345678
Powered by UPI ICICI Bank
Share Receipt"""

GPAY = """Google Pay
₹250
Completed
17 Dec 2026, 8:41 pm
State Bank of India 4321
UPI transaction ID
634598765432
To: RAJU TEA STALL
teastall@okaxis
From: ASHA KUMAR (State Bank of India)
asha@oksbi
Google transaction ID
CICAgKj1234567"""

PAYTM = """Paid Successfully to
Big Store
store@paytm
Rs.249.50
UPI Ref No: 634511112222
17 Dec 2026, 09:15 PM
From: Paytm Payments Bank
Share"""

GPAY_OCR_NO_RUPEE = """Google Pay
1,200
Completed
Dec 17, 2026, 9:05 PM
To Priya S
priya.s@oksbi
UPI transaction ID: 634500001111"""

BANK_FAILED = """Payment Failed
Amount ₹500.00
Sent to SHOP ONE
shop1@okhdfcbank
17/12/2026 10:02
UPI Ref No 634599990000"""

SHARED_TEXT = "Paid ₹40 to Metro Cafe (metrocafe@ybl) using PhonePe. UPI Ref: 634577778888"


def test_phonepe():
    r = parse_receipt(PHONEPE)
    assert r.amount == Decimal("1.00")
    assert r.payee_name == "Asma briyani king" and r.payee_vpa == "Q338515422@ybl"
    assert r.upi_ref == "634512345678" and r.status == "success"
    assert r.when == datetime(2026, 12, 17, 20, 41)


def test_gpay_ignores_payer_details():
    r = parse_receipt(GPAY)
    assert r.amount == Decimal("250.00") and r.app == "Google Pay"
    assert r.payee_name == "Raju Tea Stall" and r.payee_vpa == "teastall@okaxis"
    assert r.upi_ref == "634598765432" and r.when == datetime(2026, 12, 17, 20, 41)


def test_paytm():
    r = parse_receipt(PAYTM)
    assert r.amount == Decimal("249.50") and r.payee_name == "Big Store" and r.payee_vpa == "store@paytm"
    assert r.upi_ref == "634511112222" and r.when == datetime(2026, 12, 17, 21, 15)


def test_ocr_dropped_rupee_sign():
    r = parse_receipt(GPAY_OCR_NO_RUPEE)
    assert r.amount == Decimal("1200.00") and r.payee_name == "Priya S" and r.payee_vpa == "priya.s@oksbi"
    assert r.upi_ref == "634500001111"


def test_failed_receipt_flagged():
    r = parse_receipt(BANK_FAILED)
    assert r.status == "failed" and r.amount == Decimal("500.00") and r.notes
    assert r.payee_vpa == "shop1@okhdfcbank" and r.when == datetime(2026, 12, 17, 10, 2)


def test_shared_text_one_line():
    r = parse_receipt(SHARED_TEXT)
    assert r.amount == Decimal("40.00") and r.payee_vpa == "metrocafe@ybl" and r.upi_ref == "634577778888"
    assert r.app == "PhonePe"


def test_unreadable():
    r = parse_receipt("blurry nonsense")
    assert not r.usable and r.payee_name == ""


def test_dates():
    assert parse_when("16 December 2026 at 08:41 PM") == datetime(2026, 12, 16, 20, 41)
    assert parse_when("12:05 am on 1 Jan 2027") == datetime(2027, 1, 1, 0, 5)


# ------------------------------------------------------------- recording
import pytest  # noqa: E402

from emergerpay.core.models import PaymentStatus as S  # noqa: E402
from emergerpay.core.service import DuplicateReceipt  # noqa: E402
from emergerpay.core.upi import parse_upi_qr  # noqa: E402


def test_record_receipt_creates_tagged_paid_entry(svc, db):
    food = db.find_category("Food & Dining")
    r = parse_receipt(PHONEPE)
    p = svc.record_receipt(r.amount, r.payee_name, r.payee_vpa, r.upi_ref, r.when, food.id, note="lunch",
                           app="PhonePe")
    assert p.status is S.PAID_VERIFIED and p.category_name == "Food & Dining" and p.upi_txn_id == r.upi_ref
    assert p.payee_vpa == "Q338515422@ybl" and p.payee_name == "Asma briyani king"
    assert p.initiated_at == datetime(2026, 12, 17, 20, 41) and p.upi_app == "PhonePe"
    # Same payee next time: suggest the category used before.
    assert svc.receipt_suggestion("Asma briyani king", "Q338515422@ybl").id == food.id


def test_duplicate_receipt_rejected(svc, db):
    r = parse_receipt(GPAY)
    svc.record_receipt(r.amount, r.payee_name, r.payee_vpa, r.upi_ref, r.when)
    with pytest.raises(DuplicateReceipt):
        svc.record_receipt(r.amount, r.payee_name, r.payee_vpa, r.upi_ref, r.when)
    assert len(db.list_payments()) == 1


def test_receipt_completes_pending_direct_payment(svc, db, clock):
    payload = parse_upi_qr("upi://pay?pa=Q338515422@ybl&pn=Asma%20briyani%20king&mc=5812")
    pending = svc.create_pending(payload, "1").payment          # "pay in your UPI app" flow
    clock.advance(minutes=3)
    r = parse_receipt(PHONEPE)
    p = svc.record_receipt(r.amount, r.payee_name, r.payee_vpa, r.upi_ref, clock(), None)
    assert p.id == pending.id and p.status is S.PAID_VERIFIED and p.upi_txn_id == "634512345678"
    assert len(db.list_payments()) == 1 and not svc.open_payments()


def test_receipt_without_upi_id_and_failed_receipt(svc, db):
    p = svc.record_receipt("99", "Corner Shop", "", "", None, None)
    assert p.payee_name == "Corner Shop" and p.status is S.PAID_VERIFIED
    with pytest.raises(ValueError, match="failed"):
        svc.record_receipt("500", "Shop One", "shop1@okhdfcbank", "634599990000", None, None, status="failed")
    with pytest.raises(ValueError, match="who you paid"):
        svc.record_receipt("5", "", "", "", None, None)


def test_receipt_screenshot_kept_and_deleted_with_expense(svc, db, tmp_path):
    from PIL import Image

    shot = tmp_path / "shared.png"
    Image.new("RGB", (540, 1200), "white").save(shot)
    r = parse_receipt(PHONEPE)
    p = svc.record_receipt(r.amount, r.payee_name, r.payee_vpa, r.upi_ref, r.when, None,
                           receipt_image=str(shot), receipts_dir=tmp_path / "receipts")
    from pathlib import Path

    assert p.receipt_path and Path(p.receipt_path).exists() and p.receipt_path.endswith(".jpg")
    svc.delete_expense(p.id)
    assert not Path(p.receipt_path).exists() and db.get_payment(p.id) is None
    # Adding it again works once the first copy was deleted.
    assert svc.record_receipt(r.amount, r.payee_name, r.payee_vpa, r.upi_ref, r.when, None).id


def test_rupee_sign_misread_by_ocr():
    r = parse_receipt("Transaction Successful\nPaid to\nAsma briyani king\nF1\nUTR: 634512345678")
    assert r.amount == Decimal("1.00") and r.payee_name == "Asma briyani king"
    r = parse_receipt("Completed\nZ 250\nTo: RAJU TEA STALL")
    assert r.amount == Decimal("250.00") and r.payee_name == "Raju Tea Stall"


def test_amount_is_the_tallest_number_on_the_screenshot():
    # The ₹ sign was dropped and many other numbers are on screen; the amount is the biggest text.
    text = "9:44\n70\nPaid to\nAsma briyani king\n4321\n150\nUPI transaction ID\n634512345678"
    layout = "\n".join(["20\t9:44", "20\t70", "28\tPaid to", "34\tAsma briyani king", "24\t4321",
                        "96\t150", "24\tUPI transaction ID", "26\t634512345678"])
    r = parse_receipt(text, layout)
    assert r.amount == Decimal("150.00") and r.amount_from == "size"


def test_tallest_line_needs_to_stand_out():
    layout = "30\t9:44\n30\t82\n30\tPaid to\n30\tShop\n30\t₹45"
    r = parse_receipt("9:44\n82\nPaid to\nShop\n₹45", layout)
    assert r.amount == Decimal("45.00") and r.amount_from == "text"    # all the same size: use text rules


def test_status_bar_numbers_ignored_without_layout():
    r = parse_receipt("9:44 5G\n70\nCompleted\nTo Priya S\n1,200\nUPI transaction ID: 634500001111")
    assert r.amount == Decimal("1200.00")


def test_rs_inside_a_word_is_not_an_amount():
    r = parse_receipt("Transfers 2\nPaid to\nCafe\n₹60")
    assert r.amount == Decimal("60.00")


def test_amount_with_tick_or_arrow():
    assert parse_receipt("Paid to\nCafe\n₹99 ✓").amount == Decimal("99.00")
    assert parse_receipt("Paid to\nCafe\nZ 250 >").amount == Decimal("250.00")


def test_amount_candidates_leave_out_refs_dates_and_status_bar():
    from emergerpay.core.receipt import amount_candidates

    text = ("9:44\n82\nTransaction Successful\n08:41 pm on 17 Dec 2026\nPaid to\nAsma briyani king\n"
            "Q338515422@ybl\nF1\nDebited from XXXXXXXX4321\nUTR: 634512345678\nBalance 2,340.50")
    c = amount_candidates(text)
    assert c[0] == Decimal("1.00")                      # misread ₹ sign ranks first
    assert Decimal("2340.50") in c
    for bad in ("82", "17", "2026", "8", "41", "4321", "634512345678", "338515422"):
        assert Decimal(bad) not in c, bad


def test_candidates_ordered_by_size_and_offered_when_amount_missing():
    from emergerpay.core.receipt import amount_candidates

    text = "Paid to\nCafe\n150\nOrder 23"
    layout = "28\tPaid to\n30\tCafe\n96\t150\n24\tOrder 23\n"
    assert amount_candidates(text, layout)[:2] == [Decimal("150.00"), Decimal("23.00")]
    r = parse_receipt("Paid to\nCafe\nOrder 23 items 4\nnothing big")
    assert r.amount is None or r.amount in (Decimal("23.00"), Decimal("4.00"))
    assert set(r.candidates) | {r.amount} >= {Decimal("23.00"), Decimal("4.00")}


def test_no_text_note():
    assert "No text could be read" in parse_receipt("").notes[0]


def test_amount_after_keyword():
    assert parse_receipt("Payment done\nJuice Point\nAmount paid 75 for order 12").amount == Decimal("75.00")
    assert parse_receipt("Total: 1,250.00\nTo Cafe").amount == Decimal("1250.00")
    assert parse_receipt("Debited from A/c XX4321\nSent to Cafe\n₹60").amount == Decimal("60.00")


# ------------------------- a real Google Pay receipt (dark theme, amount ₹1)
GPAY_DARK = """R
To RITHESH DEVIKA
+91 ••••• •5923
{amount}
Pay again
Completed
17 Dec 2026, 8:42 pm
City Union Bank 7471
UPI transaction ID
233400157004
To: Ms DEVIKA L
••••23-1@okaxis on Google Pay
From: Mr Rithesh Prabakaran (City Union Bank)
••••jr05@okaxis on Google Pay
Google transaction ID
CICAgIToOMj2Og
POWERED BY UPI
Google Pay"""


def _gpay(amount_line):
    return parse_receipt(GPAY_DARK.format(amount=amount_line))


def test_real_gpay_receipt_details():
    r = _gpay("₹1")
    assert r.amount == Decimal("1.00")
    assert r.payee_name == "Rithesh Devika"
    assert r.payee_vpa == ""                       # masked UPI IDs are not taken as the payee's ID
    assert r.upi_ref == "233400157004" and r.app == "Google Pay" and r.status == "success"
    assert r.when == datetime(2026, 12, 17, 20, 42)


def test_big_thin_one_read_as_a_letter():
    for misread in ("₹I", "₹l", "₹|", "<1", "< 1", "₹ I"):
        assert _gpay(misread).amount == Decimal("1.00"), misread
    assert _gpay("₹1OO").amount == Decimal("100.00")
    assert _gpay("Rs 2,5OO").amount == Decimal("2500.00")


def test_amount_missing_offers_no_masked_or_bank_numbers():
    r = _gpay("Pay again")                         # the recognizer skipped the amount entirely
    for bad in ("5923", "7471", "91", "233400157004", "2026", "17"):
        assert Decimal(bad) not in r.candidates and r.amount != Decimal(bad), bad


def test_tesseract_output_from_the_real_screenshot():
    # What Tesseract read from the user's screenshot, after EMerger's clean-up (inverted, enlarged).
    text = "To RITHESH DEVIKA\n+91 eeeee +5923\n<1\n© Completed\n17 Dec 2026, 8:42pm\nGEA ity Union Bank 7471\n" \
           "UPI transaction ID\n233400157004\nTo: Ms DEVIKA L\n++«23-1Bokaxis on Google Pay"
    r = parse_receipt(text)
    assert r.amount == Decimal("1.00") and r.payee_name == "Rithesh Devika" and r.upi_ref == "233400157004"


def test_words_are_not_turned_into_amounts():
    assert parse_receipt("Rs IOS app\nPaid to\nCafe\n₹45").amount == Decimal("45.00")
