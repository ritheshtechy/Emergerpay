"""Speed check: a year of expenses (1,500), then time each screen. Fails if one is slow.

    xvfb-run -a python tools/ui_perf_test.py

Limits are generous (a test machine is not a phone); they catch a screen that suddenly builds
thousands of widgets again (History once took 3-5 seconds).
"""
import os
import random
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.update(EMP_DATA_DIR=tempfile.mkdtemp(), EMP_ADS_URL="", EMP_SUPABASE_URL="", KIVY_NO_ARGS="1")
from kivy.config import Config
Config.set("graphics", "width", "400"); Config.set("graphics", "height", "820")
from datetime import timedelta
from kivy.clock import Clock
from emergerpay.ui.app import EMergerPayApp
from emergerpay.core import profile
random.seed(1)
app = EMergerPayApp(); app.show_daily_ad = lambda: False
T = {}
def seed():
    t = time.perf_counter()
    profile.create(app.db, "T U", "t@example.com", True); app.db.set_setting(profile.TUTORIAL_KEY, "1")
    cats = app.db.list_categories()
    now = app.svc.now()
    for i in range(1500):
        c = random.choice(cats)
        if i % 3:
            app.svc.record_receipt(str(random.randint(10, 3000)), f"Shop {i % 120}", f"shop{i % 120}@okaxis", f"6345{i:08d}",
                                   now - timedelta(hours=i * 5.8), c.id)
        else:
            app.svc.record_cash(str(random.randint(10, 500)), c.id, reason=f"cash {i}", when=now - timedelta(hours=i * 5.8))
    T["seed 1500"] = time.perf_counter() - t
def timed(name, fn):
    def go():
        t = time.perf_counter(); fn(); T[name] = time.perf_counter() - t
    return go
def h(): return app.sm.get_screen("home")
steps = [(seed, 0.5),
         (timed("home refresh", lambda: app.go("home", root=True)), 0.5),
         (timed("home refresh again", lambda: h().refresh()), 0.5),
         (timed("bar tap (redraw slide)", lambda: (h()._go_slide(1), h()._pick_bar(3))), 0.5),
         (timed("history open", lambda: app.go("history", root=True)), 0.6),
         (timed("history refresh again", lambda: app.sm.current_screen.refresh()), 0.5),
         (timed("insights open", lambda: app.go("insights", root=True)), 0.6),
         (timed("settings open", lambda: app.go("settings", root=True)), 0.5),
         (timed("receipt sheet open", lambda: __import__("emergerpay.ui.receipt_import", fromlist=["x"]).ReceiptSheet().open()), 0.5),
         (lambda: app.stop(), 0.1)]
def run(dt):
    fn, d = steps.pop(0); fn()
    if steps: Clock.schedule_once(run, d)
t0 = time.perf_counter()
Clock.schedule_once(lambda dt: T.__setitem__("start to first frame", time.perf_counter() - t0), 0)
Clock.schedule_once(run, 1.0); app.run()
LIMITS = {"home refresh": 0.5, "bar tap (redraw slide)": 0.3, "history open": 1.0, "history refresh again": 1.0,
          "insights open": 1.0, "settings open": 0.5, "receipt sheet open": 0.5}
slow = []
for k, v in T.items():
    limit = LIMITS.get(k)
    flag = "" if limit is None or v <= limit else f"  SLOW (limit {limit * 1000:.0f} ms)"
    if flag:
        slow.append(k)
    print(f"{k:28} {v * 1000:8.0f} ms{flag}")
print("all fast" if not slow else f"{len(slow)} slow")
sys.exit(1 if slow else 0)
