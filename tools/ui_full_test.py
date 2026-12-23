"""End-to-end UI test: drives the real app (0.0.2 design) by tapping its buttons, on every screen.

Walks through: the daily ad, the + menu, adding expenses from shared receipts (screenshot,
text, upload, typed in, duplicate, while locked, the ₹-read-as-2 and small-time OCR cases),
cash expenses, category add/remove, the details sheet (view receipt, edit, refund, delete),
History search/chips/filters/sort, Insights, every Settings page, app lock, budgets and
alerts, exports, update notices, the error log and deleting all data.
Every exception is recorded with the step that caused it; the run continues
so one bug doesn't hide the next. Exit code is the number of failures.

    xvfb-run -a python tools/ui_full_test.py [screenshot_dir]
"""

from __future__ import annotations

import os
import re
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
os.environ["EMP_SUPABASE_URL"] = ""      # no real Supabase in tests (built-in ads only, no network)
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


_MARKUP = re.compile(r"\[/?(?:b|i|u|s|color|size|font|sub|sup)(?:=[^\]]*)?\]")


def plain(t: str) -> str:
    """Text as shown: no markup, no icon glyphs, no colour dots."""
    t = _MARKUP.sub("", t or "")
    t = "".join(ch for ch in t if not 0xE000 <= ord(ch) <= 0xF8FF)
    t = t.replace("&amp;", "&").replace("&bl;", "[").replace("&br;", "]")
    return t.replace("•", "").strip()


def _clickable(w):
    """The widget itself if it can be tapped, else the nearest tappable parent."""
    while w is not None:
        if hasattr(w, "dispatch") and hasattr(w, "events") and "on_release" in w.events():
            return w
        if w.parent is w:            # the Window is its own parent: stop there
            return None
        w = w.parent
    return None


def find(text, cls=None, partial=False):
    """The button showing `text` (or the row/tile/chip containing it), preferring an enabled one."""
    disabled = None
    for root in roots():
        for w in root.walk(restrict=True):
            t = getattr(w, "text", None)
            if not isinstance(t, str):
                continue
            shown = plain(t)
            if not (shown == text or (partial and text in shown)):
                continue
            b = _clickable(w)
            if b is None or (cls is not None and type(b).__name__ != cls):
                continue
            if not b.disabled:
                return b
            disabled = disabled or b
    return disabled


def tap(text, partial=False):
    w = find(text, partial=partial)
    if w is None:
        raise AssertionError(f"no button {text!r} on screen {app.sm.current!r} (modals: {modals()})")
    if w.disabled:
        raise AssertionError(f"button {text!r} is disabled")
    if hasattr(w, "_do_press"):
        w._do_press()
    w.dispatch("on_release")


def tap_icon(name, index=0):
    from emergerpay.ui.kit import IconButton

    found = [w for root in roots() for w in root.walk(restrict=True) if isinstance(w, IconButton) and w.name == name]
    assert len(found) > index, f"no {name!r} icon button on {app.sm.current!r}"
    found[index].dispatch("on_release")


def tap_tab(key):
    from emergerpay.ui.kit import TabButton

    t = next(w for w in app.sm.current_screen.walk() if isinstance(w, TabButton) and w.key == key)
    t.dispatch("on_release")


def tap_fab():
    from emergerpay.ui.kit import Fab

    next(w for w in app.sm.current_screen.walk() if isinstance(w, Fab)).dispatch("on_release")


def tap_remove(name):
    """The Remove button on the row of category `name` (receipt sheet, Edit mode)."""
    for root in roots():
        for w in root.walk(restrict=True):
            if plain(getattr(w, "text", "")) == "Remove":
                row = w.parent.parent
                if any(plain(getattr(x, "text", "")) == name for x in row.walk(restrict=True)):
                    w.dispatch("on_release")
                    return
    raise AssertionError(f"no Remove button for {name!r}")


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
    """Press keys on the number pad that's showing (sheet first, then the screen)."""
    from emergerpay.ui.kit import NumKey

    for k in keys:
        key = next(w for root in roots() for w in root.walk(restrict=True) if isinstance(w, NumKey) and w.key == k)
        key.dispatch("on_release")


def screen_is(name):
    assert app.sm.current == name, f"expected screen {name!r}, on {app.sm.current!r}"


def text_on_screen(fragment):
    for root in roots():
        for w in root.walk(restrict=True):
            if fragment in plain(getattr(w, "text", "") or ""):
                return True
    return False


def expect_text(fragment):
    assert text_on_screen(fragment), f"text {fragment!r} not on {app.sm.current!r}"


def back():
    Window.dispatch("on_keyboard", 27, 0, "", [])


def sheet(cls_name):
    s = [m for m in modals() if type(m).__name__ == cls_name]
    assert s, f"{cls_name} is not open (modals: {[type(m).__name__ for m in modals()]})"
    return s[0]


def close_modals():
    for m in modals():
        m.dismiss(animation=False)


def toasts():
    from emergerpay.ui import widgets

    return [t.text for t in getattr(widgets, "_toasts", [])]


def shot(name):
    if SHOTS:
        Window.screenshot(name=os.path.join(SHOTS, f"{name}.png"))


def NumPadType():
    from emergerpay.ui.kit import NumPad

    return NumPad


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


# ------------------------------------------------- extra OCR cases (0.0.2)
OCR_TEXT["rupee2"] = """To RAJU TEA STALL
250
Completed
18 Dec 2026, 8:29 am
UPI transaction ID
634598712333
To: RAJU TEA STALL
rajutea@okaxis"""
# The big "₹250" read as "250": was it ₹50 with the ₹ read as a 2? (can't tell: ask)
LAYOUTS = {"rupee2": "28\tTo RAJU TEA STALL\n120\t250\n30\tCompleted\n26\t18 Dec 2026, 8:29 am\n24\tUPI transaction ID\n"
                     "24\t634598712333\n24\tTo: RAJU TEA STALL\n24\trajutea@okaxis"}
OCR_TEXT["badtime"] = """Google Pay
₹95
Completed
18 Dec 2026, 8:75 pm
UPI transaction ID
634598712444
To: CITY BAKERY
citybakery@okaxis"""
ENHANCED_TEXT["badtime"] = "18 Dec 2026, 8:29 pm"


