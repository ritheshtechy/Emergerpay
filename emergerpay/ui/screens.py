"""All app screens (PRD section 7)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from decimal import Decimal

from kivy.app import App
from kivy.clock import Clock
from kivy.metrics import dp, sp
from kivy.properties import StringProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.screenmanager import Screen
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget
from kivy.utils import escape_markup as esc

from ..core.insights import month_key
from ..core.models import PaymentStatus
from ..core.upi import format_inr, parse_amount
from ..core.upi_apps import app_name
from . import theme as T
from .kit import PageScroll
from .i18n import _
from .widgets import (
    AppButton, Card, ListBox, PaymentRow,
    secondary, toast,
)


# ----------------------------------------------------------------- helpers
def app():
    return App.get_running_app()


def txt(text="", *, color=T.INK, size=T.FONT, bold=False, halign="left", **kw) -> Label:
    w = Label(text=text, color=color, font_size=size, bold=bold, halign=halign, valign="middle",
              markup=True, size_hint_y=None, **kw)
    w.bind(width=lambda *_: setattr(w, "text_size", (w.width, None)),
           texture_size=lambda *_: setattr(w, "height", max(w.texture_size[1], dp(4))))
    w.height = dp(4) if not text else w.height
    return w


def muted(text="", **kw) -> Label:
    kw.setdefault("size", T.FONT_SM)
    kw.setdefault("color", T.MUTED)
    return txt(text, **kw)


FIELD_BG = str(Path(__file__).resolve().parents[1] / "assets" / "field_bg.png")


def field(hint="", text="", *, multiline=False, input_filter=None, password=False, max_len=None,
          input_type="text") -> TextInput:
    """Text box. input_type picks the phone keyboard: "number", "tel", "text"."""
    ti = TextInput(hint_text=hint, text=text, multiline=multiline, input_filter=input_filter, password=password,
                   input_type=input_type,
                   size_hint_y=None, height=T.TAP, font_size=T.FONT, padding=[dp(14), dp(15)],
                   foreground_color=T.INK, hint_text_color=T.INK3, cursor_color=T.BRAND, write_tab=False)
    # The design's soft ivory field with rounded corners.
    # A real rounded picture, tinted ivory. With no picture (background_normal ""), Kivy's
    # border image borrows the last texture drawn, and the background colour drawn on top
    # left the typed words invisible (names and budget amounts while typing).
    ti.background_normal = ti.background_active = FIELD_BG
    ti.background_color = T.IVORY
    ti.border = (32, 32, 32, 32)
    if max_len:
        ti.bind(text=lambda w, v: setattr(w, "text", v[:max_len]) if len(v) > max_len else None)
    return ti


def detached(w):
    """Remove a reused widget from its old parent before adding it again.

    Screens rebuild their content on every visit; a widget kept across visits
    still belongs to the previous layout and Kivy refuses to add it twice.
    """
    if w.parent is not None:
        w.parent.remove_widget(w)
    return w


def status_label(p) -> str:
    if p.upi_app == "Cash" and p.status is PaymentStatus.PAID_VERIFIED:
        return "Paid in cash"
    return _(p.status.label) if p.status.label in ("Paid", "Failed", "Pending") else p.status.label


def row(*widgets, height=None, spacing=dp(10)) -> BoxLayout:
    b = BoxLayout(spacing=spacing, size_hint_y=None, height=height or T.TAP)
    for w in widgets:
        b.add_widget(detached(w))
    return b


def gap(h=dp(8)) -> Widget:
    return Widget(size_hint_y=None, height=h)


def payee_label(p) -> str:
    """Who was paid: name, plus the UPI ID when there is a real one."""
    vpa = p.payee_vpa if p.payee_vpa and not p.payee_vpa.startswith("receipt:") else ""
    name = p.payee_name or vpa
    return f"{name} ({vpa})" if vpa and name != vpa else name


def status_colors(status: PaymentStatus):
    return T.STATUS_COLORS[status.value]


def status_tag(p) -> tuple[str, tuple]:
    """The small tag under the amount: ('✓ Verified', green), ('Cash', grey), ('Failed', red)..."""
    from .kit import ic

    if p.status is PaymentStatus.PAID_VERIFIED:
        if p.upi_app == "Cash":
            return f"{ic('cash')} Cash", T.INK3
        return f"{ic('check')} Verified", T.OK
    if p.status is PaymentStatus.PAID_UNVERIFIED:
        return f"{ic('check')} Paid", T.OK
    if p.status is PaymentStatus.FAILED:
        return "Failed", T.DANGER
    if p.status is PaymentStatus.REFUNDED:
        return "Refunded", T.INK3
    return "Pending", T.PENDING


def payment_row(p, on_tap, with_date: bool = False, divider: bool = False) -> PaymentRow:
    """One expense: category tile, name, 'Food · 10:50 AM', amount and its tag."""
    a = app()
    cat = a.db.get_category(p.category_id)
    icon_name, colour, short = T.cat_style(cat)
    when = ""
    if p.initiated_at:
        when = p.initiated_at.strftime("%d %b · %I:%M %p" if with_date else "%I:%M %p").lstrip("0")
    name = p.payee_name or p.payee_vpa
    if p.upi_app == "Cash":
        exp = a.db.get_expense(p.id)
        if exp and exp.note:
            name = exp.note if p.payee_name == "Cash" else f"{exp.note} · {p.payee_name}"
    sub = f"{esc(short) if cat else '[color=a86a12]' + _('Uncategorized') + '[/color]'} · {when}"
    tag, tag_colour = status_tag(p)
    r = PaymentRow(name=esc(name), subtitle=sub, amount=format_inr(p.amount), status_text=tag,
                   status_fg=tag_colour, accent=colour, icon_name=icon_name, divider=divider,
                   struck=p.status in (PaymentStatus.FAILED, PaymentStatus.REFUNDED), payment_id=p.id)
    r.bind(on_release=lambda *_: on_tap(p.id))
    return r


class AppBar(BoxLayout):
    """Page title (or the EMerger logo), an optional back button and action icons."""
    title = StringProperty("")

    def __init__(self, title: str = "", back: bool = False, logo: bool = False, **kw):
        super().__init__(size_hint_y=None, height=dp(62), padding=[dp(16), dp(8), dp(16), dp(6)], spacing=dp(12),
                         title=title, **kw)
        from .kit import IconButton

        if back:
            b = IconButton(name="left", px=dp(20))
            b.bind(on_release=lambda *_: app().go_back())
            self.add_widget(_middle(b))
        if logo:
            mark = Label(text="E", bold=True, color=T.WHITE, font_size=dp(17), size_hint=(None, None),
                         size=(dp(32), dp(32)))
            with mark.canvas.before:
                from kivy.graphics import Color, RoundedRectangle

                Color(rgba=T.EMERALD)
                rr = RoundedRectangle(radius=[dp(10)], pos=mark.pos, size=mark.size)
            mark.bind(pos=lambda w, v: setattr(rr, "pos", v), size=lambda w, v: setattr(rr, "size", v))
            self.add_widget(_middle(mark))
        self.lbl = Label(text=self.title, bold=True, color=T.INK, halign="left", valign="middle",
                         font_size=sp(18) if logo else (sp(20) if back else T.FONT_TITLE), shorten=True)
        self.lbl.bind(size=lambda w, v: setattr(w, "text_size", v))
        self.bind(title=lambda *_: setattr(self.lbl, "text", self.title))
        self.add_widget(self.lbl)
        self.actions = BoxLayout(size_hint_x=None, spacing=dp(8))
        self.actions.bind(minimum_width=self.actions.setter("width"))
        self.add_widget(self.actions)

    def set_actions(self, *buttons) -> None:
        self.actions.clear_widgets()
        for b in buttons:
            self.actions.add_widget(_middle(b))


def _middle(w) -> Widget:
    """Centre a fixed-size widget vertically in a row."""
    from kivy.uix.anchorlayout import AnchorLayout

    holder = AnchorLayout(size_hint_x=None, width=w.width, anchor_y="center")
    w.bind(width=lambda *_: setattr(holder, "width", w.width))
    holder.add_widget(w)
    return holder


class BaseScreen(Screen):
    """Title bar + (fixed area) + scrolling body + optional footer and bottom bar."""

    title = ""
    back = True
    scroll = True
    nav = False           # the bottom bar with the + button (main tabs)
    tab = ""              # which tab is highlighted
    logo = False          # the EMerger logo instead of a title (Home)
    ads = True            # the ad banner under the title

    def __init__(self, **kw):
        super().__init__(**kw)
        from kivy.graphics import Color, Rectangle
        from kivy.uix.floatlayout import FloatLayout

        with self.canvas.before:
            Color(rgba=T.BG)
            self._bg = Rectangle()
        self.bind(pos=lambda *_: setattr(self._bg, "pos", self.pos),
                  size=lambda *_: setattr(self._bg, "size", self.size))
        layer = FloatLayout()
        self.root_box = BoxLayout(orientation="vertical")
        self.header = AppBar(title=_(self.title), back=self.back, logo=self.logo)
        self.root_box.add_widget(self.header)
        if self.ads:
            from .ads import AdBanner

            self.root_box.add_widget(AdBanner())
        self.fixed = BoxLayout(orientation="vertical", size_hint_y=None, height=0, padding=[dp(16), 0],
                               spacing=dp(10))
        self.fixed.bind(minimum_height=self.fixed.setter("height"))
        self.root_box.add_widget(self.fixed)
        bottom = dp(104) if self.nav else dp(20)
        self.body = ListBox(padding=[dp(16), dp(8), dp(16), bottom], spacing=dp(12))
        if self.scroll:
            self.scroller = PageScroll(do_scroll_x=False, bar_width=dp(2), effect_cls="ScrollEffect")
            self.scroller.add_widget(self.body)
            self.root_box.add_widget(self.scroller)
        else:
            self.body.size_hint_y = 1
            self.root_box.add_widget(self.body)
        self.footer = BoxLayout(size_hint_y=None, height=0, padding=[dp(16), dp(8)], spacing=dp(10))
        self.root_box.add_widget(self.footer)
        layer.add_widget(self.root_box)
        if self.nav:
            from .kit import BottomBar

            self.bottom_bar = BottomBar(self.tab or self.name, on_tab=lambda t: app().go(t, root=True),
                                        on_add=lambda: app().open_add_menu(), pos_hint={"x": 0, "y": 0})
            layer.add_widget(self.bottom_bar)
        self.add_widget(layer)

    def set_footer(self, *buttons) -> None:
        self.footer.clear_widgets()
        for b in buttons:
            self.footer.add_widget(b)
        self.footer.height = (T.TAP + dp(16)) if buttons else 0

    def on_pre_enter(self, *a):
        self.header.title = _(self.title)
        self.refresh()

    def refresh(self) -> None:
        pass


# ==================================================================== lock
class LockScreen(BaseScreen):
    """FR-2: app lock: an EMerger PIN, the phone's fingerprint, or both (fingerprint first)."""

    title = ""
    back = False
    scroll = False
    ads = False

    def refresh(self):
        from .kit import NumPad

        b = self.body
        b.clear_widgets()
        self.pin = ""
        b.add_widget(Widget())
        mark = Label(text="E", bold=True, color=T.WHITE, font_size=dp(30), size_hint=(None, None),
                     size=(dp(64), dp(64)))
        with mark.canvas.before:
            from kivy.graphics import Color, RoundedRectangle

            Color(rgba=T.EMERALD)
            rr = RoundedRectangle(radius=[dp(20)], pos=mark.pos, size=mark.size)
        mark.bind(pos=lambda w, v: setattr(rr, "pos", v), size=lambda w, v: setattr(rr, "size", v))
        b.add_widget(_middle_row(mark))
        a = app()
        fingerprint = a.lock.biometric
        if not a.lock.pin_enabled:
            # Fingerprint lock only: the system prompt (the phone's own lock is its backup).
            b.add_widget(txt("[b]EMerger is locked[/b]", size=T.FONT_LG, halign="center"))
            b.add_widget(muted("Unlock with your fingerprint or your phone's screen lock.", halign="center"))
            self.msg = muted("", halign="center", color=T.DANGER)
            b.add_widget(self.msg)
            b.add_widget(Widget(size_hint_y=None, height=dp(12)))
            bio = AppButton(text="Unlock with fingerprint")
            bio.bind(on_release=lambda *_: a.platform.authenticate_fingerprint(self._bio))
            b.add_widget(bio)
            Clock.schedule_once(lambda dt: a.platform.authenticate_fingerprint(self._bio), 0.3)
            self.dots = PinDots(count=4)
            b.add_widget(Widget())
            self._pad = _PinValue(self)
            return
        b.add_widget(txt("[b]Enter app PIN[/b]", size=T.FONT_LG, halign="center"))
        b.add_widget(muted("This is your EMerger lock, not your UPI PIN.", halign="center"))
        self.dots = PinDots(count=a.lock.pin_length or 4)
        b.add_widget(_middle_row(self.dots))
        self.msg = muted("", halign="center", color=T.DANGER)
        b.add_widget(self.msg)
        pad = NumPad(self._key, decimal=False, outlined=True)
        b.add_widget(pad)
        if fingerprint:
            bio = secondary(text="Use fingerprint")
            bio.bind(on_release=lambda *_: a.platform.authenticate_fingerprint(self._bio))
            b.add_widget(bio)
            Clock.schedule_once(lambda dt: a.platform.authenticate_fingerprint(self._bio), 0.3)
        b.add_widget(Widget())
        self._pad = _PinValue(self)

    def _key(self, key):
        from .keys import keypad_append

        self.pin = self.pin[:-1] if key == "back" else keypad_append(self.pin, key, decimals=False, max_len=6)
        self._on_pin(self._pad, self.pin)

    def _bio(self, ok):
        if ok:
            app().unlocked()
        elif hasattr(self, "msg") and not app().lock.pin_enabled:
            self.msg.text = "Not unlocked. Tap the button to try again."

    def _on_pin(self, pad, value):
        self.dots.filled = len(value)
        a = app()
        wait = a.lock.locked_out_for()
        if wait:
            self.msg.text = f"Too many attempts. Try again in {wait}s."
            pad.value = ""
            return
        # Check only once the full PIN is typed: checking 4- and 5-digit prefixes
        # of a 6-digit PIN counted as failed attempts and locked users out.
        need = a.lock.pin_length
        if not need:  # length unknown: accept a 4-6 digit match, count a failure only at 6
            if len(value) >= 4 and len(value) < 6 and a.lock.matches(value):
                a.lock.verify(value)
                pad.value = ""
                a.unlocked()
                return
            need = 6
        if len(value) < need:
            return
        if a.lock.verify(value):
            pad.value = ""
            a.unlocked()
        else:
            wait = a.lock.locked_out_for()
            self.msg.text = f"Too many attempts. Try again in {wait}s." if wait else "Incorrect PIN"
            a.platform.vibrate()
            pad.value = ""


