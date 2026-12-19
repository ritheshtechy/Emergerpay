"""Settings sub-pages of the 0.0.2 design."""
from __future__ import annotations

from decimal import Decimal

from kivy.metrics import dp, sp
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.widget import Widget
from kivy.utils import escape_markup as esc

from ..core.insights import monthly_budget
from . import kit as K
from . import theme as T
from .screens import BaseScreen, PinDots, _middle_row, app
from .widgets import AppButton, confirm_dialog, danger_button, secondary, toast


class Page(BaseScreen):
    back = True
    ads = False


def _toggle_row(icon_name: str, title: str, subtitle: str, on: bool, on_change) -> K.SettingRow:
    t = K.Toggle(active=on)
    row = K.SettingRow(icon_name, title, subtitle, chevron=False, right=t)
    t.bind(active=lambda w, v: on_change(v))
    row.bind(on_release=lambda *_: setattr(t, "active", not t.active))
    return row


# ================================================================= security
class SecurityPage(Page):
    title = "Security"

    def refresh(self):
        a = app()
        b = self.body
        b.clear_widgets()
        rows = []
        rows.append(_toggle_row("lock", "App lock", "Ask for a PIN when EMerger opens" if not a.lock.enabled
                                else "On · 4-digit PIN", a.lock.enabled, self._lock))
        if a.lock.enabled:
            change = K.SettingRow("pencil", "Change PIN", "")
            change.bind(on_release=lambda *_: a.go("set_pin_page"))
            rows.append(change)
            if a.platform.biometric_available():
                rows.append(_toggle_row("fingerprint", "Use fingerprint too", "Or your phone's screen lock",
                                        a.lock.biometric, lambda v: a.lock.set_biometric(v)))
        hide = a.db.get_setting("secure_screen", "1") == "1"
        rows.append(_toggle_row("eye_off", "Hide in screenshots", "And in the recent-apps screen", hide,
                                self._hide))
        b.add_widget(K.list_card(rows))
        b.add_widget(K.small("Your EMerger PIN is only for this app. Never use your UPI PIN here.",
                             halign="center"))

    def _lock(self, on):
        a = app()
        if on and not a.lock.enabled:
            a.go("set_pin_page")
        elif not on and a.lock.enabled:
            a.lock.disable()
            toast("App lock is off")
            self.refresh()

    def _hide(self, on):
        a = app()
        a.db.set_setting("secure_screen", "1" if on else "0")
        a.platform.set_secure_screen(on)


class SetPinPage(Page):
    """Create a 4-digit PIN, then repeat it."""

    title = "Set PIN"
    scroll = False

    def on_pre_enter(self, *a):
        self.first = ""
        self.pin = ""
        super().on_pre_enter(*a)

    def refresh(self):
        a = app()
        b = self.body
        b.clear_widgets()
        b.add_widget(K.spacer(dp(10)))
        b.add_widget(K.label("Repeat your PIN" if self.first else "Create a 4-digit PIN", size=sp(14),
                             color=T.INK2, halign="center"))
        self.dots = PinDots(count=4)
        b.add_widget(_middle_row(self.dots))
        b.add_widget(K.spacer(dp(6)))
        b.add_widget(K.NumPad(self._key, decimal=False, outlined=True))
        if a.platform.biometric_available():
            b.add_widget(K.spacer(dp(8)))
            b.add_widget(K.list_card([_toggle_row("shield", "Use fingerprint too", "", a.lock.biometric,
                                                  lambda v: a.lock.set_biometric(v))]))
        b.add_widget(Widget())

    def _key(self, key):
        self.pin = self.pin[:-1] if key == "back" else (self.pin + key)[:4]
        self.dots.filled = len(self.pin)
        if len(self.pin) < 4:
            return
        if not self.first:
            self.first, self.pin = self.pin, ""
            self.refresh()
            return
        if self.pin != self.first:
            toast("PINs don't match. Try again.")
            self.first = self.pin = ""
            self.refresh()
            return
        a = app()
        try:
            a.lock.set_pin(self.pin)
        except ValueError as e:
            toast(str(e))
            self.first = self.pin = ""
            self.refresh()
            return
        toast("App lock is on")
        a.go_back()


