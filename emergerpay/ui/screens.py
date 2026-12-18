"""All app screens (PRD section 7)."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

from kivy.app import App
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.screenmanager import Screen
from kivy.uix.scrollview import ScrollView
from kivy.uix.stacklayout import StackLayout
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget
from kivy.utils import escape_markup as esc

from ..core.insights import month_key, monthly_summary, shift_month
from ..core.models import PaymentStatus
from ..core.upi import format_inr, parse_amount
from ..core.upi_apps import app_name
from . import theme as T
from .i18n import _
from .widgets import (
    AppButton, Avatar, Badge, Card, Chip, Header, HBar, Keypad, ListBox, PaymentRow, confirm_dialog,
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


def field(hint="", text="", *, multiline=False, input_filter=None, password=False, max_len=None,
          input_type="text") -> TextInput:
    """Text box. input_type picks the phone keyboard: "number", "tel", "text"."""
    ti = TextInput(hint_text=hint, text=text, multiline=multiline, input_filter=input_filter, password=password,
                   input_type=input_type,
                   size_hint_y=None, height=T.TAP, font_size=T.FONT, padding=[dp(14), dp(15)],
                   background_normal="", background_active="", background_color=(0.96, 0.97, 0.98, 1),
                   foreground_color=T.INK, cursor_color=T.BRAND, write_tab=False)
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


def payment_row(p, on_tap) -> PaymentRow:
    fg, bg = status_colors(p.status)
    cat = app().db.get_category(p.category_id)
    when = p.initiated_at.strftime("%d %b %H:%M") if p.initiated_at else ""
    if p.status.is_paid:
        sub = f"{esc(cat.name) if cat else '[color=#b45309]' + _('Uncategorized') + '[/color]'} · {when}"
    else:
        sub = when
    r = PaymentRow(name=p.payee_name or p.payee_vpa, subtitle=sub, amount=format_inr(p.amount),
                   status_text=_(p.status.label) if p.status.label in ("Paid", "Failed", "Pending") else p.status.label,
                   status_fg=fg, status_bg=bg, accent=cat.color if cat else T.MUTED,
                   struck=p.status in (PaymentStatus.FAILED, PaymentStatus.REFUNDED), payment_id=p.id)
    from kivy.utils import get_color_from_hex
    if cat:
        r.accent = get_color_from_hex(cat.color)
    r.bind(on_release=lambda *_: on_tap(p.id))
    return r


class BaseScreen(Screen):
    """Header + scrollable body + optional footer."""

    title = ""
    back = True
    scroll = True
    nav = False

    def __init__(self, **kw):
        super().__init__(**kw)
        from kivy.graphics import Color, Rectangle

        with self.canvas.before:
            Color(rgba=T.BG)
            self._bg = Rectangle()
        self.bind(pos=lambda *_: setattr(self._bg, "pos", self.pos),
                  size=lambda *_: setattr(self._bg, "size", self.size))
        self.root_box = BoxLayout(orientation="vertical")
        self.header = Header(title=_(self.title), back=self.back)
        self.root_box.add_widget(self.header)
        self.body = ListBox(padding=[dp(16), dp(14)], spacing=dp(12))
        if self.scroll:
            sv = ScrollView(do_scroll_x=False, bar_width=dp(3))
            sv.add_widget(self.body)
            self.root_box.add_widget(sv)
        else:
            self.body.size_hint_y = 1
            self.root_box.add_widget(self.body)
        self.footer = BoxLayout(size_hint_y=None, height=0, padding=[dp(16), dp(8)], spacing=dp(10))
        self.root_box.add_widget(self.footer)
        if self.nav:
            self.root_box.add_widget(NavBar(active=self.name))
        self.add_widget(self.root_box)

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


class NavBar(BoxLayout):
    def __init__(self, active: str, **kw):
        super().__init__(size_hint_y=None, height=dp(60), **kw)
        from kivy.graphics import Color, Line, Rectangle

        with self.canvas.before:
            Color(rgba=T.WHITE)
            self._r = Rectangle()
            Color(rgba=T.LINE)
            self._l = Line(points=[])
        self.bind(pos=self._d, size=self._d)
        for name, label in (("home", "Home"), ("history", "History"), ("insights", "Insights"),
                            ("settings", "Settings")):
            b = AppButton(text=_(label), bg=(0, 0, 0, 0), fg=T.BRAND if name == active else T.MUTED,
                          font_size=T.FONT_SM, height=dp(60))
            b.bind(on_release=lambda _b, n=name: app().go(n, root=True))
            self.add_widget(b)

    def _d(self, *_):
        self._r.pos, self._r.size = self.pos, self.size
        self._l.points = [self.x, self.top, self.right, self.top]


# =================================================================== login
class LoginScreen(BaseScreen):
    """FR-1: mobile number + OTP."""

    title = "Login"
    back = False

    def __init__(self, **kw):
        super().__init__(**kw)
        self.stage = "mobile"
        self.mobile = field(_("Mobile number"), input_filter="int", max_len=10, input_type="tel")
        self.otp = field("6-digit OTP", input_filter="int", max_len=6, input_type="number")
        self.name_in = field("Your name (optional)", max_len=40)
        self.server = field("Server address, e.g. https://api.example.com", input_type="url")
        self.busy = False
        self.show_server = False

    def refresh(self):
        b = self.body
        b.clear_widgets()
        b.add_widget(gap(dp(20)))
        b.add_widget(txt("[b]EMerger[/b]", size=dp(30), color=T.BRAND))
        b.add_widget(muted("Pay in any UPI app, share the receipt to EMerger, and see where every rupee goes.",
                           size=T.FONT))
        b.add_widget(gap(dp(12)))
        self.err = muted("", color=T.DANGER)
        from .. import config

        online = app().server_configured or config.ALLOW_SERVER_CHANGE
        if not online:
            b.add_widget(muted("Everything works on this phone without an account. Backup to the cloud isn't "
                               "available in this version yet."))
        elif self.stage == "mobile":
            b.add_widget(txt(_("Mobile number")))
            b.add_widget(detached(self.mobile))
            b.add_widget(detached(self.name_in))
            self.btn = AppButton(text=_("Send OTP"))
            self.btn.bind(on_release=lambda *_: self.send())
            b.add_widget(self.err)
            b.add_widget(self.btn)
        else:
            b.add_widget(txt(f"Enter the OTP sent to +91 {esc(self.mobile.text)}"))
            b.add_widget(detached(self.otp))
            self.btn = AppButton(text=_("Verify"))
            self.btn.bind(on_release=lambda *_: self.verify())
            b.add_widget(self.err)
            b.add_widget(self.btn)
            ch = secondary(text="Change number")
            ch.bind(on_release=lambda *_: self._stage("mobile"))
            b.add_widget(ch)
        b.add_widget(gap(dp(16)))
        b.add_widget(muted("We never ask for your UPI PIN, bank or card details. Payments are completed "
                           "inside your own UPI app."))
        skip = secondary(text="Use without an account")
        skip.bind(on_release=lambda *_: app().continue_offline())
        b.add_widget(skip)
        b.add_widget(muted("Without an account everything works on this phone; your ledger just isn't backed "
                           "up.", halign="center"))
        from .. import config

        if not config.ALLOW_SERVER_CHANGE:
            return  # release build: fixed server, no settings to show
        srv = AppButton(text=("Hide server settings" if self.show_server else "Server settings"),
                        bg=(0, 0, 0, 0), fg=T.MUTED, font_size=T.FONT_SM)
        srv.bind(on_release=lambda *_: self._toggle_server())
        b.add_widget(srv)
        if self.show_server:
            self.server.text = app().api.base_url
            b.add_widget(detached(self.server))

    def _toggle_server(self):
        self.show_server = not self.show_server
        self.refresh()

    def _stage(self, s):
        self.stage = s
        self.refresh()

    def _start(self, label):
        if self.busy:
            return False
        if self.show_server:
            try:
                app().set_api_url(self.server.text)
            except ValueError as e:
                self.err.text = esc(str(e))
                return False
        self.busy = True
        self.err.text = ""
        self.btn.disabled = True
        self.btn.text = label
        return True

    def _fail(self, e, label):
        from ..core.sync import OfflineError

        self.busy = False
        self.btn.disabled = False
        self.btn.text = label
        if isinstance(e, OfflineError):
            self.err.text = (f"Can't reach the server at {esc(app().api.base_url)}. Check your internet "
                             "connection or the server address in Server settings, or use without an account.")
        else:
            self.err.text = esc(str(e))

    def send(self):
        a = app()
        if not self._start("Sending OTP..."):
            return
        mobile = self.mobile.text

        def ok(out):
            self.busy = False
            if out.get("dev_otp"):
                self.otp.text = out["dev_otp"]
                toast(f"Dev mode: OTP {out['dev_otp']} filled in")
            self._stage("otp")

        a.run_bg(lambda: a.api.request_otp(mobile), ok, lambda e: self._fail(e, _("Send OTP")))

    def verify(self):
        a = app()
        if not self._start("Verifying..."):
            return
        mobile, otp, name = self.mobile.text, self.otp.text, self.name_in.text

        def ok(out):
            self.busy = False
            self.stage = "mobile"
            self.otp.text = ""
            a.logged_in(out["mobile"], name, out["token"])

        a.run_bg(lambda: a.api.verify_otp(mobile, otp, name), ok, lambda e: self._fail(e, _("Verify")))


# ==================================================================== lock
class LockScreen(BaseScreen):
    """FR-2: local app lock (device biometrics or app PIN)."""

    title = "Unlock"
    back = False
    scroll = False

    def refresh(self):
        b = self.body
        b.clear_widgets()
        self.pin = ""
        b.add_widget(gap(dp(20)))
        b.add_widget(txt("[b]Enter app PIN[/b]", size=T.FONT_LG, halign="center"))
        b.add_widget(muted("This is your EMerger lock, not your UPI PIN.", halign="center"))
        self.dots = txt("", size=dp(30), halign="center")
        b.add_widget(self.dots)
        self.msg = muted("", halign="center")
        b.add_widget(self.msg)
        pad = Keypad(decimals=False, max_len=6, size_hint_y=None, height=dp(260))
        pad.bind(value=self._on_pin)
        b.add_widget(pad)
        a = app()
        if a.lock.biometric and a.platform.biometric_available():
            bio = secondary(text="Use fingerprint / screen lock")
            bio.bind(on_release=lambda *_: a.platform.authenticate_device(self._bio))
            b.add_widget(bio)
            Clock.schedule_once(lambda dt: a.platform.authenticate_device(self._bio), 0.3)
        self._pad = pad

    def _bio(self, ok):
        if ok:
            app().unlocked()

    def _on_pin(self, pad, value):
        self.dots.text = "* " * len(value) if value else ""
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


# ==================================================================== home
class HomeScreen(BaseScreen):
    title = "EMerger"
    back = False
    nav = True

    def refresh(self):
        a = app()
        b = self.body
        b.clear_widgets()
        user = a.db.get_user()
        if user and user.name:
            b.add_widget(muted(f"Hi {esc(user.name)}"))

        if a.compromised_warning:
            warn = Card(bg=T.WARN_BG, border=T.WARN)
            warn.add_widget(txt("[b]Security warning[/b]: this device appears to be rooted. Other apps may be "
                                "able to read your data.", size=T.FONT_SM, color=T.WARN))
            b.add_widget(warn)

        how = Card(bg=T.BRAND_BG, border=T.BRAND)
        how.add_widget(txt("[b]Track every UPI payment[/b]", color=T.BRAND_DARK))
        how.add_widget(muted("1. Pay in Google Pay, PhonePe, Paytm or any UPI app.\n"
                             "2. On the success screen tap [b]Share[/b] and choose [b]EMerger[/b].\n"
                             "3. Pick what the expense was and confirm.", color=T.BRAND_DARK))
        add = AppButton(text="Add from receipt", height=dp(64), font_size=T.FONT_LG)
        add.bind(on_release=lambda *_: a.open_import())
        how.add_widget(add)
        b.add_widget(how)

        summary = monthly_summary(a.db, month_key(a.svc.now()))
        card = Card()
        card.add_widget(muted(_("This month")))
        card.add_widget(txt(f"[b]{format_inr(summary.total)}[/b]", size=T.FONT_XL))
        card.add_widget(muted(f"{summary.count} expenses" + (
            f" · last month {format_inr(summary.previous_total)}" if summary.previous_total else "")))
        card_btn = secondary(text=_("Insights"))
        card_btn.bind(on_release=lambda *_: a.go("insights", root=True))
        card.add_widget(card_btn)
        b.add_widget(card)

        open_ = a.svc.open_payments()
        if open_:
            c = Card(bg=T.PENDING_BG, border=T.PENDING)
            c.add_widget(txt(f"[b]{len(open_)} payment(s) waiting for status[/b]", color=T.PENDING))
            btn = AppButton(text="Tell us what happened", bg=T.PENDING)
            btn.bind(on_release=lambda *_: a.ask_status(open_[0].id))
            c.add_widget(btn)
            b.add_widget(c)

        unc = a.svc.uncategorized()
        if unc:
            c = Card(bg=T.WARN_BG, border=T.WARN)
            c.add_widget(txt(f"[b]{len(unc)} {_('Uncategorized')}[/b] · tag them so your summary is accurate",
                             color=T.WARN, size=T.FONT_SM))
            btn = AppButton(text="Categorize now", bg=T.WARN)
            btn.bind(on_release=lambda *_: a.open_category_sheet(unc[0].id))
            c.add_widget(btn)
            b.add_widget(c)

        b.add_widget(txt("[b]Recent expenses[/b]"))
        recent = a.db.list_payments(limit=8)
        if not recent:
            b.add_widget(muted("No expenses yet. After your next UPI payment, tap Share on the success screen "
                               "and choose EMerger."))
        lst = ListBox()
        for p in recent:
            lst.add_widget(payment_row(p, a.open_detail))
        b.add_widget(lst)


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


# ============================================================ history
class HistoryScreen(BaseScreen):
    """FR-20: list with search and filters."""

    title = "History"
    back = False
    nav = True

    def __init__(self, **kw):
        super().__init__(**kw)
        self.search = field(_("Search") + " payee, note, tag, UPI ref")
        self.search.bind(text=lambda *_: self._debounced())
        self.status_filter = ""
        self.category_filter: int | None = None
        self.range_filter = "all"
        self.min_amount = field("Min ₹", input_filter="float", input_type="number")
        self.max_amount = field("Max ₹", input_filter="float", input_type="number")
        self.list_box = None
        self.min_amount.bind(text=lambda *_: self._debounced())
        self.max_amount.bind(text=lambda *_: self._debounced())
        self._ev = None

    def _debounced(self):
        if self._ev:
            self._ev.cancel()
        self._ev = Clock.schedule_once(lambda dt: self.render_list(), 0.25)

    def refresh(self):
        a = app()
        b = self.body
        b.clear_widgets()
        b.add_widget(detached(self.search))

        def chip_row(options, current, setter, group):
            s = StackLayout(size_hint_y=None, spacing=dp(6))
            s.bind(minimum_height=s.setter("height"))
            for label, val in options:
                c = Chip(text=label, group=group, value=val, allow_no_selection=False,
                         state="down" if val == current else "normal")
                c.bind(on_release=lambda ch: (setter(ch.value), self.render_list()))
                s.add_widget(c)
            return s

        b.add_widget(chip_row([("All", "all"), ("This month", "month"), ("Last 7 days", "7d"),
                               ("Last month", "lastmonth")], self.range_filter,
                              lambda v: setattr(self, "range_filter", v), "hrange"))
        b.add_widget(chip_row([("Any status", ""), ("Paid", "paid"), ("Pending", "open"), ("Failed", "failed"),
                               ("Uncategorized", "unc")], self.status_filter,
                              lambda v: setattr(self, "status_filter", v), "hstatus"))
        cats = [("Any category", None)] + [(c.name, c.id) for c in a.db.list_categories()]
        b.add_widget(chip_row(cats, self.category_filter, lambda v: setattr(self, "category_filter", v), "hcat"))
        b.add_widget(row(self.min_amount, self.max_amount))
        self.list_box = ListBox()
        self.count = muted("")
        b.add_widget(self.count)
        b.add_widget(self.list_box)
        self.render_list()

    def render_list(self):
        if self.list_box is None:   # search text set before the screen was first opened
            return
        a = app()
        now = a.svc.now()
        df = dt_ = None
        if self.range_filter == "month":
            df = datetime(now.year, now.month, 1)
        elif self.range_filter == "7d":
            df = now - timedelta(days=7)
        elif self.range_filter == "lastmonth":
            first = datetime(now.year, now.month, 1)
            dt_ = first
            df = datetime(*(int(x) for x in shift_month(month_key(now), -1).split("-")), 1)
        statuses = {
            "paid": [PaymentStatus.PAID_UNVERIFIED, PaymentStatus.PAID_VERIFIED],
            "open": [PaymentStatus.PENDING, PaymentStatus.UNKNOWN],
            "failed": [PaymentStatus.FAILED],
        }.get(self.status_filter)

        def dec(s):
            try:
                return Decimal(s) if s.strip() else None
            except Exception:
                return None

        items = a.db.list_payments(search=self.search.text, statuses=statuses, category_id=self.category_filter,
                                   uncategorized=self.status_filter == "unc", date_from=df, date_to=dt_,
                                   min_amount=dec(self.min_amount.text), max_amount=dec(self.max_amount.text),
                                   limit=300)
        self.list_box.clear_widgets()
        total = sum((p.amount for p in items if p.status.is_paid), Decimal("0"))
        self.count.text = f"{len(items)} payments · {format_inr(total)} paid"
        for p in items:
            self.list_box.add_widget(payment_row(p, a.open_detail))


# ================================================================== detail
class DetailScreen(BaseScreen):
    title = "Expense details"

    def refresh(self):
        a = app()
        p = a.db.get_payment(a.detail_id)
        b = self.body
        b.clear_widgets()
        if not p:
            return
        exp = a.db.get_expense(p.id)
        fg, bg = status_colors(p.status)
        card = Card()
        card.add_widget(txt(f"[b]{format_inr(p.amount)}[/b]", size=T.FONT_XL))
        card.add_widget(Badge(text=p.status.label, fg=fg, bg=bg))
        card.add_widget(txt(f"[b]{esc(p.payee_name or payee_label(p))}[/b]"))
        vpa = p.payee_vpa if not p.payee_vpa.startswith("receipt:") else ""
        if vpa:
            card.add_widget(muted(esc(vpa)))
        lines = [("Date", f"{p.initiated_at:%d %b %Y, %I:%M %p}" if p.initiated_at else "")]
        if p.upi_txn_id:
            lines.append(("UPI ref", p.upi_txn_id))
        if p.upi_app and p.upi_app != "receipt":
            lines.append(("Paid via", app_name(p.upi_app)))
        if p.note:
            lines.append(("Payment note", p.note))
        if p.failure_reason:
            lines.append(("Reason", p.failure_reason))
        for k, v in lines:
            card.add_widget(muted(f"{k}: [color=#1b1f2a]{esc(v)}[/color]"))
        b.add_widget(card)

        if p.status.is_paid or p.status.is_open:
            cc = Card()
            cat = a.db.get_category(exp.category_id) if exp else None
            draft = " (draft until status is confirmed)" if exp and exp.is_draft else ""
            cc.add_widget(txt(f"Category: [b]{esc(cat.name) if cat else _('Uncategorized')}[/b]{draft}"))
            if exp and exp.note:
                cc.add_widget(muted(f"Note: {esc(exp.note)}"))
            if exp and exp.tags:
                cc.add_widget(muted("Tags: " + esc(", ".join(exp.tags))))
            if exp:
                cc.add_widget(muted("Business" if exp.business_flag else "Personal"))
            edit = secondary(text="Edit category / note")
            edit.bind(on_release=lambda *_: a.open_category_sheet(p.id))
            cc.add_widget(edit)
            b.add_widget(cc)

        if p.receipt_path:
            from pathlib import Path

            from kivy.uix.image import Image

            if Path(p.receipt_path).exists():
                rc = Card()
                rc.add_widget(txt("[b]Receipt[/b]"))
                rc.add_widget(Image(source=p.receipt_path, size_hint_y=None, height=dp(420), fit_mode="contain"))
                b.add_widget(rc)

        actions = []
        if p.status.is_open:
            actions.append(("Update status", lambda: a.ask_status(p.id), None))
        if p.status.is_paid:
            actions.append(("Mark refunded", lambda: confirm_dialog(
                "Mark refunded?", "Refunded payments are excluded from your spend totals.",
                lambda: (a.svc.mark_refunded(p.id), self.refresh(), a.sync_soon()), yes="Mark refunded"), None))
        actions.append(("Delete expense", lambda: confirm_dialog(
            "Delete this expense?", "It will be removed from your history and totals, with its receipt.",
            lambda: a.delete_expense(p.id), yes="Delete", danger=True), T.DANGER))
        for label, fn, color in actions:
            btn = secondary(text=label)
            if color:
                btn.fg = btn.border = color
            btn.bind(on_release=lambda _b, f=fn: f())
            b.add_widget(btn)


# ================================================================ insights
class InsightsScreen(BaseScreen):
    """FR-21/FR-22: monthly summary, category chart, top payees, budgets."""

    title = "Insights"
    back = False
    nav = True

    def __init__(self, **kw):
        super().__init__(**kw)
        self.month = ""

    def refresh(self):
        from kivy.utils import get_color_from_hex

        a = app()
        self.month = self.month or month_key(a.svc.now())
        s = monthly_summary(a.db, self.month)
        b = self.body
        b.clear_widgets()

        nav = row(height=dp(44))
        prev = secondary(text="<", size_hint_x=None, width=dp(52), height=dp(44))
        nxt = secondary(text=">", size_hint_x=None, width=dp(52), height=dp(44))
        prev.bind(on_release=lambda *_: self._shift(-1))
        nxt.bind(on_release=lambda *_: self._shift(1))
        y, m = (int(x) for x in self.month.split("-"))
        nav.add_widget(prev)
        nav.add_widget(Label(text=f"{datetime(y, m, 1):%B %Y}", bold=True, color=T.INK, font_size=T.FONT))
        nav.add_widget(nxt)
        b.add_widget(nav)

        card = Card()
        card.add_widget(muted(_("Total spent")))
        card.add_widget(txt(f"[b]{format_inr(s.total)}[/b]", size=T.FONT_XL))
        if s.previous_total:
            diff = s.total - s.previous_total
            word = "more" if diff > 0 else "less"
            card.add_widget(muted(f"{format_inr(abs(diff))} {word} than last month"))
        card.add_widget(muted(f"{s.count} payments · Personal {format_inr(s.personal_total)} · "
                              f"Business {format_inr(s.business_total)}"))
        b.add_widget(card)

        cc = Card()
        cc.add_widget(txt("[b]By category[/b]"))
        if not s.by_category:
            cc.add_widget(muted("No paid payments this month."))
        for t in s.by_category:
            line = row(height=dp(22))
            line.add_widget(txt(esc(t.name), size=T.FONT_SM))
            line.add_widget(txt(f"{format_inr(t.amount)}  [color=#5b6475]{t.share:.0%}[/color]", size=T.FONT_SM,
                                halign="right"))
            cc.add_widget(line)
            cc.add_widget(HBar(ratio=t.share, color=get_color_from_hex(t.color), size_hint_y=None,
                               height=dp(10)))
        b.add_widget(cc)

        if s.budgets:
            bc = Card()
            bc.add_widget(txt(f"[b]{_('Budgets')}[/b]"))
            for bs in s.budgets:
                color = {"ok": T.OK, "warn": T.WARN, "over": T.DANGER}[bs.level]
                bc.add_widget(txt(f"{esc(bs.name)}: {format_inr(bs.spent)} of {format_inr(bs.limit)} "
                                  f"([b]{bs.ratio:.0%}[/b])", size=T.FONT_SM, color=color))
                bc.add_widget(HBar(ratio=bs.ratio, color=color, size_hint_y=None, height=dp(10)))
            b.add_widget(bc)

        tp = Card()
        tp.add_widget(txt(f"[b]{_('Top payees')}[/b]"))
        if not s.top_payees:
            tp.add_widget(muted("Nothing yet."))
        for t in s.top_payees:
            line = row(height=dp(26))
            line.add_widget(txt(f"{esc(t.name)} [color=#5b6475]({t.count})[/color]", size=T.FONT_SM))
            line.add_widget(txt(format_inr(t.amount), size=T.FONT_SM, halign="right"))
            tp.add_widget(line)
        b.add_widget(tp)

        if s.uncategorized_count:
            b.add_widget(muted(f"{s.uncategorized_count} uncategorized payment(s) are included as "
                               f"'{_('Uncategorized')}'."))
        bud = secondary(text="Set budgets")
        bud.bind(on_release=lambda *_: a.go("budgets"))
        b.add_widget(bud)

    def _shift(self, d):
        self.month = shift_month(self.month, d)
        self.refresh()


# ============================================================== categories
class CategoriesScreen(BaseScreen):
    """FR-19: create, rename, reorder, hide; personal or business."""

    title = "Categories"

    def refresh(self):
        a = app()
        b = self.body
        b.clear_widgets()
        add_row = row()
        self.new_name = field("New category name", max_len=30)
        add = AppButton(text="Add", size_hint_x=None, width=dp(80))
        add.bind(on_release=lambda *_: self.add())
        add_row.add_widget(self.new_name)
        add_row.add_widget(add)
        b.add_widget(add_row)
        cats = a.db.list_categories(include_hidden=True)
        for i, c in enumerate(cats):
            card = Card(padding=dp(10), spacing=dp(6))
            name = field(text=c.name, max_len=30)
            name.bind(focus=lambda w, f, cat=c: None if f else self.rename(cat, w.text))
            card.add_widget(name)
            ctl = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(6))
            for label, fn in (
                ("Up", lambda cat=c, idx=i: self.move(cats, idx, -1)),
                ("Down", lambda cat=c, idx=i: self.move(cats, idx, 1)),
                ("Show" if c.is_hidden else "Hide", lambda cat=c: self.toggle(cat, "is_hidden")),
                ("Business" if c.business else "Personal", lambda cat=c: self.toggle(cat, "business")),
            ):
                btn = secondary(text=label, height=dp(40), font_size=T.FONT_SM)
                btn.bind(on_release=lambda _b, f=fn: f())
                ctl.add_widget(btn)
            card.add_widget(ctl)
            if c.is_hidden:
                card.opacity = 0.55
            b.add_widget(card)

    def add(self):
        try:
            app().db.add_category(self.new_name.text)
        except ValueError as e:
            toast(str(e))
            return
        self.refresh()

    def rename(self, cat, text):
        if text.strip() and text.strip() != cat.name:
            cat.name = text.strip()
            try:
                app().db.update_category(cat)
            except ValueError as e:
                toast(str(e))

    def toggle(self, cat, attr):
        setattr(cat, attr, not getattr(cat, attr))
        app().db.update_category(cat)
        self.refresh()

    def move(self, cats, idx, d):
        j = idx + d
        if 0 <= j < len(cats):
            ids = [c.id for c in cats]
            ids[idx], ids[j] = ids[j], ids[idx]
            app().db.reorder_categories(ids)
            self.refresh()


# ================================================================= budgets
class BudgetsScreen(BaseScreen):
    """FR-22: monthly budget per category."""

    title = "Budgets"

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
    """Everyone you've paid, with how much in total."""

    title = "Payees"

    def refresh(self):
        a = app()
        b = self.body
        b.clear_widgets()
        totals: dict[int, list] = {}
        for p in a.db.list_payments(statuses=[PaymentStatus.PAID_UNVERIFIED, PaymentStatus.PAID_VERIFIED]):
            t = totals.setdefault(p.payee_id, [Decimal("0"), 0, p])
            t[0] += p.amount
            t[1] += 1
        if not totals:
            b.add_widget(muted("People and shops you pay will appear here."))
        for amount, count, p in sorted(totals.values(), key=lambda t: t[0], reverse=True):
            card = Card(padding=dp(12))
            top = row(Avatar(text=p.payee_name or p.payee_vpa), height=dp(44), spacing=dp(12))
            nm = BoxLayout(orientation="vertical")
            nm.add_widget(txt(f"[b]{esc(p.payee_name or payee_label(p))}[/b]"))
            nm.add_widget(muted(f"{count} payment{'s' if count != 1 else ''} · {format_inr(amount)}"))
            top.add_widget(nm)
            card.add_widget(top)
            hist = secondary(text="See payments", height=dp(44))
            hist.bind(on_release=lambda _b, name=(p.payee_name or p.payee_vpa): self.show_history(name))
            card.add_widget(hist)
            b.add_widget(card)

    def show_history(self, text):
        h = app().sm.get_screen("history")
        h.search.text = text
        app().go("history", root=True)


