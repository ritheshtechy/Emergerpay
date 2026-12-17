"""EMerger Pay Kivy application: navigation and the payment flow controller."""

from __future__ import annotations

import logging
import os
import threading
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.uix.screenmanager import NoTransition, ScreenManager, SlideTransition

from .. import APP_NAME
from ..core.export import export_csv, export_pdf
from ..core.insights import budget_alerts, month_bounds, month_key, shift_month
from ..core.models import User
from ..core.reminders import next_alarms
from ..core.security import AppLock
from ..core.service import PaymentService, ScanResult
from ..core.status import NextStep
from ..core.storage import Storage
from ..core.sync import APIClient, APIError, OfflineError, cached_flagged, sync_now
from ..core.upi import QRParseError
from ..core.upi_apps import BY_KEY
from ..platform import get_platform
from . import theme as T
from .i18n import set_language
from .screens import (
    AmountScreen, BudgetsScreen, CategoriesScreen, ConfirmScreen, DetailScreen, HistoryScreen, HomeScreen,
    InsightsScreen, LockScreen, LoginScreen, PayeesScreen, ResultScreen, ScanScreen, SettingsScreen,
    StatusCheckScreen,
)
from .receipt_import import ImportScreen
from .widgets import confirm_dialog, toast

log = logging.getLogger("emergerpay")

