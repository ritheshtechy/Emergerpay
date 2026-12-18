"""End-to-end UI test: drives the real app by tapping its buttons, on every screen.

Runs a local backend, then walks through login, adding expenses from shared
receipts (screenshot, text, upload, manual, duplicate, while locked), every
screen (each at least twice), the category sheet, expense details with the
kept receipt, app lock, back button, exports, sync and data deletion.
Every exception is recorded with the step that caused it; the run continues
so one bug doesn't hide the next. Exit code is the number of failures.

    xvfb-run -a python tools/ui_full_test.py [screenshot_dir]
"""

from __future__ import annotations

import os
import socket
import sys
import tempfile
import threading
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
DATA = tempfile.mkdtemp()
os.environ["EMP_DATA_DIR"] = DATA
os.environ["KIVY_NO_ARGS"] = "1"
SHOTS = sys.argv[1] if len(sys.argv) > 1 else None
if SHOTS:
    os.makedirs(SHOTS, exist_ok=True)

# ------------------------------------------------------------- local backend
import uvicorn  # noqa: E402

from emergerpay.server.app import create_app  # noqa: E402

_sock = socket.socket()
_sock.bind(("127.0.0.1", 0))
PORT = _sock.getsockname()[1]
_sock.close()
_srv = uvicorn.Server(uvicorn.Config(create_app(os.path.join(DATA, "srv.db"), dev_otp=True, env="development"),
                                     host="127.0.0.1", port=PORT, log_level="error"))
threading.Thread(target=_srv.run, daemon=True).start()
while not _srv.started:
    time.sleep(0.02)

from kivy.config import Config  # noqa: E402

Config.set("graphics", "width", "400")
Config.set("graphics", "height", "820")
from kivy.base import ExceptionHandler, ExceptionManager  # noqa: E402
from kivy.clock import Clock  # noqa: E402
from kivy.core.window import Window  # noqa: E402
from kivy.uix.modalview import ModalView  # noqa: E402
from kivy.uix.textinput import TextInput  # noqa: E402

from emergerpay.ui.app import EMergerPayApp  # noqa: E402

app = EMergerPayApp()
failures: list[str] = []
log: list[str] = []
current = ["start"]


class Catch(ExceptionHandler):
    def handle_exception(self, inst):
        if "deliberate test error" in str(inst):
            return ExceptionManager.PASS
        failures.append(f"[{current[0]}] uncaught {type(inst).__name__}: {inst}\n{traceback.format_exc()}")
        return ExceptionManager.PASS


ExceptionManager.add_handler(Catch())


# ------------------------------------------------------------------ helpers
def modals():
    return [w for w in Window.children if isinstance(w, ModalView)]


def roots():
    """Where to look for buttons: open dialogs first, then the current screen."""
    return modals() + [app.sm.current_screen]


def find(text, cls=None, partial=False):
    """First matching button, preferring an enabled one (a hidden header '<' is disabled)."""
    disabled = None
    for root in roots():
        for w in root.walk(restrict=True):
            t = getattr(w, "text", None)
            if not isinstance(t, str):
                continue
            if (t == text or (partial and text in t)) and (cls is None or type(w).__name__ == cls) \
                    and hasattr(w, "dispatch") and "on_release" in w.events():
                if not w.disabled:
                    return w
                disabled = disabled or w
    return disabled


def tap(text, partial=False):
    w = find(text, partial=partial)
    if w is None:
        raise AssertionError(f"no button {text!r} on screen {app.sm.current!r} (modals: {modals()})")
    if w.disabled:
        raise AssertionError(f"button {text!r} is disabled")
    if hasattr(w, "_do_press"):
        w._do_press()          # toggles chips like a real touch
    w.dispatch("on_release")


def fields():
    out = []
    for root in roots():
        out += [w for w in root.walk(restrict=True) if isinstance(w, TextInput)]
    return out


def field_with_hint(hint):
    for f in fields():
        if hint in (f.hint_text or ""):
            return f
    raise AssertionError(f"no text box with hint {hint!r} on {app.sm.current!r}")


def type_into(hint, text):
    f = field_with_hint(hint)
    f.text = text
    return f


