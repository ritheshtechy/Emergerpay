"""Monthly summary, category breakdown, top payees and budgets (FR-21, FR-22)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from .categories import UNCATEGORIZED
from .models import PaymentStatus
from .storage import Storage

PAID = [PaymentStatus.PAID_UNVERIFIED, PaymentStatus.PAID_VERIFIED]  # refunds excluded


def month_key(d: datetime) -> str:
    return d.strftime("%Y-%m")


def month_bounds(month: str) -> tuple[datetime, datetime]:
    y, m = (int(x) for x in month.split("-"))
    start = datetime(y, m, 1)
    end = datetime(y + (m == 12), 1 if m == 12 else m + 1, 1)
    return start, end


def shift_month(month: str, delta: int) -> str:
    y, m = (int(x) for x in month.split("-"))
    idx = y * 12 + (m - 1) + delta
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


@dataclass
class CategoryTotal:
    category_id: int | None
    name: str
    color: str
    icon: str
    amount: Decimal
    count: int
    share: float  # 0..1


@dataclass
class PayeeTotal:
    payee_id: int
    name: str
    vpa: str
    amount: Decimal
    count: int


@dataclass
class BudgetStatus:
    category_id: int
    name: str
    limit: Decimal
    spent: Decimal

    @property
    def ratio(self) -> float:
        return float(self.spent / self.limit) if self.limit else 0.0

    @property
    def level(self) -> str:
        """'ok', 'warn' (>=80%) or 'over' (>=100%)."""
        r = self.ratio
        return "over" if r >= 1 else "warn" if r >= 0.8 else "ok"


@dataclass
class MonthlySummary:
    month: str
    total: Decimal
    count: int
    business_total: Decimal
    personal_total: Decimal
    uncategorized_count: int
    by_category: list[CategoryTotal] = field(default_factory=list)
    top_payees: list[PayeeTotal] = field(default_factory=list)
    budgets: list[BudgetStatus] = field(default_factory=list)
    previous_total: Decimal = Decimal("0")


def monthly_summary(db: Storage, month: str, top_n: int = 5) -> MonthlySummary:
    start, end = month_bounds(month)
    payments = db.list_payments(statuses=PAID, date_from=start, date_to=end)
    cats = {c.id: c for c in db.list_categories(include_hidden=True)}

    total = Decimal("0")
    biz = Decimal("0")
    by_cat: dict[int | None, list] = defaultdict(lambda: [Decimal("0"), 0])
    by_payee: dict[int, list] = defaultdict(lambda: [Decimal("0"), 0, "", ""])
    uncategorized = 0
    for p in payments:
        total += p.amount
        by_cat[p.category_id][0] += p.amount
        by_cat[p.category_id][1] += 1
        bp = by_payee[p.payee_id]
        bp[0] += p.amount
        bp[1] += 1
        bp[2], bp[3] = p.payee_name or p.payee_vpa, p.payee_vpa
        if p.category_id is None:
            uncategorized += 1
        exp = db.get_expense(p.id) if p.category_id is not None else None  # type: ignore[arg-type]
        if exp and exp.business_flag:
            biz += p.amount

    by_category = []
    for cid, (amt, n) in by_cat.items():
        c = cats.get(cid)
        by_category.append(CategoryTotal(
            cid, c.name if c else UNCATEGORIZED, c.color if c else "#adb5bd", c.icon if c else "?",
            amt, n, float(amt / total) if total else 0.0,
        ))
    by_category.sort(key=lambda t: t.amount, reverse=True)

    top = sorted(
        (PayeeTotal(pid, v[2], v[3], v[0], v[1]) for pid, v in by_payee.items()),
        key=lambda t: t.amount, reverse=True,
    )[:top_n]

    spent_by_cat = {t.category_id: t.amount for t in by_category}
    budgets = [
        BudgetStatus(b.category_id, cats[b.category_id].name if b.category_id in cats else "?",
                     b.limit_amount, spent_by_cat.get(b.category_id, Decimal("0")))
        for b in db.list_budgets(month)
    ]

    ps, pe = month_bounds(shift_month(month, -1))
    prev_total = sum((p.amount for p in db.list_payments(statuses=PAID, date_from=ps, date_to=pe)), Decimal("0"))

    return MonthlySummary(month, total, len(payments), biz, total - biz, uncategorized,
                          by_category, top, budgets, prev_total)


def budget_alerts(db: Storage, month: str, category_id: int | None) -> list[str]:
    """FR-22: messages for budgets crossing 80% / 100% (call after categorizing)."""
    if category_id is None:
        return []
    summary = monthly_summary(db, month)
    out = []
    for b in summary.budgets:
        if b.category_id != category_id:
            continue
        if b.level == "over":
            out.append(f"You've exceeded your {b.name} budget ({b.ratio:.0%} used).")
        elif b.level == "warn":
            out.append(f"You've used {b.ratio:.0%} of your {b.name} budget.")
    return out
