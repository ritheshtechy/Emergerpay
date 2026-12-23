"""EMerger Kivy application: navigation and the receipt -> expense flow."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.uix.screenmanager import NoTransition, ScreenManager, SlideTransition

from .. import APP_NAME
from ..core import profile
from ..core.ads import ADS_URL, popup_due
from ..core.export import export_csv, export_pdf
from ..core.insights import budget_alerts, month_bounds, month_key, shift_month
from ..core.reminders import next_alarms
from ..core.security import AppLock
from ..core.service import PaymentService
from ..core.status import NextStep
from ..core.storage import Storage
from ..platform import get_platform
from . import theme as T
from .i18n import set_language
from .pages import PAGES
from .onboarding import ONBOARD_SCREENS
from .tutorial import TUTORIAL_SCREENS
from .export_page import EXPORT_SCREENS
from .screens import BudgetsScreen, CategoriesScreen, LockScreen, PayeesScreen, ResultScreen, StatusCheckScreen
from .tabs import HistoryScreen, HomeScreen, InsightsScreen, SettingsScreen
from .widgets import toast

log = logging.getLogger("emergerpay")

LOCK_AFTER_SECONDS = 60
REASK_AFTER_SECONDS = 30 * 60   # after "Not sure", don't ask again on every app open
FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"


class CrashGuard:
    """Keeps the app open when a bug raises, and records it for the user to send.

    Without this, any unexpected exception closes a Kivy app on Android.
    The last errors are kept in errors.log (shown under Settings -> Error log).
    """

    MAX_BYTES = 64_000

    def __init__(self, path: Path):
        self.path = path
        self._last_toast = 0.0

    def handle_exception(self, inst) -> int:
        import time
        import traceback

        from kivy.base import ExceptionManager

        text = "".join(traceback.format_exception(type(inst), inst, inst.__traceback__))
        log.error("unhandled error\n%s", text)
        try:
            from .. import __version__

            old = self.path.read_text(encoding="utf-8") if self.path.exists() else ""
            entry = f"--- {datetime.now():%Y-%m-%d %H:%M:%S} v{__version__}\n{text}\n"
            self.path.write_text((old + entry)[-self.MAX_BYTES:], encoding="utf-8")
        except OSError:
            pass
        if time.time() - self._last_toast > 3:
            self._last_toast = time.time()
            try:
                toast("Something went wrong. The app kept running and saved the error in Settings > Error log.",
                      duration=4)
            except Exception:
                pass
        return ExceptionManager.PASS

    def record(self, message: str) -> None:
        """Add a problem to the error log without interrupting the user."""
        try:
            from .. import __version__

            old = self.path.read_text(encoding="utf-8") if self.path.exists() else ""
            entry = f"--- {datetime.now():%Y-%m-%d %H:%M:%S} v{__version__}\n{message}\n\n"
            self.path.write_text((old + entry)[-self.MAX_BYTES:], encoding="utf-8")
        except OSError:
            pass
        log.warning(message)

    def read(self) -> str:
        try:
            return self.path.read_text(encoding="utf-8")
        except OSError:
            return ""

    def clear(self) -> None:
        try:
            self.path.unlink()
        except OSError:
            pass


@dataclass
class Flow:
    """The payment currently shown on the status / result screens."""

    payment_id: int | None = None


class LazyScreenManager(ScreenManager):
    """Creates each screen the first time it's needed instead of all at start."""

    def __init__(self, factories: dict, **kw):
        self._factories = dict(factories)
        super().__init__(**kw)

    def _ensure(self, name):
        cls = self._factories.pop(name, None)
        if cls is not None:
            self.add_widget(cls(name=name))

    def get_screen(self, name):
        self._ensure(name)
        return super().get_screen(name)

    def has_screen(self, name):
        return name in self._factories or super().has_screen(name)


