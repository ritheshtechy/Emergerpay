"""End-to-end UI test: drives the real app by tapping its buttons, on every screen.

Runs a local backend, then walks through login, every payment outcome, every
screen (each at least twice), every button on the detail/settings screens,
the category sheet, app lock, back button, exports and data deletion.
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
_srv = uvicorn.Server(uvicorn.Config(create_app(os.path.join(DATA, "srv.db"), dev_otp=True),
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


MERCHANT = "upi://pay?pa=teastall@okaxis&pn=Raju%20Tea%20Stall&mc=5814&cu=INR"
FIXED = "upi://pay?pa=store@ybl&pn=Big%20Store&am=249.50&cu=INR&mc=5411"
SIGNED = ("upi://pay?ver=01&mode=02&pa=shop.biz@ybl&pn=Shop%20Biz&tr=ORD123&mc=5411&orgid=180001"
          "&sign=MEUCIQC+a/b=")
PERSON = "upi://pay?pa=priya.s@oksbi&pn=Priya%20%5Bb%5DS"   # name contains "[b]" markup

# ------------------------------------------------------------------- login
step("login screen shown")(lambda: (screen_is("login"), shot("01_login")))


@step("server unreachable -> clear error, button usable again", 2.5)
def _():
    tap("Server settings")
    type_into("Server address", "http://127.0.0.1:9")
    type_into("Mobile number", "9876543210")
    tap("Send OTP")
    assert find("Sending OTP...") is not None, "no busy state while sending"


@step("offline error text")
def _():
    expect_text("Can't reach the server")
    assert find("Send OTP") is not None and not find("Send OTP").disabled
    shot("02_login_error")


@step("send OTP to real server", 1.5)
def _():
    type_into("Server address", f"http://127.0.0.1:{PORT}")
    type_into("Your name", "Asha")
    tap("Send OTP")


@step("verify OTP", 1.5)
def _():
    expect_text("Enter the OTP")
    assert len(field_with_hint("6-digit").text) == 6
    tap("Verify")


@step("logged in -> home", 1.0)
def _():
    screen_is("home")
    assert app.db.get_user().server_token
    expect_text("Hi Asha")
    shot("03_home")


# ------------------------------------------------- merchant: success + tag
@step("open scanner, paste invalid link")
def _():
    tap("Scan & Pay")
    screen_is("scan")
    tap("Paste link")
    type_into("upi://pay", "https://not-upi.example")
    tap("Continue")


@step("invalid QR keeps user on scanner", 1.8)
def _():
    screen_is("scan")


@step("paste merchant QR")
def _():
    tap("Paste link")
    type_into("upi://pay", MERCHANT)
    tap("Continue")


@step("amount keypad incl. delete")
def _():
    screen_is("amount")
    keypad("4567")
    tap("Del")
    tap("Del")
    keypad(".5")
    expect_text("₹45.5")
    shot("04_amount")
    tap("Continue")


@step("confirm and double-tap pay")
def _():
    screen_is("confirm")
    n = payment_count()
    tap("Google Pay")
    tap("Pay with UPI app")
    w = find("Pay with UPI app")
    if w is not None and not w.disabled:
        tap("Pay with UPI app")
    app.launch_payment()          # a second launch attempt must be ignored
    assert payment_count() == n + 1, "double tap created two payments"
    assert app.db.get_setting("preferred_upi_app") == "gpay"


@step("UPI app returns success", 1.0)
def _():
    sim("success")


@step("result + category sheet; expand More")
def _():
    screen_is("result")
    expect_text("Payment successful")
    tap("More ...")
    shot("05_sheet")


@step("tag with a note")
def _():
    type_into("Note", "Evening chai")
    type_into("Tags", "office, team")
    tap("Food & Dining")


@step("tagged")
def _():
    expect_text("Tagged as")
    tap("Done")
    screen_is("home")


# ------------------------------------- fixed amount, no response -> ask user
@step("fixed-amount QR: amount locked")
def _():
    app.handle_qr_text(FIXED)
    screen_is("amount")
    expect_text("fixed by this QR")
    tap("Continue")
    tap("Pay with UPI app")


@step("UPI app gives no response", 1.0)
def _():
    sim("none")


@step("status check -> Not sure")
def _():
    screen_is("status_check")
    shot("06_status")
    back()   # back must not skip the question
    screen_is("status_check")
    tap("Not sure")


@step("not sure -> home, pending banner, no forced re-ask", 1.0)
def _():
    screen_is("home")
    expect_text("waiting for status")
    app.enter_home()


@step("still home after re-entering (throttled)", 0.8)
def _():
    screen_is("home")
    tap("Tell us what happened")
    screen_is("status_check")
    tap("Yes, paid")


@step("paid -> category sheet -> skip", 1.0)
def _():
    screen_is("result")
    tap("Skip")


# --------------------------------------------- signed merchant QR, cancel
@step("signed QR, user backs out of UPI app")
def _():
    app.handle_qr_text(SIGNED)
    keypad("75")
    tap("Continue")
    tap("Pay with UPI app")


@step("cancel", 1.0)
def _():
    sim("cancel")


@step("cancel shows status question (no data returned)")
def _():
    # Our simulator's cancel returns Status=CANCELLED -> Failed.
    screen_is("result")
    expect_text("Payment failed")
    tap("Retry")


@step("retry goes straight to confirm with the same amount and QR")
def _():
    screen_is("confirm")
    expect_text("₹75.00")
    expect_text("declined an automatic payment to this payee before")   # learned from the decline
    tap("Try automatic hand-off instead")


@step("retry succeeds", 1.0)
def _():
    sim("success")


@step("retry: skip tag")
def _():
    p = app.db.get_payment(app.flow.payment_id)
    assert "sign=MEUCIQC+a/b=" in p.raw_qr and p.sent_tr == "ORD123"
    tap("Skip")
    tap("Done")


# ------------------------------------- QR-only small merchant (PhonePe Q...)
@step("QR-only merchant: scan-only guidance, no hand-off first")
def _():
    app.handle_qr_text("upi://pay?pa=Q338515422@ybl&pn=Asma%20briyani%20king&mc=5812&am=1.00")
    expect_text("Pay by QR scan only")
    tap("Continue")
    screen_is("confirm")
    expect_text("allow to be paid only by scanning its QR")
    tap("Pay in your UPI app")


@step("QR-only merchant: sheet says scan the QR")
def _():
    expect_text("Paying by UPI ID or link isn't allowed")
    assert find("Open app") is not None
    tap("Cancel")


@step("QR-only merchant: back home", 0.6)
def _():
    back()
    back()
    screen_is("home")


# ------------------------------------------------ person QR, failure
@step("person QR with markup in name; large amount warning")
def _():
    app.handle_qr_text(PERSON)
    expect_text("personal UPI ID")
    keypad("15000")
    tap("Continue")
    screen_is("confirm")
    expect_text("large amount")
    expect_text("This is a person's UPI ID")
    assert find("Pay with UPI app") is None, "person QR should not lead with the automatic hand-off"
    tap("Pay in your UPI app")


@step("person QR: main button opens direct payment")
def _():
    expect_text("Pay directly in your UPI app")
    tap("Cancel")


@step("person QR: automatic hand-off still available", 0.6)
def _():
    screen_is("confirm")
    tap("Try automatic hand-off instead")


@step("UPI app reports failure", 1.0)
def _():
    sim("failure")


@step("failed result explains and offers direct payment")
def _():
    expect_text("Payment failed")
    expect_text("Declined for security reasons")
    shot("06b_failed")
    tap("Pay directly in UPI app")


@step("direct-pay sheet: pick app, copy, open", 1.8)
def _():
    expect_text("Pay directly in your UPI app")
    expect_text("priya.s@oksbi")
    shot("06c_direct")
    tap("PhonePe")
    n = payment_count()
    tap("Copy UPI ID and open app")
    assert payment_count() == n + 1
    p = app.db.get_payment(app.flow.payment_id)
    assert p.upi_app == "phonepe" and p.status.value == "pending"


@step("back from UPI app -> asked if it went through", 0.8)
def _():
    screen_is("status_check")
    tap("Yes, paid")


@step("direct payment paid -> tag it")
def _():
    screen_is("result")
    expect_text("Payment successful")
    tap("Gifts & Donations") if find("Gifts & Donations") else (tap("More ..."), tap("Gifts & Donations"))


@step("direct payment tagged")
def _():
    expect_text("Tagged as")
    tap("Done")


@step("same QR again within 2 minutes -> duplicate warning")
def _():
    app.handle_qr_text(MERCHANT)
    expect_text("Pay again?")
    tap("Pay again")


@step("confirm screen also offers direct payment")
def _():
    screen_is("amount")
    keypad("30")
    tap("Continue")
    tap("UPI app declines it? Pay directly in the UPI app")
    expect_text("Pay directly in your UPI app")
    tap("Cancel")


@step("back home after cancelling", 0.6)
def _():
    assert not modals()
    back()
    back()
    screen_is("home")


# ------------------------------------------------------------- history x3
for i in range(3):
    @step(f"history visit {i + 1}")
    def _(i=i):
        tap("History")
        screen_is("history")
        expect_text("payments ·")
        if i == 0:
            shot("07_history")


@step("history filters and search")
def _():
    for chip in ("This month", "Last 7 days", "Last month", "All", "Paid", "Pending", "Failed",
                 "Uncategorized", "Any status", "Food & Dining", "Any category"):
        tap(chip)
    type_into("Search", "Raju")
    type_into("Min", "40")
    type_into("Max", "50")


@step("search results", 0.8)
def _():
    expect_text("1 payments")
    type_into("Search", "")
    type_into("Min", "")
    type_into("Max", "")


# ------------------------------------------------------- detail actions
def open_detail_of(name, status=None):
    p = next(p for p in app.db.list_payments() if (p.payee_name or "").startswith(name)
             and (status is None or p.status.value == status))
    app.open_detail(p.id)
    return p


@step("detail: mark verified, save payee, edit category")
def _():
    open_detail_of("Raju")
    screen_is("detail")
    shot("08_detail")
    tap("Mark verified (checked bank SMS)")
    expect_text("Paid (verified)")
    tap("Save payee (favorite)")
    expect_text("Remove from saved payees")
    tap("Edit category / note")


@step("edit sheet: change category")
def _():
    tap("Groceries")


@step("detail: remove category via sheet")
def _():
    expect_text("Groceries")
    tap("Edit category / note")
    tap("Remove category")


@step("detail: uncategorized, back via back button")
def _():
    expect_text("Uncategorized")
    tap("Edit category / note")
    back()                      # back closes the sheet, not the screen
    screen_is("detail")


@step("sheet closed by back", 0.6)
def _():
    assert not modals(), "sheet still open after back"


@step("detail: report payee (confirm dialog)")
def _():
    tap("Report this UPI ID as suspicious")
    tap("Report")


@step("detail: refund (confirm dialog)")
def _():
    tap("Mark refunded")
    tap("Mark refunded")


@step("detail: refunded, back to history")
def _():
    expect_text("Refunded")
    back()
    screen_is("history")


@step("detail of failed payment -> retry")
def _():
    open_detail_of("Priya", "failed")
    expect_text("Pay directly in UPI app")
    tap("Retry")
    screen_is("confirm")
    back()
    screen_is("detail")
    back()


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
            shot("09_insights")


@step("budgets: invalid then valid")
def _():
    tap("Set budgets")
    screen_is("budgets")
    boxes = [f for f in fields() if f.hint_text == "No budget"]
    boxes[0].text = "0"
    tap("Save")
    screen_is("budgets")       # rejected, stays
    boxes[0].text = "100"
    tap("Save")
    screen_is("insights")


@step("budget shows on insights")
def _():
    app.sm.current_screen.refresh()
    expect_text("Budgets")


# ----------------------------------------------------------- settings
for i in range(2):
    @step(f"settings visit {i + 1}")
    def _(i=i):
        tap("Settings")
        screen_is("settings")
        if i == 0:
            shot("10_settings")


@step("categories: add, rename, move, hide, business")
def _():
    tap("Manage categories")
    screen_is("categories")
    type_into("New category", "Pets")
    tap("Add")
    type_into("New category", "pets")
    tap("Add")                     # duplicate -> rejected with a toast, no crash
    tap("Down")
    tap("Up")
    tap("Hide")
    tap("Show")
    tap("Personal")
    expect_text("Pets")
    back()
    screen_is("settings")


@step("categories again")
def _():
    tap("Manage categories")
    screen_is("categories")
    back()


@step("saved payees: pay from list")
def _():
    tap("Saved payees")
    screen_is("payees")
    expect_text("reported")
    tap("Pay")
    screen_is("amount")
    back()
    screen_is("payees")


@step("payees: history shortcut")
def _():
    tap("History")
    screen_is("history")
    tap("Settings")


@step("preferences: UPI app, screenshots, reminders")
def _():
    tap("PhonePe")
    assert app.db.get_setting("preferred_upi_app") == "phonepe"
    tap("Block screenshots on confirm screen: on")
    assert app.db.get_setting("secure_confirm") == "0"
    tap("Block screenshots on confirm screen: off")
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
    assert any(f.endswith(".csv") for f in out) and any(f.endswith(".pdf") for f in out), out


@step("sync now", 2.0)
def _():
    tap("Sync now")


@step("synced")
def _():
    assert not app.db.unsynced_payments(), "unsynced payments remain"
    app.sm.current_screen.refresh()
    expect_text("Last sync:")


# ------------------------------------------------------------- app lock
@step("app lock: mismatch, weak, then 6-digit PIN")
def _():
    type_into("New app PIN", "482613")
    type_into("Repeat PIN", "482600")
    tap("Turn on app lock")
    assert not app.lock.enabled
    type_into("New app PIN", "1111")
    type_into("Repeat PIN", "1111")
    tap("Turn on app lock")
    assert not app.lock.enabled
    type_into("New app PIN", "482613")
    type_into("Repeat PIN", "482613")
    tap("Turn on app lock")
    assert app.lock.enabled


@step("lock while on insights")
def _():
    tap("Insights")
    app.show_lock()


@step("typing 4-5 digits does not count as failures")
def _():
    screen_is("lock")
    shot("11_lock")
    keypad("4826")
    keypad("1")
    assert app.db.get_setting("lock_failures") == "0", "partial PIN counted as failure"
    keypad("3")


@step("unlock returns to the screen the user was on")
def _():
    screen_is("insights")


@step("wrong PIN once")
def _():
    app.show_lock()
    keypad("000000")
    expect_text("Incorrect PIN")
    keypad("482613")
    screen_is("insights")


# ----------------------------------------------------------- language
@step("language: Tamil then English")
def _():
    tap("Settings")
    tap("தமிழ்")
    assert app.db.get_setting("language") == "ta"
    tap("English")
    assert app.db.get_setting("language") == "en"


# ------------------------------------------- receipts shared from any app
RECEIPT_TEXT = """Transaction Successful
08:41 pm on 17 Dec 2026
Paid to
Asma briyani king
Q338515422@ybl
₹1
UTR: 634512345678
Share Receipt"""


def receipt_png():
    from PIL import Image, ImageDraw

    path = os.path.join(DATA, f"receipt_{time.time()}.png")
    im = Image.new("RGB", (360, 640), "white")
    d = ImageDraw.Draw(im)
    for i, line in enumerate(RECEIPT_TEXT.replace("₹", "Rs ").splitlines()):
        d.text((20, 40 + i * 40), line, fill="black")
    im.save(path)
    return path


def fake_ocr(path):
    return RECEIPT_TEXT


@step("home -> Add from receipt -> enter it myself")
def _():
    app.platform.ocr_image = fake_ocr     # ML Kit only exists on the phone
    tap("Home")
    tap("Add from receipt")
    screen_is("import")
    expect_text("Share")
    tap("Enter it myself")


@step("manual receipt: amount, payee, category, confirm")
def _():
    expect_text("What was this expense?")
    type_into("Amount", "85")
    type_into("Paid to", "Corner Shop")
    tap("Groceries")
    n = payment_count()
    tap("Confirm")
    assert payment_count() == n + 1
    p = app.db.list_payments(limit=1)[0]
    assert p.payee_name == "Corner Shop" and str(p.amount) == "85.00" and p.category_name == "Groceries"


@step("shared screenshot opens import and reads it", 1.0)
def _():
    from emergerpay.platform.base import SharedItem

    screen_is("home")
    app.import_shared(SharedItem(image_path=receipt_png(), text=""))


@step("popup pre-filled from the receipt")
def _():
    screen_is("import")
    shot("12_receipt_popup")
    assert field_with_hint("Amount").text == "1.00"
    assert field_with_hint("Paid to").text == "Asma briyani king"
    expect_text("UPI ref 634512345678")
    tap("Food & Dining")
    tap("Confirm")


@step("receipt saved as paid + tagged")
def _():
    p = app.db.find_payment_by_txn("634512345678")
    assert p and p.status.value == "paid_verified" and p.category_name == "Food & Dining"
    assert p.payee_vpa == "Q338515422@ybl"


@step("same receipt shared again -> already added", 1.0)
def _():
    from emergerpay.platform.base import SharedItem

    app.import_shared(SharedItem(image_path=receipt_png(), text=""))


@step("duplicate: confirm shows 'Already added' and links to it")
def _():
    n = payment_count()
    tap("Confirm")
    assert payment_count() == n
    expect_text("already in your expenses")
    tap("View it")
    screen_is("detail")
    expect_text("Asma briyani king")


@step("share while app is locked waits for unlock")
def _():
    from emergerpay.platform.base import SharedItem

    app.show_lock()
    app.import_shared(SharedItem(text="Paid ₹40 to Metro Cafe (metrocafe@ybl) using PhonePe. UPI Ref: 634577778888"))
    screen_is("lock")
    keypad("482613")


@step("after unlock the receipt popup appears", 1.0)
def _():
    screen_is("import")
    assert field_with_hint("Amount").text == "40.00"
    tap("Cancel")


@step("upload screenshot button", 0.6)
def _():
    app.platform.pick_image = lambda cb: cb(receipt_png())
    tap("Upload screenshot")


@step("uploaded screenshot is read", 1.0)
def _():
    expect_text("What was this expense?")
    tap("Cancel")


@step("back from import to home", 0.6)
def _():
    assert not modals()
    back()
    screen_is("home")


# ------------------------------------------------------- crash guard
@step("an unexpected error does not close the app")
def _():
    def boom(dt):
        raise RuntimeError("deliberate test error")
    Clock.schedule_once(boom, 0)


@step("error recorded and shown in Settings", 0.8)
def _():
    assert app.sm.current, "app stopped"
    tap("Settings")
    expect_text("Error log")
    expect_text("deliberate test error")
    tap("Clear error log")
    expect_text("No errors recorded.")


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


@step("data deleted", 1.0)
def _():
    screen_is("login")
    assert payment_count() == 0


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
