"""EMerger backend (FastAPI): login by mobile OTP, backup/sync of the expense
ledger, and DPDP data export / deletion. It never touches money.

Run (development):
    EMP_ENV=development EMP_DEV_OTP=1 uvicorn emergerpay.server.app:create_app --factory

Production (EMP_ENV=production, the default) refuses to start with settings
that are unsafe on the internet: the console SMS sender (logs codes), the
dev OTP shortcut (returns codes in responses). It also hides the API docs
and adds rate limits, request-size limits and security headers. See
SECURITY.md for the go-live checklist.

Environment:
    EMP_ENV                 production (default) | development
    EMP_DB                  path to the SQLite database
    EMP_DEV_OTP=1           development only: return the OTP in the response
    EMP_SMS_PROVIDER        console (development) | msg91 (see sms.py)
    EMP_OTP_DAILY_CAP       whole-server cap on OTP SMS per day (default 2000)
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import threading
import time
from collections import defaultdict, deque
from contextlib import contextmanager
from datetime import datetime
from typing import Iterator, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from .sms import SMSError, SMSSender, get_sms_sender

OTP_TTL = 300
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_SECONDS = 30
TOKEN_TTL = 60 * 60 * 24 * 90
MAX_SESSIONS_PER_USER = 10
MOBILE_RE = re.compile(r"^[6-9]\d{9}$")

# Abuse limits (per mobile number / per client IP / whole server).
OTP_PER_MOBILE_HOUR, OTP_PER_MOBILE_DAY = 5, 10
OTP_PER_IP_HOUR, OTP_PER_IP_DAY = 20, 100
VERIFY_FAILS_PER_MOBILE_HOUR = 10
VERIFY_PER_IP_HOUR = 60
REQUESTS_PER_IP_MINUTE = 240
MAX_BODY_BYTES = 1_000_000
MAX_RECORDS_PER_PUSH = 500
MAX_RECORDS_PER_USER = 50_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, mobile TEXT UNIQUE NOT NULL, name TEXT DEFAULT '',
    created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS otps (mobile TEXT PRIMARY KEY, code_hash TEXT NOT NULL, salt TEXT NOT NULL,
    expires_at INTEGER NOT NULL, attempts INTEGER DEFAULT 0, sent_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS otp_sends (mobile TEXT NOT NULL, ip TEXT NOT NULL, sent_at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS ix_otp_sends_time ON otp_sends(sent_at);
CREATE TABLE IF NOT EXISTS verify_fails (mobile TEXT NOT NULL, ip TEXT NOT NULL, at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tokens (token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS payments (user_id INTEGER NOT NULL, tr_ref TEXT NOT NULL, payee_vpa TEXT NOT NULL,
    payee_name TEXT DEFAULT '', amount TEXT NOT NULL, status TEXT NOT NULL, note TEXT DEFAULT '',
    upi_txn_id TEXT DEFAULT '', upi_app TEXT DEFAULT '', initiated_at TEXT NOT NULL, resolved_at TEXT,
    category TEXT DEFAULT '', expense_note TEXT DEFAULT '', tags TEXT DEFAULT '', business INTEGER DEFAULT 0,
    raw_qr_hash TEXT DEFAULT '', updated_at INTEGER NOT NULL, PRIMARY KEY (user_id, tr_ref));
DROP TABLE IF EXISTS reports;
"""


class DB:
    def __init__(self, path: str):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.tx() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self.lock:
            try:
                yield self.conn
                self.conn.commit()
            except Exception:
                self.conn.rollback()
                raise


def _h(value: str, salt: str = "") -> str:
    return hashlib.sha256((salt + value).encode()).hexdigest()


class RateLimiter:
    """In-memory sliding window per key (one server process; resets on restart)."""

    def __init__(self) -> None:
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key: str, limit: int, window: float, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        with self.lock:
            q = self.hits[key]
            while q and q[0] <= now - window:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            if len(self.hits) > 100_000:   # never grow without bound
                for k in [k for k, v in self.hits.items() if not v][:50_000]:
                    del self.hits[k]
            return True


# ------------------------------------------------------------------ schemas
def _clean_text(v: str) -> str:
    """Single line, no control characters."""
    return "".join(ch for ch in " ".join(str(v).split()) if ch.isprintable())