def keypad(keys):
    from emergerpay.ui.widgets import Keypad

    pad = next(w for w in app.sm.current_screen.walk() if isinstance(w, Keypad))
    for k in keys:
        pad.press(k)


def screen_is(name):
    assert app.sm.current == name, f"expected screen {name!r}, on {app.sm.current!r}"


def text_on_screen(fragment):
    for root in roots():
        for w in root.walk(restrict=True):
            if fragment in (getattr(w, "text", "") or ""):
                return True
    return False


def expect_text(fragment):
    assert text_on_screen(fragment), f"text {fragment!r} not on {app.sm.current!r}"


def back():
    Window.dispatch("on_keyboard", 27, 0, "", [])


def sim(kind):
    from emergerpay.ui.simulator import UPISimulator

    s = [m for m in modals() if isinstance(m, UPISimulator)]
    assert s, "UPI app (simulator) did not open"
    s[0]._finish(kind)


def shot(name):
    if SHOTS:
        Window.screenshot(name=os.path.join(SHOTS, f"{name}.png"))


def payment_count():
    return len(app.db.list_payments())


steps: list[tuple[str, callable, float]] = []


def step(name, delay=0.35):
    def deco(fn):
        steps.append((name, fn, delay))
        return fn
    return deco



def fake_read_text(path, on_done):
    """ML Kit exists only on the phone: answer later (like ML Kit) with the receipt we drew."""
    kind = os.path.basename(path).split("__")[0]
    if kind == "broken":
        Clock.schedule_once(lambda dt: on_done("", "MlKitException: Waiting for the text model", ""), 0.1)
    else:
        Clock.schedule_once(lambda dt: on_done(OCR_TEXT.get(kind, ""), "", ""), 0.1)


OCR_TEXT = {
    "phonepe": """Transaction Successful
08:41 pm on 17 Dec 2026
Paid to
Asma briyani king
Q338515422@ybl
₹1
UTR: 634512345678
Share Receipt""",
    "gpay": """Google Pay
₹250
Completed
17 Dec 2026, 8:41 pm
UPI transaction ID
634598765432
To: RAJU TEA STALL
teastall@okaxis
From: ASHA KUMAR (State Bank of India)
asha@oksbi""",
    "blurry": "",
    # Amount in an odd place with no ₹ sign: the user picks it from the numbers found.
    "noamount": """Payment done
Juice Point
juice@okaxis
75 · order 12
Ref 634599887766""",
}


def receipt_png(kind):
    """A screenshot file named after the receipt it stands for."""
    from PIL import Image, ImageDraw

    path = os.path.join(DATA, f"{kind}__{time.time()}.png")
    im = Image.new("RGB", (360, 640), "white")
    d = ImageDraw.Draw(im)
    for i, line in enumerate(OCR_TEXT.get(kind, "???").replace("₹", "Rs ").splitlines()):
        d.text((20, 40 + i * 40), line, fill="black")
    im.save(path)
    return path


def share(kind=None, text=""):
    from emergerpay.platform.base import SharedItem

    app.import_shared(SharedItem(image_path=receipt_png(kind) if kind else None, text=text))


# ------------------------------------------------------------------- login
step("login screen shown")(lambda: (screen_is("login"), shot("01_login")))


@step("server unreachable -> clear error, button usable again", 2.5)
def _():
    tap("Server settings")
    type_into("Server address", "http://127.0.0.1:9")
    type_into("Mobile number", "9876543210")
    tap("Send OTP")


@step("offline error text")
def _():
    expect_text("Can't reach the server")
    assert not find("Send OTP").disabled


@step("send OTP to real server", 1.5)
def _():
    type_into("Server address", f"http://127.0.0.1:{PORT}")
    type_into("Your name", "Asha")
    tap("Send OTP")


@step("verify OTP", 1.5)
def _():
    expect_text("Enter the OTP")
    tap("Verify")


@step("logged in -> home is about receipts, no Scan & Pay", 1.0)
def _():
    screen_is("home")
    expect_text("Hi Asha")
    expect_text("Track every UPI payment")
    assert find("Scan & Pay") is None, "Scan & Pay should be gone"
    assert app.sm.has_screen("scan") is False
    shot("02_home")


