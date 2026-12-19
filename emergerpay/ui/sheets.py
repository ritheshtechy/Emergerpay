"""Bottom sheets of the 0.0.2 design: Add menu, Cash expense, Filters, Payment details."""
from __future__ import annotations

from decimal import Decimal

from kivy.clock import Clock
from kivy.metrics import dp, sp
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.utils import escape_markup as esc

from ..core.models import PaymentStatus
from ..core.upi import parse_amount
from ..core.upi_apps import app_name
from . import kit as K
from . import theme as T
from .i18n import _
from .screens import app
from .widgets import AppButton, BottomSheet, confirm_dialog, danger_button, secondary, toast


class Sheet(BottomSheet):
    """A sheet whose content is rebuilt by render() into self.box."""

    def __init__(self, **kw):
        super().__init__(auto_dismiss=True, **kw)
        self.box = BoxLayout(orientation="vertical", padding=[dp(18), dp(8), dp(18), dp(18)], spacing=dp(10),
                             size_hint_y=None)
        self.box.bind(minimum_height=self.box.setter("height"))
        self.box.bind(height=lambda *_: setattr(self, "content_height", self.box.height))
        sv = ScrollView(do_scroll_x=False, bar_width=0)
        sv.add_widget(self.box)
        self.add_widget(sv)

    def skip(self):          # Android back button
        self.dismiss()

    def footer(self, *buttons, ratio=(1, 2)):
        row = BoxLayout(size_hint_y=None, height=T.TAP, spacing=dp(10))
        for b, r in zip(buttons, ratio if len(buttons) > 1 else (1,)):
            b.size_hint_x = r
            row.add_widget(b)
        self.box.add_widget(K.spacer(dp(4)))
        self.box.add_widget(row)


def category_tiles(selected, on_pick, cats, extra=(), cols: int = 4) -> GridLayout:
    """4-column grid of category tiles (+ extra tiles like More / + New)."""
    grid = GridLayout(cols=cols, spacing=dp(8), size_hint_y=None)
    grid.bind(minimum_height=grid.setter("height"))
    for cat in cats:
        icon_name, colour, short = T.cat_style(cat)
        t = K.CatTile(name=icon_name, label=short, color=colour, on=cat.id == selected, value=cat.id)
        t.bind(on_release=lambda tile: on_pick(tile.value))
        grid.add_widget(t)
    for icon_name, text, colour, fn in extra:
        t = K.CatTile(name=icon_name, label=text, color=colour)
        t.bind(on_release=lambda *_, f=fn: f())
        grid.add_widget(t)
    return grid


# ================================================================ add menu
class AddMenu(Sheet):
    """The + button: Add from receipt or Cash expense."""

    def __init__(self, **kw):
        super().__init__(**kw)
        a = app()
        self.box.add_widget(K.sheet_head(_("Add expense")))
        for icon_name, title, sub, solid, fn in (
                ("scan", "Add from receipt", "Pick a UPI payment screenshot", True, a.open_import),
                ("cash", "Cash expense", "Type it in, about 5 seconds", False, a.open_cash)):
            opt = Option(icon_name, title, sub, solid)
            opt.bind(on_release=lambda *_, f=fn: (self.dismiss(), Clock.schedule_once(lambda dt: f(), 0.15)))
            self.box.add_widget(opt)
        cancel = secondary(text=_("Cancel"))
        cancel.bind(on_release=lambda *_: self.dismiss())
        self.footer(cancel)


class Option(ButtonBehavior, K.Box):
    def __init__(self, icon_name, title, sub, solid, **kw):
        super().__init__(bg=T.IVORY, radius=dp(18), size_hint_y=None, height=dp(74), padding=dp(14), spacing=dp(14),
                         **kw)
        hold = AnchorLayout(size_hint_x=None, width=dp(46))
        hold.add_widget(K.IconTile(name=icon_name, color=T.EMERALD, solid=solid, box=dp(46), px=dp(23),
                                   radius=dp(15)))
        self.add_widget(hold)
        col = BoxLayout(orientation="vertical")
        t = Label(text=f"[b]{title}[/b]", markup=True, color=T.INK, font_size=sp(15), halign="left", valign="bottom")
        t.bind(size=lambda w, v: setattr(w, "text_size", v))
        s = Label(text=sub, color=T.INK2, font_size=sp(12.5), halign="left", valign="top")
        s.bind(size=lambda w, v: setattr(w, "text_size", v))
        col.add_widget(t)
        col.add_widget(s)
        self.add_widget(col)


