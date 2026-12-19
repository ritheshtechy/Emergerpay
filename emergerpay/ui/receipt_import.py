"""Add an expense from a UPI receipt shared by any UPI app (the "Add from receipt" sheet).

Flow: pay in Google Pay / PhonePe / Paytm / any app -> tap Share on the success screen ->
choose EMerger (or + -> Add from receipt -> Choose a payment screenshot) -> the receipt is
read on the phone -> amount, payee and time are filled in -> pick a category -> Confirm.
The same sheet edits a saved expense (Edit in its details).
"""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from kivy.clock import Clock
from kivy.metrics import dp, sp
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.textinput import TextInput
from kivy.utils import escape_markup as esc

from ..core.image_prep import enhanced_copy
from ..core.receipt import ReceiptData, parse_receipt, parse_when_checked
from ..core.service import DuplicateReceipt
from ..core.upi import format_inr, parse_amount
from . import kit as K
from . import theme as T
from .i18n import _
from .screens import app
from .sheets import Sheet as _SheetBase
from .widgets import AppButton, confirm_dialog, secondary, toast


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


class ReceiptSheet(_SheetBase):
    """Add from receipt: pick or share a screenshot, check what was read, pick a category, Confirm.

    data: what was read already (or empty); image_path: the screenshot to read now;
    edit_id: edit that saved expense instead of adding one.
    """

    def __init__(self, data: ReceiptData | None = None, image_path: str | None = None, shared_text: str = "",
                 edit_id: int | None = None, read: bool = False, **kw):
        super().__init__(**kw)
        a = app()
        self.data = data or ReceiptData()
        self.image_path = image_path
        self.shared_text = shared_text or ""
        self.edit_id = edit_id
        self.reading = False
        self.show_more = False
        self.editing_cats = False
        self.adding_cat = False
        self.show_raw = False
        self._first = None
        self.selected = None
        amount, payee, note, when = "", "", "", None
        if edit_id is not None:
            p = a.db.get_payment(edit_id)
            exp = a.db.get_expense(edit_id)
            amount = f"{p.amount:.2f}"
            payee = "" if (p.upi_app == "Cash" and p.payee_name == "Cash") else (p.payee_name or p.payee_vpa)
            note = exp.note if exp else ""
            when = p.initiated_at
            self.selected = p.category_id
            self.cash = p.upi_app == "Cash"
        else:
            self.cash = False
        self.amount = TextInput(text=amount, hint_text="0.00", multiline=False, input_filter="float",
                                input_type="number", halign="left", font_size=sp(42), font_name=_BOLD_FONT,
                                size_hint_y=None, height=dp(64), background_normal="", background_active="",
                                background_color=(0, 0, 0, 0), foreground_color=T.INK, hint_text_color=T.INK3,
                                cursor_color=T.EMERALD, padding=[dp(4), dp(8)])
        self.payee_box, self.payee = K.soft_input("Shop or person", payee, caption=_("Paid to"), max_len=60)
        self.when_box, self.when = K.soft_input("e.g. 18 Dec 2026, 8:29 PM", caption="Date & time")
        self.note_box, self.note = K.soft_input(_("Add a note (optional)") if not self.cash else "What was it for?",
                                                note, max_len=50)
        self.new_box, self.new_cat = K.soft_input(_("New category name"), max_len=30)
        if when:
            self.when.text = _fmt_when(when)
        if edit_id is None:
            self._apply(self.data)
        self.render()
        if read:
            self.load(image_path, shared_text)      # a shared/picked receipt: read it now

    # ------------------------------------------------------------- reading
    def load(self, image_path: str | None, text: str = "") -> None:
        """Read a shared or picked screenshot (and/or shared text), then fill the sheet."""
        self.image_path = image_path
        self.shared_text = text or ""
        problem = image_problem(image_path) if image_path else ""
        if problem:
            self.image_path = None
            self._read_done("", problem, "")
            return
        self.reading = True
        self.render()
        if image_path:
            self._first = None
            app().platform.read_text(image_path, self._read_done)
        else:
            self._read_done("", "", "")

    def pick(self):
        app().platform.pick_image(lambda path: self.load(path, "") if path else None)

    def _read_done(self, ocr_text: str, error: str = "", layout: str = "") -> None:
        a = app()
        first = self._first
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
            # Keep the reason so the user can send it (About > Error log).
            a.crash_guard.record(f"Reading the receipt screenshot failed: {error}")
            data.notes.append("Couldn't read this screenshot. Please enter the amount and who you paid.")
        elif not data.usable and text.strip():
            data.notes.append("Couldn't read the amount from this screenshot. Please enter it.")
        self.data = data
        self._apply(data)
        self.render()

    def _apply(self, data: ReceiptData) -> None:
        a = app()
        if data.amount is not None:
            self.amount.text = f"{data.amount:.2f}"
        if data.payee_name or data.payee_vpa:
            self.payee.text = data.payee_name or data.payee_vpa
        if data.when:
            self.when.text = _fmt_when(data.when)
        sugg = a.svc.receipt_suggestion(data.payee_name, data.payee_vpa)
        if sugg and self.selected is None:
            self.selected = sugg.id

    # -------------------------------------------------------------- render
    def render(self):
        from .screens import detached
        from .sheets import category_tiles

        d = self.data
        b = self.box
        b.clear_widgets()
        title = _("Edit expense") if self.edit_id is not None else _("Add from receipt")
        b.add_widget(K.sheet_head(title, on_close=self.dismiss))
        if self.edit_id is None:
            if self.reading:
                b.add_widget(_strip("scan", "Reading the screenshot...", "Amount and shop are read for you"))
            elif self.image_path or d.raw_text:
                got = d.app or "payment"
                b.add_widget(_strip("check", f"Read from your {esc(got)} receipt",
                                    "Check the details below", tick=d.usable))
            else:
                pick = _strip("scan", "Choose a payment screenshot", "Amount and shop are read for you",
                              dashed=True)
                pick.bind(on_release=lambda *_: self.pick())
                b.add_widget(pick)
        for n in d.notes:
            b.add_widget(K.label(esc(n), size=sp(12.5), color=T.DANGER if "Couldn't" in n or "failed" in n
                                 else T.WARN))
        b.add_widget(K.label(_("Amount"), size=sp(12), color=T.INK2, halign="center"))
        row = BoxLayout(size_hint_y=None, height=dp(64))
        row.add_widget(Label())
        rupee = Label(text="₹", font_size=sp(28), color=T.INK3, size_hint_x=None, width=dp(26), halign="right",
                      valign="middle")
        rupee.bind(size=lambda w, v: setattr(w, "text_size", v))
        row.add_widget(rupee)
        self.amount.size_hint_x, self.amount.width = None, dp(200)
        row.add_widget(detached(self.amount))
        row.add_widget(Label(size_hint_x=None, width=dp(26)))
        row.add_widget(Label())
        b.add_widget(row)
        if d.candidates and self.edit_id is None:
            b.add_widget(K.label("Which is the amount? Tap it:" if (not d.usable or d.amount_unsure)
                                 else "Not right? Tap the amount:", size=sp(12),
                                 color=T.WARN if not d.usable or d.amount_unsure else T.INK2))
            chips = K.HScroll(height=dp(36))
            for amt in d.candidates[:6]:
                c = K.pill(format_inr(amt))
                c.bind(on_release=lambda _c, v=amt: self._use_amount(v))
                chips.add(c)
            b.add_widget(chips)
        b.add_widget(detached(self.payee_box))
        b.add_widget(detached(self.when_box))
        info = []
        if d.payee_vpa:
            info.append(f"UPI ID {esc(d.payee_vpa)}")
        if d.upi_ref:
            info.append(f"UPI ref {esc(d.upi_ref)}")
        if info and self.edit_id is None:
            b.add_widget(K.label(" · ".join(info), size=sp(12), color=T.INK2))
        if d.raw_text.strip() and self.edit_id is None:
            raw = K.LinkLabel(text=("Hide" if self.show_raw else "Show") + " text read from the screenshot",
                              color=T.INK2, font_size=sp(12), size_hint_y=None, height=dp(28))
            raw.bind(on_release=lambda *_: self._toggle_raw())
            b.add_widget(raw)
            if self.show_raw:
                b.add_widget(K.label(esc(d.raw_text.strip()[:1500]), size=sp(12), color=T.INK2))
        self._render_categories(b, category_tiles)
        b.add_widget(detached(self.note_box))
        cancel = secondary(text=_("Cancel"))
        cancel.bind(on_release=lambda *_: self.dismiss())
        ok = AppButton(text=_("Save") if self.edit_id is not None else _("Confirm"))
        ok.bind(on_release=lambda *_: self.confirm())
        self.footer(cancel, ok)

    def _render_categories(self, b, category_tiles):
        head = BoxLayout(size_hint_y=None, height=dp(26))
        head.add_widget(K.label("[b]Category[/b]", size=sp(13.5)))
        edit = K.LinkLabel(text="[b]Done[/b]" if self.editing_cats else "[b]Edit[/b]", markup=True,
                           color=T.EMERALD, font_size=sp(13), size_hint_x=None, width=dp(50))
        edit.bind(on_release=lambda *_: self._toggle_edit())
        head.add_widget(edit)
        b.add_widget(head)
        cats = self._ordered()
        if self.editing_cats:
            b.add_widget(K.label("Add your own, or remove the ones you don't use. Past expenses keep their "
                                 "category.", size=sp(12), color=T.INK2))
            b.add_widget(self._add_row())
            rows = []
            for c in cats:
                icon_name, colour, short = T.cat_style(c)
                rm = AppButton(text="Remove", bg=(0, 0, 0, 0), fg=T.DANGER, font_size=sp(13), height=dp(36),
                               size_hint=(None, None), width=dp(86))
                rm.bind(on_release=lambda _b, cat=c: self._remove_cat(cat))
                r = K.SettingRow(icon_name, c.name, chevron=False, right=rm, tile_colour=colour)
                rows.append(r)
            b.add_widget(K.list_card(rows))
            return
        top = cats[:6]
        if self.selected is not None and all(c.id != self.selected for c in top):
            chosen = [c for c in cats if c.id == self.selected]
            top = chosen + top[:5]
        shown = cats if self.show_more else top
        extra = []
        if not self.show_more and len(cats) > len(top):
            extra.append(("dots", _("More"), (0.42, 0.45, 0.50, 1), self._more))
        extra.append(("plus", "+ New", T.EMERALD, self._start_add))
        b.add_widget(category_tiles(self.selected, self._pick, shown, extra))
        if self.adding_cat:
            b.add_widget(self._add_row())

    def _add_row(self):
        from .screens import detached

        row = BoxLayout(size_hint_y=None, height=self.new_box.height, spacing=dp(8))
        row.add_widget(detached(self.new_box))
        add = AppButton(text="Add", size_hint=(None, None), width=dp(76), height=self.new_box.height)
        add.bind(on_release=lambda *_: self._add_cat())
        hold = AnchorLayout(size_hint_x=None, width=dp(76))
        hold.add_widget(add)
        row.add_widget(hold)
        return row

    def _ordered(self):
        a = app()
        usage = a.db.category_usage()
        return sorted(a.db.list_categories(), key=lambda c: (-usage.get(c.id, 0), c.sort_order))

    # ------------------------------------------------------------- actions
    def _pick(self, cid):
        self.selected = None if self.selected == cid else cid
        self.render()

    def _use_amount(self, value):
        self.amount.text = f"{value:.2f}"

    def _toggle_raw(self):
        self.show_raw = not self.show_raw
        self.render()

    def _more(self):
        self.show_more = True
        self.render()

    def _start_add(self):
        self.adding_cat = True
        self.render()

    def _toggle_edit(self):
        self.editing_cats = not self.editing_cats
        self.adding_cat = False
        self.render()

    def _add_cat(self):
        try:
            cat = app().svc.add_category(self.new_cat.text)
        except ValueError as e:
            toast(str(e))
            return
        self.new_cat.text = ""
        self.selected = cat.id
        self.editing_cats = self.adding_cat = False
        self.render()
        toast(f"Added '{cat.name}'")

    def _remove_cat(self, cat):
        try:
            app().svc.remove_category(cat.id)
        except ValueError as e:
            toast(str(e))
            return
        if self.selected == cat.id:
            self.selected = None
        self.render()
        toast(f"Removed '{cat.name}'")

    def _read_when(self):
        """(datetime or None, ok). Empty = keep what was read / now."""
        text = self.when.text.strip()
        if not text:
            return None, True
        dt, _time_ok = parse_when_checked(text)
        if dt is None:
            return None, False
        return dt, True

    def confirm(self):
        from .sheets import _month_spent

        a = app()
        try:
            amount = parse_amount(self.amount.text)
        except ValueError as e:
            toast(str(e))
            return
        when, ok = self._read_when()
        if not ok:
            toast("Type the date like 18 Dec 2026, 8:29 PM")
            return
        if when and when > a.svc.now().replace(second=59) and when.date() > a.svc.now().date():
            toast("That date is in the future")
            return
        if self.edit_id is not None:
            try:
                p = a.svc.edit_expense(self.edit_id, amount=amount, payee_name=self.payee.text, when=when,
                                       category_id=self.selected, note=self.note.text)
            except ValueError as e:
                toast(str(e))
                return
            self.dismiss()
            toast("Saved")
            a.refresh_current()
            return
        name = self.payee.text.strip()
        vpa = self.data.payee_vpa
        if name == vpa:
            name = ""
        before = _month_spent()
        try:
            p = a.svc.record_receipt(amount, name, vpa, self.data.upi_ref, when or self.data.when, self.selected,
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
        a.after_saved(p, before)
        cat = f" as {p.category_name}" if p.category_name else ""
        toast(f"Added {format_inr(p.amount)} to {p.payee_name or p.payee_vpa}{cat}")
        Clock.schedule_once(lambda dt: a.go("home", root=True), 0.1)


_BOLD_FONT = str(Path(__file__).resolve().parents[1] / "assets" / "fonts" / "EMergerSans-Bold.ttf")


def _fmt_when(dt: datetime) -> str:
    return dt.strftime("%d %b %Y, %I:%M %p").lstrip("0")


def _strip(icon_name: str, title: str, sub: str, dashed: bool = False, tick: bool = False):
    """The tinted strip at the top: pick a screenshot / reading / read from <app>."""
    from kivy.uix.behaviors import ButtonBehavior

    class Strip(ButtonBehavior, K.Box):
        pass

    s = Strip(bg=T.TINT, border=(0.75, 0.83, 0.80, 1) if dashed else (0, 0, 0, 0), radius=dp(16),
              size_hint_y=None, height=dp(66), padding=[dp(14), dp(10)], spacing=dp(12))
    hold = AnchorLayout(size_hint_x=None, width=dp(30))
    hold.add_widget(K.Icon(name=icon_name, px=dp(24), tint=T.EMERALD))
    s.add_widget(hold)
    col = BoxLayout(orientation="vertical")
    t = Label(text=f"[b]{title}[/b]", markup=True, color=T.INK, font_size=sp(14), halign="left", valign="bottom",
              shorten=True)
    t.bind(size=lambda w, v: setattr(w, "text_size", v))
    st = Label(text=sub, color=T.INK2, font_size=sp(12), halign="left", valign="top", shorten=True)
    st.bind(size=lambda w, v: setattr(w, "text_size", v))
    col.add_widget(t)
    col.add_widget(st)
    s.add_widget(col)
    if tick:
        s.add_widget(Label(text=f"[b]{K.ic('check')} Read[/b]", markup=True, color=T.OK, font_size=sp(12),
                           size_hint_x=None, width=dp(60)))
    return s