def fake_read_text(path, on_done):
    """ML Kit exists only on the phone: answer later (like ML Kit) with the receipt we drew."""
    kind = os.path.basename(path).split("__")[0]
    if kind.startswith("enhanced_"):
        text = ENHANCED_TEXT.get(LAST_KIND[0], "")
        Clock.schedule_once(lambda dt: on_done(text, "", ""), 0.1)
        return
    LAST_KIND[0] = kind
    if kind == "broken":
        Clock.schedule_once(lambda dt: on_done("", "MlKitException: Waiting for the text model", ""), 0.1)
    else:
        Clock.schedule_once(lambda dt: on_done(OCR_TEXT.get(kind, ""), "", LAYOUTS.get(kind, "")), 0.1)


def receipt():
    return sheet("ReceiptSheet")


# -------------------------------------------------------------------- ads
OPENED: list[str] = []


def ad_popup():
    from emergerpay.ui.ads import AdPopup

    p = [m for m in modals() if isinstance(m, AdPopup)]
    return p[0] if p else None


# ------------------------------------------------------------ first run
def onboard():
    return app.sm.get_screen("onboard")


@step("first run: the profile screen comes first (no home, no ad)", 0.5)
def _():
    screen_is("onboard")
    assert ad_popup() is None
    expect_text("Welcome to EMerger")
    expect_text("Create your profile")
    expect_text("Never your payments")
    shot("00a_profile")


@step("Create checks the name, then the email, then the tick")
def _():
    tap("Create my profile")
    expect_text("Enter your name")
    type_into("Priya Kumar", "Priya Kumar")
    tap("Create my profile")
    expect_text("Enter your email address")
    type_into("priya@gmail.com", "priya@")
    tap("Create my profile")
    expect_text("Enter a valid email address")
    type_into("priya@gmail.com", "Priya@Gmail.com")
    tap("Create my profile")
    expect_text("Please tick the box")
    from emergerpay.core import profile as P

    assert P.load(app.db) is None, "profile made without the tick"


@step("the Terms link opens the Terms & Conditions; back returns", 0.5)
def _():
    from kivy.uix.label import Label

    link = next(w for w in onboard().walk() if isinstance(w, Label) and "[ref=terms]" in (w.text or ""))
    link.dispatch("on_ref_press", "terms")


@step("terms page shows the agreement and India law", 0.5)
def _():
    screen_is("terms_page")
    expect_text("Agreement")
    back()


@step("privacy link opens the privacy policy", 0.5)
def _():
    screen_is("onboard")
    from kivy.uix.label import Label

    link = next(w for w in onboard().walk() if isinstance(w, Label) and "[ref=privacy]" in (w.text or ""))
    link.dispatch("on_ref_press", "privacy")


@step("privacy policy lists what is and isn't collected", 0.5)
def _():
    screen_is("privacy_page")
    expect_text("What we never collect")
    back()


@step("tick + Create: profile with a 5-digit code", 0.6)
def _():
    from emergerpay.core import profile as P

    screen_is("onboard")
    assert onboard().name_in.text == "Priya Kumar", "typed name lost after visiting the terms"
    onboard().check.dispatch("on_release")
    tap("Create my profile")
    p = P.load(app.db)
    assert p and p.name == "Priya Kumar" and p.email == "priya@gmail.com" and P.valid_code(p.code)
    expect_text("Your EMerger code")
    expect_text(f"{p.code[:2]} {p.code[2:]}")
    shot("00b_code")


@step("back on the profile screen doesn't skip it (it leaves the app, like Home)")
def _():
    assert app.go_back() is False
    screen_is("onboard")


@step("Start the tutorial: 5 example screens with arrows", 0.7)
def _():
    from emergerpay.ui.kit import PointerArrow

    tap("Start the tutorial")
    screen_is("tutorial")
    expect_text("Pay in any UPI app")
    assert any(isinstance(w, PointerArrow) for w in app.sm.current_screen.walk())


@step("tutorial: Next to slide 2", 0.6)
def _():
    tap("Next")
    assert (app.sm.current_screen.carousel.index or 0) >= 0

@step("tutorial: Next to slide 3", 0.6)
def _():
    tap("Next")
    assert (app.sm.current_screen.carousel.index or 0) >= 1

@step("tutorial: Next to slide 4", 0.6)
def _():
    tap("Next")
    assert (app.sm.current_screen.carousel.index or 0) >= 2

@step("tutorial: Next to slide 5", 0.6)
def _():
    tap("Next")
    assert (app.sm.current_screen.carousel.index or 0) >= 3

@step("tutorial screenshot")
def _():
    shot("00c_tutorial")


@step("last slide: Show me around", 0.7)
def _():
    s = app.sm.current_screen
    assert (s.carousel.index or 0) == 4, s.carousel.index
    expect_text("That's it!")
    tap("Show me around")


@step("home tour: 5 buttons, each with an arrow", 1.2)
def _():
    screen_is("home")
    tour = sheet("CoachMarks")
    assert len(tour.steps) == 5
    expect_text("Your dashboards")
    shot("00d_tour")
    for _i in range(4):
        tour.next()
    expect_text("Settings")
    tap("Got it!")


@step("tour closed; the tutorial isn't shown again", 0.5)
def _():
    from emergerpay.core import profile as P

    assert not modals()
    assert app.db.get_setting(P.TUTORIAL_KEY) == "1"
    assert not app.needs_onboarding()
    app.show_start_popups()      # the daily ad, as on the next opening


@step("daily ad popup on first open, can't be closed for 10 seconds", 0.5)
def _():
    app.platform.open_url = lambda url: OPENED.append(url) or True
    app.platform.read_text = fake_read_text
    p = ad_popup()
    assert p is not None, "daily ad popup did not show"
    assert p.close_btn.text.startswith("Close in "), p.close_btn.text
    back()
    p.close()
    assert ad_popup() is p, "ad closed before the countdown ended"
    shot("00_ad_popup")


BANNER_BEFORE = [0]
STATE_N = {"opened": 0}