# ------------------------------------------------- add from receipt (manual)
@step("Add from receipt -> Enter it myself")
def _():
    app.platform.read_text = fake_read_text
    tap("Add from receipt")
    screen_is("import")
    expect_text("Upload screenshot")
    tap("Enter it myself")


@step("manual: empty amount rejected, then saved")
def _():
    type_into("Paid to", "Corner Shop")
    tap("Confirm")
    assert modals(), "popup closed without an amount"
    type_into("Amount", "85")
    tap("Groceries")
    tap("Confirm")


@step("manual expense saved, back on home", 0.6)
def _():
    screen_is("home")
    p = app.db.list_payments(limit=1)[0]
    assert p.payee_name == "Corner Shop" and str(p.amount) == "85.00" and p.category_name == "Groceries"


# ----------------------------------------------- shared receipt screenshots
@step("PhonePe screenshot shared -> read", 1.0)
def _():
    share("phonepe")


@step("popup pre-filled from the screenshot")
def _():
    screen_is("import")
    shot("03_receipt_popup")
    assert field_with_hint("Amount").text == "1.00"
    assert field_with_hint("Paid to").text == "Asma briyani king"
    expect_text("UPI ref 634512345678")
    tap("Show text read from the screenshot")
    expect_text("Transaction Successful")
    tap("Food & Dining")
    type_into("Note", "lunch")
    tap("Confirm")


@step("saved with category, note and the screenshot", 0.6)
def _():
    p = app.db.find_payment_by_txn("634512345678")
    assert p and p.status.value == "paid_verified" and p.category_name == "Food & Dining"
    assert p.receipt_path and os.path.exists(p.receipt_path), "receipt screenshot not kept"
    assert app.db.get_expense(p.id).note == "lunch"


@step("Google Pay screenshot: payer details ignored", 1.0)
def _():
    share("gpay")


@step("Google Pay popup")
def _():
    assert field_with_hint("Amount").text == "250.00"
    assert field_with_hint("Paid to").text == "Raju Tea Stall"
    tap("Confirm")                          # no category: stays uncategorized


@step("shared text only (no image)", 1.0)
def _():
    share(text="Paid ₹40 to Metro Cafe (metrocafe@ybl) using PhonePe. UPI Ref: 634577778888")


@step("text receipt popup")
def _():
    assert field_with_hint("Amount").text == "40.00"
    tap("Transport")
    tap("Confirm")


@step("unreadable screenshot -> asks to fill in", 1.0)
def _():
    share("blurry")


@step("amount not found -> tap it from the numbers on the receipt", 1.0)
def _():
    share("noamount")


@step("tap the amount chip fills the amount")
def _():
    expect_text("Which is the amount? Tap it:")
    assert field_with_hint("Amount").text == ""
    shot("03b_pick_amount")
    tap("₹75.00")
    assert field_with_hint("Amount").text == "75.00"
    tap("Cancel")


@step("unreadable: amount empty, user fills it")
def _():
    expect_text("Check the amount")
    assert field_with_hint("Amount").text == ""
    type_into("Amount", "120")
    type_into("Paid to", "Auto rickshaw")
    tap("Transport")
    tap("Confirm")


@step("screenshot reading fails -> told, error logged", 1.0)
def _():
    share("broken")


@step("reading failure: message, manual entry, error log entry")
def _():
    expect_text("Couldn't read this screenshot")
    assert "Waiting for the text model" in app.crash_guard.read()
    tap("Cancel")


@step("same receipt shared again -> already added", 1.0)
def _():
    share("phonepe")


@step("duplicate: not saved again, can view it")
def _():
    n = payment_count()
    tap("Confirm")
    assert payment_count() == n
    expect_text("already in your expenses")
    tap("View it")
    screen_is("detail")


@step("details show the kept receipt screenshot")
def _():
    expect_text("Asma briyani king")
    expect_text("Receipt")
    from kivy.uix.image import Image

    assert any(isinstance(w, Image) for w in app.sm.current_screen.walk()), "no receipt image"
    shot("04_detail")
    tap("Edit category / note")


@step("edit category from details")
def _():
    tap("Shopping") if find("Shopping") else (tap("More ..."), tap("Shopping"))