# ================================================================ settings
class SettingsScreen(BaseScreen):
    title = "Settings"
    back = False
    nav = True

    def refresh(self):
        a = app()
        b = self.body
        b.clear_widgets()
        user = a.db.get_user()

        acct = Card()
        if user and user.server_token:
            acct.add_widget(txt(f"[b]{esc(user.name or 'Account')}[/b]"))
            acct.add_widget(muted(f"+91 {user.mobile} · backed up"))
            last = a.db.get_setting("last_sync")
            acct.add_widget(muted(f"Last sync: {last or 'never'}"))
            s = secondary(text="Sync now")
            s.bind(on_release=lambda *_: a.sync(manual=True))
            acct.add_widget(s)
            from .. import config

            if config.ALLOW_SERVER_CHANGE:
                srv_in = field("Server address", text=a.api.base_url, input_type="url")
                srv_btn = secondary(text="Save server address")

                def save_server(*_):
                    try:
                        toast(f"Server: {a.set_api_url(srv_in.text)}")
                    except ValueError as e:
                        toast(str(e))

                srv_btn.bind(on_release=save_server)
                acct.add_widget(muted("Backup server"))
                acct.add_widget(srv_in)
                acct.add_widget(srv_btn)
        else:
            acct.add_widget(txt("[b]Offline mode[/b]"))
            acct.add_widget(muted("Log in to back up your ledger and see reported payees."))
            li = AppButton(text=_("Login"))
            li.bind(on_release=lambda *_: a.go("login", root=True))
            acct.add_widget(li)
        b.add_widget(acct)

        # App lock
        lock = Card()
        lock.add_widget(txt("[b]App lock[/b]"))
        lock.add_widget(muted("A 4-6 digit PIN for this app only. Never use your UPI PIN here."))
        if a.lock.enabled:
            off = secondary(text="Turn off app lock")
            off.bind(on_release=lambda *_: (a.lock.disable(), self.refresh()))
            lock.add_widget(off)
            if a.platform.biometric_available():
                bio = secondary(text=f"Fingerprint / screen lock: {'on' if a.lock.biometric else 'off'}")
                bio.bind(on_release=lambda *_: (a.lock.set_biometric(not a.lock.biometric), self.refresh()))
                lock.add_widget(bio)
        else:
            pin = field("New app PIN (4-6 digits)", input_filter="int", password=True, max_len=6, input_type="number")
            pin2 = field("Repeat PIN", input_filter="int", password=True, max_len=6, input_type="number")
            lock.add_widget(pin)
            lock.add_widget(pin2)
            on = AppButton(text="Turn on app lock")
            on.bind(on_release=lambda *_: self.set_pin(pin.text, pin2.text))
            lock.add_widget(on)
        b.add_widget(lock)


        # Privacy on screen
        sec = Card()
        sec.add_widget(txt("[b]Screen privacy[/b]"))
        hide = a.db.get_setting("secure_screen", "1") == "1"
        hb = secondary(text=f"Hide EMerger in screenshots and recent apps: {'on' if hide else 'off'}")

        def toggle_hide(*_):
            a.db.set_setting("secure_screen", "0" if hide else "1")
            a.platform.set_secure_screen(not hide)
            self.refresh()

        hb.bind(on_release=toggle_hide)
        sec.add_widget(hb)
        sec.add_widget(muted("Stops other apps and screen recordings from capturing your expenses."))
        b.add_widget(sec)

        # Reminders
        rem = Card()
        rem.add_widget(txt("[b]Reminders[/b]"))
        on = a.db.get_setting("reminder_enabled", "1") == "1"
        tb = secondary(text=f"Daily uncategorized reminder: {'on' if on else 'off'}")
        tb.bind(on_release=lambda *_: (a.db.set_setting("reminder_enabled", "0" if on else "1"), self.refresh()))
        rem.add_widget(tb)
        if on:
            t = a.db.get_setting("reminder_time", "21:00")
            times = StackLayout(size_hint_y=None, spacing=dp(6))
            times.bind(minimum_height=times.setter("height"))
            for opt in ("09:00", "13:00", "18:00", "21:00", "22:30"):
                c = Chip(text=opt, group="remtime", value=opt, allow_no_selection=False,
                         state="down" if opt == t else "normal")
                c.bind(on_release=lambda ch: a.db.set_setting("reminder_time", ch.value))
                times.add_widget(c)
            rem.add_widget(times)
        b.add_widget(rem)

        # Data
        data = Card()
        data.add_widget(txt("[b]Data[/b]"))
        for label, fn in (
            ("Manage categories", lambda: a.go("categories")),
            ("Budgets", lambda: a.go("budgets")),
            ("Payees", lambda: a.go("payees")),
            ("Export this month (CSV)", lambda: a.export("csv", "month")),
            ("Export this month (PDF)", lambda: a.export("pdf", "month")),
            ("Export last 12 months (CSV)", lambda: a.export("csv", "year")),
        ):
            btn = secondary(text=label)
            btn.bind(on_release=lambda _b, f=fn: f())
            data.add_widget(btn)
        b.add_widget(data)

        # Language
        from .i18n import LANGUAGES, get_language

        lang = Card()
        lang.add_widget(txt(f"[b]{_('Language')}[/b]"))
        ls = StackLayout(size_hint_y=None, spacing=dp(6))
        ls.bind(minimum_height=ls.setter("height"))
        for code, label in LANGUAGES.items():
            c = Chip(text=label, group="lang", value=code, allow_no_selection=False,
                     state="down" if code == get_language() else "normal",
                     font_script_name="Taml" if code == "ta" else "Zyyy")
            c.bind(on_release=lambda ch: a.set_language(ch.value))
            ls.add_widget(c)
        lang.add_widget(ls)
        b.add_widget(lang)

        # Privacy
        priv = Card(bg=T.DANGER_BG, border=T.DANGER)
        priv.add_widget(txt("[b]Privacy[/b]", color=T.DANGER))
        priv.add_widget(muted("Delete all your data from this phone" + (
            " and our servers" if user and user.server_token else "") + ". This cannot be undone."))
        dl = AppButton(text="Delete my data", bg=T.DANGER)
        dl.bind(on_release=lambda *_: confirm_dialog(
            "Delete all data?", "All payments, categories and settings will be erased.", a.delete_all_data,
            yes="Delete", danger=True))
        priv.add_widget(dl)
        if user and user.server_token:
            lo = secondary(text="Log out")
            lo.bind(on_release=lambda *_: a.logout())
            priv.add_widget(lo)
        b.add_widget(priv)
        # Error log: what to send us if something goes wrong on a phone.
        errors = a.crash_guard.read()
        err = Card()
        err.add_widget(txt("[b]Error log[/b]"))
        if errors:
            last = errors.strip().split("\n--- ")[-1].strip().splitlines()
            summary = "\n".join(last[:1] + last[-3:])
            err.add_widget(muted(f"{errors.count('--- ')} error(s) recorded. Latest:"))
            err.add_widget(muted(esc(summary[-600:]), color=T.DANGER))
            share = secondary(text="Share error log")
            share.bind(on_release=lambda *_: a.share_error_log())
            clear = secondary(text="Clear error log")
            clear.bind(on_release=lambda *_: (a.crash_guard.clear(), self.refresh()))
            err.add_widget(share)
            err.add_widget(clear)
        else:
            err.add_widget(muted("No errors recorded."))
        b.add_widget(err)

        from .. import __version__

        b.add_widget(muted(f"EMerger v{__version__} · We never ask for your UPI PIN or bank details.",
                           halign="center"))

    def set_pin(self, p1, p2):
        if p1 != p2:
            toast("PINs don't match")
            return
        try:
            app().lock.set_pin(p1)
        except ValueError as e:
            toast(str(e))
            return
        toast("App lock is on")
        self.refresh()
