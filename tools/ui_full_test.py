"""End-to-end UI test: drives the real app by tapping its buttons, on every screen.

Walks through adding expenses from shared
receipts (screenshot, text, upload, manual, duplicate, while locked), every
screen (each at least twice), the category sheet, expense details with the
kept receipt, app lock, back button, exports, sync and data deletion.
Every exception is recorded with the step that caused it; the run continues
so one bug doesn't hide the next. Exit code is the number of failures.

    xvfb-run -a python tools/ui_full_test.py [screenshot_dir]
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
DATA = tempfile.mkdtemp()
os.environ["EMP_DATA_DIR"] = DATA
os.environ["KIVY_NO_ARGS"] = "1"
os.environ["EMP_ADS_URL"] = ""
os.environ["EMP_SUPABASE_URL"] = ""      # no real Supabase in tests      # built-in ads only: no network in tests
SHOTS = sys.argv[1] if len(sys.argv) > 1 else None
if SHOTS:
    os.makedirs(SHOTS, exist_ok=True)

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



LAST_KIND = [""]
# What the cleaned-up re-read finds (the dark receipt's big thin "₹1" becomes legible).
ENHANCED_TEXT = {"darkgpay": "To RITHESH DEVIKA\n<1"}


def fake_read_text(path, on_done):
    """ML Kit exists only on the phone: answer later (like ML Kit) with the receipt we drew."""
    kind = os.path.basename(path).split("__")[0]
    if kind.startswith("enhanced_"):
        # EMerger's cleaned-up second read of the receipt read just before.
        text = ENHANCED_TEXT.get(LAST_KIND[0], "")
        Clock.schedule_once(lambda dt: on_done(text, "", ""), 0.1)
        return
    LAST_KIND[0] = kind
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
    # Dark-mode Google Pay receipt where the first read misses the big thin "₹1".
    "darkgpay": """To RITHESH DEVIKA