@step("category changed; back to the receipt screen, then home", 0.6)
def _():
    expect_text("Shopping")
    back()
    screen_is("import")      # came here from the duplicate-receipt dialog
    back()
    screen_is("home")


@step("upload screenshot button", 0.6)
def _():
    app.platform.pick_image = lambda cb: cb(receipt_png("gpay"))
    tap("Add from receipt")
    tap("Upload screenshot")


@step("uploaded screenshot is read (already added)", 1.0)
def _():
    expect_text("What was this expense?")
    tap("Cancel")


@step("back from import to home", 0.6)
def _():
    assert not modals()
    back()
    screen_is("home")


# ------------------------------------------------------- categorize later
@step("uncategorized banner -> categorize now")
def _():
    expect_text("Uncategorized")
    tap("Categorize now")


@step("category sheet from home")
def _():
    expect_text("What was this for?")
    tap("Food & Dining")


@step("all categorized", 0.6)
def _():
    app.sm.current_screen.refresh()
    assert not app.svc.uncategorized()


# ------------------------------------------------------------- history x3
for i in range(3):
    @step(f"history visit {i + 1}")
    def _(i=i):
        tap("History")
        screen_is("history")
        expect_text("payments ·")
        if i == 0:
            shot("05_history")


@step("history filters and search")
def _():
    for chip in ("This month", "Last 7 days", "Last month", "All", "Paid", "Pending", "Failed",
                 "Uncategorized", "Any status", "Food & Dining", "Any category"):
        tap(chip)
    type_into("Search", "Asma")
    type_into("Min", "")
    type_into("Max", "")


@step("search results", 0.8)
def _():
    expect_text("1 payments")
    type_into("Search", "")


# --------------------------------------------------------- refund + delete
def open_detail_of(name):
    p = next(p for p in app.db.list_payments() if (p.payee_name or "").startswith(name))
    app.open_detail(p.id)
    return p


@step("details: mark refunded")
def _():
    open_detail_of("Auto")
    screen_is("detail")
    assert find("Pay again") is None and find("Retry") is None
    tap("Mark refunded")
    tap("Mark refunded")


@step("refunded")
def _():
    expect_text("Refunded")
    tap("Delete expense")
    tap("Delete")


@step("deleted expense is gone", 0.8)
def _():
    assert not any((p.payee_name or "").startswith("Auto") for p in app.db.list_payments())
    screen_is("history")


# ----------------------------------------------------- insights + budgets
for i in range(2):
    @step(f"insights visit {i + 1}")
    def _(i=i):
        tap("Insights")
        screen_is("insights")
        tap("<")
        tap(">")
        expect_text("Total spent")
        if i == 0:
            shot("06_insights")


@step("budgets: invalid then valid")
def _():
    tap("Set budgets")
    boxes = [f for f in fields() if f.hint_text == "No budget"]
    boxes[0].text = "0"
    tap("Save")
    screen_is("budgets")
    boxes[0].text = "100"
    tap("Save")
    screen_is("insights")


# ----------------------------------------------------------- settings
for i in range(2):
    @step(f"settings visit {i + 1}")
    def _(i=i):
        tap("Settings")
        screen_is("settings")
        assert not text_on_screen("Preferred UPI app"), "payment settings should be gone"
        expect_text("EMerger v")
        if i == 0:
            shot("07_settings")


@step("categories: add, move, hide, business")
def _():
    tap("Manage categories")
    type_into("New category", "Pets")
    tap("Add")
    tap("Down")
    tap("Up")
    tap("Hide")
    tap("Show")
    tap("Personal")
    back()
    screen_is("settings")


@step("payees list -> see payments")
def _():
    tap("Payees")
    screen_is("payees")
    expect_text("Asma briyani king")
    assert find("Pay") is None
    tap("See payments")
    screen_is("history")
    tap("Settings")


@step("screen privacy on by default, can be turned off and on")
def _():
    assert app.db.get_setting("secure_screen", "1") == "1"
    tap("Hide EMerger in screenshots and recent apps: on")
    assert app.db.get_setting("secure_screen") == "0"
    tap("Hide EMerger in screenshots and recent apps: off")
    assert app.db.get_setting("secure_screen") == "1"