class EMergerPayApp(App):
    title = APP_NAME

    def build(self):
        Window.clearcolor = T.BG
        # Pan the screen so the focused text box stays above the phone keyboard.
        Window.softinput_mode = "below_target"
        self.platform = get_platform()
        data_dir = self.platform.data_dir()
        data_dir.mkdir(parents=True, exist_ok=True)
        from kivy.base import ExceptionHandler, ExceptionManager

        self.crash_guard = CrashGuard(data_dir / "errors.log")
        guard = self.crash_guard
        ExceptionManager.add_handler(type("Guard", (ExceptionHandler,), {
            "handle_exception": lambda self, inst: guard.handle_exception(inst)})())
        self.db = Storage(os.environ.get("EMP_DB_PATH") or data_dir / "emergerpay.db")
        from .i18n import AVAILABLE

        lang = self.db.get_setting("language", "en") or "en"
        if lang not in AVAILABLE:            # e.g. Tamil picked in 0.0.2: now "coming soon"
            lang = "en"
            self.db.set_setting("language", lang)
        set_language(lang)
        self._apply_font()
        self.svc = PaymentService(self.db)
        from ..core.ads import AdStore
        from ..core.remote import configured

        try:
            self.remote = configured()          # Supabase: ads + update notices
        except ValueError as e:
            log.error("Supabase settings ignored: %s", e)
            self.remote = None
        self.ads = AdStore(data_dir / "ads", url=os.environ.get("EMP_ADS_URL", ADS_URL), remote=self.remote)
        from ..core.updates import UpdateChecker

        self.updates = UpdateChecker(data_dir / "updates", self.remote)
        self.lock = AppLock(self.db)
        self.flow = Flow()
        self.detail_id: int | None = None
        self.stack: list[str] = []
        self.locked = False
        self._before_lock: str | None = None
        self._pending_share = None   # a receipt shared while the app was locked
        self._paused_at: float | None = None
        self.compromised_warning = False     # checked just after start (_after_start)

        # Screens are built the first time they're opened, so the app opens fast.
        self.sm = LazyScreenManager({
            "lock": LockScreen, "home": HomeScreen, "status_check": StatusCheckScreen,
            "result": ResultScreen, "history": HistoryScreen,
            "insights": InsightsScreen, "categories": CategoriesScreen, "budgets": BudgetsScreen,
            "payees": PayeesScreen, "settings": SettingsScreen, **PAGES, **ONBOARD_SCREENS, **TUTORIAL_SCREENS, **EXPORT_SCREENS,
        }, transition=SlideTransition(duration=0.18))
        Window.bind(on_keyboard=self._on_key)
        return self.sm

    def on_start(self):
        self.platform.set_secure_screen(self.db.get_setting("secure_screen", "1") == "1")
        self.platform.set_share_handler(self.import_shared)
        shared = self.platform.take_shared()
        if shared is not None:
            self._pending_share = shared
            self._share_visit = True       # opened to save a receipt: no update notice now
        profile.count(self.db, "opens")
        if self.lock.enabled:
            self.show_lock()
        else:
            self.enter_home()
        # Not needed for the first screen: after it's on show.
        Clock.schedule_once(lambda dt: self._after_start(), 0.6)

    def _after_start(self) -> None:
        self.sync_profile()
        self.refresh_ads()
        self.check_updates()
        self.platform.request_notifications()
        self.schedule_reminders()          # opened: cancel any waiting 'add your spends' reminder
        self.setup_update_check()
        if self.platform.is_device_compromised():
            self.compromised_warning = True
            if self.sm.current == "home":
                self.sm.get_screen("home").refresh()

    # ------------------------------------------------------------ navigation
    def go(self, name: str, root: bool = False, direction: str = "left") -> None:
        if self.locked and name not in ("lock",):
            return
        cur = self.sm.current
        if root:
            self.stack = []
            self.sm.transition = NoTransition()
        else:
            if cur and cur not in ("lock", "status_check", "result"):
                self.stack.append(cur)
            self.sm.transition = SlideTransition(direction=direction, duration=0.18)
        if cur == name:
            self.sm.get_screen(name).on_pre_enter()
        self.sm.current = name

    def go_back(self) -> bool:
        if self.sm.current in ("home", "lock", "onboard"):
            return False
        if self.sm.current == "tutorial":
            self.tutorial_finished(tour=False)
            return True
        if self.sm.current in ("status_check",):
            return True  # must answer
        if self.sm.current in ("result",) or not self.stack:
            self.go("home", root=True)
            return True
        prev = self.stack.pop()
        self.sm.transition = SlideTransition(direction="right", duration=0.18)
        self.sm.current = prev
        return True

    def _on_key(self, window, key, *args):
        if key != 27:  # 27 = Android back / Esc
            return False
        from kivy.uix.modalview import ModalView

        # Back closes the top dialog or sheet first.
        for w in Window.children:
            if isinstance(w, ModalView):
                if hasattr(w, "skip"):
                    w.skip()
                else:
                    w.dismiss()
                return True
        if self.go_back():
            return True
        # On a root screen: leave the app running in the background like other
        # Android apps, instead of letting Kivy kill it.
        return self.platform.move_to_background()

    # ---------------------------------------------------------------- lock
    def show_lock(self) -> None:
        if self.sm.current != "lock":
            self._before_lock = self.sm.current
        self.locked = True
        self.sm.transition = NoTransition()
        self.sm.current = "lock"

    def unlocked(self) -> None:
        self.locked = False
        prev, self._before_lock = self._before_lock, None
        if self._pending_share is not None:
            item, self._pending_share = self._pending_share, None
            self.import_shared(item)
            return
        if prev and prev not in ("home",):
            self.sm.transition = NoTransition()
            self.sm.current = prev   # back to where the user was
            return
        self.enter_home()

    def enter_home(self, popups: bool = True) -> None:
        if self.needs_onboarding():
            self.go("onboard", root=True)
            return
        self.go("home", root=True)
        if self._pending_share is not None:
            item, self._pending_share = self._pending_share, None
            Clock.schedule_once(lambda dt: self.import_shared(item), 0.2)
            return
        Clock.schedule_once(lambda dt: self.check_open_payments(), 0.3)
        if popups:
            Clock.schedule_once(lambda dt: self.show_start_popups(), 1.0)

    # ------------------------------------------------- profile and tutorial
    def needs_onboarding(self) -> bool:
        """No profile yet, or the terms changed since the user accepted them."""
        p = profile.load(self.db)
        return p is None or not p.accepted_current_terms

    def onboarding_finished(self) -> None:
        """After the profile (or re-accepting new terms): the tutorial the first time, else Home."""
        if self.db.get_setting(profile.TUTORIAL_KEY) != "1":
            self.start_tutorial(first_run=True)
        else:
            self.enter_home()

    def start_tutorial(self, first_run: bool = False) -> None:
        scr = self.sm.get_screen("tutorial")
        scr.first_run = first_run
        self.go("tutorial", root=True)

    def tutorial_finished(self, tour: bool) -> None:
        self.db.set_setting(profile.TUTORIAL_KEY, "1")
        self.enter_home(popups=False)
        if tour and self.sm.current == "home":
            Clock.schedule_once(lambda dt: self.show_home_tour(), 0.6)

    def show_home_tour(self) -> None:
        from .tutorial import CoachMarks, home_tour_steps

        if self.sm.current != "home" or self.locked:
            return
        CoachMarks(home_tour_steps(self.sm.get_screen("home"))).open()

    def sync_profile(self) -> None:
        """Send the profile / usage counts to Supabase in the background (quietly retried later)."""
        from .. import __version__

        if self.remote is None or profile.load(self.db) is None:
            return

        def done(p, error):
            Clock.schedule_once(lambda dt: self._profile_synced(error), 0)
        profile.sync_in_background(self.db, self.remote, __version__, done)

    def _profile_synced(self, error) -> None:
        if error is not None:
            log.info("profile not synced yet: %s", error)
        scr = self.sm.current_screen
        if scr is not None and hasattr(scr, "synced"):
            scr.synced()

    def delete_profile(self) -> None:
        """Delete the profile from Supabase and the phone, then ask for a new one."""
        import threading

        toast("Deleting your profile…")

        def work():
            error = None
            try:
                profile.delete_remote(self.db, self.remote)
            except profile.Offline:
                error = "No internet connection. Connect and try again."
            except Exception:
                log.exception("deleting the profile failed")
                error = "Couldn't delete your profile right now. Please try again."
            Clock.schedule_once(lambda dt: self._profile_deleted(error), 0)
        threading.Thread(target=work, daemon=True).start()

    def _profile_deleted(self, error) -> None:
        if error:
            toast(error, duration=4)
            return
        toast("Your profile was deleted")
        self.go("onboard", root=True)

    def show_start_popups(self) -> None:
        """On opening: an update notice if one is due, else the daily ad (never both)."""
        if not self.show_update_notice():
            self.show_daily_ad()

    # -------------------------------------------------------------- updates
    def _popup_free(self, any_screen: bool = False) -> bool:
        from kivy.uix.modalview import ModalView

        return not self.locked and (any_screen or self.sm.current == "home") and \
            not any(isinstance(w, ModalView) for w in Window.children)

    def show_update_notice(self, force: bool = False) -> bool:
        """'Update available' if the last check found a newer version (once a day; always if required)."""
        from .. import __version__
        from ..core.updates import prompt_due, prompt_key

        release = self.updates.cached()
        if release is None or release.status(__version__) is None:
            return False
        if not force and getattr(self, "_share_visit", False):
            return False                   # opened from a UPI app's Share: never interrupt saving
        if not force and not prompt_due(release, __version__, self.db.get_setting("update_prompt")):
            return False
        if not self._popup_free(any_screen=force):
            return False
        from .update import UpdatePopup

        self.db.set_setting("update_prompt", prompt_key(release))
        UpdatePopup(release, __version__, release.status(__version__)).open()
        return True

    def check_updates(self, force: bool = False, on_result=None) -> bool:
        """Ask Supabase for the latest version in the background (at most every few hours)."""
        def done(release, error):
            def back(dt):
                if on_result is not None:
                    on_result(release, error)
                elif release is not None:
                    self._notice_when_free(5)
            Clock.schedule_once(back, 0)
        return self.updates.refresh(done, force=force)

    def _notice_when_free(self, tries: int) -> None:
        """Show the notice once nothing else is open (the daily ad may be on screen)."""
        if self.show_update_notice() or tries <= 0:
            return
        if self.updates.cached() is not None:
            Clock.schedule_once(lambda dt: self._notice_when_free(tries - 1), 5)

    def check_updates_now(self) -> None:
        """Settings > Check for updates."""
        from .. import __version__

        if self.remote is None:
            toast("Update checks aren't set up in this version.")
            return

        def result(release, error):
            if error is not None or release is None:
                toast("Couldn't check for updates. Are you online?")
            elif release.status(__version__) is None:
                toast(f"You have the latest version ({__version__}).")
            else:
                self.show_update_notice(force=True)

        if self.check_updates(force=True, on_result=result):
            toast("Checking for updates...")

    # ------------------------------------------------------------------ ads
    def refresh_ads(self, force: bool = False) -> None:
        """Fetch the latest myjobhunter.in ads in the background (at most every few hours)."""
        def done(changed):
            if changed:
                from .ads import refresh_banners

                Clock.schedule_once(lambda dt: refresh_banners(), 0)
        self.ads.refresh(done, force=force)

    def show_daily_ad(self) -> bool:
        """The popup ad, once a day, on Home, when nothing else is open."""
        from kivy.uix.modalview import ModalView

        if self.locked or self.sm.current != "home":
            return False
        if any(isinstance(w, ModalView) for w in Window.children):
            return False
        if not popup_due(self.db.get_setting("ad_popup_day")):
            return False
        current = self.ads.current()
        if not current.enabled or current.popup is None:
            return False
        from datetime import date

        from .ads import AdPopup

        self.db.set_setting("ad_popup_day", date.today().isoformat())
        AdPopup(current.popup, current.seconds).open()
        return True

    # ------------------------------------------------ receipts from any app
    def import_shared(self, item) -> None:
        self._share_visit = True           # no update notice during this visit (see show_update_notice)
        if self.needs_onboarding():
            self._pending_share = item   # handled after the profile is made
            if self.sm.current not in ("onboard", "terms_page", "privacy_page", "lock"):
                self.enter_home()
            return
        """A receipt shared from Google Pay, PhonePe, Paytm, the gallery..."""
        if self.locked:
            self._pending_share = item   # handled after unlock
            return
        if getattr(item, "error", "") and not item.image_path and not item.text:
            toast(item.error, duration=4)
            return
        from .receipt_import import ReceiptSheet

        self.go("home", root=True)
        Clock.schedule_once(lambda dt: ReceiptSheet(image_path=item.image_path, shared_text=item.text,
                                                    read=True).open(), 0.15)

    def open_add_menu(self) -> None:
        """The + button: Add from receipt or Cash expense."""
        from .sheets import AddMenu

        if not self.locked:
            AddMenu().open()

    def open_cash(self) -> None:
        """'Cash expense' sheet: amount, what it was for, category."""
        from .sheets import CashSheet

        if not self.locked:
            CashSheet().open()

    def open_import(self) -> None:
        """'Add from receipt' sheet with 'Choose a payment screenshot'."""
        from .receipt_import import ReceiptSheet

        if not self.locked:
            ReceiptSheet().open()

    def open_search(self) -> None:
        self.go("history", root=True)
        self.sm.get_screen("history").focus_search()

    def refresh_current(self) -> None:
        """Redraw the screen on show (after a sheet saved or deleted something)."""
        scr = self.sm.current_screen
        if scr is not None and hasattr(scr, "refresh") and self.sm.current != "lock":
            scr.refresh()

    def after_saved(self, p, spent_before) -> None:
        """Budget alerts (category and the overall monthly budget), then redraw."""
        from ..core.insights import monthly_budget_alert, monthly_summary

        if p and p.initiated_at:
            month = month_key(p.initiated_at)
            msgs = list(budget_alerts(self.db, month, p.category_id))
            if month == month_key(self.svc.now()):
                msg = monthly_budget_alert(self.db, month, spent_before, monthly_summary(self.db, month).total)
                if msg:
                    msgs.append(msg)
            for msg in msgs[:2]:
                toast(msg, duration=4)
                self.platform.notify("Budget alert", msg)
        self.refresh_current()

    def check_open_payments(self) -> None:
        """Ask about payments still waiting for a status (left over from earlier versions)."""
        import time

        open_ = self.svc.open_payments()
        if not open_:
            return
        last = float(self.db.get_setting("status_asked_at", "0") or 0)
        if time.time() - last < REASK_AFTER_SECONDS:
            return  # the Home banner still shows it; don't force the question every time
        self.ask_status(open_[0].id)

    # --------------------------------------------------------- scan -> pay
    # ------------------------------------------------- pay directly (fallback)
    def ask_status(self, payment_id: int) -> None:
        self.flow.payment_id = payment_id
        self.go("status_check", root=True)

    def answer_status(self, payment_id: int, answer: str) -> None:
        import time

        res = self.svc.user_answer(payment_id, answer)
        if res.next_step is NextStep.ASK_USER:
            self.db.set_setting("status_asked_at", str(time.time()))
            toast("Okay, we'll ask you again later.")
            remaining = [p for p in self.svc.open_payments() if p.id != payment_id]
            self.flow.payment_id = None
            if remaining and answer != "not_sure":
                self.ask_status(remaining[0].id)
            else:
                self.go("home", root=True)
            return
        self.show_result(payment_id, categorize=res.next_step is NextStep.CATEGORIZE)

    def show_result(self, payment_id: int, categorize: bool) -> None:
        self.flow.payment_id = payment_id
        self.go("result", root=True)
        if categorize:
            p = self.db.get_payment(payment_id)
            exp = self.db.get_expense(payment_id)
            if exp and exp.category_id and not exp.is_draft:
                return  # draft already finalized
            if p and p.category_id is None:
                Clock.schedule_once(lambda dt: self.open_category_sheet(payment_id), 0.25)

    # ---------------------------------------------------------- categorize
    def open_category_sheet(self, payment_id: int) -> None:
        from .category_sheet import CategorySheet

        def done(saved):
            cur = self.sm.current
            if cur in ("home", "result", "history"):
                self.sm.get_screen(cur).refresh()
            if not saved and cur == "home":
                return

        CategorySheet(payment_id, on_done=done).open()

    def after_categorized(self, payment_id: int, category_id: int | None, quiet: bool = False) -> None:
        p = self.db.get_payment(payment_id)
        if p and p.initiated_at:
            for msg in budget_alerts(self.db, month_key(p.initiated_at), category_id):
                toast(msg, duration=4)
                self.platform.notify("Budget alert", msg)
                return
        if not quiet:
            toast("Saved")

    def open_detail(self, payment_id: int) -> None:
        from .sheets import DetailSheet

        self.detail_id = payment_id
        DetailSheet(payment_id).open()

    # ------------------------------------------------------------ settings
    def _apply_font(self) -> None:
        """Use EMergerSans (Roboto + Noto Sans Tamil, see tools/build_tamil_font.py) app-wide.

        Tamil needs HarfBuzz shaping, which Kivy applies when a label's
        font_script_name is set, so Tamil mode sets it on every Label.
        """
        from kivy.core.text import LabelBase
        from kivy.lang import Builder

        from .i18n import get_language

        regular, bold = FONTS / "EMergerSans-Regular.ttf", FONTS / "EMergerSans-Bold.ttf"
        if regular.exists() and bold.exists():
            LabelBase.register("Roboto", str(regular), fn_bold=str(bold))
        if get_language() == "ta":
            Builder.load_string("<Label>:\n    font_script_name: 'Taml'\n")

    def set_language(self, code: str) -> None:
        self.db.set_setting("language", code)
        set_language(code)
        self.setup_update_check()          # the update notification follows the language too
        toast("Language changes apply fully after restarting the app")
        self.sm.current_screen.on_pre_enter()      # redraw this page; keep the way back

    def export(self, fmt: str, span: str) -> None:
        """This month ("month") or the last 12 months ("year")."""
        from ..core import daterange as DR

        now = self.svc.now()
        first = month_bounds(shift_month(month_key(now), -11 if span != "month" else 0))[0].date()
        rng = (first, DR.month_range(now.year, now.month)[1])
        self.export_range(fmt, rng)

    def export_range(self, fmt: str, rng) -> None:
        """Save a CSV or PDF of the expenses from rng[0] to rng[1] (both days included), then share it."""
        from ..core import daterange as DR

        start, end = DR.bounds(rng)
        out_dir = self.platform.export_dir()
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"emerger_{DR.file_label(rng)}.{fmt}"
        try:
            if fmt == "csv":
                export_csv(self.db, start, end, path)
            else:
                p = profile.load(self.db)
                export_pdf(self.db, start, end, path, who=f"{p.name} · Code {p.code}" if p else "")
        except Exception as e:
            log.exception("export failed")
            toast(f"Export failed: {e}")
            return
        saved = self.platform.share_file(path, "text/csv" if fmt == "csv" else "application/pdf")
        toast(f"Saved to Downloads/EMerger/{saved}" if saved else f"Saved {path}", duration=4)

    def share_error_log(self) -> None:
        text = self.crash_guard.read()
        if not text:
            toast("No errors recorded")
            return
        out_dir = self.platform.export_dir()
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / "emerger_errors.txt"
        path.write_text(text, encoding="utf-8")
        saved = self.platform.share_file(path, "text/plain")
        toast(f"Saved to Downloads/EMerger/{saved}" if saved else f"Saved {path}")

    @property
    def receipts_dir(self) -> Path:
        return self.platform.data_dir() / "receipts"

    def delete_expense(self, payment_id: int) -> None:
        self.svc.delete_expense(payment_id)
        toast("Expense deleted")
        self.go_back() if self.stack else self.go("home", root=True)

    def delete_all_data(self) -> None:
        self._wipe_local()

    def _wipe_local(self) -> None:
        import shutil

        self.db.wipe_all(keep=profile.KEEP_ON_WIPE)   # the profile is deleted separately (Settings → Profile)
        shutil.rmtree(self.receipts_dir, ignore_errors=True)
        self.lock.disable()
        self.flow = Flow()
        toast("All data deleted")
        self.go("home", root=True)

    # ------------------------------------------------------------ networking
    # ----------------------------------------------------------------- sync
    # ----------------------------------------------------------- lifecycle
    def on_pause(self):
        import time

        self._paused_at = time.time()
        self._share_visit = False          # left the app: the next normal open may show the update notice
        self.schedule_reminders(leaving=True)
        return True

    def on_resume(self):
        import time

        away = time.time() - (self._paused_at or time.time())
        self.schedule_reminders()          # back in the app: cancel the 'add your spends' reminders
        waiting = getattr(self, "_update_popup", None)
        if waiting is not None:
            Clock.schedule_once(lambda dt: waiting.resumed(), 0.3)   # back from 'allow installs'
        if away > 60:
            profile.count(self.db, "opens")
            self.sync_profile()
        self.refresh_ads()
        if self.lock.enabled and away > LOCK_AFTER_SECONDS:
            self.show_lock()      # the daily ad comes after unlock (enter_home)
        elif self.sm.current == "settings":
            self.sm.get_screen("settings").refresh()   # back from the phone's notification switch
        elif self.sm.current in ("home",):
            self.sm.get_screen("home").refresh()
            Clock.schedule_once(lambda dt: self.show_start_popups(), 1.5)
        self.check_updates()

    def schedule_reminders(self, leaving: bool = False) -> None:
        """Hand the current reminders to the OS so they fire while the app is closed.

        leaving: the person is leaving the app, so also the 'add your spends' reminders (3 hours
        later, then 8 PM on the next 3 days). Any other call (opening the app) cancels those.
        """
        try:
            alarms = list(next_alarms(self.svc))
            if leaving and self.db.get_setting("reminder_enabled", "1") == "1" \
                    and not self.needs_onboarding():
                from ..core.nudges import nudges
                from .i18n import get_language

                alarms += nudges(self.svc.now(), get_language())
            self.platform.schedule_alarms(alarms)
        except Exception:  # never let a reminder problem break the app
            log.exception("scheduling reminders failed")

    def setup_update_check(self) -> None:
        """Android checks for a new version every 12 hours, even with the app closed, and
        notifies once per version (text in the app's language)."""
        if self.remote is None:
            return
        try:
            from ..core.nudges import update_text
            from .i18n import get_language

            title, body = update_text(get_language(), "{version}")
            self.platform.configure_update_check(self.remote.url, self.remote.key, title, body)
        except Exception:
            log.exception("setting up the update check failed")

    def on_stop(self):
        self.db.close()


def run() -> None:
    logging.basicConfig(level=logging.INFO)
    EMergerPayApp().run()