# ============================================================= cash expense
class CashSheet(Sheet):
    """Amount-first keypad, reason, one-tap category."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.amount = ""
        self.selected: int | None = None
        self.reason_box, self.reason = K.soft_input("What was it for?", caption="Reason", max_len=50)
        self.render()

    def render(self):
        from .screens import detached

        a = app()
        b = self.box
        b.clear_widgets()
        b.add_widget(K.sheet_head(_("Cash expense"), on_close=self.dismiss))
        b.add_widget(K.label("Amount spent", size=sp(12), color=T.INK2, halign="center"))
        self.amount_lbl = K.label("", size=sp(46), bold=True, halign="center")
        self._show()
        b.add_widget(self.amount_lbl)
        b.add_widget(detached(self.reason_box))
        head = BoxLayout(size_hint_y=None, height=dp(26))
        head.add_widget(K.label("[b]Category[/b]", size=sp(13.5)))
        edit = K.LinkLabel(text="[b]Edit[/b]", markup=True, color=T.EMERALD, font_size=sp(13), size_hint_x=None,
                           width=dp(50))
        edit.bind(on_release=lambda *_: a.go("categories") or self.dismiss())
        head.add_widget(edit)
        b.add_widget(head)
        chips = K.HScroll(height=dp(42))
        for cat in self._cats():
            icon_name, colour, _short = T.cat_style(cat)
            c = CatChip(icon_name, cat.name, colour, on=cat.id == self.selected, value=cat.id)
            c.bind(on_release=lambda ch: self._pick(ch.value))
            chips.add(c)
        b.add_widget(chips)
        b.add_widget(K.NumPad(self._key))
        cancel = secondary(text=_("Cancel"))
        cancel.bind(on_release=lambda *_: self.dismiss())
        save = AppButton(text=_("Save"))
        save.bind(on_release=lambda *_: self.save())
        self.footer(cancel, save)

    def _cats(self):
        a = app()
        usage = a.db.category_usage()
        cats = a.db.list_categories()
        return sorted(cats, key=lambda c: (-usage.get(c.id, 0), c.sort_order))

    def _show(self):
        shown = self.amount or "[color=97a19d]0[/color]"
        self.amount_lbl.text = f"[color=97a19d][size={int(sp(28))}]₹[/size][/color]{shown}"

    def _key(self, key):
        self.amount = K.amount_typed(self.amount, key)
        self._show()

    def _pick(self, cid):
        self.selected = None if self.selected == cid else cid
        self.render()

    def save(self):
        a = app()
        try:
            amount = parse_amount(self.amount)
        except ValueError as e:
            toast(str(e))
            return
        if self.selected is None and not self.reason.text.strip():
            toast("Pick a category or type what it was for")
            return
        before = _month_spent()
        try:
            p = a.svc.record_cash(amount, self.selected, reason=self.reason.text)
        except ValueError as e:
            toast(str(e))
            return
        self.dismiss()
        a.after_saved(p, before)
        cat = f" for {p.category_name}" if p.category_name else ""
        toast(f"Added cash {K.money(p.amount)}{cat}")


class CatChip(ButtonBehavior, K.Box):
    """Rounded chip with a small round icon (the cash sheet's category row)."""

    def __init__(self, icon_name, text, colour, on=False, value=0, **kw):
        super().__init__(bg=T.WHITE if on else T.IVORY, border=colour if on else (0, 0, 0, 0), border_width=1.4,
                         radius=dp(20), size_hint=(None, None), height=dp(40), padding=[dp(6), 0, dp(12), 0],
                         spacing=dp(8), **kw)
        self.value = value
        hold = AnchorLayout(size_hint_x=None, width=dp(28))
        hold.add_widget(K.IconTile(name=icon_name, color=colour, solid=on, box=dp(28), px=dp(15), radius=dp(14)))
        self.add_widget(hold)
        lbl = Label(text=f"[b]{esc(text)}[/b]", markup=True, color=T.INK if on else T.INK2, font_size=sp(12.5),
                    size_hint_x=None)
        lbl.bind(texture_size=lambda w, v: (setattr(w, "width", v[0]), setattr(self, "width", v[0] + dp(54))))
        self.add_widget(lbl)


def _month_spent() -> Decimal:
    from ..core.insights import month_key, monthly_summary

    a = app()
    return monthly_summary(a.db, month_key(a.svc.now())).total


# ================================================================= filters
class FilterSheet(Sheet):
    """History filters: type, category, amount range, sort."""

    def __init__(self, history, **kw):
        super().__init__(**kw)
        self.h = history
        self.min_box, self.min_in = K.soft_input("₹ 0", caption="Min", input_filter="float",
                                                 text=f"{history.f_min:f}" if history.f_min is not None else "")
        self.max_box, self.max_in = K.soft_input("₹ Any", caption="Max", input_filter="float",
                                                 text=f"{history.f_max:f}" if history.f_max is not None else "")
        self.render()

    def render(self):
        from .screens import detached
        from .tabs import SORTS

        a = app()
        h = self.h
        b = self.box
        b.clear_widgets()
        reset = K.LinkLabel(text="[b]Reset[/b]", markup=True, color=T.EMERALD, font_size=sp(13), size_hint_x=None,
                            width=dp(60))
        reset.bind(on_release=lambda *_: (h.reset_filters(), self.min_in.setter("text")(self.min_in, ""),
                                          self.max_in.setter("text")(self.max_in, ""), self.render()))
        b.add_widget(K.sheet_head(_("Filters"), right=reset))
        b.add_widget(K.label("[b]Payment type[/b]", size=sp(13.5)))
        b.add_widget(K.Seg([("all", "All"), ("upi", "UPI"), ("cash", "Cash")], h.f_type, self._type))
        head = BoxLayout(size_hint_y=None, height=dp(24))
        head.add_widget(K.label("[b]Category[/b]", size=sp(13.5)))
        if h.f_cat is not None:
            clr = K.LinkLabel(text="[b]Clear[/b]", markup=True, color=T.EMERALD, font_size=sp(13), size_hint_x=None,
                              width=dp(50))
            clr.bind(on_release=lambda *_: self._cat(None))
            head.add_widget(clr)
        b.add_widget(head)
        b.add_widget(category_tiles(h.f_cat, self._cat, a.db.list_categories()[:8]))
        b.add_widget(K.label("[b]Amount range[/b]", size=sp(13.5)))
        rng = BoxLayout(size_hint_y=None, height=self.min_box.height, spacing=dp(10))
        rng.add_widget(detached(self.min_box))
        rng.add_widget(detached(self.max_box))
        b.add_widget(rng)
        b.add_widget(K.label("[b]Sort by[/b]", size=sp(13.5)))
        sorts = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(8))
        for key, label in SORTS.items():
            c = K.pill(label, on=h.sort == key)
            c.bind(on_release=lambda _c, k=key: self._sort(k))
            sorts.add_widget(c)
        b.add_widget(sorts)
        self._apply_amounts()
        n = len(h.payments())
        show = AppButton(text=f"Show {n} payment{'' if n == 1 else 's'}")
        show.bind(on_release=lambda *_: self.done())
        self.footer(show)

    def _apply_amounts(self):
        def val(t):
            try:
                return Decimal(t) if t.strip() else None
            except Exception:  # noqa: BLE001
                return None
        self.h.f_min, self.h.f_max = val(self.min_in.text), val(self.max_in.text)

    def _type(self, t):
        self.h.f_type = t
        self.render()

    def _cat(self, cid):
        self.h.f_cat = None if self.h.f_cat == cid else cid
        self.h.f_uncat = False
        self.render()

    def _sort(self, key):
        self.h.sort = key
        self.render()

    def done(self):
        self._apply_amounts()
        self.dismiss()
        self.h.refresh()