class _PinValue:
    """Stands in for the old keypad's .value: clearing it clears the typed PIN."""

    def __init__(self, screen):
        self.screen = screen

    @property
    def value(self):
        return self.screen.pin

    @value.setter
    def value(self, v):
        self.screen.pin = v
        self.screen.dots.filled = len(v)


class PinDots(BoxLayout):
    """○ ○ ○ ○ filled as the PIN is typed."""

    def __init__(self, count: int = 4, **kw):
        super().__init__(size_hint=(None, None), height=dp(20), spacing=dp(16), **kw)
        self.count = count
        self.filled = 0
        self.width = count * dp(16) + (count - 1) * dp(16)
        self.bind(pos=self._draw, size=self._draw)

    def __setattr__(self, k, v):
        super().__setattr__(k, v)
        if k == "filled" and hasattr(self, "count"):
            self._draw()

    def _draw(self, *_):
        from kivy.graphics import Color, Ellipse, Line

        self.canvas.clear()
        with self.canvas:
            for i in range(self.count):
                x = self.x + i * dp(32)
                if i < self.filled:
                    Color(rgba=T.EMERALD)
                    Ellipse(pos=(x, self.y + dp(2)), size=(dp(16), dp(16)))
                else:
                    Color(rgba=(0.80, 0.84, 0.83, 1))
                    Line(circle=(x + dp(8), self.y + dp(10), dp(7)), width=dp(1.2))


