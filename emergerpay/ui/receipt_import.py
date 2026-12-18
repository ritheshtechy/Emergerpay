"""Add an expense from a UPI receipt shared by any UPI app.

Flow: pay in Google Pay / PhonePe / Paytm / any app -> tap Share on the
success screen -> choose EMerger -> (Upload screenshot) -> the receipt
is read on the phone -> "What was this expense?" -> Confirm -> saved.
"""

from __future__ import annotations

import time
from pathlib import Path

from kivy.clock import Clock
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.image import Image
from kivy.uix.scrollview import ScrollView
from kivy.uix.stacklayout import StackLayout
from kivy.utils import escape_markup as esc
from kivy.utils import get_color_from_hex

from ..core.receipt import ReceiptData, parse_receipt
from ..core.service import DuplicateReceipt
from ..core.upi import format_inr, parse_amount
from . import theme as T
from .i18n import _
from .screens import BaseScreen, app, field, muted, txt
from .widgets import AppButton, BottomSheet, Card, Chip, confirm_dialog, secondary, toast


def preview_copy(path: str) -> str | None:
    """A PNG copy for display (shared files may have no extension; Kivy also caches by path)."""
    try:
        from PIL import Image as PILImage, ImageOps

        from ..core.service import MAX_IMAGE_PIXELS

        PILImage.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS

        out_dir = Path(path).parent / "receipt_previews"
        out_dir.mkdir(parents=True, exist_ok=True)
        for old in out_dir.glob("*.png"):
            old.unlink(missing_ok=True)
        out = out_dir / f"preview_{int(time.time() * 1000)}.png"
        with PILImage.open(path) as im:
            im = ImageOps.exif_transpose(im)
            im.thumbnail((900, 1600))
            im.save(out)
        return str(out)
    except Exception:
        return None


def image_problem(path: str) -> str:
    """Why an image from another app can't be used ("" if it's fine). Reads only the header."""
    try:
        from PIL import Image as PILImage

        from ..core.service import MAX_IMAGE_PIXELS

        with PILImage.open(path) as im:
            w, h = im.size
        if w * h > MAX_IMAGE_PIXELS:
            return "This image is too large to be a receipt screenshot."
        return ""
    except Exception:
        return "This file isn't an image EMerger can read."


def enhanced_copy(path: str) -> str | None:
    """A copy that's easier to read: grayscale, dark mode inverted, contrast boosted, enlarged."""
    try:
        from PIL import Image as PILImage, ImageOps, ImageStat

        from ..core.service import MAX_IMAGE_PIXELS

        PILImage.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
        with PILImage.open(path) as im:
            g = ImageOps.exif_transpose(im).convert("L")
        if ImageStat.Stat(g).mean[0] < 110:       # dark theme: make it dark text on white
            g = ImageOps.invert(g)
        g = ImageOps.autocontrast(g, cutoff=1)
        if g.width < 1400:
            scale = min(2.0, 2400 / g.width)
            g = g.resize((int(g.width * scale), int(g.height * scale)), PILImage.LANCZOS)
        out = Path(path).with_name(f"enhanced_{int(time.time() * 1000)}.png")
        for old in Path(path).parent.glob("enhanced_*.png"):
            old.unlink(missing_ok=True)
        g.save(out)
        return str(out)
    except Exception:
        return None


