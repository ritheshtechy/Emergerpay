"""Home dashboards on many phone sizes: swipe from the top, middle and bottom of the card
(page scrolled and not), and a single tap on a bar shows its amount (Daily / Weekly / Monthly).

    xvfb-run -a python tools/ui_touch_test.py            # all sizes
    xvfb-run -a python tools/ui_touch_test.py 360 640    # one size (used by the loop)
"""
import os
import subprocess
import sys
import tempfile

SIZES = [(360, 640), (360, 760), (393, 851), (400, 820), (412, 915), (480, 1000)]


def run_all() -> int:
    bad = 0
    for w, h in SIZES:
        out = subprocess.run([sys.executable, __file__, str(w), str(h)], capture_output=True, text=True,
                             timeout=240)
        lines = [ln for ln in out.stdout.splitlines() if ln.startswith(("OK", "FAIL", "SKIP"))]
        print(f"--- {w}x{h}")
        print("\n".join(lines) or out.stderr[-2000:])
        bad += sum(ln.startswith("FAIL") for ln in lines) + (0 if lines else 1)
    print(f"\n{'all passed' if not bad else f'{bad} failure(s)'}")
    return 1 if bad else 0


def run_one(W: int, H: int) -> int:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    os.environ.update(EMP_DATA_DIR=tempfile.mkdtemp(), EMP_ADS_URL="", EMP_SUPABASE_URL="", KIVY_NO_ARGS="1")
    from kivy.config import Config

    Config.set("graphics", "width", str(W))
    Config.set("graphics", "height", str(H))
    from datetime import timedelta

    from kivy.clock import Clock
    from kivy.tests.common import UnitTestTouch

    from emergerpay.core import profile
    from emergerpay.ui.app import EMergerPayApp

    app = EMergerPayApp()
    app.show_daily_ad = lambda: False
    results = []

    def home():
        return app.sm.get_screen("home")

    def seed():
        profile.create(app.db, "Test User", "test@example.com", True)
        app.db.set_setting(profile.TUTORIAL_KEY, "1")
        now = app.svc.now()
        for i in range(14):
            app.svc.record_cash(str(60 + i * 25), app.db.find_category("Food & Dining").id, reason=f"Item {i}",
                                when=now - timedelta(days=i))
        app.go("home", root=True)

    def visible(frac):
        c, s = home().carousel, home().scroller
        _, cy = c.to_window(c.center_x, c.y + c.height * frac)
        _, sy = s.to_window(s.x, s.y)
        return sy + 2 <= cy <= sy + s.height - 2

    def swipe(frac, scrolled):
        def go(*_):
            h = home()
            h.scroller.scroll_y = 0.6 if scrolled else 1
            h.carousel._go(0, animate=False)
            h.slide = 0
            Clock.schedule_once(lambda *_: start(frac, scrolled), 0.3)
        return go

    def start(frac, scrolled):
        name = f"swipe {'scrolled' if scrolled else 'top of page'}, card {int(frac * 100)}% up"
        if not visible(frac):
            results.append(("SKIP", name + " (not on screen)"))
            return
        c = home().carousel
        x, y = c.to_window(c.center_x, c.y + c.height * frac)
        t = UnitTestTouch(x, y)
        t.touch_down()
        st = {"i": 0}

        def step(dt):
            st["i"] += 1
            t.touch_move(x - 12 * st["i"], y + 1.5 * st["i"])     # a slightly slanted swipe
            if st["i"] < 9:
                Clock.schedule_once(step, 1 / 60)
            else:
                Clock.schedule_once(lambda *_: (t.touch_up(), Clock.schedule_once(
                    lambda *_: results.append(("OK" if home().carousel.index == 1 else "FAIL", name)), 0.6)),
                    1 / 60)
        Clock.schedule_once(step, 1 / 60)

    def tap_bar(period, idx):
        def go(*_):
            h = home()
            h.scroller.scroll_y = 1
            h.period, h.bar = period, None
            h._go_slide(1)
            h._redraw_slide(1)
            Clock.schedule_once(lambda *_: press(period, idx), 0.6)
        return go

    def bar_at(idx):
        cols = [w for w in home().carousel.slides[1].walk() if type(w).__name__ == "BarColumn"]
        return cols[idx] if idx < len(cols) else None

    def tap(x, y, then, delay=0.5):
        t = UnitTestTouch(x, y)
        t.touch_down()
        Clock.schedule_once(lambda *_: t.touch_up(), 0.08)
        Clock.schedule_once(lambda *_: then(), delay)

    def press(period, idx):
        b = bar_at(idx)
        if b is None:
            results.append(("FAIL", f"tap {period} bar {idx}: no such bar"))
            return
        # 1. the empty space well above a short bar does nothing
        top_of_bar = b.y + 23 + getattr(b, "_bar_h", 4)
        above = top_of_bar + 40 < b.top - 2
        if above:
            x, y = b.to_window(b.center_x, b.top - 4)
            tap(x, y, lambda: results.append(
                ("OK" if home().bar is None else "FAIL", f"tap above {period} bar {idx + 1} does nothing")), 0.4)
        # 2. a tap on the bar itself shows its amount, 3. tapping it again hides it
        def on_bar():
            b2 = bar_at(idx)
            x, y = b2.to_window(b2.center_x, b2.y + 23 + max(getattr(b2, "_bar_h", 4), 8) / 2)
            def shown():
                results.append(("OK" if home().bar == idx else "FAIL",
                                f"one tap on {period} bar {idx + 1} shows its amount"))
                b3 = bar_at(idx)
                x3, y3 = b3.to_window(b3.center_x, b3.y + 23 + max(getattr(b3, "_bar_h", 4), 8) / 2)
                tap(x3, y3, lambda: results.append(
                    ("OK" if home().bar is None else "FAIL", f"tap {period} bar {idx + 1} again hides it")))
            tap(x, y, shown)
        Clock.schedule_once(lambda *_: on_bar(), 0.5 if above else 0)

    plan = [(seed, 1.2)]
    for scrolled in (False, True):
        for frac in (0.85, 0.5, 0.15):
            plan.append((swipe(frac, scrolled), 1.8))
    for period, idx in (("day", 6), ("day", 2), ("week", 1), ("month", 5)):
        plan.append((tap_bar(period, idx), 2.6))
    plan.append((lambda *_: app.stop(), 0.1))

    def run(dt):
        fn, d = plan.pop(0)
        fn()
        if plan:
            Clock.schedule_once(run, d)

    Clock.schedule_once(run, 1.5)
    app.run()
    for status, name in results:
        print(f"{status:4} {name}")
    return 1 if any(s == "FAIL" for s, _ in results) else 0


if __name__ == "__main__":
    sys.exit(run_one(int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) == 3 else run_all())