# ========================================================== payment details
class DetailSheet(Sheet):
    """Tap any payment: big amount, how it was paid, details, Delete / Edit."""

    def __init__(self, payment_id: int, **kw):
        super().__init__(**kw)
        self.pid = payment_id
        self.render()

    def render(self):
        a = app()
        p = a.db.get_payment(self.pid)
        b = self.box
        b.clear_widgets()
        if p is None:
            self.dismiss()
            return
        exp = a.db.get_expense(p.id)
        cat = a.db.get_category(p.category_id)
        icon_name, colour, _short = T.cat_style(cat)
        b.add_widget(K.sheet_head(""))
        top = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(150), spacing=dp(2))
        hold = AnchorLayout(size_hint_y=None, height=dp(56))
        hold.add_widget(K.IconTile(name=icon_name, color=colour, box=dp(52), px=dp(26), radius=dp(18)))
        top.add_widget(hold)
        name = p.payee_name or p.payee_vpa
        if p.upi_app == "Cash" and exp and exp.note and p.payee_name == "Cash":
            name = exp.note
        top.add_widget(K.label(esc(name), size=sp(13), color=T.INK2, halign="center"))
        top.add_widget(K.label(f"[b]{K.money(p.amount)}[/b]", size=sp(34), halign="center",
                               color=T.INK3 if p.status in (PaymentStatus.FAILED, PaymentStatus.REFUNDED) else T.INK))
        top.add_widget(_status_pill(p))
        b.add_widget(top)
        rows = []
        if p.initiated_at:
            rows.append(_detail_row("Date", p.initiated_at.strftime("%a %d %b %Y, %I:%M %p")))
        rows.append(_detail_row("Category", cat.name if cat else _("Uncategorized")))
        if p.upi_app == "Cash":
            rows.append(_detail_row("Paid via", "Cash"))
            if p.payee_name and p.payee_name != "Cash":
                rows.append(_detail_row("Paid to", p.payee_name))
        else:
            if p.upi_app:
                rows.append(_detail_row("Paid via", app_name(p.upi_app) if p.upi_app != "receipt" else "UPI"))
            if p.payee_vpa and "@" in p.payee_vpa:
                rows.append(_detail_row("UPI ID", p.payee_vpa))
            if p.upi_txn_id:
                rows.append(_detail_row("UPI ref", p.upi_txn_id))
        note = exp.note if exp and exp.note and not (p.upi_app == "Cash" and p.payee_name == "Cash") else ""
        rows.append(_detail_row("Note", note or "[color=97a19d]None[/color]"))
        if p.receipt_path:
            r = K.SettingRow("image", "Receipt screenshot", value="View", chevron=True)
            r.bind(on_release=lambda *_: _show_image(p.receipt_path))
            rows.append(r)
        card = K.list_card(rows)
        card.padding = [dp(4), dp(2)]
        b.add_widget(card)
        if p.status.is_paid:
            refund = K.LinkLabel(text="Mark as refunded", color=T.INK2, font_size=sp(12.5), size_hint_y=None,
                                 height=dp(30))
            refund.bind(on_release=lambda *_: self._refund())
            b.add_widget(refund)
        delete = danger_button(text=f"{K.ic('x')}  Delete", markup=True)
        delete.bind(on_release=lambda *_: confirm_dialog(
            "Delete this expense?", f"{K.money(p.amount)} to {esc(p.payee_name or p.payee_vpa)} will be removed.",
            self._delete, yes="Delete", danger=True))
        edit = AppButton(text=_("Edit"))
        edit.bind(on_release=lambda *_: self._edit())
        self.footer(delete, edit, ratio=(1, 1))

    def _delete(self):
        a = app()
        a.svc.delete_expense(self.pid)
        self.dismiss()
        toast("Expense deleted")
        a.refresh_current()

    def _refund(self):
        a = app()
        a.svc.mark_refunded(self.pid)
        toast("Marked as refunded")
        self.render()
        a.refresh_current()

    def _edit(self):
        from ..core.receipt import ReceiptData
        from .receipt_import import ReceiptSheet

        self.dismiss()
        ReceiptSheet(ReceiptData(), edit_id=self.pid).open()