class ImportScreen(BaseScreen):
    title = "Add from receipt"

    def __init__(self, **kw):
        super().__init__(**kw)
        self.image_path: str | None = None
        self.shared_text = ""
        self.reading = False

    def refresh(self):
        a = app()
        b = self.body
        b.clear_widgets()
        how = Card()
        how.add_widget(txt("[b]Add any UPI payment in seconds[/b]"))
        how.add_widget(muted("1. Pay in Google Pay, PhonePe, Paytm or any UPI app.\n"
                             "2. On the payment success screen tap [b]Share[/b] and choose [b]EMerger[/b].\n"
                             "3. Pick the category and confirm."))
        b.add_widget(how)

        if self.image_path:
            prev = preview_copy(self.image_path)
            if prev:
                img = Image(source=prev, size_hint_y=None, height=dp(300), fit_mode="contain")
                b.add_widget(img)
        self.status = muted("Reading the receipt..." if self.reading else "", halign="center")
        b.add_widget(self.status)

        up = AppButton(text="Upload screenshot")
        up.bind(on_release=lambda *_: a.platform.pick_image(self.on_picked))
        b.add_widget(up)
        manual = secondary(text="Enter it myself")
        manual.bind(on_release=lambda *_: self.open_sheet(ReceiptData()))
        b.add_widget(manual)

    # -------------------------------------------------------------- input
    def load(self, image_path: str | None, text: str = "") -> None:
        """Called for a share (image and/or text) or an uploaded screenshot."""
        self.image_path = image_path
        self.shared_text = text or ""
        self.reading = True
        if app().sm.current == self.name:
            self.refresh()
        problem = image_problem(image_path) if image_path else ""
        if problem:
            self.image_path = None
            self._read_done("", problem, "")
        elif image_path:
            self._first = None
            app().platform.read_text(image_path, self._read_done)
        else:
            self._read_done("", "", "")

    def on_picked(self, path):
        if path:
            self.load(path, "")

    def _read_done(self, ocr_text: str, error: str = "", layout: str = "") -> None:
        a = app()
        first = getattr(self, "_first", None)
        if first is None and self.image_path and not error:
            # No amount found? Read a cleaned-up copy once more (dark-mode receipts,
            # big thin digits) before asking the user.
            if not parse_receipt("\n".join(t for t in (self.shared_text, ocr_text) if t), layout).usable:
                second = enhanced_copy(self.image_path)
                if second:
                    self._first = (ocr_text, layout)
                    a.platform.read_text(second, self._read_done)
                    return
        if first is not None:
            self._first = None
            ocr_text = "\n".join(t for t in (first[0], ocr_text) if t)
            layout = "\n".join(t for t in (first[1], layout) if t)
            error = ""          # the first read worked; a failed second read isn't an error
        self.reading = False
        if error:
            # Keep the reason so the user can send it (Settings > Error log).
            a.crash_guard.record(f"Reading the receipt screenshot failed: {error}")
        text = "\n".join(t for t in (self.shared_text, ocr_text) if t)
        data = parse_receipt(text, layout)
        if error and not data.usable:
            data.notes.append("Couldn't read this screenshot. Please enter the amount and who you paid.")
        if hasattr(self, "status"):
            self.status.text = "" if data.usable else \
                "Couldn't read the amount from this screenshot. Please enter it below."
        self.open_sheet(data)

    def open_sheet(self, data: ReceiptData) -> None:
        if app().locked:
            # A share can arrive just before the app locks; show it after unlock.
            self._pending_data = data
            return
        ReceiptSheet(data, self.image_path).open()

    def on_enter(self, *a):
        data, self._pending_data = getattr(self, "_pending_data", None), None
        if data is not None:
            ReceiptSheet(data, self.image_path).open()


