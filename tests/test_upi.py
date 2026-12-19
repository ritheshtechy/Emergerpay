from decimal import Decimal
from urllib.parse import parse_qs, urlsplit

import pytest

from emergerpay.core.upi import (
    QRParseError, build_pay_uri, clean_note, format_inr, is_valid_vpa, new_tr_ref, parse_amount,
    parse_upi_qr, parse_upi_response,
)
from tests.conftest import FIXED_QR, MERCHANT_QR, PERSON_QR


def test_parse_merchant_qr():
    p = parse_upi_qr(MERCHANT_QR)
    assert p.pa == "teastall@okaxis" and p.pn == "Raju Tea Stall" and p.mc == "5814"
    assert p.is_merchant and not p.amount_locked


def test_parse_fixed_amount_locks():
    p = parse_upi_qr(FIXED_QR)
    assert p.am == Decimal("249.50") and p.amount_locked and p.tn == "Order 42"


def test_person_qr():
    assert not parse_upi_qr(PERSON_QR).is_merchant


def test_case_insensitive_keys_and_extras():
    p = parse_upi_qr("UPI://pay?PA=a.b@okhdfc&PN=X&sign=abc")
    assert p.pa == "a.b@okhdfc" and p.extra == {"sign": "abc"}


@pytest.mark.parametrize("bad, msg", [
    ("", "Empty"),
    ("https://example.com", "not a UPI"),
    ("upi://pay?pn=NoVpa", "missing the payee"),
    ("upi://pay?pa=notavpa", "Invalid UPI ID"),
    ("upi://pay?pa=a@b&cu=USD", "Invalid UPI ID"),
    ("upi://pay?pa=ab@okaxis&cu=USD", "Unsupported currency"),
    ("upi://pay?pa=ab@okaxis&am=-5", "invalid amount"),
    ("upi://mandate?pa=ab@okaxis", "mandate"),
    ("upi://collect?pa=ab@okaxis", "Unsupported"),
])
def test_rejects_bad_qr(bad, msg):
    with pytest.raises(QRParseError, match=msg):
        parse_upi_qr(bad)


def test_vpa_validation():
    assert is_valid_vpa("9876543210@paytm")
    assert not is_valid_vpa("@okaxis") and not is_valid_vpa("abc") and not is_valid_vpa("a b@x")


@pytest.mark.parametrize("raw, ok", [("10", "10.00"), ("1,000.5", "1000.50"), ("0.01", "0.01")])
def test_parse_amount_ok(raw, ok):
    assert parse_amount(raw) == Decimal(ok)


@pytest.mark.parametrize("raw", ["", "0", "-1", "abc", "1.234", "nan", "inf", "2000000"])
def test_parse_amount_bad(raw):
    with pytest.raises(ValueError):
        parse_amount(raw)


def test_format_inr_indian_grouping():
    assert format_inr(Decimal("1234567.8")) == "₹12,34,567.80"
    assert format_inr(Decimal("999")) == "₹999.00"
    assert format_inr(Decimal("100000")) == "₹1,00,000.00"


def test_clean_note_truncates():
    assert len(clean_note("x" * 80)) == 50
    assert clean_note("a\n b") == "a b"


def test_build_pay_uri_roundtrip():
    tr = new_tr_ref()
    assert len(tr) <= 35 and tr.isalnum()
    uri = build_pay_uri("shop@okaxis", "Shop & Co", Decimal("20"), tr, note="Tea", mc="5814")
    q = parse_qs(urlsplit(uri).query)
    assert uri.startswith("upi://pay?")
    assert q["pa"] == ["shop@okaxis"] and q["pn"] == ["Shop & Co"] and q["am"] == ["20.00"]
    assert q["tr"] == [tr] and q["cu"] == ["INR"] and q["mc"] == ["5814"]
    again = parse_upi_qr(uri)
    assert again.pa == "shop@okaxis" and again.am == Decimal("20.00")


def test_ios_scheme():
    assert build_pay_uri("a.b@ybl", "A", Decimal(1), "T1", scheme="phonepe").startswith("phonepe://pay?")
    assert build_pay_uri("a.b@ybl", "A", Decimal(1), "T1", scheme="gpay").startswith("gpay://upi/pay?")


def test_parse_upi_response():
    r = parse_upi_response("txnId=AX1&responseCode=00&Status=SUCCESS&txnRef=EMP1")
    assert r == {"txnid": "AX1", "responsecode": "00", "status": "SUCCESS", "txnref": "EMP1"}
    assert parse_upi_response(None) == {}