DEFAULT_API = os.environ.get("EMP_API_URL", "http://127.0.0.1:8000")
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
    """State of the current scan -> pay -> categorize run."""

    scan: ScanResult | None = None
    amount_text: str = ""
    note: str = ""
    upi_app: str = ""
    amount_warnings: list = field(default_factory=list)
    payment_id: int | None = None
    awaiting_upi: bool = False
    paying_directly: bool = False   # user went to pay inside the UPI app themselves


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
        set_language(self.db.get_setting("language", "en") or "en")
        self._apply_font()
        self.svc = PaymentService(self.db, flagged_vpas=cached_flagged(self.db))
        self.lock = AppLock(self.db)
        user = self.db.get_user()
        self.api = APIClient(self.db.get_setting("api_url", DEFAULT_API) or DEFAULT_API,
                             token=user.server_token if user else "")
        self.flow = Flow()
        self.detail_id: int | None = None
        self.stack: list[str] = []
        self.locked = False
        self._before_lock: str | None = None
        self._pending_share = None   # a receipt shared while the app was locked
        self._paused_at: float | None = None
        self.compromised_warning = self.platform.is_device_compromised()

        self.sm = ScreenManager(transition=SlideTransition(duration=0.18))
        for cls, name in (
            (LoginScreen, "login"), (LockScreen, "lock"), (HomeScreen, "home"), (ScanScreen, "scan"),
            (AmountScreen, "amount"), (ConfirmScreen, "confirm"), (StatusCheckScreen, "status_check"),
            (ResultScreen, "result"), (HistoryScreen, "history"), (DetailScreen, "detail"),
            (InsightsScreen, "insights"), (CategoriesScreen, "categories"), (BudgetsScreen, "budgets"),
            (PayeesScreen, "payees"), (SettingsScreen, "settings"), (ImportScreen, "import"),
        ):
            self.sm.add_widget(cls(name=name))
        Window.bind(on_keyboard=self._on_key)
        return self.sm

    def on_start(self):
        self.platform.request_notifications()
        self.platform.set_share_handler(self.import_shared)
        shared = self.platform.take_shared()
        if shared is not None:
            self._pending_share = shared
        if self.db.get_user() is None and self.db.get_setting("offline_mode") != "1":
            self.go("login", root=True)
        elif self.lock.enabled:
            self.show_lock()
        else:
            self.enter_home()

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
        if self.sm.current in ("home", "login", "lock"):
            return False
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

        from .simulator import UPISimulator

        # Back closes the top dialog or sheet first.
        for w in Window.children:
            if isinstance(w, ModalView):
                if not isinstance(w, UPISimulator):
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

    # ---------------------------------------------------------- login/lock
    def logged_in(self, mobile: str, name: str, token: str) -> None:
        user = self.db.get_user() or User(id=None, mobile=mobile)
        user.mobile, user.server_token = mobile, token
        user.name = name or user.name
        self.db.save_user(user)
        self.db.set_setting("offline_mode", None)
        self.api.token = token
        self.enter_home()
        self.sync()

    def continue_offline(self) -> None:
        self.db.set_setting("offline_mode", "1")
        self.enter_home()

    def show_lock(self) -> None:
        if self.sm.current not in ("lock", "login"):
            self._before_lock = self.sm.current
        self.locked = True
        self.sm.transition = NoTransition()
        self.sm.current = "lock"

    def unlocked(self) -> None:
        self.locked = False
        prev, self._before_lock = self._before_lock, None
        if self.flow.awaiting_upi:
            return
        if self._pending_share is not None:
            item, self._pending_share = self._pending_share, None
            self.import_shared(item)
            return
        if prev and prev not in ("home",):
            self.sm.transition = NoTransition()
            self.sm.current = prev   # back to where the user was
            return
        self.enter_home()

    def enter_home(self) -> None:
        self.go("home", root=True)
        if self._pending_share is not None:
            item, self._pending_share = self._pending_share, None
            Clock.schedule_once(lambda dt: self.import_shared(item), 0.2)
            return
        Clock.schedule_once(lambda dt: self.check_open_payments(), 0.3)

    # ------------------------------------------------ receipts from any app
    def import_shared(self, item) -> None:
        """A receipt shared from Google Pay, PhonePe, Paytm, the gallery..."""
        if self.locked or self.sm.current == "login":
            self._pending_share = item   # handled after unlock / login
            return
        scr = self.sm.get_screen("import")
        self.go("import", root=True)
        scr.load(item.image_path, item.text)

    def open_import(self) -> None:
        scr = self.sm.get_screen("import")
        scr.image_path, scr.shared_text = None, ""
        self.go("import")

    def check_open_payments(self) -> None:
        """FR-14: restore a payment left Pending (e.g. app killed during the UPI trip)."""
        import time

        open_ = self.svc.open_payments()
        if not open_ or self.flow.awaiting_upi:
            return
        last = float(self.db.get_setting("status_asked_at", "0") or 0)
        if time.time() - last < REASK_AFTER_SECONDS:
            return  # the Home banner still shows it; don't force the question every time
        self.ask_status(open_[0].id)

    # --------------------------------------------------------- scan -> pay
    def handle_qr_text(self, text: str) -> None:
        try:
            scan = self.svc.scan(text)
        except QRParseError as e:
            toast(str(e))
            if self.sm.current == "scan":
                Clock.schedule_once(lambda dt: self.sm.get_screen("scan").refresh(), 1.5)
            return
        self.flow = Flow(scan=scan, upi_app=self.db.get_setting("preferred_upi_app", "") or "")
        dup = scan.duplicate_of
        if dup:
            confirm_dialog("Scanned again", next(w.message for w in scan.warnings if w.kind.value == "duplicate"),
                           lambda: self.go("amount"), yes="Pay again")
            return
        self.go("amount")

    def pay_saved_payee(self, payee_id: int, amount: Decimal | None = None) -> None:
        payee = self.db.get_payee(payee_id)
        if not payee:
            return
        from urllib.parse import urlencode

        params = {"pa": payee.vpa, "pn": payee.display_name}
        if payee.mcc:
            params["mc"] = payee.mcc
        qr = "upi://pay?" + urlencode(params)
        try:
            scan = self.svc.scan(qr)
        except QRParseError as e:
            toast(str(e))
            return
        self.flow = Flow(scan=scan, amount_text=f"{amount:.2f}" if amount else "",
                         upi_app=self.db.get_setting("preferred_upi_app", "") or "")
        self.go("amount")

    def launch_payment(self) -> None:
        f = self.flow
        if f.awaiting_upi or f.scan is None:
            return  # already handed off; a second tap must not start a second payment
        try:
            intent = self.svc.create_pending(f.scan.payload, f.amount_text, f.note, upi_app=f.upi_app)
        except ValueError as e:
            toast(str(e))
            return
        f.payment_id = intent.payment.id
        if f.upi_app:
            self.set_preferred_app(f.upi_app)
        upi_app = BY_KEY.get(f.upi_app)
        f.awaiting_upi = True
        launched = self.platform.launch_upi(intent.uri, upi_app, self.on_upi_result)
        if not launched:
            f.awaiting_upi = False
            self.svc.user_answer(intent.payment.id, "failed")
            toast("No UPI app found. Install a UPI app such as Google Pay, PhonePe, Paytm or BHIM.")
            return
        self.sync_soon()

    def on_upi_result(self, response: str | None, cancelled: bool) -> None:
        f = self.flow
        if not f.awaiting_upi or f.payment_id is None:
            return
        f.awaiting_upi = False
        res = self.svc.handle_upi_result(f.payment_id, response, platform=self.platform.name,
                                         activity_cancelled=cancelled)
        self.sync_soon()
        if self.locked:
            return
        if res.next_step is NextStep.ASK_USER:
            self.ask_status(f.payment_id)
        else:
            self.show_result(f.payment_id, categorize=res.next_step is NextStep.CATEGORIZE)

    # ------------------------------------------------- pay directly (fallback)
    def open_pay_direct(self, payment_id: int | None = None) -> None:
        """Offer 'Pay directly in your UPI app' for the current flow or a failed payment."""
        if payment_id is not None:
            old = self.db.get_payment(payment_id)
            if not old:
                return
            payload = self.svc.retry_payload(old)
            self.flow = Flow(scan=ScanResult(payload=payload, payee=self.db.get_payee(old.payee_id)),
                             amount_text=f"{old.amount:.2f}", note=old.note,
                             upi_app=old.upi_app or self.db.get_setting("preferred_upi_app", "") or "")
        if self.flow.scan is None:
            return
        from .pay_direct import PayDirectSheet

        PayDirectSheet().open()

    def pay_directly(self, upi_app) -> None:
        """Record a pending payment, copy the UPI ID and open the UPI app normally."""
        from kivy.core.clipboard import Clipboard

        f = self.flow
        if f.awaiting_upi or f.scan is None:
            return
        try:
            intent = self.svc.create_pending(f.scan.payload, f.amount_text, f.note, upi_app=upi_app.key)
        except ValueError as e:
            toast(str(e))
            return
        f.payment_id = intent.payment.id
        try:
            Clipboard.copy(f.scan.payload.pa)
        except Exception:
            log.info("clipboard unavailable")
        if not self.platform.open_upi_app(upi_app):
            self.svc.user_answer(intent.payment.id, "failed")
            toast(f"Couldn't open {upi_app.name}.")
            return
        f.paying_directly = True
        self.sync_soon()
        if self.platform.name != "android":
            # No real app switch on desktop: ask straight away.
            Clock.schedule_once(lambda dt: self._back_from_direct_payment(), 1.0)

    def _back_from_direct_payment(self) -> None:
        f = self.flow
        if not f.paying_directly or f.payment_id is None:
            return
        f.paying_directly = False
        self.ask_status(f.payment_id)

    def ask_status(self, payment_id: int) -> None:
        self.flow.payment_id = payment_id
        self.go("status_check", root=True)

    def answer_status(self, payment_id: int, answer: str) -> None:
        import time

        res = self.svc.user_answer(payment_id, answer)
        self.sync_soon()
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

    def retry_payment(self, payment_id: int) -> None:
        """FR-15: same payee, same amount, same QR, one tap: straight to confirm."""
        old = self.db.get_payment(payment_id)
        if not old:
            return
        payload = self.svc.retry_payload(old)
        self.flow = Flow(scan=ScanResult(payload=payload, payee=self.db.get_payee(old.payee_id)),
                         amount_text=f"{old.amount:.2f}", note=old.note,
                         upi_app=old.upi_app or self.db.get_setting("preferred_upi_app", "") or "")
        self.flow.amount_warnings = self.svc.amount_warnings(payload, old.amount)
        self.go("confirm")

    # ---------------------------------------------------------- categorize
    def open_category_sheet(self, payment_id: int) -> None:
        from .category_sheet import CategorySheet

        def done(saved):
            cur = self.sm.current
            if cur in ("home", "detail", "result", "history"):
                self.sm.get_screen(cur).refresh()
            if not saved and cur == "home":
                return

        CategorySheet(payment_id, on_done=done).open()

    def after_categorized(self, payment_id: int, category_id: int | None, quiet: bool = False) -> None:
        self.sync_soon()
        p = self.db.get_payment(payment_id)
        if p and p.initiated_at:
            for msg in budget_alerts(self.db, month_key(p.initiated_at), category_id):
                toast(msg, duration=4)
                self.platform.notify("Budget alert", msg)
                return
        if not quiet:
            toast("Saved")

    def open_detail(self, payment_id: int) -> None:
        self.detail_id = payment_id
        self.go("detail")

    # ------------------------------------------------------------ settings
    def set_preferred_app(self, key: str) -> None:
        self.db.set_setting("preferred_upi_app", key)
        user = self.db.get_user()
        if user:
            user.preferred_upi_app = key
            self.db.save_user(user)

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
        toast("Language changes apply fully after restarting the app")
        self.go(self.sm.current, root=True)

    def report_payee(self, vpa: str) -> None:
        def do():
            self.db.set_payee_flagged(vpa, True)
            toast("Thanks. We'll warn you before paying this UPI ID again.")
            if self.sm.current == "detail":
                self.sm.get_screen("detail").refresh()
            if self.api.token:
                self.run_bg(lambda: self.api.report(vpa, "reported from app"),
                            on_err=lambda e: log.info("report not sent: %s", e))

        confirm_dialog("Report UPI ID?", f"Report [b]{vpa}[/b] as suspicious? Other users will be warned "
                       "if several people report it.", do, yes="Report", danger=True)

    def export(self, fmt: str, span: str) -> None:
        now = self.svc.now()
        if span == "month":
            start, end = month_bounds(month_key(now))
            label = month_key(now)
        else:
            start, _ = month_bounds(shift_month(month_key(now), -11))
            end = month_bounds(month_key(now))[1]
            label = f"{month_key(start)}_to_{month_key(now)}"
        out_dir = self.platform.export_dir()
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"emergerpay_{label}.{fmt}"
        try:
            if fmt == "csv":
                export_csv(self.db, start, end, path)
            else:
                export_pdf(self.db, start, end, path)
        except Exception as e:
            log.exception("export failed")
            toast(f"Export failed: {e}")
            return
        saved = self.platform.share_file(path, "text/csv" if fmt == "csv" else "application/pdf")
        toast(f"Saved to Downloads/EMerger Pay/{saved}" if saved else f"Saved {path}", duration=4)

    def share_error_log(self) -> None:
        text = self.crash_guard.read()
        if not text:
            toast("No errors recorded")
            return
        out_dir = self.platform.export_dir()
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / "emergerpay_errors.txt"
        path.write_text(text, encoding="utf-8")
        saved = self.platform.share_file(path, "text/plain")
        toast(f"Saved to Downloads/EMerger Pay/{saved}" if saved else f"Saved {path}")

    def delete_all_data(self) -> None:
        user = self.db.get_user()
        if user and user.server_token:
            def failed(e):
                if isinstance(e, APIError) and e.status == 401:
                    self._wipe_local()   # session already gone on the server
                elif isinstance(e, OfflineError):
                    toast("You're offline. Connect to the internet to delete server data too.")
                else:
                    toast(str(e))

            toast("Deleting your data...")
            self.run_bg(self.api.delete_account, on_ok=lambda _: self._wipe_local(), on_err=failed)
            return
        self._wipe_local()

    def _wipe_local(self) -> None:
        self.db.wipe_all()
        self.lock.disable()
        self.api.token = ""
        self.flow = Flow()
        toast("All data deleted")
        self.go("login", root=True)

    def logout(self) -> None:
        if self.api.token:
            token_client = APIClient(self.api.base_url, token=self.api.token)
            self.run_bg(token_client.logout, on_err=lambda e: None)
        user = self.db.get_user()
        if user:
            user.server_token = ""
            self.db.save_user(user)
        self.api.token = ""
        self.go("login", root=True)

    # ------------------------------------------------------------ networking
    def run_bg(self, fn, on_ok=None, on_err=None) -> None:
        """Run a blocking call (network) off the UI thread; callbacks run on the UI thread.

        Network calls on the UI thread froze the app for up to the 10 s timeout,
        which Android reports as "app isn't responding".
        """
        def work():
            try:
                out = fn()
            except Exception as e:  # noqa: BLE001 - shown to the user
                if on_err:
                    Clock.schedule_once(lambda dt, e=e: on_err(e), 0)
                else:
                    log.exception("background call failed")
                return
            if on_ok:
                Clock.schedule_once(lambda dt: on_ok(out), 0)

        threading.Thread(target=work, daemon=True).start()

    def set_api_url(self, url: str) -> str:
        url = url.strip().rstrip("/")
        if url and "://" not in url:
            url = "https://" + url
        self.db.set_setting("api_url", url or None)
        self.api.base_url = url or DEFAULT_API
        return self.api.base_url

    # ----------------------------------------------------------------- sync
    def sync_soon(self) -> None:
        if not hasattr(self, "_sync_trigger"):
            self._sync_trigger = Clock.create_trigger(self._sync_tick, 1.0)
        self._sync_trigger()

    def _sync_tick(self, dt) -> None:
        self.sync()

    def sync(self, manual: bool = False) -> None:
        if not self.api.token:
            if manual:
                toast("Log in to back up your data")
            return

        # Run sync in a separate connection-safe call; Storage is thread-safe.
        def work():
            try:
                out = sync_now(self.db, self.api)
                self.db.set_setting("last_sync", datetime.now().strftime("%d %b %Y, %I:%M %p"))
                self.svc.flagged_vpas = {v.lower() for v in cached_flagged(self.db)}
                msg = f"Synced · {out['pushed']} sent" + (f", {out['restored']} restored" if out["restored"] else "")
            except OfflineError as e:
                msg = str(e)
            except APIError as e:
                msg = str(e)
            except Exception as e:  # pragma: no cover
                log.exception("sync failed")
                msg = f"Sync failed: {e}"
            if manual:
                Clock.schedule_once(lambda dt: (toast(msg), self._refresh_current()), 0)

        threading.Thread(target=work, daemon=True).start()

    def _refresh_current(self):
        scr = self.sm.get_screen(self.sm.current)
        if hasattr(scr, "refresh") and self.sm.current in ("home", "settings", "history", "insights"):
            scr.refresh()

    # ----------------------------------------------------------- lifecycle
    def on_pause(self):
        import time

        self._paused_at = time.time()
        self.schedule_reminders()
        return True

    def on_resume(self):
        import time

        away = time.time() - (self._paused_at or time.time())
        if self.lock.enabled and away > LOCK_AFTER_SECONDS and not self.flow.awaiting_upi:
            self.show_lock()
        if self.flow.paying_directly:
            # Back from paying inside the UPI app: ask how it went.
            Clock.schedule_once(lambda dt: self._back_from_direct_payment(), 0.5)
        elif self.flow.awaiting_upi:
            # Android normally delivers onActivityResult before onResume. If
            # nothing arrives (some apps, or iOS), fall back to asking the user.
            Clock.schedule_once(self._resume_without_result, 2.0)
        elif self.sm.current in ("home",):
            self.sm.get_screen("home").refresh()

    def _resume_without_result(self, dt):
        if self.flow.awaiting_upi:
            self.on_upi_result(None, True)

    def schedule_reminders(self) -> None:
        """Hand the current reminders to the OS so they fire while the app is closed."""
        try:
            self.platform.schedule_alarms(next_alarms(self.svc))
        except Exception:  # never let a reminder problem break the app
            log.exception("scheduling reminders failed")

    def on_stop(self):
        self.db.close()


def run() -> None:
    logging.basicConfig(level=logging.INFO)
    EMergerPayApp().run()
