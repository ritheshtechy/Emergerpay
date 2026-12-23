"""CSV / PDF export for a date range (FR-23)."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from .models import Payment
from .storage import Storage
from .upi import format_inr

CSV_HEADER = ["Date", "Time", "Payee", "UPI ID", "Amount (INR)", "Status", "Category",
              "Personal/Business", "Note", "Tags", "UPI Txn ID", "Reference", "UPI App"]


def _rows(db: Storage, date_from: datetime, date_to: datetime) -> list[tuple[Payment, list[str]]]:
    out = []
    for p in reversed(db.list_payments(date_from=date_from, date_to=date_to)):
        e = db.get_expense(p.id)  # type: ignore[arg-type]
        when = p.initiated_at or datetime.now()
        out.append((p, [
            when.strftime("%Y-%m-%d"), when.strftime("%H:%M"), p.payee_name or p.payee_vpa, p.payee_vpa,
            f"{p.amount:.2f}", p.status.label, p.category_name or ("" if not p.status.is_paid else "Uncategorized"),
            ("Business" if e.business_flag else "Personal") if e else "",
            (e.note if e and e.note else p.note), ";".join(e.tags) if e else "", p.upi_txn_id, p.tr_ref, p.upi_app,
        ]))
    return out


_FORMULA_START = ("=", "+", "-", "@", "\t", "\r", "\uff1d", "\uff0b", "\uff0d", "\uff20")


def csv_safe(value) -> str:
    """A cell Excel / Google Sheets will never run as a formula (CSV injection).

    Names, notes and references come from receipts shared by other apps, so a cell starting with
    = + - @ (or a tab / CR, or their full-width forms) gets a leading ' : spreadsheets then show
    it as plain text and hide the '. Amounts are written separately and stay numbers.
    """
    text = "" if value is None else str(value)
    stripped = text.lstrip(" ")
    return "'" + text if stripped.startswith(_FORMULA_START) else text


def export_csv(db: Storage, date_from: datetime, date_to: datetime, path: str | Path | None = None) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_HEADER)
    amount_col = CSV_HEADER.index("Amount (INR)")          # always a plain number like 250.00
    for _, row in _rows(db, date_from, date_to):
        w.writerow([v if i == amount_col else csv_safe(v) for i, v in enumerate(row)])
    text = buf.getvalue()
    if path:
        Path(path).write_text(text, encoding="utf-8-sig")  # BOM so Excel reads ₹/Tamil correctly
    return text


def export_pdf(db: Storage, date_from: datetime, date_to: datetime, path: str | Path,
               who: str = "") -> Path:
    """A4 portrait statement: totals, then expenses grouped by day, then spending by category.

    Drawn with Pillow (in the Android build too) with the app's own font, so ₹ and Tamil
    show correctly. Long names and categories wrap onto more lines instead of being cut.
    who: optional "Priya Kumar · Code 56290" line under the title.
    """
    return _StatementPdf(db, date_from, date_to, who).save(Path(path))


_export_pdf_pillow = export_pdf       # older name, kept for callers and tests

_EMERALD, _DEEP, _INK, _MUTED, _LINE = "#0e5a4d", "#062b25", "#14211e", "#56645f", "#e8e3d8"
_IVORY, _MIST, _ZEBRA = "#f8f5ef", "#e5f0ec", "#fbfaf7"


def _whole(v) -> str:
    """₹1,480 (no paise) for totals."""
    return format_inr(Decimal(str(v)).quantize(Decimal("1"))).rsplit(".", 1)[0]


def _paid_by(p: Payment) -> str:
    from .upi_apps import app_name

    if (p.upi_app or "").lower() == "cash":
        return "Cash"
    name = app_name(p.upi_app) if p.upi_app and p.upi_app != "receipt" else ""
    return f"UPI · {name}" if name else "UPI"


class _StatementPdf:
    DPI = 200
    W, H = 1654, 2339                 # A4 portrait at 200 dpi
    M = 110                           # page margin

    def __init__(self, db: Storage, date_from: datetime, date_to: datetime, who: str = ""):
        from PIL import ImageFont

        self.db, self.date_from, self.date_to, self.who = db, date_from, date_to, who
        fonts = Path(__file__).resolve().parent.parent / "assets" / "fonts"

        def font(size, bold=False):
            try:
                return ImageFont.truetype(str(fonts / ("EMergerSans-Bold.ttf" if bold else
                                                       "EMergerSans-Regular.ttf")), size)
            except OSError:
                return ImageFont.load_default()
        self.f_title, self.f_meta = font(46, True), font(25)
        self.f_card, self.f_card_v = font(24), font(38, True)
        self.f_head, self.f_cell, self.f_cell_b = font(25, True), font(27), font(27, True)
        self.f_small = font(22)
        inner = self.W - 2 * self.M
        # Time | Paid to | Category | Paid by | Amount
        fr = [0.13, 0.34, 0.20, 0.17, 0.16]
        self.cols = [int(inner * f) for f in fr]
        self.cols[-1] = inner - sum(self.cols[:-1])
        self.pad = 14
        self.line_h = 36
        self.pages: list = []
        self.page = self.d = None
        self.y = 0

    # ------------------------------------------------------------ helpers
    def _wrap(self, text: str, font, width: int) -> list[str]:
        """Split text into lines that fit width (long words are broken too)."""
        lines: list[str] = []
        for para in (text or "").split("\n"):
            cur = ""
            for word in para.split():
                trial = f"{cur} {word}".strip()
                if self.d.textlength(trial, font=font) <= width:
                    cur = trial
                    continue
                if cur:
                    lines.append(cur)
                while self.d.textlength(word, font=font) > width:      # a very long word
                    cut = len(word)
                    while cut > 1 and self.d.textlength(word[:cut], font=font) > width:
                        cut -= 1
                    lines.append(word[:cut])
                    word = word[cut:]
                cur = word
            lines.append(cur)
        return lines or [""]

    def _new_page(self):
        from PIL import Image, ImageDraw

        self.page = Image.new("RGB", (self.W, self.H), "white")
        self.d = ImageDraw.Draw(self.page)
        self.pages.append(self.page)
        self.y = self.M

    def _room(self, h: int) -> bool:
        return self.y + h <= self.H - self.M - 50          # leave space for the page number

    def _table_head(self):
        h = 56
        self.d.rectangle([self.M, self.y, self.W - self.M, self.y + h], fill=_EMERALD)
        x = self.M
        for i, (title, w) in enumerate(zip(("Time", "Paid to", "Category", "Paid by", "Amount"), self.cols)):
            if i == 4:
                tw = self.d.textlength(title, font=self.f_head)
                self.d.text((x + w - self.pad - tw, self.y + 14), title, font=self.f_head, fill="white")
            else:
                self.d.text((x + self.pad, self.y + 14), title, font=self.f_head, fill="white")
            x += w
        self.y += h

    def _ensure(self, h: int, head: bool = True):
        if not self._room(h):
            self._new_page()
            if head:
                self._table_head()

    # ------------------------------------------------------------ parts
    def _header(self, rows):
        d = self.d
        d.text((self.M, self.y), "EMerger · Expense statement", font=self.f_title, fill=_EMERALD)
        self.y += 66
        meta = f"{self.date_from:%-d %b %Y} – {(self.date_to - timedelta(seconds=1)):%-d %b %Y}"
        if self.who:
            meta += f"  ·  {self.who}"
        meta += f"  ·  Made {datetime.now():%-d %b %Y}"
        d.text((self.M, self.y), meta, font=self.f_meta, fill=_MUTED)
        self.y += 58
        total = sum((p.amount for p in rows), Decimal("0"))
        cash = sum((p.amount for p in rows if (p.upi_app or "").lower() == "cash"), Decimal("0"))
        cards = [("Total spent", _whole(total)), ("UPI", _whole(total - cash)),
                 ("Cash", _whole(cash)), ("Expenses", str(len(rows)))]
        gap = 20
        cw = (self.W - 2 * self.M - gap * 3) // 4
        for i, (k, v) in enumerate(cards):
            x = self.M + i * (cw + gap)
            d.rounded_rectangle([x, self.y, x + cw, self.y + 110], radius=18, fill=_IVORY)
            d.text((x + 22, self.y + 16), k, font=self.f_card, fill=_MUTED)
            d.text((x + 22, self.y + 52), v, font=self.f_card_v, fill=_INK)
        self.y += 140

    def _day_row(self, day: datetime, total: Decimal):
        h = 52
        self._ensure(h + 60)                  # never leave a day title alone at the bottom
        d = self.d
        d.rectangle([self.M, self.y, self.W - self.M, self.y + h], fill=_MIST)
        d.text((self.M + self.pad, self.y + 12), f"{day:%a, %-d %b %Y}", font=self.f_cell_b, fill=_EMERALD)
        amt = _whole(total)
        tw = d.textlength(amt, font=self.f_cell_b)
        d.text((self.W - self.M - self.pad - tw, self.y + 12), amt, font=self.f_cell_b, fill=_EMERALD)
        self.y += h

    def _row(self, p: Payment, zebra: bool):
        when = p.initiated_at or datetime.now()
        cells = [when.strftime("%-I:%M %p"), p.payee_name or p.payee_vpa or "",
                 p.category_name or "Uncategorized", _paid_by(p), format_inr(p.amount)]
        wrapped = [self._wrap(t, self.f_cell, w - 2 * self.pad) for t, w in zip(cells, self.cols)]
        h = max(len(w) for w in wrapped) * self.line_h + 22
        self._ensure(h)
        d = self.d
        if zebra:
            d.rectangle([self.M, self.y, self.W - self.M, self.y + h], fill=_ZEBRA)
        x = self.M
        for i, (lines, w) in enumerate(zip(wrapped, self.cols)):
            for j, line in enumerate(lines):
                ty = self.y + 12 + j * self.line_h
                if i == 4:
                    tw = d.textlength(line, font=self.f_cell)
                    d.text((x + w - self.pad - tw, ty), line, font=self.f_cell, fill=_INK)
                else:
                    d.text((x + self.pad, ty), line, font=self.f_cell, fill=_INK)
            x += w
        self.y += h
        d.line([self.M, self.y, self.W - self.M, self.y], fill=_LINE, width=2)

    def _categories(self, rows):
        totals: dict[str, list] = {}
        for p in rows:
            t = totals.setdefault(p.category_name or "Uncategorized", [Decimal("0"), 0])
            t[0] += p.amount
            t[1] += 1
        if not totals:
            return
        grand = sum((v[0] for v in totals.values()), Decimal("0")) or Decimal("1")
        self._ensure(150, head=False)
        self.y += 40
        self.d.text((self.M, self.y), "Spending by category", font=self.f_title, fill=_EMERALD)
        self.y += 76
        bar_w = 420
        for name, (amt, n) in sorted(totals.items(), key=lambda kv: kv[1][0], reverse=True):
            self._ensure(56, head=False)
            d = self.d
            d.text((self.M, self.y + 8), f"{name}  ({n})", font=self.f_cell, fill=_INK)
            bx = self.W - self.M - bar_w - 260
            d.rounded_rectangle([bx, self.y + 18, bx + bar_w, self.y + 34], radius=8, fill=_IVORY)
            d.rounded_rectangle([bx, self.y + 18, bx + max(16, int(bar_w * float(amt / grand))), self.y + 34],
                                radius=8, fill=_EMERALD)
            text = f"{_whole(amt)}  {float(amt / grand) * 100:.0f}%"
            tw = d.textlength(text, font=self.f_cell_b)
            d.text((self.W - self.M - tw, self.y + 8), text, font=self.f_cell_b, fill=_INK)
            self.y += 56

    def save(self, path: Path) -> Path:
        rows = [p for p, _ in _rows(self.db, self.date_from, self.date_to) if p.status.is_paid]
        rows.sort(key=lambda p: p.initiated_at or datetime.min, reverse=True)       # newest first
        self._new_page()
        self._header(rows)
        if rows:
            self._table_head()
            by_day: dict = {}
            for p in rows:
                by_day.setdefault((p.initiated_at or datetime.now()).date(), []).append(p)
            for day, items in by_day.items():
                self._day_row(datetime.combine(day, datetime.min.time()), sum((p.amount for p in items),
                                                                              Decimal("0")))
                for i, p in enumerate(items):
                    self._row(p, zebra=bool(i % 2))
            self._categories(rows)
        else:
            self.d.text((self.M, self.y + 40), "No expenses in these dates.", font=self.f_cell, fill=_MUTED)
        n = len(self.pages)
        for i, pg in enumerate(self.pages, 1):
            from PIL import ImageDraw

            d = ImageDraw.Draw(pg)
            label = f"EMerger  ·  Page {i} of {n}"
            tw = d.textlength(label, font=self.f_small)
            d.text(((self.W - tw) / 2, self.H - self.M + 10), label, font=self.f_small, fill=_MUTED)
        self.pages[0].save(path, "PDF", resolution=self.DPI, save_all=True, append_images=self.pages[1:],
                           quality=92)
        return path
