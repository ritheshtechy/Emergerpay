"""Local-first SQLite ledger (PRD NFR: "a payment record must never be lost").

Every write goes to the on-device database first and is marked unsynced;
:mod:`emergerpay.core.sync` pushes it to the server when online.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Iterator

from .categories import DEFAULT_CATEGORIES, RENAMED, TOP_COUNT
from .models import Budget, Category, Expense, Payee, Payment, PaymentStatus, User

SCHEMA_VERSION = 3

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS user (
    id INTEGER PRIMARY KEY,
    mobile TEXT NOT NULL,
    name TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    app_lock_enabled INTEGER DEFAULT 0,
    preferred_upi_app TEXT DEFAULT '',
    server_token TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS payee (
    id INTEGER PRIMARY KEY,
    vpa TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name TEXT DEFAULT '',
    mcc TEXT DEFAULT '',
    is_favorite INTEGER DEFAULT 0,
    last_category_id INTEGER REFERENCES category(id),
    flagged INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS category (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    icon TEXT DEFAULT '',
    color TEXT DEFAULT '#0f6b5c',
    is_hidden INTEGER DEFAULT 0,
    sort_order INTEGER DEFAULT 0,
    is_default INTEGER DEFAULT 0,
    business INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS payment (
    id INTEGER PRIMARY KEY,
    payee_id INTEGER NOT NULL REFERENCES payee(id),
    amount TEXT NOT NULL,
    currency TEXT DEFAULT 'INR',
    note TEXT DEFAULT '',
    tr_ref TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL,
    upi_txn_id TEXT DEFAULT '',
    upi_app TEXT DEFAULT '',
    response_code TEXT DEFAULT '',
    failure_reason TEXT DEFAULT '',
    initiated_at TEXT NOT NULL,
    resolved_at TEXT,
    raw_qr_hash TEXT DEFAULT '',
    synced INTEGER DEFAULT 0,
    raw_qr TEXT DEFAULT '',
    sent_tr TEXT DEFAULT '',
    receipt_path TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_payment_status ON payment(status);
CREATE INDEX IF NOT EXISTS ix_payment_initiated ON payment(initiated_at);
CREATE TABLE IF NOT EXISTS expense (
    id INTEGER PRIMARY KEY,
    payment_id INTEGER NOT NULL UNIQUE REFERENCES payment(id) ON DELETE CASCADE,
    category_id INTEGER REFERENCES category(id),
    note TEXT DEFAULT '',
    tags TEXT DEFAULT '[]',
    categorized_at TEXT,
    business_flag INTEGER DEFAULT 0,
    is_draft INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS budget (
    id INTEGER PRIMARY KEY,
    category_id INTEGER NOT NULL REFERENCES category(id),
    month TEXT NOT NULL,
    limit_amount TEXT NOT NULL,
    UNIQUE(category_id, month)
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
"""


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _iso(value: datetime | None) -> str | None:
    return value.isoformat(timespec="seconds") if value else None