def _status_pill(p) -> AnchorLayout:
    if p.upi_app == "Cash" and p.status.is_paid:
        text, fg, bg = f"{K.ic('cash')} Paid in cash", T.INK2, T.SEG_BG
    elif p.status is PaymentStatus.PAID_VERIFIED:
        text, fg, bg = f"{K.ic('check')} Verified from receipt", T.OK, T.OK_BG
    elif p.status is PaymentStatus.PAID_UNVERIFIED:
        text, fg, bg = f"{K.ic('check')} Paid", T.OK, T.OK_BG
    elif p.status is PaymentStatus.FAILED:
        text, fg, bg = "Failed", T.DANGER, T.DANGER_BG
    elif p.status is PaymentStatus.REFUNDED:
        text, fg, bg = "Refunded", T.INK2, T.SEG_BG
    else:
        text, fg, bg = "Pending", T.PENDING, T.PENDING_BG
    pill = K.Box(bg=bg, radius=dp(12), size_hint=(None, None), height=dp(24), padding=[dp(10), 0])
    lbl = Label(text=f"[b]{text}[/b]", markup=True, font_size=sp(12), color=fg)
    lbl.bind(texture_size=lambda w, v: setattr(pill, "width", v[0] + dp(20)))
    pill.add_widget(lbl)
    hold = AnchorLayout(size_hint_y=None, height=dp(28))
    hold.add_widget(pill)
    return hold


def _detail_row(label: str, value: str) -> BoxLayout:
    row = BoxLayout(size_hint_y=None, height=dp(44), padding=[dp(14), 0], spacing=dp(10))
    row.divider = False
    a = Label(text=f"[b]{label}[/b]", markup=True, color=T.INK2, font_size=sp(13), size_hint_x=None, width=dp(92),
              halign="left", valign="middle")
    a.bind(size=lambda w, v: setattr(w, "text_size", v))
    b = Label(text=value if value.startswith("[color") else f"[b]{esc(value)}[/b]", markup=True, color=T.INK,
              font_size=sp(13.5), halign="right", valign="middle", shorten=True)
    b.bind(size=lambda w, v: setattr(w, "text_size", v))
    row.add_widget(a)
    row.add_widget(b)
    return row


def _show_image(path: str) -> None:
    from kivy.uix.image import Image
    from kivy.uix.modalview import ModalView

    from .receipt_import import preview_copy

    shown = preview_copy(path) or path
    view = ModalView(size_hint=(0.94, 0.86), background="", background_color=(0, 0, 0, 0.85))
    img = Image(source=shown, fit_mode="contain")
    img.bind(on_touch_down=lambda *_: view.dismiss())
    view.add_widget(img)
    view.open()