@step("backup server must be https")
def _():
    type_into("Server address", "http://evil.example.com")
    tap("Save server address")
    assert app.api.base_url != "http://evil.example.com", "insecure server address accepted"


@step("reminders")
def _():
    tap("18:00")
    assert app.db.get_setting("reminder_time") == "18:00"
    tap("Daily uncategorized reminder: on")
    tap("Daily uncategorized reminder: off")
    app.schedule_reminders()


@step("exports CSV, PDF, 12 months", 1.0)
def _():
    tap("Export this month (CSV)")
    tap("Export this month (PDF)")
    tap("Export last 12 months (CSV)")
    out = os.listdir(app.platform.export_dir())
    assert any(f.startswith("emerger_") and f.endswith(".csv") for f in out), out
    assert any(f.endswith(".pdf") for f in out), out


@step("sync now", 2.0)
def _():
    tap("Sync now")


@step("synced")
def _():
    assert not app.db.unsynced_payments()


# ------------------------------------------------------------- app lock
@step("app lock with a PIN starting with 0")
def _():
    type_into("New app PIN", "042613")
    type_into("Repeat PIN", "042613")
    tap("Turn on app lock")
    assert app.lock.enabled


@step("lock while on insights")
def _():
    tap("Insights")
    app.show_lock()


@step("partial PIN not counted; unlock back to insights")
def _():
    screen_is("lock")
    keypad("0426")
    assert app.db.get_setting("lock_failures") == "0"
    keypad("13")
    screen_is("insights")


@step("receipt shared while locked waits for unlock", 1.0)
def _():
    app.show_lock()
    share(text="Paid ₹55 to Juice Point (juice@ybl). UPI Ref: 634511223344")


@step("still locked, no popup over the lock screen")
def _():
    screen_is("lock")
    assert not modals(), "receipt popup shown over the lock screen"
    keypad("042613")


@step("after unlock the receipt popup appears", 1.0)
def _():
    screen_is("import")
    assert field_with_hint("Amount").text == "55.00"
    tap("Cancel")


@step("back home", 0.6)
def _():
    back()
    screen_is("home")


# ----------------------------------------------------------- language
@step("language: Tamil then English")
def _():
    tap("Settings")
    tap("தமிழ்")
    tap("English")
    assert app.db.get_setting("language") == "en"


# ------------------------------------------------------- crash guard
@step("an unexpected error does not close the app")
def _():
    def boom(dt):
        raise RuntimeError("deliberate test error")
    Clock.schedule_once(boom, 0)


@step("error recorded and shown in Settings", 0.8)
def _():
    tap("Settings")
    expect_text("deliberate test error")
    expect_text("error(s) recorded")
    tap("Clear error log")


# ------------------------------------------------------- back on root
@step("back on home leaves the app running")
def _():
    tap("Home")
    back()
    screen_is("home")


# ------------------------------------------------------ logout + delete
@step("logout")
def _():
    tap("Settings")
    tap("Log out")
    screen_is("login")
    tap("Use without an account")
    screen_is("home")


@step("delete my data")
def _():
    tap("Settings")
    tap("Turn off app lock")
    tap("Delete my data")
    tap("Delete")


@step("data and receipt screenshots deleted", 1.0)
def _():
    screen_is("login")
    assert payment_count() == 0
    assert not os.path.exists(app.receipts_dir), "receipt screenshots left behind"


@step("finish")
def _():
    app.stop()


# -------------------------------------------------------------- runner
def run(dt):
    if not steps:
        return
    name, fn, delay = steps.pop(0)
    current[0] = name
    try:
        fn()
        log.append(f"ok   {name}")
    except Exception as e:  # noqa: BLE001
        failures.append(f"[{name}] {type(e).__name__}: {e}\n{traceback.format_exc()}")
        log.append(f"FAIL {name}: {e}")
        if name == "finish":
            return
    Clock.schedule_once(run, delay)


Clock.schedule_once(run, 1.5)
app.run()
_srv.should_exit = True
print("\n".join(log))
print(f"\n{len(log) - len(failures)} steps ok, {len(failures)} failures")
for f in failures:
    print("\n" + f)
sys.exit(len(failures))