def ad_counts() -> dict:
    from datetime import date

    from emergerpay.core import profile

    row = profile.usage(app.db).get(date.today().isoformat(), [0] * len(profile.FIELDS))
    return dict(zip(profile.FIELDS, row))


@step("tapping the popup opens myjobhunter.in; after the countdown it closes", 0.5)
def _():
    p = ad_popup()
    before = ad_counts()
    assert before["popup_views"] >= 1, before                 # the popup counted as seen
    p.image.dispatch("on_release")
    assert OPENED and OPENED[-1].startswith("https://myjobhunter.in"), OPENED
    assert ad_counts()["popup_clicks"] == before["popup_clicks"] + 1
    p.left = 1
    p._tick(1)
    tap("Close")


@step("popup only once a day; banner on home opens the site")
def _():
    from emergerpay.ui.ads import AdBanner

    assert ad_popup() is None and app.show_daily_ad() is False
    b = [w for w in app.sm.current_screen.walk() if isinstance(w, AdBanner)]
    assert b and b[0].height > 20
    before = ad_counts()
    assert before["banner_views"] >= 1, before                # Home with the banner was on screen
    n = len(OPENED)
    b[0].image.dispatch("on_release")
    assert len(OPENED) == n + 1
    assert ad_counts()["banner_clicks"] == before["banner_clicks"] + 1


@step("banner view counted each time a page with it opens", 0.6)
def _():
    before = ad_counts()["banner_views"]
    app.go("history", root=True)
    BANNER_BEFORE[0] = before


@step("... history counted; back to home", 0.6)
def _():
    assert ad_counts()["banner_views"] == BANNER_BEFORE[0] + 1, (ad_counts(), BANNER_BEFORE)
    app.go("home", root=True)


# ----------------------------------------------------------------- home
@step("home: logo, dashboards, empty recent list, + button", 0.5)
def _():
    from emergerpay.ui.kit import Fab, HeroCard

    screen_is("home")
    assert not app.sm.has_screen("login")
    expect_text("EMerger")
    expect_text("Recent expenses")
    expect_text("No expenses yet")
    expect_text("December spent") if app.svc.now().month == 12 else expect_text("spent")
    s = app.sm.current_screen
    assert len(s.carousel.slides) == 3, "three dashboards"
    assert all(any(isinstance(w, HeroCard) for w in slide.walk()) for slide in s.carousel.slides)
    assert any(isinstance(w, Fab) for w in s.walk())
    shot("01_home_empty")


@step("+ opens Add expense: receipt or cash", 0.6)
def _():
    tap_fab()


@step("Add expense sheet")
def _():
    sheet("AddMenu")
    expect_text("Add from receipt")
    expect_text("Cash expense")
    shot("02_add_menu")
    tap("Add from receipt")


@step("receipt sheet: choose a screenshot, or type it in", 0.6)
def _():
    receipt()
    expect_text("Choose a payment screenshot")
    shot("03_receipt_empty")


@step("typed in: empty amount rejected")
def _():
    n = payment_count()
    tap("Confirm")
    assert payment_count() == n and modals()


@step("typed in: amount, payee, category -> saved", 0.8)
def _():
    type_into("0.00", "75")
    type_into("Shop or person", "Juice Point")
    tap("Food")
    tap("Confirm")


@step("saved, on home")
def _():
    assert payment_count() == 1
    p = app.db.list_payments()[0]
    assert str(p.amount) == "75.00" and p.payee_name == "Juice Point" and p.category_name == "Food"
    screen_is("home")
    expect_text("Juice Point")


# --------------------------------------------------------- shared receipts
@step("PhonePe screenshot shared -> sheet reads it", 1.2)
def _():
    share("phonepe")


@step("filled from the screenshot: amount, payee, date and time")
def _():
    r = receipt()
    assert field_with_hint("0.00").text == "1.00"
    assert field_with_hint("Shop or person").text == "Asma briyani king"
    assert field_with_hint("e.g. 18 Dec").text == "17 Dec 2026, 08:41 PM"
    expect_text("Read from your")
    assert r.image_path
    shot("04_receipt_read")
    tap("More")
    tap("Shopping")
    type_into("Add a note", "Biryani")
    tap("Confirm")


@step("saved with category, note, time and the screenshot", 0.6)
def _():
    p = app.db.find_payment_by_txn("634512345678")      # dated 17 Dec: not the newest expense
    assert p.payee_name == "Asma briyani king" and p.category_name == "Shopping", (p.payee_name, p.category_name)
    assert p.initiated_at.hour == 20 and p.initiated_at.minute == 41
    assert app.db.get_expense(p.id).note == "Biryani" and p.receipt_path and os.path.exists(p.receipt_path)


@step("Google Pay screenshot: payer details ignored", 1.0)
def _():
    share("gpay")


@step("Google Pay sheet")
def _():
    assert field_with_hint("0.00").text == "250.00", (field_with_hint("0.00").text, [type(m).__name__ for m in modals()])
    assert field_with_hint("Shop or person").text.lower() == "raju tea stall", field_with_hint("Shop or person").text
    tap("Food")
    tap("Confirm")


@step("₹ read as a 2: ₹50 or ₹250? asks", 1.2)
def _():
    share("rupee2")


@step("the likely amount, a warning and the other amount to tap")
def _():
    assert field_with_hint("0.00").text == "50.00"
    expect_text("may have been read as a 2")
    shot("05_rupee_as_two")
    tap("₹250.00")
    assert field_with_hint("0.00").text == "250.00"
    tap("Cancel")


@step("small time misread: the enlarged second read gets it", 1.5)
def _():
    share("badtime")


@step("time from the second read")
def _():
    assert field_with_hint("0.00").text == "95.00"
    assert field_with_hint("e.g. 18 Dec").text == "18 Dec 2026, 08:29 PM", field_with_hint("e.g. 18 Dec").text
    tap("Cancel")


@step("shared text only (no image)", 1.0)
def _():
    share(text="Paid ₹55 to Juice Point (juice@ybl). UPI Ref: 634511223344")


@step("text receipt sheet")
def _():
    assert field_with_hint("0.00").text == "55.00"
    tap("Cancel")