class Storage:
    """Thread-safe wrapper around a single SQLite connection."""

    def __init__(self, path: str | Path = ":memory:"):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        if self.path != ":memory:":
            self.conn.execute("PRAGMA journal_mode = WAL")
            self.conn.execute("PRAGMA synchronous = FULL")
        self._migrate()

    # ------------------------------------------------------------------ infra
    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self.conn
                self.conn.commit()
            except Exception:
                self.conn.rollback()
                raise

    def _q(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self.conn.execute(sql, args).fetchall()

    def _migrate(self) -> None:
        with self.tx() as c:
            c.executescript(SCHEMA)
            # v1 -> v2: original QR + the tr actually sent to the UPI app.
            cols = {r[1] for r in c.execute("PRAGMA table_info(payment)")}
            # v2 -> v3: receipt screenshot kept with the expense.
            for col in ("raw_qr", "sent_tr", "receipt_path"):
                if col not in cols:
                    c.execute(f"ALTER TABLE payment ADD COLUMN {col} TEXT DEFAULT ''")
            c.execute("INSERT INTO meta VALUES ('schema', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                      (str(SCHEMA_VERSION),))
            if c.execute("SELECT COUNT(*) FROM category").fetchone()[0] == 0:
                for i, (name, icon, color, business) in enumerate(DEFAULT_CATEGORIES):
                    c.execute(
                        "INSERT INTO category(name, icon, color, sort_order, is_default, business)"
                        " VALUES (?,?,?,?,1,?)",
                        (name, icon, color, i, int(business)),
                    )
            self._categories_v2(c)

    @staticmethod
    def _categories_v2(c) -> None:
        """0.0.4: Grocery, Fuel, Food, Snacks, Medicine, P2P first; Hospital; pictures (icon names).

        Runs once. Renames the old defaults (Groceries, Food & Dining, Health), adds the new ones
        that are missing (or brings back a removed one), and puts the six on top, in that order,
        keeping everyone's other categories after them. Past expenses keep their category (ids).
        """
        if c.execute("SELECT value FROM meta WHERE key='categories_v2'").fetchone():
            return

        def find(name):
            return c.execute("SELECT id, is_hidden FROM category WHERE name=? COLLATE NOCASE", (name,)).fetchone()

        for old, new in RENAMED.items():
            if find(old) and not find(new):
                c.execute("UPDATE category SET name=? WHERE name=? COLLATE NOCASE", (new, old))
        order = []
        for i, (name, icon, color, business) in enumerate(DEFAULT_CATEGORIES):
            row = find(name)
            if row is None:
                cur = c.execute("INSERT INTO category(name, icon, color, sort_order, is_default, business)"
                                " VALUES (?,?,?,?,1,?)", (name, icon, color, 1000 + i, int(business)))
                cid = cur.lastrowid
            else:
                cid = row[0]
                c.execute("UPDATE category SET icon=?, color=? WHERE id=?", (icon, color, cid))
                if i < TOP_COUNT and row[1]:
                    c.execute("UPDATE category SET is_hidden=0 WHERE id=?", (cid,))
            if i < TOP_COUNT:
                order.append(cid)
        rest = [r[0] for r in c.execute("SELECT id FROM category ORDER BY sort_order, id") if r[0] not in order]
        for pos, cid in enumerate(order + rest):
            c.execute("UPDATE category SET sort_order=? WHERE id=?", (pos, cid))
        c.execute("INSERT INTO meta VALUES ('categories_v2', '1') ON CONFLICT(key) DO NOTHING")

    def close(self) -> None:
        with self._lock:
            self.conn.close()

    # --------------------------------------------------------------- settings
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        rows = self._q("SELECT value FROM settings WHERE key=?", (key,))
        return rows[0]["value"] if rows else default

    def set_setting(self, key: str, value: str | None) -> None:
        with self.tx() as c:
            if value is None:
                c.execute("DELETE FROM settings WHERE key=?", (key,))
            else:
                c.execute(
                    "INSERT INTO settings(key, value) VALUES (?, ?)"
                    " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, value),
                )

    # ------------------------------------------------------------------- user
    def get_user(self) -> User | None:
        rows = self._q("SELECT * FROM user ORDER BY id LIMIT 1")
        if not rows:
            return None
        r = rows[0]
        return User(
            id=r["id"], mobile=r["mobile"], name=r["name"], created_at=_dt(r["created_at"]),
            app_lock_enabled=bool(r["app_lock_enabled"]), preferred_upi_app=r["preferred_upi_app"],
            server_token=r["server_token"],
        )

    def save_user(self, user: User) -> User:
        with self.tx() as c:
            if user.id is None:
                user.created_at = user.created_at or datetime.now()
                cur = c.execute(
                    "INSERT INTO user(mobile, name, created_at, app_lock_enabled, preferred_upi_app, server_token)"
                    " VALUES (?,?,?,?,?,?)",
                    (user.mobile, user.name, _iso(user.created_at), int(user.app_lock_enabled),
                     user.preferred_upi_app, user.server_token),
                )
                user.id = cur.lastrowid
            else:
                c.execute(
                    "UPDATE user SET mobile=?, name=?, app_lock_enabled=?, preferred_upi_app=?, server_token=?"
                    " WHERE id=?",
                    (user.mobile, user.name, int(user.app_lock_enabled), user.preferred_upi_app,
                     user.server_token, user.id),
                )
        return user

    def delete_user(self) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM user")

    # ----------------------------------------------------------------- payees
    @staticmethod
    def _payee(r: sqlite3.Row) -> Payee:
        return Payee(
            id=r["id"], vpa=r["vpa"], display_name=r["display_name"], mcc=r["mcc"],
            is_favorite=bool(r["is_favorite"]), last_category_id=r["last_category_id"],
            flagged=bool(r["flagged"]),
        )

    def upsert_payee(self, vpa: str, display_name: str = "", mcc: str = "") -> Payee:
        with self.tx() as c:
            row = c.execute("SELECT * FROM payee WHERE vpa=?", (vpa,)).fetchone()
            if row is None:
                cur = c.execute(
                    "INSERT INTO payee(vpa, display_name, mcc) VALUES (?,?,?)", (vpa, display_name, mcc)
                )
                pid = cur.lastrowid
            else:
                pid = row["id"]
                c.execute(
                    "UPDATE payee SET display_name=COALESCE(NULLIF(?, ''), display_name),"
                    " mcc=COALESCE(NULLIF(?, ''), mcc) WHERE id=?",
                    (display_name, mcc, pid),
                )
            return self._payee(c.execute("SELECT * FROM payee WHERE id=?", (pid,)).fetchone())

    def get_payee(self, payee_id: int) -> Payee | None:
        rows = self._q("SELECT * FROM payee WHERE id=?", (payee_id,))
        return self._payee(rows[0]) if rows else None

    def find_payee(self, vpa: str) -> Payee | None:
        rows = self._q("SELECT * FROM payee WHERE vpa=?", (vpa,))
        return self._payee(rows[0]) if rows else None

    def list_payees(self, favorites_only: bool = False) -> list[Payee]:
        sql = "SELECT * FROM payee"
        if favorites_only:
            sql += " WHERE is_favorite=1"
        return [self._payee(r) for r in self._q(sql + " ORDER BY display_name COLLATE NOCASE")]

    def set_payee_favorite(self, payee_id: int, favorite: bool) -> None:
        with self.tx() as c:
            c.execute("UPDATE payee SET is_favorite=? WHERE id=?", (int(favorite), payee_id))

    def set_payee_flagged(self, vpa: str, flagged: bool) -> None:
        with self.tx() as c:
            c.execute("UPDATE payee SET flagged=? WHERE vpa=?", (int(flagged), vpa))

    def set_payee_last_category(self, payee_id: int, category_id: int | None) -> None:
        with self.tx() as c:
            c.execute("UPDATE payee SET last_category_id=? WHERE id=?", (category_id, payee_id))

    # ------------------------------------------------------------- categories
    @staticmethod
    def _category(r: sqlite3.Row) -> Category:
        return Category(
            id=r["id"], name=r["name"], icon=r["icon"], color=r["color"], is_hidden=bool(r["is_hidden"]),
            sort_order=r["sort_order"], is_default=bool(r["is_default"]), business=bool(r["business"]),
        )

    def list_categories(self, include_hidden: bool = False) -> list[Category]:
        sql = "SELECT * FROM category"
        if not include_hidden:
            sql += " WHERE is_hidden=0"
        return [self._category(r) for r in self._q(sql + " ORDER BY sort_order, id")]

    def get_category(self, category_id: int | None) -> Category | None:
        if category_id is None:
            return None
        rows = self._q("SELECT * FROM category WHERE id=?", (category_id,))
        return self._category(rows[0]) if rows else None

    def find_category(self, name: str) -> Category | None:
        rows = self._q("SELECT * FROM category WHERE name=? COLLATE NOCASE", (name,))
        if not rows and name in RENAMED:            # a name from before 0.0.4
            rows = self._q("SELECT * FROM category WHERE name=? COLLATE NOCASE", (RENAMED[name],))
        return self._category(rows[0]) if rows else None

    def top_categories(self, count: int = TOP_COUNT) -> list[Category]:
        """The categories shown first when picking one (the first ones in the user's order)."""
        return self.list_categories()[:count]

    def move_category(self, category_id: int, position: int) -> None:
        """Put a (visible) category at a position in the order; the others shift."""
        ids = [c.id for c in self.list_categories() if c.id != category_id]
        position = max(0, min(len(ids), position))
        ids.insert(position, category_id)
        self.reorder_categories(ids)  # type: ignore[arg-type]

    def add_category(self, name: str, icon: str = "", color: str = "#0f6b5c", business: bool = False) -> Category:
        name = name.strip()
        if not name:
            raise ValueError("Category name is required")
        if self.find_category(name):
            raise ValueError(f"Category '{name}' already exists")
        with self.tx() as c:
            order = c.execute("SELECT COALESCE(MAX(sort_order), -1) + 1 FROM category").fetchone()[0]
            cur = c.execute(
                "INSERT INTO category(name, icon, color, sort_order, business) VALUES (?,?,?,?,?)",
                (name, icon, color, order, int(business)),
            )
        return self.get_category(cur.lastrowid)  # type: ignore[return-value]

    def update_category(self, cat: Category) -> None:
        other = self.find_category(cat.name)
        if other and other.id != cat.id:
            raise ValueError(f"Category '{cat.name}' already exists")
        with self.tx() as c:
            c.execute(
                "UPDATE category SET name=?, icon=?, color=?, is_hidden=?, sort_order=?, business=? WHERE id=?",
                (cat.name.strip(), cat.icon, cat.color, int(cat.is_hidden), cat.sort_order, int(cat.business), cat.id),
            )

    def reorder_categories(self, ordered_ids: list[int]) -> None:
        with self.tx() as c:
            for i, cid in enumerate(ordered_ids):
                c.execute("UPDATE category SET sort_order=? WHERE id=?", (i, cid))

    def category_usage(self) -> dict[int, int]:
        rows = self._q(
            "SELECT e.category_id AS cid, COUNT(*) AS n FROM expense e"
            " JOIN payment p ON p.id = e.payment_id"
            " WHERE e.category_id IS NOT NULL AND e.is_draft=0 GROUP BY e.category_id"
        )
        return {r["cid"]: r["n"] for r in rows}

    # --------------------------------------------------------------- payments
    _PAYMENT_SELECT = (
        "SELECT p.*, y.vpa AS payee_vpa, y.display_name AS payee_name,"
        " e.category_id AS category_id, c.name AS category_name"
        " FROM payment p JOIN payee y ON y.id = p.payee_id"
        " LEFT JOIN expense e ON e.payment_id = p.id AND e.is_draft = 0"
        " LEFT JOIN category c ON c.id = e.category_id"
    )

    @staticmethod
    def _payment(r: sqlite3.Row) -> Payment:
        return Payment(
            id=r["id"], payee_id=r["payee_id"], amount=Decimal(r["amount"]), currency=r["currency"],
            note=r["note"], tr_ref=r["tr_ref"], status=PaymentStatus(r["status"]), upi_txn_id=r["upi_txn_id"],
            upi_app=r["upi_app"], response_code=r["response_code"], failure_reason=r["failure_reason"],
            initiated_at=_dt(r["initiated_at"]), resolved_at=_dt(r["resolved_at"]),
            raw_qr_hash=r["raw_qr_hash"], synced=bool(r["synced"]), raw_qr=r["raw_qr"] or "",
            sent_tr=r["sent_tr"] or "", receipt_path=r["receipt_path"] or "",
            payee_vpa=r["payee_vpa"], payee_name=r["payee_name"],
            category_id=r["category_id"], category_name=r["category_name"] or "",
        )

    def create_payment(self, p: Payment) -> Payment:
        p.initiated_at = p.initiated_at or datetime.now()
        with self.tx() as c:
            cur = c.execute(
                "INSERT INTO payment(payee_id, amount, currency, note, tr_ref, status, upi_app,"
                " initiated_at, raw_qr_hash, synced, raw_qr, sent_tr) VALUES (?,?,?,?,?,?,?,?,?,0,?,?)",
                (p.payee_id, f"{p.amount:.2f}", p.currency, p.note, p.tr_ref, p.status.value,
                 p.upi_app, _iso(p.initiated_at), p.raw_qr_hash, p.raw_qr, p.sent_tr),
            )
        return self.get_payment(cur.lastrowid)  # type: ignore[return-value]

    def update_payment(self, p: Payment) -> Payment:
        with self.tx() as c:
            c.execute(
                "UPDATE payment SET status=?, upi_txn_id=?, upi_app=?, response_code=?, failure_reason=?,"
                " resolved_at=?, note=?, synced=0 WHERE id=?",
                (p.status.value, p.upi_txn_id, p.upi_app, p.response_code, p.failure_reason,
                 _iso(p.resolved_at), p.note, p.id),
            )
        return self.get_payment(p.id)  # type: ignore[arg-type,return-value]

    def edit_payment(self, payment_id: int, amount: Decimal, payee_id: int, initiated_at: datetime | None) -> None:
        """The user's own correction of an expense (Edit): amount, who was paid, when."""
        with self.tx() as c:
            c.execute("UPDATE payment SET amount=?, payee_id=?, initiated_at=?, synced=0 WHERE id=?",
                      (str(amount), payee_id, _iso(initiated_at), payment_id))

    def set_receipt_path(self, payment_id: int, path: str) -> None:
        with self.tx() as c:
            c.execute("UPDATE payment SET receipt_path=? WHERE id=?", (path, payment_id))

    def delete_payment(self, payment_id: int) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM expense WHERE payment_id=?", (payment_id,))
            c.execute("DELETE FROM payment WHERE id=?", (payment_id,))

    def get_payment(self, payment_id: int) -> Payment | None:
        rows = self._q(self._PAYMENT_SELECT + " WHERE p.id=?", (payment_id,))
        return self._payment(rows[0]) if rows else None

    def find_payment_by_txn(self, upi_txn_id: str) -> Payment | None:
        if not upi_txn_id:
            return None
        rows = self._q(self._PAYMENT_SELECT + " WHERE p.upi_txn_id=? LIMIT 1", (upi_txn_id,))
        return self._payment(rows[0]) if rows else None

    def get_payment_by_ref(self, tr_ref: str) -> Payment | None:
        rows = self._q(self._PAYMENT_SELECT + " WHERE p.tr_ref=?", (tr_ref,))
        return self._payment(rows[0]) if rows else None

    def list_payments(
        self,
        *,
        search: str = "",
        statuses: list[PaymentStatus] | None = None,
        category_id: int | None = None,
        uncategorized: bool = False,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        min_amount: Decimal | None = None,
        max_amount: Decimal | None = None,
        payee_id: int | None = None,
        limit: int | None = None,
    ) -> list[Payment]:
        """FR-20: search and filter by date, category, status and amount."""
        where, args = [], []
        if search:
            like = f"%{search.strip()}%"
            where.append("(y.vpa LIKE ? OR y.display_name LIKE ? OR p.note LIKE ? OR c.name LIKE ?"
                         " OR p.upi_txn_id LIKE ? OR e.note LIKE ? OR e.tags LIKE ?)")
            args += [like] * 7
        if statuses:
            where.append(f"p.status IN ({','.join('?' * len(statuses))})")
            args += [s.value for s in statuses]
        if category_id is not None:
            where.append("e.category_id = ?")
            args.append(category_id)
        if uncategorized:
            where.append("p.status IN ('paid_unverified','paid_verified') AND e.category_id IS NULL")
        if date_from:
            where.append("p.initiated_at >= ?")
            args.append(_iso(date_from))
        if date_to:
            where.append("p.initiated_at < ?")
            args.append(_iso(date_to))
        if min_amount is not None:
            where.append("CAST(p.amount AS REAL) >= ?")
            args.append(float(min_amount))
        if max_amount is not None:
            where.append("CAST(p.amount AS REAL) <= ?")
            args.append(float(max_amount))
        if payee_id is not None:
            where.append("p.payee_id = ?")
            args.append(payee_id)
        sql = self._PAYMENT_SELECT
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY p.initiated_at DESC, p.id DESC"
        if limit:
            sql += f" LIMIT {int(limit)}"
        return [self._payment(r) for r in self._q(sql, tuple(args))]

    def recent_payment_for_qr(self, raw_qr_hash: str, since: datetime) -> Payment | None:
        rows = self._q(
            self._PAYMENT_SELECT + " WHERE p.raw_qr_hash=? AND p.initiated_at >= ?"
            " AND p.status != 'failed' ORDER BY p.initiated_at DESC LIMIT 1",
            (raw_qr_hash, _iso(since)),
        )
        return self._payment(rows[0]) if rows else None

    def unsynced_payments(self) -> list[Payment]:
        return [self._payment(r) for r in self._q(self._PAYMENT_SELECT + " WHERE p.synced=0")]

    def mark_synced(self, payment_ids: list[int]) -> None:
        with self.tx() as c:
            c.executemany("UPDATE payment SET synced=1 WHERE id=?", [(i,) for i in payment_ids])

    def _mark_unsynced(self, c: sqlite3.Connection, payment_id: int) -> None:
        c.execute("UPDATE payment SET synced=0 WHERE id=?", (payment_id,))

    # --------------------------------------------------------------- expenses
    @staticmethod
    def _expense(r: sqlite3.Row) -> Expense:
        return Expense(
            id=r["id"], payment_id=r["payment_id"], category_id=r["category_id"], note=r["note"],
            tags=json.loads(r["tags"] or "[]"), categorized_at=_dt(r["categorized_at"]),
            business_flag=bool(r["business_flag"]), is_draft=bool(r["is_draft"]),
        )

    def get_expense(self, payment_id: int) -> Expense | None:
        rows = self._q("SELECT * FROM expense WHERE payment_id=?", (payment_id,))
        return self._expense(rows[0]) if rows else None

    def business_payment_ids(self, ids) -> set[int]:
        """Which of these payments are marked business (one query instead of one per payment)."""
        ids = [int(i) for i in ids if i is not None]
        out: set[int] = set()
        for k in range(0, len(ids), 500):
            chunk = ids[k:k + 500]
            marks = ",".join("?" * len(chunk))
            out.update(r["payment_id"] for r in self._q(
                f"SELECT payment_id FROM expense WHERE is_draft=0 AND business_flag=1 AND payment_id IN ({marks})",
                tuple(chunk)))                                       # nosec B608: placeholders only
        return out

    def save_expense(self, e: Expense) -> Expense:
        e.categorized_at = e.categorized_at or datetime.now()
        tags = json.dumps(sorted({t.strip() for t in e.tags if t.strip()}))
        with self.tx() as c:
            c.execute(
                "INSERT INTO expense(payment_id, category_id, note, tags, categorized_at, business_flag, is_draft)"
                " VALUES (?,?,?,?,?,?,?) ON CONFLICT(payment_id) DO UPDATE SET category_id=excluded.category_id,"
                " note=excluded.note, tags=excluded.tags, categorized_at=excluded.categorized_at,"
                " business_flag=excluded.business_flag, is_draft=excluded.is_draft",
                (e.payment_id, e.category_id, e.note, tags, _iso(e.categorized_at), int(e.business_flag),
                 int(e.is_draft)),
            )
            self._mark_unsynced(c, e.payment_id)
        return self.get_expense(e.payment_id)  # type: ignore[return-value]

    def delete_expense(self, payment_id: int) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM expense WHERE payment_id=?", (payment_id,))
            self._mark_unsynced(c, payment_id)

    # ---------------------------------------------------------------- budgets
    def set_budget(self, category_id: int, month: str, limit_amount: Decimal) -> Budget:
        with self.tx() as c:
            c.execute(
                "INSERT INTO budget(category_id, month, limit_amount) VALUES (?,?,?)"
                " ON CONFLICT(category_id, month) DO UPDATE SET limit_amount=excluded.limit_amount",
                (category_id, month, f"{limit_amount:.2f}"),
            )
        return next(b for b in self.list_budgets(month) if b.category_id == category_id)

    def delete_budget(self, category_id: int, month: str) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM budget WHERE category_id=? AND month=?", (category_id, month))

    def list_budgets(self, month: str) -> list[Budget]:
        return [
            Budget(id=r["id"], category_id=r["category_id"], month=r["month"], limit_amount=Decimal(r["limit_amount"]))
            for r in self._q("SELECT * FROM budget WHERE month=?", (month,))
        ]

    # ------------------------------------------------------------------ wipe
    def wipe_all(self, keep: tuple[str, ...] = ()) -> None:
        """DPDP: delete all personal data on request (settings named in keep survive)."""
        with self.tx() as c:
            for t in ("expense", "budget", "payment", "payee", "user"):
                c.execute(f"DELETE FROM {t}")  # nosec B608: fixed table names, no user input
            marks = ",".join("?" * len(keep))
            c.execute(f"DELETE FROM settings WHERE key NOT IN ({marks})" if keep  # nosec B608: placeholders
                      else "DELETE FROM settings", tuple(keep))
            c.execute("DELETE FROM category WHERE is_default=0")
            c.execute("UPDATE category SET is_hidden=0")
