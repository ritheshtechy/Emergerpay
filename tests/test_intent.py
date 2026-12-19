"""UPI intent building: what is actually sent to the user's UPI app."""
import sqlite3
from decimal import Decimal
from urllib.parse import parse_qsl, urlsplit

from emergerpay.core.storage import Storage
from emergerpay.core.upi import build_intent_uri, parse_upi_qr
from tests.conftest import MERCHANT_QR, PERSON_QR  # noqa: F401

SIGNED_QR = ("upi://pay?ver=01&mode=02&pa=shop.biz@ybl&pn=Shop%20Biz&tr=ORD123&mc=5411"
             "&mid=M1&msid=S1&mtid=T1&orgid=180001&sign=MEUCIQC+a/b=")


def q(uri):
    return dict(parse_qsl(urlsplit(uri).query, keep_blank_values=True))


def test_person_qr_sent_as_scanned_plus_amount():
    # Google Pay personal QRs carry extra fields (aid, mode...) that must survive.
    qr = "upi://pay?pa=priya.s@oksbi&pn=Priya%20S&aid=uGICAgID+x/Y=&mode=02"
    uri, tr = build_intent_uri(parse_upi_qr(qr), "100")
    assert uri == qr + "&am=100.00"
    assert tr == ""


def test_merchant_qr_gets_no_reference_note_or_currency_added():
    uri, tr = build_intent_uri(parse_upi_qr(MERCHANT_QR), Decimal("20"))
    assert uri == MERCHANT_QR + "&am=20.00"
    assert tr == ""


def test_signed_qr_passes_through_byte_for_byte():
    uri, tr = build_intent_uri(parse_upi_qr(SIGNED_QR), "75")
    assert uri == SIGNED_QR + "&am=75.00"
    assert "sign=MEUCIQC+a/b=" in uri            # '+' not turned into a space
    assert tr == "ORD123"                        # merchant's own order id kept


def test_qr_with_amount_is_not_changed_at_all():
    qr = "upi://pay?pa=cafe@okicici&pn=Cafe&mc=5812&tr=BILL-9&am=150&tn=Table%204&purpose=00"
    uri, tr = build_intent_uri(parse_upi_qr(qr), "150")
    assert uri == qr and tr == "BILL-9"


def test_saved_payee_without_qr_gets_minimal_link():
    from emergerpay.core.upi import UPIPayload

    uri, tr = build_intent_uri(UPIPayload(pa="a.b@okaxis", pn="A B"), "10")
    assert q(uri) == {"pa": "a.b@okaxis", "pn": "A B", "am": "10.00", "cu": "INR"} and tr == ""
    uri, _ = build_intent_uri(UPIPayload(pa="shop@ybl", pn="Shop", mc="5411"), "10")
    assert q(uri)["mc"] == "5411"


def test_service_records_sent_tr_and_matches_response(svc, db):
    scan = svc.scan(SIGNED_QR)
    intent = svc.create_pending(scan.payload, "75")
    p = db.get_payment(intent.payment.id)
    assert p.sent_tr == "ORD123" and p.raw_qr == SIGNED_QR and p.tr_ref.startswith("EMP")
    res = svc.handle_upi_result(p.id, "Status=SUCCESS&txnId=X1&txnRef=ORD123")
    assert res.status.is_paid


def test_p2p_response_without_ref_is_accepted(svc, db):
    intent = svc.create_pending(svc.scan(PERSON_QR).payload, "10")
    res = svc.handle_upi_result(intent.payment.id, "Status=SUCCESS&txnId=X1&txnRef=SOMETHING")
    assert res.status.is_paid


def test_retry_resends_original_signed_qr(svc, db):
    intent = svc.create_pending(svc.scan(SIGNED_QR).payload, "75")
    svc.handle_upi_result(intent.payment.id, "Status=FAILURE")
    again = svc.retry(intent.payment.id)
    assert "sign=MEUCIQC+a/b=" in again.uri and q(again.uri)["am"] == "75.00"


def test_migrates_v1_database(tmp_path):
    path = tmp_path / "old.db"
    c = sqlite3.connect(path)
    c.executescript("""
        CREATE TABLE payee (id INTEGER PRIMARY KEY, vpa TEXT NOT NULL UNIQUE, display_name TEXT DEFAULT '',
            mcc TEXT DEFAULT '', is_favorite INTEGER DEFAULT 0, last_category_id INTEGER, flagged INTEGER DEFAULT 0);
        CREATE TABLE payment (id INTEGER PRIMARY KEY, payee_id INTEGER NOT NULL, amount TEXT NOT NULL,
            currency TEXT DEFAULT 'INR', note TEXT DEFAULT '', tr_ref TEXT NOT NULL UNIQUE, status TEXT NOT NULL,
            upi_txn_id TEXT DEFAULT '', upi_app TEXT DEFAULT '', response_code TEXT DEFAULT '',
            failure_reason TEXT DEFAULT '', initiated_at TEXT NOT NULL, resolved_at TEXT,
            raw_qr_hash TEXT DEFAULT '', synced INTEGER DEFAULT 0);
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
        INSERT INTO meta VALUES ('schema', '1');
        INSERT INTO payee(id, vpa) VALUES (1, 'a.b@okaxis');
        INSERT INTO payment(payee_id, amount, tr_ref, status, initiated_at)
            VALUES (1, '5.00', 'EMPOLD', 'paid_unverified', '2026-12-01T10:00:00');
    """)
    c.commit()
    c.close()
    s = Storage(path)
    p = s.get_payment_by_ref("EMPOLD")
    assert p.amount == Decimal("5.00") and p.raw_qr == "" and p.sent_tr == ""
    assert s.get_setting("x") is None
    s.close()


def test_qr_only_merchants_recognised():
    from emergerpay.core.upi import is_qr_only_merchant

    for vpa in ("Q338515422@ybl", "q123456789@ybl", "paytmqr281005050101abcd@paytm", "bharatpe.0812345@fbpe"):
        assert is_qr_only_merchant(vpa), vpa
    for vpa in ("teastall@okaxis", "quickmart@ybl", "9876543210@ybl", "shop.biz@ybl"):
        assert not is_qr_only_merchant(vpa), vpa


def test_direct_payment_reason(svc, db):
    phonepe_small = "upi://pay?pa=Q338515422@ybl&pn=Asma%20briyani%20king&mc=5812&mode=02"
    assert svc.direct_payment_reason(parse_upi_qr(PERSON_QR)) == "person"
    assert svc.direct_payment_reason(parse_upi_qr(phonepe_small)) == "qr_only"
    merchant = parse_upi_qr(MERCHANT_QR)
    assert svc.direct_payment_reason(merchant) is None
    # A failed hand-off is remembered: next time pay inside the UPI app first.
    intent = svc.create_pending(merchant, "20")
    svc.handle_upi_result(intent.payment.id, "Status=FAILURE")
    assert svc.direct_payment_reason(parse_upi_qr(MERCHANT_QR)) == "declined_before"