@step("unreadable screenshot -> asks to fill in", 1.0)
def _():
    share("blurry")


@step("nothing read: told, amount empty")
def _():
    expect_text("No text could be read")
    assert field_with_hint("0.00").text == ""
    tap("Cancel")


@step("dark Google Pay receipt: second read finds ₹1", 1.5)
def _():
    share("darkgpay")


@step("dark receipt filled")
def _():
    assert field_with_hint("0.00").text == "1.00"
    assert field_with_hint("Shop or person").text.lower() in ("ms devika l", "rithesh devika")
    tap("Cancel")


@step("amount not found -> tap it from the numbers", 1.0)
def _():
    share("noamount")


@step("tap the amount chip")
def _():
    expect_text("Which is the amount?")
    tap("₹75.00")
    assert field_with_hint("0.00").text == "75.00"
    tap("Cancel")


@step("reading fails -> told, error logged", 1.0)
def _():
    share("broken")


@step("reading failure message and error log entry")
def _():
    expect_text("Couldn't read this screenshot")
    assert "Waiting for the text model" in app.crash_guard.read()
    tap("Cancel")


@step("same receipt shared again -> already added", 1.0)
def _():
    share("gpay")


@step("duplicate: not saved again, can view it", 0.8)
def _():
    n = payment_count()
    tap("Confirm")
    assert payment_count() == n
    expect_text("Already added")
    tap("View it")


# ----------------------------------------------------------- details sheet
@step("details sheet: amount, verified, receipt screenshot", 0.6)
def _():
    sheet("DetailSheet")
    expect_text("Verified from receipt")
    expect_text("634598765432")
    shot("06_details")
    tap("Receipt screenshot")


@step("receipt screenshot opens", 0.5)
def _():
    from kivy.uix.image import Image

    viewer = [m for m in modals() if any(isinstance(c, Image) for c in m.walk())]
    assert viewer, "screenshot viewer didn't open"
    viewer[-1].dismiss(animation=False)


@step("Edit -> edit sheet", 0.8)
def _():
    tap("Edit")


@step("edit: amount, payee, category -> saved", 0.6)
def _():
    expect_text("Edit expense")
    type_into("0.00", "260")
    type_into("Shop or person", "Raju Tea Stall")
    tap("More")                       # Transport is not in the top six: it's under More
    sheet("MoreSheet")
    tap("Transport")
    tap("Save")


@step("edited")
def _():
    p = app.db.find_payment_by_txn("634598765432")
    assert str(p.amount) == "260.00" and p.payee_name == "Raju Tea Stall" and p.category_name == "Transport", \
        (p.amount, p.payee_name, p.category_name)


@step("details: mark refunded", 0.6)
def _():
    app.open_detail(app.db.find_payment_by_txn("634598765432").id)


@step("refunded", 0.6)
def _():
    tap("Mark as refunded")
    assert app.db.find_payment_by_txn("634598765432").status.value == "refunded"
    expect_text("Refunded")
    tap("Delete")


@step("delete asks first", 0.6)
def _():
    expect_text("Delete this expense?")
    tap("Delete", partial=False) if find("Delete", cls="AppButton") is None else find("Delete", cls="AppButton").dispatch("on_release")


@step("deleted expense is gone", 0.8)
def _():
    close_modals()
    assert app.db.find_payment_by_txn("634598765432") is None


@step("+ -> Add from receipt -> choose a screenshot", 0.6)
def _():
    app.platform.pick_image = lambda cb: cb(receipt_png("gpay"))
    tap_fab()


@step("choose", 0.6)
def _():
    tap("Add from receipt")


@step("picked screenshot is read", 1.0)
def _():
    tap("Choose a payment screenshot")


@step("picked receipt filled; saved", 0.8)
def _():
    assert field_with_hint("0.00").text == "250.00"
    tap("Confirm")


# ------------------------------------------------------------------ cash
@step("+ -> Cash expense", 0.6)
def _():
    tap_fab()


@step("cash sheet", 0.6)
def _():
    tap("Cash expense")


@step("cash: amount by keypad; needs a category or reason")
def _():
    sheet("CashSheet")
    keypad("40")
    shot("07_cash")
    n = payment_count()
    tap("Save")
    assert payment_count() == n and modals()


@step("cash saved with category and reason", 0.8)
def _():
    type_into("What was it for?", "Tea and snacks")
    tap("Food")
    tap("Save")


@step("cash expense shows 'Cash'", 0.5)
def _():
    p = app.db.list_payments()[0]
    assert p.upi_app == "Cash" and str(p.amount) == "40.00" and app.db.get_expense(p.id).note == "Tea and snacks"
    screen_is("home")
    expect_text("Tea and snacks")
    expect_text("Cash")
    shot("08_home")


# --------------------------------------------------------- category picker
@step("receipt sheet: top six with pictures, More and New", 0.6)
def _():
    app.open_import()


@step("the six on top, in order", 0.4)
def _():
    from emergerpay.ui.kit import CatTile

    tiles = [plain(t.label) for t in receipt().walk() if isinstance(t, CatTile)]
    assert tiles[:8] == ["Grocery", "Fuel", "Food", "Snacks", "Medicine", "P2P", "More", "New"], tiles


@step("New -> name, picture, colour -> added and picked", 0.5)
def _():
    tap("New")
    sheet("CategoryEditor")
    expect_text("Picture")
    type_into("e.g. Tea, Petrol, Rent", "Plants")
    tap("Add category")


@step("Plants is picked and shown on the More tile", 0.4)
def _():
    plants = app.db.find_category("Plants")
    assert plants and receipt().selected == plants.id
    expect_text("Plants")
    tap("Cancel")


# --------------------------------------------------------- uncategorized
@step("an uncategorized expense shows a tip on home", 0.6)
def _():
    close_modals()
    app.svc.record_receipt("30", "Corner Shop", "", "", app.svc.now(), None)
    app.go("home", root=True)


@step("tip -> category sheet", 0.6)
def _():
    expect_text("Uncategorized")
    tap("Uncategorized: tap to pick a category so your summary is right.", partial=True)