# ============================================================== preferences
class PreferencesPage(Page):
    title = "Preferences"

    def refresh(self):
        from .i18n import LANGUAGES, get_language

        a = app()
        b = self.body
        b.clear_widgets()
        limit = monthly_budget(a.db)
        rem_on = a.db.get_setting("reminder_enabled", "1") == "1"
        items = [
            ("target", "Monthly budget", K.money(limit, decimals=False) if limit else "Not set", "budget_page"),
            ("grid", "Categories", str(len(a.db.list_categories())), "categories"),
            ("globe", "Language", LANGUAGES.get(get_language(), "English"), "language_page"),
            ("bell", "Reminders", a.db.get_setting("reminder_time", "21:00") if rem_on else "Off", "reminders_page"),
        ]
        rows = []
        for icon_name, title, value, page in items:
            r = K.SettingRow(icon_name, title, value=value)
            r.bind(on_release=lambda _r, pg=page: a.go(pg))
            rows.append(r)
        b.add_widget(K.list_card(rows))


class MonthlyBudgetPage(Page):
    title = "Monthly budget"
    scroll = False

    def on_pre_enter(self, *a):
        limit = monthly_budget(app().db)
        self.value = f"{limit:f}".rstrip("0").rstrip(".") if limit else ""
        super().on_pre_enter(*a)

    def refresh(self):
        a = app()
        b = self.body
        b.clear_widgets()
        b.add_widget(K.spacer(dp(14)))
        b.add_widget(K.label("Budget for each month", size=sp(12.5), color=T.INK2, halign="center"))
        self.amount = K.label("", size=sp(46), bold=True, halign="center")
        self._show()
        b.add_widget(self.amount)
        b.add_widget(K.label("You'll get an alert at 80% and when it's used up.", size=sp(12), color=T.INK3,
                             halign="center"))
        b.add_widget(K.NumPad(self._key, decimal=False))
        save = AppButton(text="Save budget")
        save.bind(on_release=lambda *_: self.save())
        b.add_widget(save)
        row = BoxLayout(size_hint_y=None, height=T.TAP, spacing=dp(10))
        if monthly_budget(a.db):
            clear = secondary(text="Remove budget")
            clear.bind(on_release=lambda *_: (a.db.set_setting("monthly_budget", ""), toast("Budget removed"),
                                              a.go_back()))
            row.add_widget(clear)
        per = secondary(text="Budgets by category")
        per.bind(on_release=lambda *_: a.go("budgets"))
        row.add_widget(per)
        b.add_widget(row)
        b.add_widget(Widget())

    def _show(self):
        shown = f"{int(self.value):,}" if self.value else "[color=97a19d]0[/color]"
        self.amount.text = f"[color=97a19d][size={int(sp(28))}]₹[/size][/color]{shown}"

    def _key(self, key):
        self.value = K.amount_typed(self.value, key, max_len=8).split(".")[0]
        self._show()

    def save(self):
        a = app()
        if not self.value or int(self.value) <= 0:
            toast("Enter a budget amount")
            return
        a.db.set_setting("monthly_budget", str(Decimal(self.value)))
        toast(f"Monthly budget: {K.money(Decimal(self.value), decimals=False)}")
        a.go_back()


class LanguagePage(Page):
    title = "Language"

    def refresh(self):
        from .i18n import LANGUAGES, get_language

        a = app()
        b = self.body
        b.clear_widgets()
        rows = []
        for code, name in LANGUAGES.items():
            radio = Radio(active=code == get_language())
            label = "தமிழ் (Tamil)" if code == "ta" else name
            r = K.SettingRow("", label, chevron=False, right=radio)
            r.bind(on_release=lambda _r, c=code: (a.set_language(c), self.refresh()))
            rows.append(r)
        b.add_widget(K.list_card(rows))


