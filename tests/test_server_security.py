"""Security behaviour of the public backend."""
import pytest
from fastapi.testclient import TestClient

from emergerpay.server import app as srv
from emergerpay.server.sms import ConsoleSender, MSG91Sender, SMSError


class FakeSMS:
    production_safe = True

    def __init__(self):
        self.codes = {}

    def send_otp(self, mobile, code):
        self.codes[mobile] = code


def make(tmp_path, env="production", **kw):
    sms = kw.pop("sms", FakeSMS())
    app = srv.create_app(str(tmp_path / "s.db"), sms=sms, env=env, **kw)
    return TestClient(app), sms


def login(client, sms, mobile="9876543210"):
    assert client.post("/auth/otp/request", json={"mobile": mobile}).status_code == 200
    r = client.post("/auth/otp/verify", json={"mobile": mobile, "otp": sms.codes[mobile]})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}


# ------------------------------------------------------------ fail closed
def test_production_refuses_console_sms_and_dev_otp(tmp_path):
    with pytest.raises(RuntimeError, match="SMS provider"):
        srv.create_app(str(tmp_path / "a.db"), sms=ConsoleSender(), env="production")
    with pytest.raises(RuntimeError, match="EMP_DEV_OTP"):
        srv.create_app(str(tmp_path / "b.db"), sms=FakeSMS(), env="production", dev_otp=True)


def test_production_is_the_default(tmp_path, monkeypatch):
    monkeypatch.delenv("EMP_ENV", raising=False)
    with pytest.raises(RuntimeError):
        srv.create_app(str(tmp_path / "c.db"), sms=ConsoleSender())


def test_msg91_needs_credentials():
    with pytest.raises(SMSError):
        MSG91Sender("", "")


def test_production_hides_docs_and_never_returns_the_code(tmp_path):
    client, sms = make(tmp_path)
    assert client.get("/docs").status_code == 404 and client.get("/openapi.json").status_code == 404
    r = client.post("/auth/otp/request", json={"mobile": "9876543210"})
    assert "dev_otp" not in r.json()


def test_security_headers(tmp_path):
    client, _ = make(tmp_path)
    h = client.get("/health").headers
    assert h["x-content-type-options"] == "nosniff" and h["cache-control"] == "no-store"
    assert "max-age" in h["strict-transport-security"] and h["x-frame-options"] == "DENY"


# --------------------------------------------------------- OTP abuse
def test_otp_limits_per_number(tmp_path, monkeypatch):
    client, sms = make(tmp_path)
    t = [1_000_000]
    monkeypatch.setattr(srv.time, "time", lambda: t[0])
    ok = 0
    for _ in range(8):
        r = client.post("/auth/otp/request", json={"mobile": "9876543210"})
        ok += r.status_code == 200
        t[0] += 31                         # past the 30 s resend wait each time
    assert ok == srv.OTP_PER_MOBILE_HOUR   # then "too many codes for this number"


def test_five_wrong_tries_kill_the_code(tmp_path):
    """Each code allows 5 tries; the right code after that is refused (counters must persist)."""
    client, sms = make(tmp_path)
    client.post("/auth/otp/request", json={"mobile": "9876543210"})
    for _ in range(5):
        assert client.post("/auth/otp/verify", json={"mobile": "9876543210", "otp": "000000"}).status_code == 400
    r = client.post("/auth/otp/verify", json={"mobile": "9876543210", "otp": sms.codes["9876543210"]})
    assert r.status_code == 429


def test_otp_limits_per_ip_and_daily_cap(tmp_path, monkeypatch):
    client, sms = make(tmp_path)
    codes = [client.post("/auth/otp/request", json={"mobile": f"98765{i:05d}"}).status_code for i in range(25)]
    assert codes.count(200) == srv.OTP_PER_IP_HOUR and codes[-1] == 429
    monkeypatch.setenv("EMP_OTP_DAILY_CAP", "2")
    client2, _ = make(tmp_path / ".." / "x", env="production") if False else make_cap(tmp_path)
    r = [client2.post("/auth/otp/request", json={"mobile": f"91234{i:05d}"}).status_code for i in range(3)]
    assert r == [200, 200, 503]


def make_cap(tmp_path):
    d = tmp_path / "cap"
    d.mkdir()
    return make(d)