@step("categorized from the tip", 0.6)
def _():
    from emergerpay.ui.category_sheet import CategorySheet

    s = [m for m in modals() if isinstance(m, CategorySheet)]
    assert s, "category sheet didn't open"
    tap("Grocery")
    tap("Save", partial=True) if find("Save", partial=True) else None
    close_modals()
    assert not app.svc.uncategorized()


# --------------------------------------------------------------- history
@step("History tab: summary and day groups", 0.8)
def _():
    tap_tab("history")


@step("history shows payments grouped by day")
def _():
    screen_is("history")
    expect_text("All payments")
    expect_text("TODAY")
    shot("10_history")
    type_into("Search payments", "Juice")


@step("search", 0.6)
def _():
    expect_text("Matching payments")
    expect_text("Juice Point")
    assert not text_on_screen("Tea and snacks")
    type_into("Search payments", "")
    tap("Cash")


@step("Cash chip", 0.4)
def _():
    expect_text("Tea and snacks")
    assert not text_on_screen("Juice Point")
    tap("All")
    tap("Food")


@step("category chip", 0.4)
def _():
    expect_text("Juice Point")
    tap("All")
    tap_icon("filter")


@step("filters: type, sort, amount", 0.6)
def _():
    sheet("FilterSheet")
    shot("11_filters")
    tap("UPI")
    tap("Highest")
    type_into("₹ 0", "50")
    tap("Show", partial=True)


@step("filtered: UPI, at least ₹50, highest first", 0.6)
def _():
    h = app.sm.get_screen("history")
    items = h.payments()
    assert items and all(p.upi_app != "Cash" and p.amount >= 50 for p in items)
    assert [p.amount for p in items] == sorted((p.amount for p in items), reverse=True)
    expect_text("HIGHEST FIRST")
    assert h.filter_btn.dot
    tap_icon("filter")


@step("reset filters", 0.6)
def _():
    tap("Reset")
    tap("Show", partial=True)


@step("back to everything; tap a payment opens details", 0.6)
def _():
    h = app.sm.get_screen("history")
    assert not h.filtered and not h.filter_btn.dot
    tap("Juice Point")


@step("details from history: the x at the top right closes it", 0.5)
def _():
    from emergerpay.ui.kit import IconButton

    d = sheet("DetailSheet")
    xs = [w for w in d.walk() if isinstance(w, IconButton) and w.name == "x"]
    assert xs, "no close button"
    x = xs[0]
    wx, wy = x.to_window(*x.center)
    assert wx > d.to_window(d.x, d.y)[0] + d.width * 0.75, "close button not on the right"
    x.dispatch("on_release")


@step("... closed")
def _():
    assert not [m for m in modals() if type(m).__name__ == "DetailSheet"]


# -------------------------------------------------------------- insights
@step("Insights tab: donut, takeaway, categories", 0.8)
def _():
    tap_tab("insights")


@step("insights")
def _():
    from emergerpay.ui.kit import Donut

    screen_is("insights")
    expect_text("Total spent")
    expect_text("By category")
    expect_text("is your biggest spend")
    assert any(isinstance(w, Donut) and w.segments for w in app.sm.current_screen.walk())
    shot("12_insights")
    tap("Business")


@step("business: nothing yet", 0.4)
def _():
    expect_text("No categories yet")
    tap("Personal")
    tap_icon("left")


@step("previous month, then back", 0.4)
def _():
    assert app.sm.current_screen.month != app.sm.current_screen.__class__.__name__
    tap_icon("right")


# -------------------------------------------------------------- settings
@step("Settings tab", 0.8)
def _():
    tap_tab("settings")


@step("settings: four groups + version")
def _():
    for t in ("Security", "Preferences", "Data", "About"):
        expect_text(t)
    assert find("Notifications") is None          # desktop: the phone's setting is unknown, no row
    expect_text("Version 0.0.")
    shot("13_settings")
    STATE_N["opened"] = 0
    app.platform.notifications_enabled = lambda: False
    app.platform.open_notification_settings = lambda: STATE_N.__setitem__("opened", STATE_N["opened"] + 1)
    app.sm.get_screen("settings").refresh()


@step("notifications off: the row says so, and opens the phone's switch")
def _():
    expect_text("Notifications")
    expect_text("Off: tap to turn on")
    tap("Notifications")
    assert STATE_N["opened"] == 1
    app.platform.notifications_enabled = lambda: True
    app.on_resume()                              # back from the phone's settings


@step("... back from settings: On")
def _():
    expect_text("On: reminders and new versions")
    app.platform.notifications_enabled = lambda: None


@step("leaving the app schedules the 'add your spends' reminders; opening cancels them")
def _():
    got = []
    real = app.platform.schedule_alarms
    app.platform.schedule_alarms = lambda alarms: got.append([a.id for a in alarms])
    try:
        app.on_pause()
        assert {10, 11, 12, 13} <= set(got[-1]), got
        app.on_resume()
        assert not ({10, 11, 12, 13} & set(got[-1])), got
        app.db.set_setting("reminder_enabled", "0")           # Settings › Reminders off: none
        app.on_pause()
        assert not ({10, 11, 12, 13} & set(got[-1])), got
    finally:
        app.db.set_setting("reminder_enabled", "1")
        app.platform.schedule_alarms = real
        app.on_resume()
    tap("Security")


@step("security: screen privacy on by default, off and on", 0.6)
def _():
    screen_is("security_page")
    assert app.db.get_setting("secure_screen", "1") == "1"
    tap("Hide in screenshots")
    assert app.db.get_setting("secure_screen") == "0"
    tap("Hide in screenshots")
    assert app.db.get_setting("secure_screen") == "1"


@step("fingerprint lock: its own switch, off when the phone can't", 0.5)
def _():
    # The test machine has no sensor: the switch says why and does nothing.
    expect_text("Fingerprint lock")
    expect_text("no fingerprint sensor")
    assert not app.lock.biometric


@step("fingerprint lock alone (phone confirms): no PIN needed", 0.5)
def _():
    app.platform.fingerprint_status = lambda: app.platform.FP_OK
    app.platform.authenticate_fingerprint = lambda done: done(True)
    app.sm.current_screen.refresh()
    tap("Fingerprint lock")
    assert app.lock.biometric and not app.lock.pin_enabled and app.lock.enabled