def _middle_row(w) -> Widget:
    """Centre a fixed-size widget horizontally."""
    from kivy.uix.anchorlayout import AnchorLayout

    holder = AnchorLayout(size_hint_y=None, height=w.height, anchor_x="center")
    holder.add_widget(w)
    return holder


# ============================================================ status check
class StatusCheckScreen(BaseScreen):
    """Section 5 rule 3: 'Did your payment go through?'"""

    title = "Payment status"
    back = False

    def refresh(self):
        a = app()
        p = a.db.get_payment(a.flow.payment_id)
        b = self.body
        b.clear_widgets()
        if not p:
            return
        b.add_widget(gap(dp(20)))
        b.add_widget(txt(f"[b]{_('Did your payment go through?')}[/b]", size=T.FONT_LG, halign="center"))
        b.add_widget(txt(f"{format_inr(p.amount)} to {esc(p.payee_name or p.payee_vpa)}", halign="center"))
        b.add_widget(muted(f"Started {p.initiated_at:%d %b, %I:%M %p}" + (
            f" via {app_name(p.upi_app)}" if p.upi_app else ""), halign="center"))
        b.add_widget(muted("Check your UPI app or bank SMS if you're unsure.", halign="center"))
        b.add_widget(gap(dp(10)))
        for label, ans, style in (("Yes, paid", "paid", T.OK), ("No, failed", "failed", T.DANGER),
                                  ("Not sure", "not_sure", None)):
            btn = AppButton(text=_(label), bg=style) if style else secondary(text=_(label))
            btn.bind(on_release=lambda _b, x=ans: a.answer_status(p.id, x))
            b.add_widget(btn)


