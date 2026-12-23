"""Clean app screenshots for the website, with realistic sample expenses.

    xvfb-run -a python tools/site_screenshots.py site/images
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import timedelta
from decimal import Decimal

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "site", "images")
os.environ["EMP_DATA_DIR"] = tempfile.mkdtemp()
os.environ["EMP_ADS_URL"] = ""
os.environ["EMP_SUPABASE_URL"] = ""      # no real Supabase in tests
os.environ["KIVY_NO_ARGS"] = "1"

from kivy.config import Config  # noqa: E402

Config.set("graphics", "width", "400")
Config.set("graphics", "height", "820")
from kivy.clock import Clock  # noqa: E402
from kivy.core.window import Window  # noqa: E402
from PIL import Image  # noqa: E402

from emergerpay.ui.app import EMergerPayApp  # noqa: E402

from emergerpay.ui import screens as _screens  # noqa: E402

_screens.BaseScreen.ads = False            # website pictures: no ad banner (the app keeps its ads)
app = EMergerPayApp()
app.show_daily_ad = lambda: False          # no ad popup over the screenshots

SAMPLE = [  # (days ago, amount, payee, UPI ID, category, app, note)
    (0, "250", "Raju Tea Stall", "teastall@okaxis", "Snacks", "Google Pay", ""),
    (0, "120", "Metro Auto", "metroauto@ybl", "Transport", "PhonePe", ""),
    (1, "1480", "Fresh Mart", "freshmart@paytm", "Grocery", "Paytm", "Weekly groceries"),
    (2, "649", "City Broadband", "citynet@okicici", "Bills & Utilities", "Google Pay", "Internet"),
    (3, "899", "Style Bazaar", "stylebazaar@ybl", "Shopping", "PhonePe", ""),
    (4, "320", "Apollo Pharmacy", "apollo@okhdfcbank", "Medicine", "Google Pay", ""),
    (5, "500", "Arun Kumar", "arun.k@oksbi", "P2P", "PhonePe", "Dinner split"),
    (6, "2100", "Indian Oil", "iocl@okaxis", "Fuel", "Paytm", ""),
    (8, "450", "PVR Cinemas", "pvr@icici", "Entertainment", "Google Pay", "Movie"),
]


def seed():
    from emergerpay.core import profile

    svc, db = app.svc, app.db
    profile.create(db, "Priya Kumar", "priya@example.com", accepted=True)
    db.set_setting(profile.TUTORIAL_KEY, "1")
    now = svc.now()
    for i, (days, amount, name, vpa, cat, upi_app, note) in enumerate(SAMPLE):
        c = db.find_category(cat)
        svc.record_receipt(amount, name, vpa, f"63451234{i:04d}", now - timedelta(days=days, hours=i),
                           c.id if c else None, note=note, app=upi_app)
    svc.record_cash("60", db.find_category("Food").id, reason="Tea and snacks")
    svc.record_cash("40", db.find_category("Transport").id, reason="Auto fare")
    from emergerpay.core.insights import month_key

    db.set_budget(db.find_category("Food").id, month_key(now), Decimal("3000"))


def clear_toasts():
    from emergerpay.ui import widgets

    for t in list(getattr(widgets, "_toasts", [])):
        Window.remove_widget(t)
    widgets._toasts.clear()


def shot(name):
    clear_toasts()
    path = Window.screenshot(name=os.path.join(OUT, f"_{name}.png"))
    Image.open(path).convert("RGB").save(os.path.join(OUT, f"{name}.webp"), "WEBP", quality=82, method=6)
    os.remove(path)


def dismiss_modals():
    from kivy.uix.modalview import ModalView

    for w in list(Window.children):
        if isinstance(w, ModalView):
            w.dismiss(animation=False)


def receipt_sheet():
    from emergerpay.core.receipt import parse_receipt
    from emergerpay.ui.receipt_import import ReceiptSheet

    data = parse_receipt("Google Pay\n₹180\nCompleted\n18 Dec 2026, 1:15 pm\nUPI transaction ID\n634598700011\n"
                         "To: ANNAPOORNA MESS\nannapoorna@okaxis")
    ReceiptSheet(data).open()


def cash_sheet():
    from emergerpay.ui.sheets import CashSheet

    s = CashSheet()
    s.amount = "60"
    s.reason.text = "Tea and snacks"
    s.selected = app.db.find_category("Food").id
    s.render()
    s.open()


def bars():
    h = app.sm.get_screen("home")
    h.period, h.bar = "day", 6
    h._rebuild(1)


def scroll(y):
    from kivy.uix.scrollview import ScrollView

    for w in app.sm.current_screen.walk():
        if isinstance(w, ScrollView):
            w.scroll_y = y
            return


STEPS = [
    (lambda: (seed(), app.go("home", root=True)), 1.0),
    (lambda: shot("home"), 0.3),
    (bars, 1.0),
    (lambda: shot("bars"), 0.3),
    (lambda: app.go("home", root=True), 0.6),
    (receipt_sheet, 0.8),
    (lambda: shot("receipt"), 0.3),
    (lambda: (dismiss_modals(), cash_sheet()), 0.8),
    (lambda: shot("cash"), 0.3),
    (lambda: (dismiss_modals(), app.go("insights", root=True)), 0.8),
    (lambda: shot("insights"), 0.3),
    (lambda: app.go("history", root=True), 0.8),
    (lambda: shot("history"), 0.3),
    (lambda: app.stop(), 0.1),
]


def run(dt):
    fn, delay = STEPS.pop(0)
    fn()
    if STEPS:
        Clock.schedule_once(run, delay)


Clock.schedule_once(run, 1.5)
app.run()
print("screenshots in", OUT)