class Radio(Widget):
    def __init__(self, active: bool, **kw):
        super().__init__(size_hint=(None, None), size=(dp(22), dp(22)), **kw)
        self.active = active
        self.bind(pos=self._draw, size=self._draw)

    def _draw(self, *_):
        from kivy.graphics import Color, Ellipse, Line

        self.canvas.clear()
        with self.canvas:
            if self.active:
                Color(rgba=T.EMERALD)
                Ellipse(pos=self.pos, size=self.size)
                Color(rgba=T.WHITE)
                Ellipse(pos=(self.x + dp(7), self.y + dp(7)), size=(dp(8), dp(8)))
            else:
                Color(rgba=(0.80, 0.84, 0.83, 1))
                Line(circle=(self.center_x, self.center_y, dp(10)), width=dp(1.2))


class RemindersPage(Page):
    title = "Reminders"

    def refresh(self):
        a = app()
        b = self.body
        b.clear_widgets()
        on = a.db.get_setting("reminder_enabled", "1") == "1"
        b.add_widget(K.list_card([_toggle_row("bell", "Daily reminder", "If something needs a category", on,
                                              self._toggle)]))
        if on:
            b.add_widget(K.section_head("Remind me at"))
            t = a.db.get_setting("reminder_time", "21:00")
            chips = K.HScroll(height=dp(38))
            for opt in ("09:00", "13:00", "18:00", "21:00", "22:30"):
                c = K.pill(opt, on=opt == t)
                c.bind(on_release=lambda _c, o=opt: (a.db.set_setting("reminder_time", o), a.schedule_reminders(),
                                                     self.refresh()))
                chips.add(c)
            b.add_widget(chips)

    def _toggle(self, on):
        a = app()
        a.db.set_setting("reminder_enabled", "1" if on else "0")
        a.schedule_reminders()
        self.refresh()


# ===================================================================== data
class DataPage(Page):
    title = "Data"

    def on_pre_enter(self, *a):
        self.span = getattr(self, "span", "month")
        super().on_pre_enter(*a)

    def refresh(self):
        a = app()
        b = self.body
        b.clear_widgets()
        b.add_widget(K.section_head("Export"))
        rng = K.SettingRow("calendar", "Date range", chevron=False,
                           value="This month" if self.span == "month" else "Last 12 months")
        rng.bind(on_release=lambda *_: self._flip())
        csv = K.SettingRow("file", "Export as CSV", "Opens in Excel or Google Sheets", chevron=False)
        csv.bind(on_release=lambda *_: a.export("csv", self.span))
        pdf = K.SettingRow("file", "Export as PDF", "A report to print or share", chevron=False)
        pdf.bind(on_release=lambda *_: a.export("pdf", self.span))
        b.add_widget(K.list_card([rng, csv, pdf]))
        b.add_widget(K.section_head("Your data"))
        payees = K.SettingRow("users", "Payees", "Everyone you've paid")
        payees.bind(on_release=lambda *_: a.go("payees"))
        b.add_widget(K.list_card([payees]))
        b.add_widget(K.spacer(dp(6)))
        delete = danger_button(text="Delete my data")
        delete.bind(on_release=lambda *_: confirm_dialog(
            "Delete all data?", "All expenses, receipt screenshots, categories and settings will be erased.",
            a.delete_all_data, yes="Delete", danger=True))
        b.add_widget(delete)
        b.add_widget(K.small("Everything is stored only on this phone. This can't be undone.", halign="center"))

    def _flip(self):
        self.span = "year" if self.span == "month" else "month"
        self.refresh()