# ================================================================== result
class ResultScreen(BaseScreen):
    """Paid / Failed / Pending result (FR-13)."""

    title = "Payment"
    back = False

    def refresh(self):
        a = app()
        p = a.db.get_payment(a.flow.payment_id)
        b = self.body
        b.clear_widgets()
        if not p:
            return
        fg, bg = status_colors(p.status)
        b.add_widget(gap(dp(24)))
        heading = ("Payment successful" if p.status.is_paid else "Payment failed" if p.status is PaymentStatus.FAILED
                   else "Refunded" if p.status is PaymentStatus.REFUNDED else "Status pending")
        badge = Card(bg=bg, border=fg)
        badge.add_widget(txt(f"[b]{heading}[/b]", color=fg, size=T.FONT_LG, halign="center"))
        b.add_widget(badge)
        b.add_widget(txt(f"[b]{format_inr(p.amount)}[/b]", size=T.FONT_XL, halign="center"))
        b.add_widget(muted(f"to {esc(payee_label(p))}", halign="center"))
        if p.upi_txn_id:
            b.add_widget(muted(f"UPI ref: {esc(p.upi_txn_id)}", halign="center"))
        if p.status is PaymentStatus.FAILED:
            if p.failure_reason:
                b.add_widget(muted(esc(p.failure_reason), halign="center"))
            b.add_widget(muted("Failed payments aren't counted in your spending.", halign="center"))
        elif p.status.is_open:
            b.add_widget(muted("We'll remind you to confirm this payment later.", halign="center"))
        elif p.status.is_paid:
            if p.category_id:
                cat = a.db.get_category(p.category_id)
                b.add_widget(txt(f"Tagged as [b]{esc(cat.name)}[/b]", halign="center", color=T.BRAND))
            else:
                tag = AppButton(text="Tag this expense")
                tag.bind(on_release=lambda *_: a.open_category_sheet(p.id))
                b.add_widget(tag)
        done = secondary(text=_("Done"))
        done.bind(on_release=lambda *_: a.go("home", root=True))
        b.add_widget(done)


