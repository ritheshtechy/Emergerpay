import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from emergerpay.core.service import PaymentService  # noqa: E402
from emergerpay.core.storage import Storage  # noqa: E402


class Clock:
    def __init__(self, start=datetime(2026, 12, 10, 12, 0)):
        self.t = start

    def __call__(self):
        return self.t

    def advance(self, **kw):
        self.t += timedelta(**kw)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def db():
    s = Storage(":memory:")
    yield s
    s.close()


@pytest.fixture
def svc(db, clock):
    return PaymentService(db, clock=clock)


MERCHANT_QR = "upi://pay?pa=teastall@okaxis&pn=Raju%20Tea%20Stall&mc=5814&cu=INR"
FIXED_QR = "upi://pay?pa=store@ybl&pn=Big%20Store&am=249.50&cu=INR&mc=5411&tn=Order%2042"
PERSON_QR = "upi://pay?pa=priya.s@oksbi&pn=Priya"
