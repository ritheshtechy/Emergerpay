"""EMerger Pay backend (FastAPI).

Responsibilities (the server never touches money):
  * Mobile + OTP login (FR-1)
  * Server-side copy of payment records and expenses (FR-11, sync)
  * Community report list of suspicious payees (FR-7)
  * DPDP: export and delete-my-data

Run:  uvicorn emergerpay.server.app:create_app --factory --reload
Env:  EMP_DB=path/to/server.db   EMP_DEV_OTP=1 (return OTP in response; dev only)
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
from contextlib import contextmanager
from typing import Iterator

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field, field_validator

from .sms import SMSSender, get_sms_sender

OTP_TTL = 300
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_SECONDS = 30
TOKEN_TTL = 60 * 60 * 24 * 90
FLAG_THRESHOLD = 3
MOBILE_RE = re.compile(r"^[6-9]\d{9}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, mobile TEXT UNIQUE NOT NULL, name TEXT DEFAULT '',
    created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS otps (mobile TEXT PRIMARY KEY, code_hash TEXT NOT NULL, salt TEXT NOT NULL,
    expires_at INTEGER NOT NULL, attempts INTEGER DEFAULT 0, sent_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tokens (token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS payments (user_id INTEGER NOT NULL, tr_ref TEXT NOT NULL, payee_vpa TEXT NOT NULL,
    payee_name TEXT DEFAULT '', amount TEXT NOT NULL, status TEXT NOT NULL, note TEXT DEFAULT '',
    upi_txn_id TEXT DEFAULT '', upi_app TEXT DEFAULT '', initiated_at TEXT NOT NULL, resolved_at TEXT,
    category TEXT DEFAULT '', expense_note TEXT DEFAULT '', tags TEXT DEFAULT '', business INTEGER DEFAULT 0,
    raw_qr_hash TEXT DEFAULT '', updated_at INTEGER NOT NULL, PRIMARY KEY (user_id, tr_ref));
CREATE TABLE IF NOT EXISTS reports (user_id INTEGER NOT NULL, vpa TEXT NOT NULL COLLATE NOCASE, reason TEXT,
    created_at INTEGER NOT NULL, PRIMARY KEY (user_id, vpa));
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


# ------------------------------------------------------------------ schemas
class OTPRequest(BaseModel):
    mobile: str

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
    otp: str = Field(min_length=6, max_length=6)
    name: str = ""


class PaymentRecord(BaseModel):
    tr_ref: str = Field(max_length=40)
    payee_vpa: str = Field(max_length=255)
    payee_name: str = ""
    amount: str
    status: str
    note: str = ""
    upi_txn_id: str = ""
    upi_app: str = ""
    initiated_at: str
    resolved_at: str | None = None
    category: str = ""
    expense_note: str = ""
    tags: list[str] = []
    business: bool = False
    raw_qr_hash: str = ""


class Report(BaseModel):
    vpa: str = Field(max_length=255)
    reason: str = Field(default="", max_length=200)


def create_app(db_path: str | None = None, sms: SMSSender | None = None, dev_otp: bool | None = None) -> FastAPI:
    db = DB(db_path or os.environ.get("EMP_DB", "emergerpay_server.db"))
    sender = sms or get_sms_sender()
    show_otp = dev_otp if dev_otp is not None else os.environ.get("EMP_DEV_OTP") == "1"
    app = FastAPI(title="EMerger Pay API", version="0.1.0")
    app.state.db = db

    def current_user(authorization: str = Header(default="")) -> int:
        token = authorization.removeprefix("Bearer ").strip()
        if not token:
            raise HTTPException(401, "Missing token")
        with db.tx() as c:
            row = c.execute("SELECT user_id, expires_at FROM tokens WHERE token_hash=?", (_h(token),)).fetchone()
        if not row or row["expires_at"] < time.time():
            raise HTTPException(401, "Session expired. Please log in again.")
        return row["user_id"]

    @app.get("/health")
    def health() -> dict:
        return {"ok": True}

    @app.post("/auth/otp/request")
    def otp_request(body: OTPRequest) -> dict:
        now = int(time.time())
        with db.tx() as c:
            row = c.execute("SELECT sent_at FROM otps WHERE mobile=?", (body.mobile,)).fetchone()
            if row and now - row["sent_at"] < OTP_RESEND_SECONDS:
                raise HTTPException(429, f"Please wait {OTP_RESEND_SECONDS - (now - row['sent_at'])}s before retrying")
            code = f"{secrets.randbelow(10**6):06d}"
            salt = secrets.token_hex(8)
            c.execute(
                "INSERT OR REPLACE INTO otps(mobile, code_hash, salt, expires_at, attempts, sent_at)"
                " VALUES (?,?,?,?,0,?)", (body.mobile, _h(code, salt), salt, now + OTP_TTL, now),
            )
        sender.send(body.mobile, f"{code} is your EMerger Pay login code. It expires in 5 minutes. Do not share it.")
        resp = {"sent": True, "expires_in": OTP_TTL}
        if show_otp:
            resp["dev_otp"] = code
        return resp

    @app.post("/auth/otp/verify")
    def otp_verify(body: OTPVerify) -> dict:
        now = int(time.time())
        with db.tx() as c:
            row = c.execute("SELECT * FROM otps WHERE mobile=?", (body.mobile,)).fetchone()
            if not row or row["expires_at"] < now:
                raise HTTPException(400, "OTP expired. Request a new one.")
            if row["attempts"] >= OTP_MAX_ATTEMPTS:
                raise HTTPException(429, "Too many attempts. Request a new OTP.")
            if not hmac.compare_digest(row["code_hash"], _h(body.otp, row["salt"])):
                c.execute("UPDATE otps SET attempts=attempts+1 WHERE mobile=?", (body.mobile,))
                raise HTTPException(400, "Incorrect OTP")
            c.execute("DELETE FROM otps WHERE mobile=?", (body.mobile,))
            user = c.execute("SELECT * FROM users WHERE mobile=?", (body.mobile,)).fetchone()
            if user is None:
                uid = c.execute("INSERT INTO users(mobile, name, created_at) VALUES (?,?,?)",
                                (body.mobile, body.name, now)).lastrowid
            else:
                uid = user["id"]
            token = secrets.token_urlsafe(32)
            c.execute("INSERT INTO tokens VALUES (?,?,?)", (_h(token), uid, now + TOKEN_TTL))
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
        return dict(u)

    @app.post("/sync/payments")
    def push_payments(records: list[PaymentRecord], uid: int = Depends(current_user)) -> dict:
        now = int(time.time())
        with db.tx() as c:
            for r in records:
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
                             (uid, since)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d.pop("user_id")
            d["tags"] = [t for t in d["tags"].split(";") if t]
            d["business"] = bool(d["business"])
            out.append(d)
        return out

    @app.post("/reports")
    def report_payee(body: Report, uid: int = Depends(current_user)) -> dict:
        with db.tx() as c:
            c.execute("INSERT OR REPLACE INTO reports VALUES (?,?,?,?)",
                      (uid, body.vpa.strip().lower(), body.reason, int(time.time())))
        return {"ok": True}

    @app.get("/flagged")
    def flagged(uid: int = Depends(current_user)) -> dict:
        with db.tx() as c:
            rows = c.execute("SELECT vpa FROM reports GROUP BY vpa HAVING COUNT(DISTINCT user_id) >= ?",
                             (FLAG_THRESHOLD,)).fetchall()
        return {"vpas": [r["vpa"] for r in rows]}

    @app.get("/me/export")
    def export_me(uid: int = Depends(current_user)) -> dict:
        return {"user": me(uid), "payments": pull_payments(0, uid)}

    @app.delete("/me")
    def delete_me(uid: int = Depends(current_user)) -> dict:
        """DPDP Act: erase all personal data on request."""
        with db.tx() as c:
            for t in ("payments", "reports", "tokens"):
                c.execute(f"DELETE FROM {t} WHERE user_id=?", (uid,))
            mobile = c.execute("SELECT mobile FROM users WHERE id=?", (uid,)).fetchone()["mobile"]
            c.execute("DELETE FROM otps WHERE mobile=?", (mobile,))
            c.execute("DELETE FROM users WHERE id=?", (uid,))
        return {"deleted": True}

    return app

