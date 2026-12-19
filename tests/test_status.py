import pytest

from emergerpay.core.models import PaymentStatus as S
from emergerpay.core.status import NextStep as N
from emergerpay.core.status import UserAnswer, resolve_upi_result, resolve_user_answer


@pytest.mark.parametrize("resp, status, step", [
    ("Status=SUCCESS&txnId=T1&responseCode=00", S.PAID_UNVERIFIED, N.CATEGORIZE),
    ("Status=SUCCESS", S.UNKNOWN, N.ASK_USER),                # no txn id
    ("Status=FAILURE&responseCode=ZM", S.FAILED, N.SHOW_FAILED),
    ("status=cancelled", S.FAILED, N.SHOW_FAILED),
    ("Status=SUBMITTED&txnId=T1", S.UNKNOWN, N.ASK_USER),
    ("", S.UNKNOWN, N.ASK_USER),
    (None, S.UNKNOWN, N.ASK_USER),
    ({"Status": "Success", "txnId": "T9"}, S.PAID_UNVERIFIED, N.CATEGORIZE),
])
def test_rules(resp, status, step):
    r = resolve_upi_result(resp)
    assert (r.status, r.next_step) == (status, step)


def test_ios_always_asks():
    assert resolve_upi_result("Status=SUCCESS&txnId=1", platform="ios").next_step is N.ASK_USER


def test_mismatched_ref_asks():
    r = resolve_upi_result("Status=SUCCESS&txnId=1&txnRef=OTHER", expected_tr_ref="MINE")
    assert r.status is S.UNKNOWN


def test_user_answers():
    assert resolve_user_answer(UserAnswer.PAID).status is S.PAID_UNVERIFIED
    assert resolve_user_answer(UserAnswer.FAILED).status is S.FAILED
    assert resolve_user_answer(UserAnswer.NOT_SURE).status is S.PENDING