+91 ••••• •5923
Completed
17 Dec 2026, 8:42 pm
City Union Bank 7471
UPI transaction ID
233400157004
To: Ms DEVIKA L
••••23-1@okaxis on Google Pay""",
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


# -------------------------------------------------------------------- ads
OPENED: list[str] = []


def ad_popup():
    from emergerpay.ui.ads import AdPopup

    p = [m for m in modals() if isinstance(m, AdPopup)]
    return p[0] if p else None


@step("daily ad popup on first open, can't be closed for 10 seconds", 0.5)
def _():
    app.platform.open_url = lambda url: OPENED.append(url) or True
    p = ad_popup()
    assert p is not None, "daily ad popup did not show"
    assert p.close_btn.text.startswith("Close in "), p.close_btn.text
    tap("Close in", partial=True)            # tapping early does nothing
    assert 8 <= p.left <= 10, p.left
    back()                                   # back button doesn't skip it
    p.close()
    assert ad_popup() is p, "ad closed before the countdown ended"
    shot("00_ad_popup")


@step("tapping the popup opens myjobhunter.in")
def _():
    p = ad_popup()
    p.image.dispatch("on_release")
    assert OPENED and OPENED[-1].startswith("https://myjobhunter.in"), OPENED


@step("after the countdown the ad can be closed", 0.5)
def _():
    p = ad_popup()
    p.left = 1
    p._tick(1)
    assert p.close_btn.text == "Close"
    tap("Close")


@step("popup only once a day")
def _():
    assert ad_popup() is None, "ad still open"
    assert app.show_daily_ad() is False, "popup shown twice on the same day"


@step("ad banner at the top of home; tap opens myjobhunter.in")
def _():
    from emergerpay.ui.ads import AdBanner

    b = [w for w in app.sm.current_screen.walk() if isinstance(w, AdBanner)]
    assert b and b[0].height > 20 and b[0].opacity == 1, "no banner on home"
    n = len(OPENED)
    b[0].image.dispatch("on_release")
    assert len(OPENED) == n + 1 and "myjobhunter.in" in OPENED[-1]
    shot("01_home_banner")


# -------------------------------------------------------------------- start
@step("opens straight to home: no login, no Scan & Pay", 0.5)
def _():
    screen_is("home")
    assert not app.sm.has_screen("login"), "login screen should be gone"
    expect_text("Track every UPI payment")
    assert find("Scan & Pay") is None
    assert not text_on_screen("OTP")
    shot("02_home")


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


@step("dark Google Pay receipt: amount missed on first read", 1.5)
def _():
    share("darkgpay")


@step("second, cleaned-up read finds the amount")
def _():
    assert field_with_hint("Amount").text == "1.00", field_with_hint("Amount").text
    assert field_with_hint("Paid to").text == "Rithesh Devika"
    expect_text("UPI ref 233400157004")
    assert not text_on_screen("23-1@okaxis"), "masked UPI ID used as the payee's ID"
    tap("Cancel")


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


@step("categories: add, move, remove, restore, business")
def _():
    tap("Manage categories")
    type_into("New category", "Pets")
    tap("Add")
    tap("Down")
    tap("Up")
    tap("Remove")
    tap("Restore")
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


# ------------------------------------------------------- cash expense
def sheet():
    from emergerpay.ui.receipt_import import ReceiptSheet

    s = [m for m in modals() if isinstance(m, ReceiptSheet)]
    assert s, "expense popup did not open"
    return s[0]


def tap_remove(name):
    """The Remove button on the row of category `name` (popup in edit mode)."""
    for w in sheet().walk(restrict=True):
        if getattr(w, "text", "") == "Remove" and any(getattr(c, "text", "") == name for c in w.parent.children):
            w.dispatch("on_release")
            return
    raise AssertionError(f"no Remove button for {name!r}")


@step("Cash expense button next to Add from receipt")
def _():
    screen_is("home")
    assert find("Add from receipt") is not None
    tap("Cash expense")
    s = sheet()
    assert s.cash
    expect_text("Cash expense")
    assert find("Show text read from the screenshot") is None


@step("cash needs an amount, and a category or a reason")
def _():
    shot("10_cash")
    n = payment_count()
    tap("Save")
    type_into("Amount", "40")
    tap("Save")
    assert payment_count() == n, "saved without a category or reason"
    assert modals(), "popup closed"


@step("cash expense saved with category and reason", 0.8)
def _():
    n = payment_count()
    type_into("What was it for", "Tea and snacks")
    tap("Food & Dining")
    tap("Save")
    assert payment_count() == n + 1
    p = app.db.list_payments()[0]
    assert p.upi_app == "Cash" and str(p.amount) == "40.00", (p.upi_app, p.amount)
    note = app.db.get_expense(p.id).note
    assert p.category_name == "Food & Dining" and note == "Tea and snacks", (p.category_name, note)


@step("cash expense on home", 0.5)
def _():
    screen_is("home")
    expect_text("Tea and snacks")
    expect_text("Paid in cash")
    shot("12_home_cash")


@step("category edit: add a new category from the popup")
def _():
    tap("Cash expense")
    tap("Edit")
    expect_text("remove the ones you don't use")


@step("category edit: type a new name and add it")
def _():
    shot("11_category_edit")
    type_into("New category name", "Plants")
    tap("Add")
    assert app.db.find_category("Plants") is not None
    assert sheet().selected == app.db.find_category("Plants").id, "new category not picked"
    assert find("Plants") is not None, "new category chip missing"


@step("category edit: duplicate name refused")
def _():
    tap("Edit")
    type_into("New category name", "plants")
    tap("Add")
    assert len([c for c in app.db.list_categories() if c.name.lower() == "plants"]) == 1


@step("category edit: remove categories")
def _():
    tap_remove("Plants")
    tap_remove("Rent")
    names = [c.name for c in app.db.list_categories()]
    assert "Plants" not in names and "Rent" not in names, names
    assert sheet().selected is None, "removed category still picked"
    tap("Done")
    assert find("Rent") is None and find("Plants") is None


@step("removed category not offered for cash; past expenses keep theirs", 0.8)
def _():
    type_into("Amount", "120")
    type_into("What was it for", "Dog food")
    tap("Groceries")
    tap("Save")
    assert app.db.list_payments()[0].category_name == "Groceries"


@step("adding a removed name again restores it")
def _():
    tap("Cash expense")
    tap("+ New")
    type_into("New category name", "Rent")
    tap("Add")
    assert "Rent" in [c.name for c in app.db.list_categories()]
    tap("Cancel")


@step("Settings category manager says Remove / Restore")
def _():
    tap("Settings")
    tap("Manage categories", partial=True)
    screen_is("categories")
    assert find("Remove") is not None and find("Restore") is not None
    assert find("Hide") is None
    back()


@step("back home after categories", 0.5)
def _():
    tap("Home") if not app.sm.current == "home" else None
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
    # On a phone, Back on Home moves the app to the background. The desktop
    # stand-in would let Kivy close the window, which ended the test early.
    asked = []
    real = app.platform.move_to_background
    app.platform.move_to_background = lambda: asked.append(1) or True
    try:
        tap("Home")
        back()
    finally:
        app.platform.move_to_background = real
    screen_is("home")
    assert asked, "Back on home didn't ask to move the app to the background"


# ------------------------------------------------------ logout + delete
@step("settings says data stays on the phone")
def _():
    tap("Settings")
    expect_text("Your data stays on this phone")
    assert find("Log out") is None and find("Sync now") is None


@step("delete my data")
def _():
    tap("Settings")
    tap("Turn off app lock")
    tap("Delete my data")
    tap("Delete")


@step("data and receipt screenshots deleted", 1.0)
def _():
    screen_is("home")
    assert payment_count() == 0
    assert not os.path.exists(app.receipts_dir), "receipt screenshots left behind"


# ------------------------------------------------------- update notices
RELEASE = {"latest_version": "9.9.0", "min_version": "0.0.0",
           "apk_url": "https://github.com/ritheshtechy/Emergerpay/releases/latest/download/EMerger.apk",
           "notes": "Faster receipts", "size_mb": 35}
ROWS = {"mode": "ok"}


def release_rows(remote):
    if ROWS["mode"] == "offline":
        raise OSError("offline")
    return [dict(RELEASE)]


def update_popup():
    from emergerpay.ui.update import UpdatePopup

    p = [m for m in modals() if isinstance(m, UpdatePopup)]
    return p[0] if p else None


def toasts():
    from emergerpay.ui import widgets

    return [t.text for t in getattr(widgets, "_toasts", [])]


@step("update check finds a new version", 1.5)
def _():
    from emergerpay.core.remote import Remote
    from emergerpay.core.updates import UpdateChecker

    tap("Home") if app.sm.current != "home" else None
    for m in modals():
        m.dismiss(animation=False)
    app.remote = Remote("https://abcd.supabase.co", "sb_publishable_test")
    app.updates = UpdateChecker(os.path.join(DATA, "updates"), app.remote, rows=release_rows)
    app.db.set_setting("update_prompt", "")
    assert app.check_updates(force=True) is True


@step("optional notice: version, what's new, Later; Download opens the APK link")
def _():
    p = update_popup()
    assert p is not None, "no update notice"
    expect_text("Update available")
    expect_text("Version 9.9.0 is ready")
    expect_text("Faster receipts")
    assert find("Later") is not None
    shot("13_update_notice")
    n = len(OPENED)
    tap("Download update")
    assert OPENED[n:] == [RELEASE["apk_url"]], OPENED[n:]


@step("optional notice only once a day")
def _():
    assert update_popup() is None, "notice still open after Download"
    assert app.show_update_notice() is False


@step("required update can't be closed")
def _():
    RELEASE["min_version"] = "9.9.0"
    app.updates.check_now()
    assert app.show_update_notice() is True


@step("required notice: no Later, Back and Download don't close it")
def _():
    p = update_popup()
    shot("14_update_required")
    expect_text("Please update EMerger")
    assert find("Later") is None
    back()
    tap("Download update")
    assert update_popup() is p, "required notice closed"
    p.dismiss(animation=False)
    RELEASE["min_version"] = "0.0.0"


@step("Settings: Check for updates (up to date)", 1.2)
def _():
    from emergerpay import __version__

    RELEASE["latest_version"] = __version__
    tap("Settings")
    expect_text(f"App version {__version__}")
    tap("Check for updates")


@step("says you have the latest version", 0.2)
def _():
    from emergerpay import __version__

    assert any(f"latest version ({__version__})" in t for t in toasts()), toasts()
    ROWS["mode"] = "offline"
    tap("Check for updates")


@step("offline: says it couldn't check", 1.2)
def _():
    pass


@step("offline message shown", 0.2)
def _():
    assert any("Couldn't check for updates" in t for t in toasts()), toasts()
    ROWS["mode"] = "ok"
    RELEASE["latest_version"] = "9.9.1"
    tap("Check for updates")


@step("new version found from Settings: notice opens there", 1.2)
def _():
    pass


@step("notice shown over Settings")
def _():
    p = update_popup()
    assert p is not None, "no notice from Settings"
    tap("Later")


@step("Later closes it")
def _():
    assert update_popup() is None, "notice still open after Later"
    app.remote = None
    from emergerpay.core.updates import UpdateChecker

    app.updates = UpdateChecker(os.path.join(DATA, "updates_off"), None)
    tap("Home")


@step("banner on every page that was opened, none on the lock screen")
def _():
    from emergerpay.ui.ads import AdBanner

    for scr in app.sm.screens:
        has = any(isinstance(w, AdBanner) for w in scr.walk())
        assert has == (scr.name != "lock"), f"banner on {scr.name}: {has}"
    assert len(app.sm.screens) >= 10, [s.name for s in app.sm.screens]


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


Clock.schedule_once(run, 2.5)   # the daily ad opens 1 s after home; leave room on slow machines
app.run()
if steps:
    failures.append(f"{len(steps)} step(s) never ran (the app closed early): "
                    + ", ".join(name for name, _, _ in steps))
    log.append(f"FAIL {len(steps)} step(s) never ran")
print("\n".join(log))
print(f"\n{len(log) - len(failures)} steps ok, {len(failures)} failures")
for f in failures:
    print("\n" + f)
sys.exit(len(failures))