# ==================================================================== about
class AboutPage(Page):
    title = "About"

    def refresh(self):
        from .. import __version__

        a = app()
        b = self.body
        b.clear_widgets()
        priv = K.Box(bg=T.TINT, border=(0.81, 0.90, 0.87, 1), radius=dp(20), size_hint_y=None, padding=dp(14),
                     spacing=dp(12))
        hold = AnchorLayout(size_hint_x=None, width=dp(42))
        hold.add_widget(K.IconTile(name="shield", color=T.EMERALD, solid=True, box=dp(42), px=dp(20)))
        priv.add_widget(hold)
        col = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(2))
        col.bind(minimum_height=col.setter("height"))
        col.add_widget(K.label("[b]Your data stays on this phone[/b]", size=sp(14.5)))
        col.add_widget(K.label("No account, no login. Receipts are read on the phone. The app only downloads ad "
                               "pictures and update notices; nothing about you is sent.", size=sp(12.5),
                               color=T.INK2))
        priv.add_widget(col)
        col.bind(height=lambda *_: setattr(priv, "height", col.height + dp(28)))
        b.add_widget(priv)
        rows = []
        pp = K.SettingRow("file", "Privacy policy", "")
        pp.bind(on_release=lambda *_: a.go("privacy_page"))
        rows.append(pp)
        if a.remote is not None:
            up = K.SettingRow("refresh", "Check for updates", f"You have version {__version__}", chevron=False)
            up.bind(on_release=lambda *_: a.check_updates_now())
            rows.append(up)
        errors = a.crash_guard.read()
        n = errors.count("--- ") if errors else 0
        er = K.SettingRow("alert", "Error log", f"{n} error(s) recorded" if n else "No errors recorded")
        er.bind(on_release=lambda *_: a.go("errors_page"))
        rows.append(er)
        b.add_widget(K.list_card(rows))
        b.add_widget(K.spacer(dp(10)))
        b.add_widget(K.label(f"EMerger · Version {__version__}", size=sp(12.5), color=T.INK3, halign="center"))


class PrivacyPage(Page):
    title = "Privacy policy"

    def refresh(self):
        b = self.body
        b.clear_widgets()
        c = K.card(spacing=dp(12))
        for head, text in (
                ("What is stored", "The expenses you add and the receipt screenshots you share, only in EMerger's "
                                   "private storage on this phone. There is no account."),
                ("Receipts", "Screenshots are read on the phone with Google ML Kit, offline. Google may receive "
                             "anonymous usage statistics, never your screenshots or their text."),
                ("Ads and updates", "EMerger downloads ad pictures and the latest version number. Nothing about "
                                    "you or your expenses is sent. Tapping an ad opens the website."),
                ("Your control", "Export your data at any time, delete any expense, or delete everything in "
                                 "Settings → Data. Uninstalling removes all of it.")):
            c.add_widget(K.label(f"[b]{head}[/b]", size=sp(14)))
            c.add_widget(K.label(text, size=sp(13.5), color=T.INK2))
        b.add_widget(c)


class ErrorLogPage(Page):
    title = "Error log"

    def refresh(self):
        a = app()
        b = self.body
        b.clear_widgets()
        errors = a.crash_guard.read()
        if not errors:
            b.add_widget(K.empty_state("check", "No errors recorded", "If something goes wrong, details appear "
                                                                      "here so you can send them to us."))
            return
        last = errors.strip().split("\n--- ")[-1].strip().splitlines()
        summary = "\n".join(last[:1] + last[-3:])
        c = K.card()
        c.add_widget(K.label(f"{errors.count('--- ')} error(s) recorded. Latest:", size=sp(13), color=T.INK2))
        c.add_widget(K.label(esc(summary[-600:]), size=sp(12.5), color=T.DANGER))
        b.add_widget(c)
        share = AppButton(text="Share error log")
        share.bind(on_release=lambda *_: a.share_error_log())
        clear = secondary(text="Clear error log")
        clear.bind(on_release=lambda *_: (a.crash_guard.clear(), self.refresh()))
        b.add_widget(share)
        b.add_widget(clear)


PAGES = {
    "security_page": SecurityPage, "set_pin_page": SetPinPage, "prefs_page": PreferencesPage,
    "budget_page": MonthlyBudgetPage, "language_page": LanguagePage, "reminders_page": RemindersPage,
    "data_page": DataPage, "about_page": AboutPage, "privacy_page": PrivacyPage, "errors_page": ErrorLogPage,
}
