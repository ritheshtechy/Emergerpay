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
from kivy.uix.label import Label
from kivy.uix.image import Image
from kivy.uix.scrollview import ScrollView
from kivy.uix.stacklayout import StackLayout
from kivy.utils import escape_markup as esc
from kivy.utils import get_color_from_hex

from ..core.image_prep import enhanced_copy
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
        if first is None and self.image_path:
            # No amount, or no believable time (small text)? Read a cleaned-up, enlarged
            # copy once more (dark-mode receipts, thin digits, tiny time) before asking the user.
            seen = parse_receipt("\n".join(t for t in (self.shared_text, ocr_text) if t), layout)
            if not seen.usable or not seen.time_read:
                second = enhanced_copy(self.image_path)
                if second:
                    self._first = (ocr_text, layout, error, seen.usable)
                    a.platform.read_text(second, self._read_done)
                    return
        if first is not None:
            self._first = None
            error = error or first[2]
            ocr_text = "\n".join(t for t in (first[0], ocr_text) if t)
            # The second copy is enlarged, so its text looks taller: if the first read already
            # had the amount, keep its sizes (the second read only adds the time).
            layout = first[1] if first[3] else "\n".join(t for t in (first[1], layout) if t)
        self.reading = False
        text = "\n".join(t for t in (self.shared_text, ocr_text) if t)
        data = parse_receipt(text, layout)
        if error and not data.usable:
            # Keep the reason so the user can send it (Settings > Error log).
            a.crash_guard.record(f"Reading the receipt screenshot failed: {error}")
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
    """'What was this expense?' popup: check the details, pick a category, confirm.

    cash=True: the same popup for money spent in cash (amount, what for, category).
    """

    def __init__(self, data: ReceiptData, image_path: str | None = None, cash: bool = False, **kw):
        super().__init__(auto_dismiss=False, **kw)
        a = app()
        self.data = data
        self.image_path = image_path
        self.cash = cash
        sugg = None if cash else a.svc.receipt_suggestion(data.payee_name, data.payee_vpa)
        self.selected = sugg.id if sugg else None
        self._load_cats(sugg)
        self.show_more = False
        self.show_raw = False
        self.editing = False
        self.new_cat = field(_("New category name"), max_len=30)

        self.amount = field("Amount (₹)", text=f"{data.amount:.2f}" if data.amount else "",
                            input_filter="float", input_type="number")
        self.payee = field("Paid to (optional)" if cash else "Paid to",
                           text=data.payee_name or data.payee_vpa, max_len=60)
        self.note = field("What was it for? e.g. Tea, Auto fare" if cash else _("Note (optional)"), max_len=50)

        self.box = BoxLayout(orientation="vertical", padding=[dp(18), dp(18), dp(18), dp(12)], spacing=dp(10),
                             size_hint_y=None)
        self.box.bind(minimum_height=self.box.setter("height"))
        self.box.bind(height=lambda *_: setattr(self, "content_height", self.box.height))
        sv = ScrollView(do_scroll_x=False, bar_width=dp(3))
        sv.add_widget(self.box)
        self.add_widget(sv)
        self.render()

    def _load_cats(self, sugg=None):
        a = app()
        cats = a.db.list_categories()
        usage = a.db.category_usage()
        ranked = sorted(cats, key=lambda c: (-usage.get(c.id, 0), c.sort_order))
        chosen = next((c for c in cats if c.id == self.selected), None)
        self.top_cats = ranked[:6]
        if chosen and chosen not in self.top_cats:
            self.top_cats = [chosen] + self.top_cats[:5]
        self.more_cats = [c for c in cats if c not in self.top_cats]
        if self.selected is not None and chosen is None:
            self.selected = None          # it was removed

    def render(self):
        from .screens import detached

        d = self.data
        b = self.box
        b.clear_widgets()
        if self.cash:
            self._render_cash(b, detached)
            return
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

        self._render_categories(b)
        b.add_widget(detached(self.note))
        self._render_buttons(b)

    def _render_cash(self, b, detached):
        b.add_widget(txt("[b]Cash expense[/b]", size=T.FONT_LG))
        b.add_widget(muted("Amount spent"))
        b.add_widget(detached(self.amount))
        b.add_widget(muted("Reason"))
        b.add_widget(detached(self.note))
        self._render_categories(b)
        b.add_widget(detached(self.payee))
        self._render_buttons(b)

    def _render_categories(self, b):
        from .screens import detached

        head = BoxLayout(size_hint_y=None, height=dp(36))
        head.add_widget(txt("[b]Category[/b]"))
        edit = AppButton(text="Done" if self.editing else "Edit", bg=(0, 0, 0, 0), fg=T.BRAND,
                         font_size=T.FONT_SM, height=dp(36), size_hint_x=None, width=dp(80))
        edit.bind(on_release=lambda *_: self._toggle_edit())
        head.add_widget(edit)
        b.add_widget(head)
        if self.editing:
            b.add_widget(muted("Add your own, or remove the ones you don't use. "
                               "Past expenses keep their category."))
            add_row = BoxLayout(size_hint_y=None, height=T.TAP, spacing=dp(8))
            add_row.add_widget(detached(self.new_cat))
            add = AppButton(text="Add", size_hint_x=None, width=dp(80))
            add.bind(on_release=lambda *_: self._add_cat())
            add_row.add_widget(add)
            b.add_widget(add_row)
            for c in self.top_cats + self.more_cats:
                row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
                name = Label(text=c.name, color=T.INK, font_size=T.FONT, halign="left", valign="middle")
                name.bind(size=lambda w, sz: setattr(w, "text_size", sz))
                row.add_widget(name)
                rm = AppButton(text="Remove", bg=(0, 0, 0, 0), fg=T.DANGER, font_size=T.FONT_SM,
                               height=dp(44), size_hint_x=None, width=dp(96))
                rm.bind(on_release=lambda _b, cat=c: self._remove_cat(cat))
                row.add_widget(rm)
                b.add_widget(row)
            return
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
        new = Chip(text="+ New", accent=T.BRAND)
        new.bind(on_release=lambda *_: self._toggle_edit())
        stack.add_widget(new)
        b.add_widget(stack)

    def _render_buttons(self, b):
        btns = BoxLayout(size_hint_y=None, height=T.TAP, spacing=dp(10))
        cancel = secondary(text="Cancel")
        cancel.bind(on_release=lambda *_: self.dismiss())
        ok = AppButton(text="Save" if self.cash else "Confirm")
        ok.bind(on_release=lambda *_: self.confirm())
        btns.add_widget(cancel)
        btns.add_widget(ok)
        b.add_widget(btns)

    def _toggle_edit(self):
        self.editing = not self.editing
        self.render()

    def _add_cat(self):
        try:
            cat = app().svc.add_category(self.new_cat.text)
        except ValueError as e:
            toast(str(e))
            return
        self.new_cat.text = ""
        self.selected = cat.id
        self.editing = False
        self._load_cats()
        self.render()
        toast(f"Added '{cat.name}'")

    def _remove_cat(self, cat):
        try:
            app().svc.remove_category(cat.id)
        except ValueError as e:
            toast(str(e))
            return
        self._load_cats()
        self.render()
        toast(f"Removed '{cat.name}'")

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
        if self.cash:
            self._confirm_cash(amount)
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

    def _confirm_cash(self, amount):
        a = app()
        if self.selected is None and not self.note.text.strip():
            toast("Pick a category or type what it was for")
            return
        try:
            p = a.svc.record_cash(amount, self.selected, reason=self.note.text, paid_to=self.payee.text)
        except ValueError as e:
            toast(str(e))
            return
        self.dismiss()
        a.after_categorized(p.id, p.category_id, quiet=True)
        cat = f" for {p.category_name}" if p.category_name else ""
        toast(f"Added cash {format_inr(p.amount)}{cat}")
        Clock.schedule_once(lambda dt: a.go("home", root=True), 0.1)