# ============================================================== categories
class CategoriesScreen(BaseScreen):
    """Your top six (shown first when adding an expense), then the rest; + New; tap one to edit."""

    title = "Categories"
    ads = False

    def refresh(self):
        from ..core.categories import TOP_COUNT
        from . import kit as K
        from .category_ui import CategoryEditor

        a = app()
        b = self.body
        b.clear_widgets()
        new = AppButton(text="+  New category")
        new.bind(on_release=lambda *_: CategoryEditor(on_saved=lambda c: self.refresh()).open())
        b.add_widget(new)
        cats = a.db.list_categories()
        top, rest = cats[:TOP_COUNT], cats[TOP_COUNT:]
        b.add_widget(K.section_head("Show first"))
        b.add_widget(K.small("These appear first when you add an expense. Use the arrows to change the order."))
        b.add_widget(K.list_card([self._row(c, i, len(cats), True) for i, c in enumerate(top)]))
        if rest:
            b.add_widget(K.section_head("More"))
            b.add_widget(K.small(f"Tap {K.ic('star')} to move a category to the top list. Tap any category to edit it."))
            b.add_widget(K.list_card([self._row(c, TOP_COUNT + i, len(cats), False) for i, c in enumerate(rest)]))
        hidden = [c for c in a.db.list_categories(include_hidden=True) if c.is_hidden]
        if hidden:
            b.add_widget(K.section_head("Deleted"))
            rows = []
            for c in hidden:
                restore = secondary(text="Restore", size_hint=(None, None), width=dp(96), height=dp(38),
                                    font_size=T.FONT_SM)
                restore.bind(on_release=lambda _b, cat=c: self._restore(cat))
                icon_name, colour, _short = T.cat_style(c)
                rows.append(K.SettingRow(icon_name, esc(c.name), chevron=False, right=restore, tile_colour=colour))
            b.add_widget(K.list_card(rows))

    def _row(self, c, pos, total, on_top):
        from ..core.categories import TOP_COUNT
        from . import kit as K
        from .category_ui import CategoryEditor

        icon_name, colour, _short = T.cat_style(c)
        ctl = BoxLayout(size_hint=(None, None), height=dp(40), spacing=dp(6))
        if on_top:
            for name, d, ok in (("up", -1, pos > 0), ("down", 1, True)):
                btn = K.IconButton(name=name, box=dp(36), px=dp(17), outlined=True)
                btn.disabled = not ok
                btn.opacity = 1 if ok else 0.3
                btn.bind(on_release=lambda _b, cat=c, p=pos + d: self._move(cat, p))
                ctl.add_widget(btn)
        else:
            star = K.IconButton(name="star", box=dp(36), px=dp(17), outlined=True, tint=T.GOLD)
            star.bind(on_release=lambda _b, cat=c: self._move(cat, TOP_COUNT - 1, to_top=True))
            ctl.add_widget(star)
        ctl.width = dp(78) if on_top else dp(36)
        sub = ("Business · " if c.business else "") + (f"#{pos + 1}" if on_top else "")
        row = K.SettingRow(icon_name, esc(c.name), sub, chevron=False, right=ctl, tile_colour=colour)
        row.bind(on_release=lambda *_: CategoryEditor(c, on_saved=lambda _c: self.refresh()).open())
        return row

    def _move(self, cat, position, to_top=False):
        app().db.move_category(cat.id, position)
        if to_top:
            toast(f"'{cat.name}' is now in the top list")
        self.refresh()

    def _restore(self, cat):
        cat.is_hidden = False
        app().db.update_category(cat)
        self.refresh()

