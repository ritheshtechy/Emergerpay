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


def all_time_total(db: Storage) -> tuple[Decimal, int]:
    """Everything spent since the app was installed (paid expenses; refunds left out) and how many."""
    payments = db.list_payments(statuses=PAID)
    return sum((p.amount for p in payments), Decimal("0")), len(payments)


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


# ------------------------------------------------------------ dashboard 2: bars
@dataclass
class SpendSeries:
    """Bars for the Daily / Weekly / Monthly chart on Home."""
    period: str                 # "day", "week" or "month"
    title: str                  # "Last 7 days", "December weeks", "Last 7 months"
    labels: list[str]           # under each bar: "Mon", "Week 1", "Dec"
    full: list[str]             # when a bar is picked: "Wed, 16 Dec", "Week 2 · Dec", "Dec 2026"
    names: list[str]            # in the comparison sentence: "Wednesday", "Week 2", "December"
    values: list[Decimal]
    future: list[bool]          # a week that hasn't started yet
    prev_name: str              # the bar before the first one
    prev_value: Decimal

    @property
    def total(self) -> Decimal:
        return sum(self.values, Decimal("0"))


def _spent(db: Storage, start: datetime, end: datetime) -> Decimal:
    return sum((p.amount for p in db.list_payments(statuses=PAID, date_from=start, date_to=end)), Decimal("0"))


def spend_series(db: Storage, period: str, now: datetime) -> SpendSeries:
    from datetime import timedelta

    today = datetime(now.year, now.month, now.day)
    if period == "day":
        days = [today - timedelta(days=i) for i in range(6, -1, -1)]
        vals = [_spent(db, d, d + timedelta(days=1)) for d in days]
        before = days[0] - timedelta(days=1)
        return SpendSeries(
            "day", "Last 7 days", [d.strftime("%a") for d in days], [d.strftime("%a, %d %b") for d in days],
            [d.strftime("%A") for d in days], vals, [False] * 7,
            before.strftime("%A"), _spent(db, before, days[0]))
    if period == "week":
        start, end = month_bounds(month_key(now))
        weeks, labels, full, names, future = [], [], [], [], []
        d, n = start, 1
        while d < end:
            w_end = min(d + timedelta(days=7), end)
            weeks.append((d, w_end))
            labels.append(f"Week {n}")
            full.append(f"Week {n} · {start:%b}")
            names.append(f"Week {n}")
            future.append(d > today)
            d, n = w_end, n + 1
        vals = [_spent(db, a, b) for a, b in weeks]
        p_start, p_end = month_bounds(shift_month(month_key(now), -1))
        last_week = max(p_start, p_end - timedelta(days=7))
        return SpendSeries("week", f"{start:%B} weeks", labels, full, names, vals, future,
                           f"the last week of {p_start:%B}", _spent(db, last_week, p_end))
    # month: the last 7 months
    months = [shift_month(month_key(now), -i) for i in range(6, -1, -1)]
    vals = [_spent(db, *month_bounds(m)) for m in months]
    firsts = [month_bounds(m)[0] for m in months]
    prev = shift_month(months[0], -1)
    return SpendSeries(
        "month", "Last 7 months", [f.strftime("%b") for f in firsts], [f.strftime("%b %Y") for f in firsts],
        [f.strftime("%B") for f in firsts], vals, [False] * 7,
        month_bounds(prev)[0].strftime("%B"), _spent(db, *month_bounds(prev)))


def compare_bar(series: SpendSeries, i: int) -> tuple[str, str]:
    """The sentence under the chart for bar i: (text, 'up' / 'down' / '')."""
    from .upi import format_inr

    def rs(v: Decimal) -> str:
        return format_inr(v).replace(".00", "")

    name = series.names[i]
    if series.future[i]:
        return f"{name} has not started yet.", ""
    prev_name = series.prev_name if i == 0 else series.names[i - 1]
    prev = series.prev_value if i == 0 else series.values[i - 1]
    diff = series.values[i] - prev
    if diff == 0:
        return f"{name} is the same as {prev_name} ({rs(prev)}).", ""
    pct = f" ({abs(diff) / prev:.0%})" if prev else ""
    word = "lower" if diff < 0 else "higher"
    return (f"{name} is {word} than {prev_name} by {rs(abs(diff))}{pct}. Before: {rs(prev)}.",
            "down" if diff < 0 else "up")


# ------------------------------------------------------------ overall monthly budget
def monthly_budget(db: Storage) -> Decimal | None:
    raw = db.get_setting("monthly_budget", "") or ""
    try:
        v = Decimal(raw)
    except Exception:  # noqa: BLE001 - empty / bad value: no budget
        return None
    return v if v > 0 else None


def monthly_budget_alert(db: Storage, month: str, before: Decimal, after: Decimal) -> str:
    """A message when this month's spending crosses 80% or 100% of the overall budget."""
    limit = monthly_budget(db)
    if not limit or after <= before:
        return ""
    for mark, text in ((Decimal("1"), "You've spent your whole monthly budget"),
                       (Decimal("0.8"), "You've used 80% of your monthly budget")):
        if before < limit * mark <= after:
            from .upi import format_inr

            return f"{text} ({format_inr(after)} of {format_inr(limit)})."
    return ""