def test_wrong_codes_lock_the_number(tmp_path, monkeypatch):
    client, sms = make(tmp_path)
    t = [2_000_000]
    monkeypatch.setattr(srv.time, "time", lambda: t[0])
    for _ in range(3):                     # 3 codes x 5 wrong tries = past the hourly limit
        client.post("/auth/otp/request", json={"mobile": "9876543210"})
        for _ in range(5):
            client.post("/auth/otp/verify", json={"mobile": "9876543210", "otp": "000000"})
        t[0] += 31
    client.post("/auth/otp/request", json={"mobile": "9876543210"})
    good = sms.codes["9876543210"]
    r = client.post("/auth/otp/verify", json={"mobile": "9876543210", "otp": good})
    assert r.status_code == 429 and "hour" in r.json()["detail"]


def test_otp_must_be_six_digits(tmp_path):
    client, _ = make(tmp_path)
    assert client.post("/auth/otp/verify", json={"mobile": "9876543210", "otp": "12a456"}).status_code == 422


# ------------------------------------------------------------- input
RECORD = {"tr_ref": "RCP1", "payee_vpa": "a.b@ybl", "payee_name": "Shop", "amount": "10.00", "status": "paid_verified",
          "initiated_at": "2026-12-17T20:41:00"}


def test_sync_rejects_bad_records(tmp_path):
    client, sms = make(tmp_path)
    auth = login(client, sms)
    bad = [dict(RECORD, amount="1e9"), dict(RECORD, status="hacked"), dict(RECORD, payee_name="x" * 500),
           dict(RECORD, tr_ref="a b;DROP"), dict(RECORD, initiated_at="yesterday"), dict(RECORD, tags=["t"] * 20)]
    for rec in bad:
        assert client.post("/sync/payments", json=[rec], headers=auth).status_code == 422, rec
    r = client.post("/sync/payments", json=[dict(RECORD, payee_name="Shop\x00\nName", tags=["a;b"])], headers=auth)
    assert r.status_code == 200
    got = client.get("/sync/payments", headers=auth).json()[0]
    assert got["payee_name"] == "Shop Name" and got["tags"] == ["a,b"]


def test_size_limits(tmp_path):
    client, sms = make(tmp_path)
    auth = login(client, sms)
    many = [dict(RECORD, tr_ref=f"R{i}") for i in range(srv.MAX_RECORDS_PER_PUSH + 1)]
    assert client.post("/sync/payments", json=many, headers=auth).status_code == 413
    big = b"[" + b" " * (srv.MAX_BODY_BYTES + 10) + b"]"
    r = client.post("/sync/payments", content=big, headers={**auth, "Content-Type": "application/json"})
    assert r.status_code == 413


def test_auth_required_and_sessions_capped(tmp_path, monkeypatch):
    monkeypatch.setattr(srv, "OTP_PER_MOBILE_DAY", 100)   # this test logs in 12 times
    monkeypatch.setattr(srv, "OTP_PER_MOBILE_HOUR", 100)
    client, sms = make(tmp_path)
    assert client.get("/sync/payments").status_code == 401
    assert client.get("/sync/payments", headers={"Authorization": "Bearer nope"}).status_code == 401
    t = [3_000_000]
    monkeypatch.setattr(srv.time, "time", lambda: t[0])
    tokens = []
    for _ in range(srv.MAX_SESSIONS_PER_USER + 2):
        tokens.append(login(client, sms))
        t[0] += 400                        # stay under the per-number hourly limit
    assert client.get("/me", headers=tokens[0]).status_code == 401     # oldest session dropped
    assert client.get("/me", headers=tokens[-1]).status_code == 200


def test_reporting_endpoints_removed(tmp_path):
    client, sms = make(tmp_path)
    auth = login(client, sms)
    assert client.post("/reports", json={"vpa": "x@ybl"}, headers=auth).status_code in (404, 405)
    assert client.get("/flagged", headers=auth).status_code == 404


def test_delete_account_removes_everything(tmp_path):
    client, sms = make(tmp_path)
    auth = login(client, sms)
    client.post("/sync/payments", json=[RECORD], headers=auth)
    assert client.delete("/me", headers=auth).json() == {"deleted": True}
    db = client.app.state.db
    with db.tx() as c:
        for table in ("users", "payments", "tokens", "otps", "otp_sends"):
            assert c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table
