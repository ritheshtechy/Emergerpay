"""Swipe and arrow checks for the home dashboards, with simulated fingers.

    xvfb-run -a python tools/ui_swipe_test.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.update(EMP_DATA_DIR=tempfile.mkdtemp(), EMP_ADS_URL="", EMP_SUPABASE_URL="", KIVY_NO_ARGS="1")
from kivy.config import Config
Config.set("graphics", "width", "400"); Config.set("graphics", "height", "820")
from kivy.clock import Clock
from kivy.tests.common import UnitTestTouch
from emergerpay.ui.app import EMergerPayApp
app = EMergerPayApp(); app.show_daily_ad = lambda: False
results = []
plan = []

def home():
    return app.sm.get_screen("home")

def card_mid():
    c = home().carousel
    x, y = c.to_window(c.center_x, c.center_y)
    return x, y

def swipe(dx, dy, frames=8):
    def go(*_):
        x, y = card_mid()
        t = UnitTestTouch(x, y); t.touch_down()
        state = {"i": 0}
        def step(dt):
            state["i"] += 1
            f = state["i"] / frames
            t.touch_move(x + dx * f, y + dy * f)
            if state["i"] < frames:
                Clock.schedule_once(step, 1 / 60)
            else:
                Clock.schedule_once(lambda *_: t.touch_up(), 1 / 60)
        Clock.schedule_once(step, 1 / 60)
    return go

def tap(widget_fn):
    def go(*_):
        w = widget_fn()
        x, y = w.to_window(w.center_x, w.center_y)
        t = UnitTestTouch(x, y); t.touch_down()
        Clock.schedule_once(lambda *_: t.touch_up(), 0.05)
    return go

def expect(label, idx):
    def go(*_):
        got = home().carousel.index
        p, n = home().prev_arrow, home().next_arrow
        results.append((label, got == idx, got, p.opacity, n.opacity))
    return go

def scroll_check(*_):
    s = home().scroller
    results.append(("vertical scroll still works", s.scroll_y < 0.99, round(s.scroll_y, 2), "", ""))

def vswipe(*_):
    s = home().scroller
    x, y = s.to_window(s.center_x, s.y + s.height * 0.3)
    t = UnitTestTouch(x, y); t.touch_down()
    st = {"i": 0}
    def step(dt):
        st["i"] += 1
        t.touch_move(x + 3, y + 30 * st["i"])
        if st["i"] < 8: Clock.schedule_once(step, 1 / 60)
        else: Clock.schedule_once(lambda *_: t.touch_up(), 1 / 60)
    Clock.schedule_once(step, 1 / 60)

def arrows_on_edges(*_):
    h = home()
    d = h.deck
    ok = abs(h.next_arrow.center_x - (d.x + d.width)) < 4 and abs(h.prev_arrow.center_x - d.x) < 4
    results.append(("arrows sit on the card edges", ok, (h.prev_arrow.center_x, h.next_arrow.center_x), "", ""))


def seed():
    from emergerpay.core import profile
    svc, db = app.svc, app.db
    profile.create(db, "Test User", "test@example.com", True)
    db.set_setting(profile.TUTORIAL_KEY, "1")
    for i in range(12):
        svc.record_cash(str(50 + i), db.find_category("Food & Dining").id, reason=f"Item {i}")
    app.go("home", root=True)

plan = [
    (seed, 1.0), (expect("start on first", 0), 0.1), (arrows_on_edges, 0.1),
    (swipe(-90, 0), 0.8), (expect("short straight swipe -> 2nd", 1), 0.1),
    (swipe(-110, 28), 0.8), (expect("slanted swipe (drifts up) -> 3rd", 2), 0.1),
    (swipe(-110, 0), 0.8), (expect("swipe past last stays on 3rd", 2), 0.1),
    (tap(lambda: home().prev_arrow), 0.8), (expect("left arrow -> 2nd", 1), 0.1),
    (tap(lambda: home().prev_arrow), 0.8), (expect("left arrow -> 1st", 0), 0.1),
    (tap(lambda: home().next_arrow), 0.8), (expect("right arrow -> 2nd", 1), 0.1),
    (swipe(100, -20), 0.8), (expect("swipe right -> 1st", 0), 0.1),
    (vswipe, 1.0), (scroll_check, 0.1), (expect("vertical scroll didn't change dashboard", 0), 0.1),
    (lambda: app.stop(), 0.1),
]

def run(dt):
    fn, d = plan.pop(0); fn()
    if plan: Clock.schedule_once(run, d)

Clock.schedule_once(run, 1.5)
app.run()
for r in results:
    print(("OK  " if r[1] else "FAIL"), r[0])
bad = [r for r in results if not r[1]]
print(f"{len(results) - len(bad)} checks ok, {len(bad)} failures")
sys.exit(1 if bad else 0)
