from decimal import Decimal

import pytest

from emergerpay.core.models import PaymentStatus as S
from emergerpay.core.service import PaymentService, WarningKind
from emergerpay.core.status import NextStep
from tests.conftest import FIXED_QR, MERCHANT_QR, PERSON_QR

OK = "Status=SUCCESS&txnId=AXI123&responseCode=00"


def pay(svc, qr=MERCHANT_QR, amount="20", resp=OK):
    scan = svc.scan(qr)
    intent = svc.create_pending(scan.payload, amount, "chai")
    res = svc.handle_upi_result(intent.payment.id, resp)
    return intent, res


def test_happy_path_categorize(svc, db):
    scan = svc.scan(MERCHANT_QR)
    intent = svc.create_pending(scan.payload, "20", "chai", upi_app="gpay")
    # Pending record exists BEFORE launching the UPI app (FR-11)
    assert db.get_payment(intent.payment.id).status is S.PENDING
    assert intent.uri == MERCHANT_QR + "&am=20.00"    # QR sent unchanged; our ref stays in our ledger
    res = svc.handle_upi_result(intent.payment.id, OK)
    assert res.next_step is NextStep.CATEGORIZE
    p = db.get_payment(intent.payment.id)
    assert p.status is S.PAID_UNVERIFIED and p.upi_txn_id == "AXI123" and p.resolved_at
    sug = svc.suggest_categories(p.id)
    assert sug.suggested.name == "Food & Dining" and sug.reason == "Based on merchant type"
    assert len(sug.chips) == 4 and sug.suggested in sug.chips
    svc.categorize(p.id, sug.suggested.id, tags=["office"])
    assert db.get_payment(p.id).category_name == "Food & Dining"
    # Next time, same payee suggestion wins over MCC
    groceries = db.find_category("Groceries")
    svc.categorize(p.id, groceries.id)
    intent2, _ = pay(svc, amount="15")
    assert svc.suggest_categories(intent2.payment.id).suggested.name == "Groceries"


def test_fixed_amount_locked(svc):
    scan = svc.scan(FIXED_QR)
    intent = svc.create_pending(scan.payload, "1", "")  # typed amount ignored
    assert intent.payment.amount == Decimal("249.50")
    assert intent.payment.note == "Order 42"
    assert any(w.blocking for w in svc.amount_warnings(scan.payload, Decimal("1")))


def test_failed_no_category_and_retry(svc, db):
    intent, res = pay(svc, resp="Status=FAILURE")
    assert res.next_step is NextStep.SHOW_FAILED
    with pytest.raises(ValueError):
        svc.categorize(intent.payment.id, 1)
    again = svc.retry(intent.payment.id)
    assert again.payment.amount == Decimal("20.00") and again.payment.id != intent.payment.id
    assert again.payment.tr_ref != intent.payment.tr_ref
    with pytest.raises(ValueError):
        svc.retry(again.payment.id)


def test_unknown_then_user_answers(svc, db):
    intent, res = pay(svc, resp=None)
    assert res.next_step is NextStep.ASK_USER
    assert [p.id for p in svc.open_payments()] == [intent.payment.id]
    assert svc.user_answer(intent.payment.id, "not_sure").status is S.PENDING
    assert svc.open_payments()
    svc.user_answer(intent.payment.id, "paid")
    assert not svc.open_payments()
    assert db.get_payment(intent.payment.id).status is S.PAID_UNVERIFIED


def test_draft_category_finalized_or_dropped(svc, db):
    intent, _ = pay(svc, resp=None)
    svc.categorize(intent.payment.id, db.find_category("Transport").id)
    assert db.get_expense(intent.payment.id).is_draft
    assert db.get_payment(intent.payment.id).category_id is None  # drafts not counted
    svc.user_answer(intent.payment.id, "paid")
    assert not db.get_expense(intent.payment.id).is_draft
    assert db.get_payment(intent.payment.id).category_name == "Transport"

    intent2, _ = pay(svc, resp=None, amount="5")
    svc.categorize(intent2.payment.id, db.find_category("Transport").id)
    svc.user_answer(intent2.payment.id, "failed")
    assert db.get_expense(intent2.payment.id) is None


