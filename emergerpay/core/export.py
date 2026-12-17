"""CSV / PDF export for a date range (FR-23)."""

from __future__ import annotations

import csv
import io
from datetime import datetime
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


def export_csv(db: Storage, date_from: datetime, date_to: datetime, path: str | Path | None = None) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_HEADER)
    for _, row in _rows(db, date_from, date_to):
        w.writerow(row)
    text = buf.getvalue()
    if path:
        Path(path).write_text(text, encoding="utf-8-sig")  # BOM so Excel reads ₹/Tamil correctly
    return text


def export_pdf(db: Storage, date_from: datetime, date_to: datetime, path: str | Path) -> Path:
    """Write a PDF statement. Uses ReportLab when installed, else Pillow (the Android build)."""
    import importlib.util

    if importlib.util.find_spec("reportlab") is None:
        return _export_pdf_pillow(db, date_from, date_to, path)
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    path = Path(path)
    doc = SimpleDocTemplate(str(path), pagesize=landscape(A4), title="EMerger Pay statement",
                            leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24)
    styles = getSampleStyleSheet()
    rows = _rows(db, date_from, date_to)
    total = sum((p.amount for p, _ in rows if p.status.is_paid), Decimal("0"))
    # The base PDF fonts have no rupee glyph, so amounts use "Rs".
    story = [
        Paragraph("EMerger Pay - Expense statement", styles["Title"]),
        Paragraph(f"{date_from:%d %b %Y} to {date_to:%d %b %Y} &nbsp;&nbsp; "
                  f"Total paid: {format_inr(total).replace('₹', 'Rs ')}", styles["Normal"]),
        Spacer(1, 10),
    ]
    cols = [0, 2, 3, 4, 5, 6, 7, 8]
    data = [[CSV_HEADER[i] for i in cols]]
    for _, row in rows:
        data.append([row[i][:40] for i in cols])
    table = Table(data, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f6b5c")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("ALIGN", (3, 1), (3, -1), "RIGHT"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f1f4f8")]),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#e3e7ee")),
    ]))
    story.append(table)
    doc.build(story)
    return path


def _export_pdf_pillow(db: Storage, date_from: datetime, date_to: datetime, path: str | Path) -> Path:
    """Render the statement as A4 page images and save them as a multi-page PDF."""
    from PIL import Image, ImageDraw, ImageFont

    path = Path(path)
    W, H, M = 1754, 1240, 60  # A4 landscape at 150 dpi
    font_file = Path(__file__).resolve().parent.parent / "assets" / "fonts" / "EMergerSans-Regular.ttf"
    bold_file = font_file.with_name("EMergerSans-Bold.ttf")

    def font(size, bold=False):
        try:
            return ImageFont.truetype(str(bold_file if bold else font_file), size)
        except OSError:
            return ImageFont.load_default()

    f_title, f_head, f_cell = font(40, True), font(20, True), font(20)
    rows = _rows(db, date_from, date_to)
    total = sum((p.amount for p, _ in rows if p.status.is_paid), Decimal("0"))
    cols = [0, 2, 3, 4, 5, 6, 7, 8]
    widths = [150, 300, 330, 150, 130, 220, 130, 220]
    row_h = 36
    pages, page, y = [], None, 0

    def new_page():
        nonlocal page, y
        page = Image.new("RGB", (W, H), "white")
        d = ImageDraw.Draw(page)
        y = M
        if not pages:
            d.text((M, y), "EMerger Pay - Expense statement", font=f_title, fill="#1b1f2a")
            y += 60
            d.text((M, y), f"{date_from:%d %b %Y} to {date_to:%d %b %Y}    Total paid: {format_inr(total)}",
                   font=f_cell, fill="#5b6475")
            y += 50
        d.rectangle([M, y, W - M, y + row_h], fill="#0f6b5c")
        x = M + 8
        for c, w in zip(cols, widths):
            d.text((x, y + 7), CSV_HEADER[c], font=f_head, fill="white")
            x += w
        y += row_h
        pages.append(page)

    new_page()
    for i, (_, row) in enumerate(rows):
        if y + row_h > H - M:
            new_page()
        d = ImageDraw.Draw(page)
        if i % 2:
            d.rectangle([M, y, W - M, y + row_h], fill="#f1f4f8")
        x = M + 8
        for c, w in zip(cols, widths):
            text = row[c]
            while text and d.textlength(text, font=f_cell) > w - 12:
                text = text[:-1]
            d.text((x, y + 7), text, font=f_cell, fill="#1b1f2a")
            x += w
        y += row_h
    pages[0].save(path, "PDF", resolution=150, save_all=True, append_images=pages[1:])
    return path