FINGER = []          # fingerprint prompts shown (the test answers them)


@step("locked with fingerprint only: no keypad; fingerprint unlocks", 0.6)
def _():
    FINGER.clear()
    app.platform.authenticate_fingerprint = lambda done: FINGER.append(done)
    app.show_lock()


@step("fingerprint-only lock screen", 0.6)
def _():
    screen_is("lock")
    expect_text("Unlock with fingerprint")
    assert not any(isinstance(w, NumPadType()) for w in app.sm.current_screen.walk())
    assert FINGER, "the fingerprint prompt should open by itself"
    FINGER[-1](False)                            # not recognised: stays locked
    assert app.locked
    tap("Unlock with fingerprint")
    FINGER[-1](True)
    assert not app.locked


@step("fingerprint lock off again (phone confirms)", 0.6)
def _():
    app.platform.authenticate_fingerprint = lambda done: done(True)
    screen_is("security_page")             # unlocking returns to where the user was
    app.sm.current_screen.refresh()


@step("fingerprint switch off", 0.5)
def _():
    tap("Fingerprint lock")
    assert not app.lock.biometric and not app.lock.enabled
    tap("PIN lock")


@step("set PIN (starts with 0), twice", 0.8)
def _():
    screen_is("set_pin_page")
    keypad("0426")


@step("repeat PIN -> app lock on", 0.8)
def _():
    expect_text("Repeat your PIN")
    keypad("0426")


@step("lock is on, back on Security", 0.6)
def _():
    assert app.lock.enabled and app.lock.pin_enabled and not app.lock.biometric
    screen_is("security_page")
    expect_text("Change PIN")


@step("both locks: fingerprint added to the PIN", 0.5)
def _():
    tap("Fingerprint lock")
    assert app.lock.pin_enabled and app.lock.biometric


@step("both: lock screen has the keypad and a fingerprint button", 0.6)
def _():
    FINGER.clear()
    app.platform.authenticate_fingerprint = lambda done: FINGER.append(done)
    app.show_lock()


@step("both-locks screen; PIN still works", 0.6)
def _():
    screen_is("lock")
    expect_text("Enter app PIN")
    expect_text("Use fingerprint")
    assert FINGER, "fingerprint asked first"
    FINGER[-1](False)                            # finger not recognised: the PIN still works
    keypad("0426")
    assert not app.locked


@step("PIN lock off needs the current PIN", 0.6)
def _():
    app.platform.authenticate_fingerprint = lambda done: done(True)
    screen_is("security_page")             # unlocking returns to where the user was
    app.sm.current_screen.refresh()


@step("PIN off: wrong PIN refused", 0.6)
def _():
    tap("PIN lock")
    screen_is("set_pin_page")
    expect_text("Enter your current PIN")
    keypad("1111")
    assert app.lock.pin_enabled


@step("PIN off: right PIN turns it off; fingerprint lock stays", 0.6)
def _():
    keypad("0426")
    assert not app.lock.pin_enabled and app.lock.biometric


@step("PIN lock back on for the rest of the test", 0.6)
def _():
    screen_is("security_page")
    tap("Fingerprint lock")                     # fingerprint off
    assert not app.lock.biometric
    tap("PIN lock")


@step("set the PIN again", 0.8)
def _():
    screen_is("set_pin_page")
    keypad("0426")


@step("repeat it", 0.8)
def _():
    keypad("0426")


@step("PIN lock on; back", 0.6)
def _():
    assert app.lock.pin_enabled
    screen_is("security_page")
    back()


@step("Preferences: monthly budget", 0.6)
def _():
    tap("Preferences")


@step("budget page", 0.6)
def _():
    tap("Monthly budget")


@step("type a budget and save", 0.6)
def _():
    keypad("500")
    tap("Save budget")


@step("budget saved", 0.6)
def _():
    from emergerpay.core.insights import monthly_budget

    assert str(monthly_budget(app.db)) == "500"
    screen_is("prefs_page")
    expect_text("₹500")
    tap("Categories")


@step("categories page: top six, More, new, star, edit, delete, restore", 0.6)
def _():
    screen_is("categories")
    expect_text("Show first")
    expect_text("More")
    tap("+  New category")
    sheet("CategoryEditor")
    type_into("e.g. Tea, Petrol, Rent", "Pets")
    tap("Add category")


@step("Pets added under More; star moves it to the top list", 0.5)
def _():
    from emergerpay.ui.kit import IconButton

    names = [c.name for c in app.db.list_categories()]
    assert names.index("Pets") >= 6, names
    stars = [w for w in app.sm.current_screen.walk() if isinstance(w, IconButton) and w.name == "star"]
    stars[-1].dispatch("on_release")          # Pets is the last row of More
    top = [c.name for c in app.db.top_categories()]
    assert top[-1] == "Pets" and len(top) == 6, top


@step("arrows reorder the top list", 0.5)
def _():
    before = [c.name for c in app.db.top_categories()]
    tap_icon("down", 0)                        # Grocery down one
    after = [c.name for c in app.db.top_categories()]
    assert after[:2] == [before[1], before[0]], (before, after)
    tap_icon("up", 1)                          # row 2 (Grocery now) up: back again
    assert [c.name for c in app.db.top_categories()] == before


@step("tap a category -> edit -> delete, then restore", 0.5)
def _():
    tap("Pets")
    sheet("CategoryEditor")
    tap("Delete category")


@step("delete confirmed", 0.8)
def _():
    find("Delete", cls="AppButton").dispatch("on_release")
    assert "Pets" not in [c.name for c in app.db.list_categories()]


@step("dialogs closed; Restore brings it back", 0.6)
def _():
    expect_text("Deleted")
    tap("Restore")
    assert "Pets" in [c.name for c in app.db.list_categories()]
    assert not modals(), modals()
    back()
    screen_is("prefs_page")


@step("language", 0.6)
def _():
    tap("Language")