def test_duplicate_scan_warning(svc, clock):
    pay(svc)
    clock.advance(seconds=60)
    assert svc.scan(MERCHANT_QR).duplicate_of is not None
    clock.advance(minutes=2)
    assert svc.scan(MERCHANT_QR).duplicate_of is None


def test_person_and_flagged_warnings(db, clock):
    svc = PaymentService(db, flagged_vpas={"Priya.S@oksbi"}, clock=clock)
    kinds = {w.kind for w in svc.scan(PERSON_QR).warnings}
    assert {WarningKind.PERSON_QR, WarningKind.FLAGGED_PAYEE} <= kinds
    payload = svc.scan(PERSON_QR).payload
    assert any(w.kind is WarningKind.HIGH_AMOUNT for w in svc.amount_warnings(payload, Decimal("15000")))


def test_uncategorized_and_refund(svc, db):
    intent, _ = pay(svc)
    svc.skip_category(intent.payment.id)
    assert [p.id for p in svc.uncategorized()] == [intent.payment.id]
    svc.mark_refunded(intent.payment.id)
    assert not svc.uncategorized()


def test_verified_from_pending_finalizes_draft(svc, db):
    intent, _ = pay(svc, resp=None)
    svc.categorize(intent.payment.id, db.find_category("Fuel").id)
    p = svc.mark_verified(intent.payment.id, "SMS1")
    assert p.status is S.PAID_VERIFIED and p.category_name == "Fuel"


def test_pay_saved_payee(svc, db):
    pay(svc)
    payee = db.find_payee("teastall@okaxis")
    db.set_payee_favorite(payee.id, True)
    assert db.list_payees(favorites_only=True)[0].vpa == "teastall@okaxis"
    intent = svc.pay_payee(payee.id, "30")
    assert intent.payment.amount == Decimal("30.00")


def test_search_and_filters(svc, db, clock):
    i1, _ = pay(svc, amount="20")
    svc.categorize(i1.payment.id, db.find_category("Food & Dining").id, note="morning chai")
    clock.advance(minutes=5)
    i2, _ = pay(svc, qr=FIXED_QR)
    assert len(db.list_payments(search="Raju")) == 1
    assert len(db.list_payments(search="morning")) == 1
    assert len(db.list_payments(min_amount=Decimal("100"))) == 1
    assert len(db.list_payments(category_id=db.find_category("Food & Dining").id)) == 1
    assert len(db.list_payments(statuses=[S.PAID_UNVERIFIED])) == 2


# ------------------------------------------------------------ cash + categories
def test_cash_expense_saved_with_category_and_reason(svc, db):
    food = db.find_category("Food & Dining")
    p = svc.record_cash("40", food.id, reason="  Tea   and snacks ")
    assert p.status is S.PAID_VERIFIED and p.upi_app == "Cash" and p.amount == Decimal("40.00")
    assert p.payee_name == "Cash" and p.category_id == food.id
    assert db.get_expense(p.id).note == "Tea and snacks"
    q = svc.record_cash("15", None, reason="Auto fare", paid_to="Ravi")
    assert q.payee_name == "Ravi" and q.id != p.id


def test_cash_expense_needs_a_valid_amount(svc):
    with pytest.raises(ValueError):
        svc.record_cash("", None)
    with pytest.raises(ValueError):
        svc.record_cash("-5", None)


def test_add_remove_restore_category(svc, db):
    cat = svc.add_category("  Pet   care ")
    assert cat.name == "Pet care" and cat in db.list_categories()
    with pytest.raises(ValueError):
        svc.add_category("pet CARE")          # already there
    with pytest.raises(ValueError):
        svc.add_category("   ")
    with pytest.raises(ValueError):
        svc.add_category("x" * 31)
    p = svc.record_cash("99", cat.id)
    svc.remove_category(cat.id)
    assert cat.id not in [c.id for c in db.list_categories()]
    assert svc._get(p.id).category_name == "Pet care"     # past expense keeps it
    back = svc.add_category("Pet care")                   # same name: restored, not duplicated
    assert back.id == cat.id and cat.id in [c.id for c in db.list_categories()]


def test_cannot_remove_the_last_category(svc, db):
    cats = db.list_categories()
    for c in cats[:-1]:
        svc.remove_category(c.id)
    with pytest.raises(ValueError):
        svc.remove_category(cats[-1].id)