class BudgetsScreen(BaseScreen):
    """FR-22: monthly budget per category."""

    title = "Budgets"
    ads = False

    def refresh(self):
        a = app()
        month = month_key(a.svc.now())
        existing = {bd.category_id: bd.limit_amount for bd in a.db.list_budgets(month)}
        b = self.body
        b.clear_widgets()
        b.add_widget(muted(f"Monthly limits for {datetime.strptime(month, '%Y-%m'):%B %Y}. You'll be alerted at "
                           "80% and 100%. Leave blank for no budget."))
        self.inputs = {}
        for c in a.db.list_categories():
            ti = field("No budget", text=f"{existing[c.id]:.0f}" if c.id in existing else "", input_filter="float",
                       input_type="number")
            ti.background_color = T.WHITE        # white boxes: this page is ivory
            self.inputs[c.id] = ti
            b.add_widget(row(txt(esc(c.name)), ti))
        save = AppButton(text=_("Save"))
        save.bind(on_release=lambda *_: self.save(month))
        self.set_footer(save)

    def save(self, month):
        a = app()
        for cid, ti in self.inputs.items():
            if ti.text.strip():
                try:
                    a.db.set_budget(cid, month, parse_amount(ti.text))
                except ValueError as e:
                    toast(f"{a.db.get_category(cid).name}: {e}")
                    return
            else:
                a.db.delete_budget(cid, month)
        toast("Budgets saved")
        a.go_back()


# ================================================================== payees
class PayeesScreen(BaseScreen):
    """Everyone you've paid, with how much in total; tap for their payments."""

    title = "Payees"
    ads = False

    def refresh(self):
        from .kit import SettingRow, empty_state, list_card

        a = app()
        b = self.body
        b.clear_widgets()
        totals: dict[int, list] = {}
        for p in a.db.list_payments(statuses=[PaymentStatus.PAID_UNVERIFIED, PaymentStatus.PAID_VERIFIED]):
            t = totals.setdefault(p.payee_id, [Decimal("0"), 0, p])
            t[0] += p.amount
            t[1] += 1
        if not totals:
            b.add_widget(empty_state("users", "No payees yet", "People and shops you pay will appear here."))
            return
        rows = []
        for amount, count, p in sorted(totals.values(), key=lambda t: t[0], reverse=True):
            name = p.payee_name or payee_label(p)
            r = SettingRow("wallet" if p.upi_app != "Cash" else "cash", esc(name),
                           f"{count} payment{'s' if count != 1 else ''} · {format_inr(amount)}")
            r.bind(on_release=lambda _r, pid=p.payee_id: self.show_history(pid))
            rows.append(r)
        b.add_widget(list_card(rows))

    def show_history(self, payee_id: int):
        h = app().sm.get_screen("history")
        h.reset_filters()
        h.f_payee = payee_id
        app().go("history", root=True)