class OTPRequest(BaseModel):
    mobile: str = Field(max_length=20)

    @field_validator("mobile")
    @classmethod
    def _mobile(cls, v: str) -> str:
        v = re.sub(r"\D", "", v)
        if len(v) == 12 and v.startswith("91"):
            v = v[2:]
        if not MOBILE_RE.match(v):
            raise ValueError("Enter a valid 10-digit Indian mobile number")
        return v


class OTPVerify(OTPRequest):
    otp: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")
    name: str = Field(default="", max_length=60)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return _clean_text(v)


Status = Literal["pending", "paid_unverified", "paid_verified", "failed", "unknown", "refunded"]
_ISO = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,6})?)?([+-]\d{2}:\d{2}|Z)?$"


class PaymentRecord(BaseModel):
    tr_ref: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9._\-]+$")
    payee_vpa: str = Field(max_length=120)
    payee_name: str = Field(default="", max_length=100)
    amount: str = Field(pattern=r"^\d{1,7}(\.\d{1,2})?$")
    status: Status
    note: str = Field(default="", max_length=100)
    upi_txn_id: str = Field(default="", max_length=40)
    upi_app: str = Field(default="", max_length=40)
    initiated_at: str = Field(max_length=40, pattern=_ISO)
    resolved_at: str | None = Field(default=None, max_length=40, pattern=_ISO)
    category: str = Field(default="", max_length=40)
    expense_note: str = Field(default="", max_length=100)
    tags: list[str] = Field(default=[], max_length=10)
    business: bool = False
    raw_qr_hash: str = Field(default="", max_length=64)

    @field_validator("payee_vpa", "payee_name", "note", "upi_txn_id", "upi_app", "category", "expense_note")
    @classmethod
    def _text(cls, v: str) -> str:
        return _clean_text(v)

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        out = [_clean_text(t)[:30] for t in v]
        return [t.replace(";", ",") for t in out if t]