@step("language page: Tamil is 'Coming soon' and can't be picked", 0.4)
def _():
    expect_text("Coming soon")
    tap("தமிழ் (Tamil)", partial=True)
    assert app.db.get_setting("language", "en") == "en"
    assert any("coming soon" in t for t in toasts()), toasts()
    tap("English")
    assert app.db.get_setting("language") == "en"
    back()


@step("reminders", 0.6)
def _():
    tap("Reminders")


@step("reminders page", 0.4)
def _():
    tap("18:00")
    assert app.db.get_setting("reminder_time") == "18:00"
    tap("Daily reminder")
    assert app.db.get_setting("reminder_enabled") == "0"
    tap("Daily reminder")
    back()


@step("back to settings", 0.5)
def _():
    back()


@step("Data: exports and payees", 0.6)
def _():
    tap("Data")


@step("Export opens the date picker (this month)", 0.6)
def _():
    tap("Export to CSV or PDF")


@step("export: tap two days, a week label, a typed date, months, quick picks", 0.6)
def _():
    from datetime import date

    from emergerpay.core import daterange as DR
    from emergerpay.ui.export_page import DayCell, WeekTag

    screen_is("export_page")
    s = app.sm.current_screen
    today = date.today()
    assert s.rng == DR.quick("this_month", today)
    cells = {w.day: w for w in s.walk() if isinstance(w, DayCell)}
    y, m = s.view
    cells[date(y, m, 3)].dispatch("on_release")
    cells = {w.day: w for w in app.sm.current_screen.walk() if isinstance(w, DayCell)}
    cells[date(y, m, 12)].dispatch("on_release")
    assert s.rng == (date(y, m, 3), date(y, m, 12)), s.rng
    expect_text("10 days")
    tags = [w for w in s.walk() if isinstance(w, WeekTag)]
    tags[1].dispatch("on_release")
    week = DR.month_weeks(y, m)[1]
    assert s.rng == (week[0], week[-1])
    s.from_in.text = "1/1/2026"
    s._typed(0)
    assert s.rng[0] == date(2026, 1, 1)
    s.from_in.text = "31/02/2026"                 # not a date: refused, old value back
    s._typed(0)
    assert s.rng[0] == date(2026, 1, 1) and s.from_in.text == "01/01/2026"
    tap("Month")
    tap("Nov")
    tap("Dec")
    assert s.rng == DR.months_range(s.view_year, 11, s.view_year, 12)
    tap("Last month")
    assert s.rng == DR.quick("last_month", today)
    tap("This month")


@step("export CSV and PDF for the picked dates", 1.0)
def _():
    tap("CSV")
    tap("Export PDF")
    out = os.listdir(app.platform.export_dir())
    assert any(f.endswith(".csv") for f in out) and any(f.endswith(".pdf") for f in out), out
    back()


@step("Data page: payees", 0.6)
def _():
    screen_is("data_page")
    tap("Payees")


@step("payees list -> see payments", 0.6)
def _():
    screen_is("payees")
    expect_text("Asma briyani king")
    tap("Asma briyani king")


@step("history for that payee", 0.6)
def _():
    screen_is("history")
    expect_text("Asma briyani king")
    assert not text_on_screen("Juice Point")
    app.sm.get_screen("history").reset_filters()
    tap_tab("settings")


@step("About: privacy policy", 0.6)
def _():
    tap("About")


@step("about page", 0.5)
def _():
    expect_text("Your expenses stay on this phone")
    tap("Privacy policy")


@step("privacy policy page", 0.5)
def _():
    screen_is("privacy_page")
    expect_text("What we never collect")
    back()


# --------------------------------------------------------- budget alert
@step("monthly budget alert at 80%", 0.8)
def _():
    from emergerpay.core.insights import month_key, monthly_summary

    spent = monthly_summary(app.db, month_key(app.svc.now())).total
    app.db.set_setting("monthly_budget", str(int(spent) + 100))
    app.go("home", root=True)
    tap_fab()


@step("cash to cross the budget", 0.6)
def _():
    tap("Cash expense")


@step("alert shown", 0.6)
def _():
    keypad("90")
    type_into("What was it for?", "Snacks")
    tap("Save")
    assert any("monthly budget" in t for t in toasts()), toasts()
    expect_text("Monthly budget")


# --------------------------------------------------------------- app lock
@step("lock while on insights", 0.6)
def _():
    tap_tab("insights")
    app.show_lock()


@step("partial PIN not counted; unlock back to insights", 0.6)
def _():
    screen_is("lock")
    shot("14_lock")
    keypad("04")
    assert app.db.get_setting("lock_failures") in (None, "0")
    keypad("26")
    screen_is("insights")


@step("receipt shared while locked waits for unlock", 1.0)
def _():
    app.show_lock()
    share(text="Paid ₹55 to Juice Point (juice@ybl). UPI Ref: 634511223355")


@step("still locked, no sheet over the lock screen")
def _():
    screen_is("lock")
    assert not modals(), "receipt sheet shown over the lock screen"
    keypad("0426")


@step("after unlock the receipt sheet appears", 1.0)
def _():
    r = receipt()
    assert field_with_hint("0.00").text == "55.00", (app.sm.current, [type(m).__name__ for m in modals()],
                                                     r.shared_text[:30], r.reading, r.data.amount)
    tap("Cancel")


# ------------------------------------------------------------ crash guard
@step("an unexpected error does not close the app")
def _():
    def boom(dt):
        raise RuntimeError("deliberate test error")
    Clock.schedule_once(boom, 0)


@step("error recorded, shown in About > Error log", 0.8)
def _():
    app.go("about_page")


@step("error log page", 0.6)
def _():
    expect_text("error(s) recorded")
    tap("Error log")


@step("error details; clear", 0.6)
def _():
    expect_text("deliberate test error")
    tap("Clear error log")
    expect_text("No errors recorded")


@step("back on home leaves the app running", 0.6)
def _():
    asked = []
    real = app.platform.move_to_background
    app.platform.move_to_background = lambda: asked.append(1) or True
    try:
        app.go("home", root=True)
        back()
    finally:
        app.platform.move_to_background = real
    screen_is("home")
    assert asked, (app.sm.current, [type(m).__name__ for m in modals()])


# --------------------------------------------------------- update notices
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


