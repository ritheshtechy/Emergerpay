"""Client for the EMerger API: login, backup/sync of the expense ledger.

Uses only the standard library so it packages cleanly for Android.
All calls are best-effort: local data is the source of truth and sync
retries on the next opportunity (offline support, PRD section 10).
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from .models import Expense, Payment, PaymentStatus
from .storage import Storage

log = logging.getLogger("emergerpay.sync")


def check_server_url(url: str) -> str:
    """Normalise a server address; only https (plain http just for local dev servers).

    Raises ValueError for anything else, so a token or expense data is never
    sent unencrypted or to a non-web address (file:, ftp:, ...).
    """
    from urllib.parse import urlsplit

    from ..config import DEV_HTTP_HOSTS

    url = (url or "").strip().rstrip("/")
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if not host or parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError("Enter a server address like https://api.example.com")
    if parts.scheme == "https" or (parts.scheme == "http" and host in DEV_HTTP_HOSTS):
        return url
    raise ValueError("The server address must start with https://")


_SSL_CONTEXT = None


def _ssl_context():
    """Certificate checking with certifi's list of trusted authorities.

    Python on Android has no system certificate list, so without this every
    https request fails (and nobody should "fix" that by turning checks off).
    """
    global _SSL_CONTEXT
    if _SSL_CONTEXT is None:
        import ssl

        try:
            import certifi

            _SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())
        except ImportError:
            _SSL_CONTEXT = ssl.create_default_context()
    return _SSL_CONTEXT


class APIError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class OfflineError(APIError):
    def __init__(self, message: str = "You're offline. We'll sync when you're back online."):
        super().__init__(0, message)


@dataclass
class APIClient:
    base_url: str
    token: str = ""
    timeout: float = 10.0

    def _call(self, method: str, path: str, body=None):
        try:
            base = check_server_url(self.base_url)
        except ValueError as e:
            raise APIError(0, str(e)) from e
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(base + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            ctx = _ssl_context() if base.startswith("https://") else None
            with urllib.request.urlopen(req, timeout=self.timeout, context=ctx) as resp:  # nosec B310: checked
                raw = resp.read(5_000_000)
        except urllib.error.HTTPError as e:
            try:
                detail = json.loads(e.read() or b"{}").get("detail", e.reason)
            except ValueError:
                detail = e.reason
            if isinstance(detail, list):  # pydantic validation errors
                detail = "; ".join(str(d.get("msg", d)).removeprefix("Value error, ") for d in detail)
            raise APIError(e.code, str(detail)) from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise OfflineError() from e
        return json.loads(raw) if raw else None

    # auth
    def request_otp(self, mobile: str) -> dict:
        return self._call("POST", "/auth/otp/request", {"mobile": mobile})

    def verify_otp(self, mobile: str, otp: str, name: str = "") -> dict:
        out = self._call("POST", "/auth/otp/verify", {"mobile": mobile, "otp": otp, "name": name})
        self.token = out["token"]
        return out

    def logout(self) -> None:
        self._call("POST", "/auth/logout")

    def delete_account(self) -> None:
        self._call("DELETE", "/me")

    # data
    def push(self, records: list[dict]) -> list[str]:
        return self._call("POST", "/sync/payments", records)["accepted"]

    def pull(self, since: int = 0) -> list[dict]:
        return self._call("GET", f"/sync/payments?since={int(since)}")



def payment_records(db: Storage) -> tuple[list[int], list[dict]]:
    ids, out = [], []
    for p in db.unsynced_payments():
        e = db.get_expense(p.id)  # type: ignore[arg-type]
        ids.append(p.id)
        out.append({
            "tr_ref": p.tr_ref, "payee_vpa": p.payee_vpa, "payee_name": p.payee_name,
            "amount": f"{p.amount:.2f}", "status": p.status.value, "note": p.note, "upi_txn_id": p.upi_txn_id,
            "upi_app": p.upi_app, "initiated_at": p.initiated_at.isoformat(timespec="seconds") if p.initiated_at else "",
            "resolved_at": p.resolved_at.isoformat(timespec="seconds") if p.resolved_at else None,
            "category": p.category_name, "expense_note": e.note if e else "", "tags": e.tags if e else [],
            "business": bool(e and e.business_flag), "raw_qr_hash": p.raw_qr_hash,
        })
    return ids, out


def sync_now(db: Storage, client: APIClient) -> dict:
    """Push local changes, then restore any server records missing locally."""
    ids, records = payment_records(db)
    pushed = 0
    if records:
        accepted = set(client.push(records))
        done = [i for i, r in zip(ids, records) if r["tr_ref"] in accepted]
        db.mark_synced(done)
        pushed = len(done)

    restored = 0
    for r in client.pull(0):
        if db.get_payment_by_ref(r["tr_ref"]):
            continue
        payee = db.upsert_payee(r["payee_vpa"], r.get("payee_name", ""))
        p = db.create_payment(Payment(
            id=None, payee_id=payee.id, amount=Decimal(r["amount"]), tr_ref=r["tr_ref"],  # type: ignore[arg-type]
            note=r.get("note", ""), upi_app=r.get("upi_app", ""), raw_qr_hash=r.get("raw_qr_hash", ""),
            initiated_at=datetime.fromisoformat(r["initiated_at"]),
        ))
        p.status = PaymentStatus(r["status"])
        p.upi_txn_id = r.get("upi_txn_id", "")
        p.resolved_at = datetime.fromisoformat(r["resolved_at"]) if r.get("resolved_at") else None
        db.update_payment(p)
        cat = db.find_category(r["category"]) if r.get("category") else None
        if cat or r.get("expense_note") or r.get("tags"):
            db.save_expense(Expense(id=None, payment_id=p.id, category_id=cat.id if cat else None,  # type: ignore[arg-type]
                                    note=r.get("expense_note", ""), tags=r.get("tags", []),
                                    business_flag=r.get("business", False)))
        db.mark_synced([p.id])  # type: ignore[list-item]
        restored += 1

    return {"pushed": pushed, "restored": restored}