def create_app(db_path: str | None = None, sms: SMSSender | None = None, dev_otp: bool | None = None,
               env: str | None = None) -> FastAPI:
    env = (env or os.environ.get("EMP_ENV", "production")).lower()
    production = env != "development"
    sender = sms or get_sms_sender()
    show_otp = dev_otp if dev_otp is not None else os.environ.get("EMP_DEV_OTP") == "1"
    if production:
        # Fail closed: these would leak login codes on a public server.
        if show_otp:
            raise RuntimeError("EMP_DEV_OTP must not be used in production")
        if not getattr(sender, "production_safe", False):
            raise RuntimeError("Configure a real SMS provider (EMP_SMS_PROVIDER=msg91) for production; "
                               "the console sender writes login codes to the logs")
    otp_daily_cap = int(os.environ.get("EMP_OTP_DAILY_CAP", "2000"))
    db = DB(db_path or os.environ.get("EMP_DB", "emergerpay_server.db"))
    limiter = RateLimiter()

    app = FastAPI(title="EMerger API", version="0.3", docs_url=None if production else "/docs",
                  redoc_url=None, openapi_url=None if production else "/openapi.json")
    app.state.db = db
    app.state.limiter = limiter

    # ------------------------------------------------------- middleware
    @app.middleware("http")
    async def guard(request: Request, call_next):
        ip = request.client.host if request.client else "?"
        if not limiter.allow(f"req:{ip}", REQUESTS_PER_IP_MINUTE, 60):
            return JSONResponse({"detail": "Too many requests. Please slow down."}, status_code=429)
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            length = request.headers.get("content-length")
            if length is None and request.method != "DELETE":
                return JSONResponse({"detail": "Content-Length required"}, status_code=411)
            if length is not None and (not length.isdigit() or int(length) > MAX_BODY_BYTES):
                return JSONResponse({"detail": "Request too large"}, status_code=413)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        if production:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    def client_ip(request: Request) -> str:
        return request.client.host if request.client else "?"

    def current_user(authorization: str = Header(default="")) -> int:
        token = authorization.removeprefix("Bearer ").strip()
        if not token or len(token) > 200:
            raise HTTPException(401, "Please log in again.")
        with db.tx() as c:
            row = c.execute("SELECT user_id, expires_at FROM tokens WHERE token_hash=?", (_h(token),)).fetchone()
        if not row or row["expires_at"] < time.time():
            raise HTTPException(401, "Session expired. Please log in again.")
        return row["user_id"]

    # ----------------------------------------------------------- routes
    @app.get("/health")
    def health() -> dict:
        return {"ok": True}

    @app.post("/auth/otp/request")
    def otp_request(body: OTPRequest, request: Request) -> dict:
        now = int(time.time())
        ip = client_ip(request)
        with db.tx() as c:
            c.execute("DELETE FROM otp_sends WHERE sent_at < ?", (now - 86400,))
            row = c.execute("SELECT sent_at FROM otps WHERE mobile=?", (body.mobile,)).fetchone()
            if row and now - row["sent_at"] < OTP_RESEND_SECONDS:
                raise HTTPException(429, f"Please wait {OTP_RESEND_SECONDS - (now - row['sent_at'])}s before retrying")

            def sends(where: str, arg, since: int) -> int:
                return c.execute(f"SELECT COUNT(*) FROM otp_sends WHERE {where} AND sent_at >= ?",  # nosec B608
                                 (arg, since)).fetchone()[0]

            if sends("mobile=?", body.mobile, now - 3600) >= OTP_PER_MOBILE_HOUR or \
                    sends("mobile=?", body.mobile, now - 86400) >= OTP_PER_MOBILE_DAY:
                raise HTTPException(429, "Too many codes requested for this number. Try again later.")
            if sends("ip=?", ip, now - 3600) >= OTP_PER_IP_HOUR or sends("ip=?", ip, now - 86400) >= OTP_PER_IP_DAY:
                raise HTTPException(429, "Too many requests. Try again later.")
            if c.execute("SELECT COUNT(*) FROM otp_sends WHERE sent_at >= ?", (now - 86400,)).fetchone()[0] \
                    >= otp_daily_cap:
                raise HTTPException(503, "Login codes are temporarily unavailable. Try again later.")
            code = f"{secrets.randbelow(10**6):06d}"
            salt = secrets.token_hex(16)
            c.execute("INSERT OR REPLACE INTO otps(mobile, code_hash, salt, expires_at, attempts, sent_at)"
                      " VALUES (?,?,?,?,0,?)", (body.mobile, _h(code, salt), salt, now + OTP_TTL, now))
            c.execute("INSERT INTO otp_sends VALUES (?,?,?)", (body.mobile, ip, now))
        try:
            sender.send_otp(body.mobile, code)
        except SMSError:
            with db.tx() as c:
                c.execute("DELETE FROM otps WHERE mobile=?", (body.mobile,))
            raise HTTPException(503, "Couldn't send the code right now. Please try again.")
        resp = {"sent": True, "expires_in": OTP_TTL}
        if show_otp:
            resp["dev_otp"] = code
        return resp

    @app.post("/auth/otp/verify")
    def otp_verify(body: OTPVerify, request: Request) -> dict:
        now = int(time.time())
        ip = client_ip(request)
        if not limiter.allow(f"verify:{ip}", VERIFY_PER_IP_HOUR, 3600):
            raise HTTPException(429, "Too many attempts. Try again later.")
        with db.tx() as c:
            c.execute("DELETE FROM verify_fails WHERE at < ?", (now - 3600,))
            fails = c.execute("SELECT COUNT(*) FROM verify_fails WHERE mobile=? AND at >= ?",
                              (body.mobile, now - 3600)).fetchone()[0]
            if fails >= VERIFY_FAILS_PER_MOBILE_HOUR:
                raise HTTPException(429, "Too many wrong codes. Try again in an hour.")
            row = c.execute("SELECT * FROM otps WHERE mobile=?", (body.mobile,)).fetchone()
            if not row or row["expires_at"] < now:
                raise HTTPException(400, "Code expired. Request a new one.")
            if row["attempts"] >= OTP_MAX_ATTEMPTS:
                raise HTTPException(429, "Too many attempts. Request a new code.")
            correct = hmac.compare_digest(row["code_hash"], _h(body.otp, row["salt"]))
            if not correct:
                # Count the failure and commit it. Raising inside this block would
                # roll the counters back, so the error is raised after the commit.
                c.execute("UPDATE otps SET attempts=attempts+1 WHERE mobile=?", (body.mobile,))
                c.execute("INSERT INTO verify_fails VALUES (?,?,?)", (body.mobile, ip, now))
        if not correct:
            raise HTTPException(400, "Incorrect code")
        with db.tx() as c:
            c.execute("DELETE FROM otps WHERE mobile=?", (body.mobile,))
            user = c.execute("SELECT * FROM users WHERE mobile=?", (body.mobile,)).fetchone()
            if user is None:
                uid = c.execute("INSERT INTO users(mobile, name, created_at) VALUES (?,?,?)",
                                (body.mobile, body.name, now)).lastrowid
            else:
                uid = user["id"]
            token = secrets.token_urlsafe(32)
            c.execute("DELETE FROM tokens WHERE expires_at < ?", (now,))
            c.execute("INSERT INTO tokens VALUES (?,?,?)", (_h(token), uid, now + TOKEN_TTL))
            # Keep at most MAX_SESSIONS_PER_USER sessions: drop the oldest.
            c.execute("DELETE FROM tokens WHERE user_id=? AND token_hash NOT IN (SELECT token_hash FROM tokens"
                      " WHERE user_id=? ORDER BY expires_at DESC LIMIT ?)", (uid, uid, MAX_SESSIONS_PER_USER))
        return {"token": token, "user_id": uid, "mobile": body.mobile}

    @app.post("/auth/logout")
    def logout(authorization: str = Header(default=""), uid: int = Depends(current_user)) -> dict:
        with db.tx() as c:
            c.execute("DELETE FROM tokens WHERE token_hash=?", (_h(authorization.removeprefix("Bearer ").strip()),))
        return {"ok": True}

    @app.get("/me")
    def me(uid: int = Depends(current_user)) -> dict:
        with db.tx() as c:
            u = c.execute("SELECT id, mobile, name, created_at FROM users WHERE id=?", (uid,)).fetchone()
        if u is None:
            raise HTTPException(401, "Please log in again.")
        return dict(u)

    @app.post("/sync/payments")
    def push_payments(records: list[PaymentRecord], uid: int = Depends(current_user)) -> dict:
        if len(records) > MAX_RECORDS_PER_PUSH:
            raise HTTPException(413, f"Send at most {MAX_RECORDS_PER_PUSH} records at a time")
        now = int(time.time())
        with db.tx() as c:
            have = c.execute("SELECT COUNT(*) FROM payments WHERE user_id=?", (uid,)).fetchone()[0]
            if have + len(records) > MAX_RECORDS_PER_USER:
                raise HTTPException(413, "Backup limit reached")
            for r in records:
                for stamp in (r.initiated_at, r.resolved_at):
                    if stamp:
                        try:
                            datetime.fromisoformat(stamp.replace("Z", "+00:00"))
                        except ValueError:
                            raise HTTPException(422, "Invalid date") from None
                c.execute(
                    "INSERT INTO payments VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
                    " ON CONFLICT(user_id, tr_ref) DO UPDATE SET status=excluded.status,"
                    " upi_txn_id=excluded.upi_txn_id, upi_app=excluded.upi_app, resolved_at=excluded.resolved_at,"
                    " note=excluded.note, category=excluded.category, expense_note=excluded.expense_note,"
                    " tags=excluded.tags, business=excluded.business, updated_at=excluded.updated_at",
                    (uid, r.tr_ref, r.payee_vpa, r.payee_name, r.amount, r.status, r.note, r.upi_txn_id, r.upi_app,
                     r.initiated_at, r.resolved_at, r.category, r.expense_note, ";".join(r.tags), int(r.business),
                     r.raw_qr_hash, now),
                )
        return {"accepted": [r.tr_ref for r in records]}

    @app.get("/sync/payments")
    def pull_payments(since: int = 0, uid: int = Depends(current_user)) -> list[dict]:
        with db.tx() as c:
            rows = c.execute("SELECT * FROM payments WHERE user_id=? AND updated_at>=? ORDER BY initiated_at",
                             (uid, max(0, since))).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d.pop("user_id")
            d["tags"] = [t for t in d["tags"].split(";") if t]
            d["business"] = bool(d["business"])
            out.append(d)
        return out

    @app.get("/me/export")
    def export_me(uid: int = Depends(current_user)) -> dict:
        return {"user": me(uid), "payments": pull_payments(0, uid)}

    @app.delete("/me")
    def delete_me(uid: int = Depends(current_user)) -> dict:
        """DPDP Act: erase all personal data on request."""
        with db.tx() as c:
            user = c.execute("SELECT mobile FROM users WHERE id=?", (uid,)).fetchone()
            c.execute("DELETE FROM payments WHERE user_id=?", (uid,))
            c.execute("DELETE FROM tokens WHERE user_id=?", (uid,))
            if user is not None:
                for table in ("otps", "otp_sends", "verify_fails"):
                    c.execute(f"DELETE FROM {table} WHERE mobile=?", (user["mobile"],))  # nosec B608: fixed names
            c.execute("DELETE FROM users WHERE id=?", (uid,))
        return {"deleted": True}

    return app
