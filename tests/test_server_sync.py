import socket
import threading
import time

import pytest
import uvicorn

from emergerpay.core.storage import Storage
from emergerpay.core.sync import APIClient, APIError, OfflineError, cached_flagged, sync_now
from emergerpay.server.app import create_app
from emergerpay.server.sms import ConsoleSender
from tests.test_service import pay


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    sms = ConsoleSender()
    app = create_app(str(tmp_path_factory.mktemp("srv") / "s.db"), sms=sms, dev_otp=False)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()
    while not srv.started:
        time.sleep(0.02)
    yield f"http://127.0.0.1:{port}", sms
    srv.should_exit = True
    th.join(5)


def login(url, sms, mobile):
    c = APIClient(url)
    c.request_otp(mobile)
    code = sms.outbox[-1][1][:6]
    with pytest.raises(APIError, match="Incorrect"):
        c.verify_otp(mobile, "000000" if code != "000000" else "111111")
    c.verify_otp(mobile, code)
    return c


def test_otp_validation(server):
    url, _ = server
    with pytest.raises(APIError, match="valid 10-digit"):
        APIClient(url).request_otp("12345")
    with pytest.raises(APIError) as e:
        APIClient(url).pull()
    assert e.value.status == 401


def test_sync_roundtrip_and_restore(server, svc, db):
    url, sms = server
    client = login(url, sms, "9876543210")
    i1, _ = pay(svc, amount="42")
    svc.categorize(i1.payment.id, db.find_category("Groceries").id, tags=["weekly"])
    pay(svc, resp=None)
    out = sync_now(db, client)
    assert out["pushed"] == 2 and not db.unsynced_payments()

    # New phone: empty DB restores from server
    fresh = Storage(":memory:")
    assert sync_now(fresh, client)["restored"] == 2
    restored = fresh.get_payment_by_ref(i1.payment.tr_ref)
    assert restored.category_name == "Groceries" and str(restored.amount) == "42.00"
    assert fresh.get_expense(restored.id).tags == ["weekly"]


def test_flagged_threshold_and_delete(server, db):
    url, sms = server
    clients = [login(url, sms, m) for m in ("9000000001", "9000000002", "9000000003")]
    for c in clients[:2]:
        c.report("scam@ybl", "fake refund")
    assert clients[0].flagged() == []
    clients[2].report("SCAM@ybl")
    sync_now(db, clients[0])
    assert cached_flagged(db) == {"scam@ybl"}
    clients[0].delete_account()
    with pytest.raises(APIError):
        clients[0].pull()


def test_offline():
    with pytest.raises(OfflineError):
        APIClient("http://127.0.0.1:9", timeout=0.5).pull()