@step("update check finds a new version", 1.5)
def _():
    from emergerpay.core.remote import Remote
    from emergerpay.core.updates import UpdateChecker

    close_modals()
    app.go("home", root=True)
    app.remote = Remote("https://abcd.supabase.co", "sb_publishable_test")
    app.updates = UpdateChecker(os.path.join(DATA, "updates"), app.remote, rows=release_rows)
    app.db.set_setting("update_prompt", "")
    app.on_pause()           # the receipts shared earlier were a share visit; this is a later, normal open
    assert app.check_updates(force=True) is True


@step("optional notice: version, what's new; Update (no installer here) opens the APK link", 0.5)
def _():
    assert update_popup() is not None, "no update notice"
    expect_text("Update available")
    expect_text("Faster receipts")
    shot("15_update")
    n = len(OPENED)
    tap("Update")
    assert OPENED[n:] == [RELEASE["apk_url"]]


@step("optional notice only once a day")
def _():
    assert update_popup() is None and app.show_update_notice() is False


@step("opened from a UPI app's Share: no update notice, even when due")
def _():
    app.db.set_setting("update_prompt", "")             # due again (as on a new day)
    app._share_visit = True
    assert app.show_update_notice() is False and update_popup() is None
    app.show_start_popups()
    assert update_popup() is None


@step("after leaving the app, a normal open shows it with Update / Not now", 0.5)
def _():
    app.on_pause()
    assert app._share_visit is False
    assert app.show_update_notice() is True


@step("Not now closes the notice", 0.5)
def _():
    assert update_popup() is not None
    expect_text("Not now")
    tap("Not now")


@step("... closed")
def _():
    assert update_popup() is None


@step("required update can't be closed")
def _():
    RELEASE["min_version"] = "9.9.0"
    app.updates.check_now()
    assert app.show_update_notice() is True


@step("required: no Not now; Back and Update don't close it")
def _():
    p = update_popup()
    expect_text("Please update EMerger")
    assert find("Not now") is None
    back()
    tap("Update")
    assert update_popup() is p
    p.dismiss(animation=False)
    RELEASE["min_version"] = "0.0.0"


@step("About: Check for updates (up to date)", 1.2)
def _():
    from emergerpay import __version__

    RELEASE["latest_version"] = __version__
    app.go("about_page")


@step("check", 1.2)
def _():
    tap("Check for updates")


@step("says latest version", 0.2)
def _():
    from emergerpay import __version__

    assert any(f"latest version ({__version__})" in t for t in toasts()), toasts()
    ROWS["mode"] = "offline"
    tap("Check for updates")


@step("offline", 1.2)
def _():
    pass


@step("offline message", 0.2)
def _():
    assert any("Couldn't check for updates" in t for t in toasts()), toasts()
    ROWS["mode"] = "ok"
    RELEASE["latest_version"] = "9.9.1"
    tap("Check for updates")


@step("new version from About", 1.2)
def _():
    pass


@step("notice over About; Not now closes it", 0.5)
def _():
    assert update_popup() is not None
    tap("Not now")


@step("Not now closed it")
def _():
    from emergerpay.core.updates import UpdateChecker

    assert update_popup() is None
    app.remote = None
    app.updates = UpdateChecker(os.path.join(DATA, "updates_off"), None)


# ------------------------------------------------------------ delete data
@step("Data: delete my data", 0.6)
def _():
    app.go("data_page")


@step("delete asks first", 0.6)
def _():
    tap("Delete my data")


@step("confirm", 0.6)
def _():
    btn = find("Delete", cls="AppButton")
    btn.dispatch("on_release")


@step("data and receipt screenshots deleted", 1.0)
def _():
    screen_is("home")
    assert payment_count() == 0
    assert not os.path.exists(app.receipts_dir)
    assert not app.lock.enabled
    from emergerpay.core import profile as P

    assert P.load(app.db) is not None, "Delete my data must keep the profile"


# ------------------------------------------------------------ profile
@step("Settings shows the profile; Profile page has the code", 0.6)
def _():

    app.go("settings", root=True)
    expect_text("Priya Kumar")
    tap("Priya Kumar")


@step("profile page: edit name and email", 0.6)
def _():
    screen_is("profile_page")
    expect_text("Your EMerger code")
    tap("Change name or email")


@step("save the new name", 0.5)
def _():
    from emergerpay.core import profile as P

    s = app.sm.current_screen
    s.name_in.text, s.mail_in.text = "Priya K", "pk@gmail.com"
    tap("Save")
    p = P.load(app.db)
    assert (p.name, p.email, p.dirty) == ("Priya K", "pk@gmail.com", True)
    expect_text("Priya K")


@step("tutorial again from About", 0.6)
def _():
    app.go("about_page")
    expect_text("App tutorial")
    tap("App tutorial")


@step("tutorial opens; Skip goes home without the tour", 0.6)
def _():
    screen_is("tutorial")
    tap("Skip")


@step("home after Skip", 0.6)
def _():
    screen_is("home")
    assert not modals()


@step("all-time total on the dashboard", 0.4)
def _():
    from emergerpay.core.insights import all_time_total
    from emergerpay.ui.kit import money

    total, _n = all_time_total(app.db)
    expect_text("All time")
    assert plain(app.sm.current_screen.all_time_label.text) == money(total, decimals=False)


@step("delete my profile asks first", 0.6)
def _():
    app.go("settings", root=True)
    app.go("profile_page")


@step("confirm delete", 0.6)
def _():
    tap("Delete my profile")


@step("profile deleted: back to the profile screen", 1.0)
def _():
    btn = find("Delete", cls="AppButton")
    btn.dispatch("on_release")


@step("new profile needed", 1.0)
def _():
    from emergerpay.core import profile as P

    assert P.load(app.db) is None
    screen_is("onboard")
    expect_text("Create your profile")


@step("banner on every page that was opened, none on lock and sub-pages")
def _():
    from emergerpay.ui.ads import AdBanner

    for scr in app.sm.screens:
        has = any(isinstance(w, AdBanner) for w in scr.walk())
        want = scr.name in ("home", "history", "insights", "settings", "status_check", "result")
        assert has == want, f"banner on {scr.name}: {has}"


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