class ReceiptSheet(BottomSheet):
    """'What was this expense?' popup: check the details, pick a category, confirm."""

    def __init__(self, data: ReceiptData, image_path: str | None = None, **kw):
        super().__init__(auto_dismiss=False, **kw)
        a = app()
        self.data = data
        self.image_path = image_path
        sugg = a.svc.receipt_suggestion(data.payee_name, data.payee_vpa)
        cats = a.db.list_categories()
        usage = a.db.category_usage()
        ranked = sorted(cats, key=lambda c: (-usage.get(c.id, 0), c.sort_order))
        self.top_cats = ranked[:6]
        if sugg and sugg not in self.top_cats:
            self.top_cats = [sugg] + self.top_cats[:5]
        self.more_cats = [c for c in cats if c not in self.top_cats]
        self.selected = sugg.id if sugg else None
        self.show_more = False
        self.show_raw = False

        self.amount = field("Amount (₹)", text=f"{data.amount:.2f}" if data.amount else "",
                            input_filter="float", input_type="number")
        self.payee = field("Paid to", text=data.payee_name or data.payee_vpa, max_len=60)
        self.note = field(_("Note (optional)"), max_len=50)

        self.box = BoxLayout(orientation="vertical", padding=[dp(18), dp(18), dp(18), dp(12)], spacing=dp(10),
                             size_hint_y=None)
        self.box.bind(minimum_height=self.box.setter("height"))
        self.box.bind(height=lambda *_: setattr(self, "content_height", self.box.height))
        sv = ScrollView(do_scroll_x=False, bar_width=dp(3))
        sv.add_widget(self.box)
        self.add_widget(sv)
        self.render()

    def render(self):
        from .screens import detached

        d = self.data
        b = self.box
        b.clear_widgets()
        b.add_widget(txt("[b]What was this expense?[/b]", size=T.FONT_LG))
        for n in d.notes:
            b.add_widget(muted(esc(n), color=T.DANGER))
        if not d.usable:
            b.add_widget(muted("Check the amount and who you paid.", color=T.WARN))
        b.add_widget(muted("Amount"))
        b.add_widget(detached(self.amount))
        if d.candidates:
            b.add_widget(muted("Which is the amount? Tap it:" if not d.usable else "Not right? Tap the amount:",
                               color=T.WARN if not d.usable else T.MUTED))
            row = StackLayout(size_hint_y=None, spacing=dp(8))
            row.bind(minimum_height=row.setter("height"))
            for amt in d.candidates[:6]:
                chip = Chip(text=format_inr(amt), accent=T.BRAND)
                chip.bind(on_release=lambda _c, v=amt: self._use_amount(v))
                row.add_widget(chip)
            b.add_widget(row)
        b.add_widget(muted("Paid to"))
        b.add_widget(detached(self.payee))
        info = []
        if d.payee_vpa:
            info.append(f"UPI ID {esc(d.payee_vpa)}")
        if d.when:
            info.append(f"{d.when:%d %b %Y, %I:%M %p}")
        if d.upi_ref:
            info.append(f"UPI ref {esc(d.upi_ref)}")
        if d.app:
            info.append(esc(d.app))
        if info:
            b.add_widget(muted(" · ".join(info)))
        if d.raw_text.strip():
            raw_btn = AppButton(text="Hide text read from the screenshot" if self.show_raw
                                else "Show text read from the screenshot",
                                bg=(0, 0, 0, 0), fg=T.MUTED, font_size=T.FONT_SM, height=dp(36))
            raw_btn.bind(on_release=lambda *_: self._toggle_raw())
            b.add_widget(raw_btn)
            if self.show_raw:
                b.add_widget(muted(esc(d.raw_text.strip()[:1500])))

        b.add_widget(txt("[b]Category[/b]"))
        stack = StackLayout(size_hint_y=None, spacing=dp(8))
        stack.bind(minimum_height=stack.setter("height"))
        for c in self.top_cats + (self.more_cats if self.show_more else []):
            chip = Chip(text=c.name, value=c.id, group="rcat", accent=get_color_from_hex(c.color),
                        state="down" if c.id == self.selected else "normal")
            chip.bind(on_release=lambda ch: self._pick(ch))
            stack.add_widget(chip)
        if not self.show_more and self.more_cats:
            more = Chip(text=_("More") + " ...", accent=T.MUTED)
            more.bind(on_release=lambda *_: self._more())
            stack.add_widget(more)
        b.add_widget(stack)
        b.add_widget(detached(self.note))

        btns = BoxLayout(size_hint_y=None, height=T.TAP, spacing=dp(10))
        cancel = secondary(text="Cancel")
        cancel.bind(on_release=lambda *_: self.dismiss())
        ok = AppButton(text="Confirm")
        ok.bind(on_release=lambda *_: self.confirm())
        btns.add_widget(cancel)
        btns.add_widget(ok)
        b.add_widget(btns)

    def _pick(self, chip):
        self.selected = chip.value if chip.state == "down" else None

    def _use_amount(self, value):
        self.amount.text = f"{value:.2f}"

    def _toggle_raw(self):
        self.show_raw = not self.show_raw
        self.render()

    def _more(self):
        self.show_more = True
        self.render()

    def skip(self):  # Android back button
        self.dismiss()

    def confirm(self):
        a = app()
        try:
            amount = parse_amount(self.amount.text)
        except ValueError as e:
            toast(str(e))
            return
        name = self.payee.text.strip()
        vpa = self.data.payee_vpa
        if name == vpa:
            name = ""
        try:
            p = a.svc.record_receipt(amount, name, vpa, self.data.upi_ref, self.data.when, self.selected,
                                     note=self.note.text, app=self.data.app, status=self.data.status,
                                     receipt_image=self.image_path, receipts_dir=a.receipts_dir)
        except DuplicateReceipt as e:
            dup = e.payment   # "e" no longer exists once the except block ends
            self.dismiss()
            confirm_dialog("Already added", f"This payment of {format_inr(dup.amount)} is already in your "
                           "expenses.", lambda: a.open_detail(dup.id), yes="View it", no="OK")
            return
        except ValueError as e:
            toast(str(e))
            return
        self.dismiss()
        a.after_categorized(p.id, p.category_id, quiet=True)
        cat = f" as {p.category_name}" if p.category_name else ""
        toast(f"Added {format_inr(p.amount)} to {p.payee_name or p.payee_vpa}{cat}")
        Clock.schedule_once(lambda dt: a.go("home", root=True), 0.1)
