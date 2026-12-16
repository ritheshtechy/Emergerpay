"""Headless UI smoke test: drives the real app through scan -> pay -> categorize and saves screenshots.

    xvfb-run -a python tools/ui_smoke.py screenshots/
"""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["EMP_DATA_DIR"] = tempfile.mkdtemp()
os.environ["KIVY_NO_ARGS"] = "1"
from kivy.config import Config
Config.set("graphics", "width", "400"); Config.set("graphics", "height", "820")
from kivy.clock import Clock
from kivy.core.window import Window
from emergerpay.ui.app import EMergerPayApp

OUT = sys.argv[1] if len(sys.argv) > 1 else "screenshots"
os.makedirs(OUT, exist_ok=True)
steps = []
def step(fn, delay=0.6):
    steps.append((fn, delay))

app = EMergerPayApp()
def shot(name):
    def f():
        Window.screenshot(name=f"{OUT}/{name}.png")
    return f

def find(widget, cls_name, text=None):
    for w in widget.walk():
        if type(w).__name__ == cls_name and (text is None or getattr(w, "text", None) == text):
            return w

step(shot("01_login"))
step(lambda: app.continue_offline())
step(shot("02_home_empty"))
step(lambda: app.go("scan"))
step(shot("03_scan"))
step(lambda: app.handle_qr_text("upi://pay?pa=teastall@okaxis&pn=Raju%20Tea%20Stall&mc=5814&cu=INR"))
def type_amount():
    kp = app.sm.get_screen("amount").keypad
    for k in "45": kp.press(k)
step(type_amount)
step(shot("04_amount"))
step(lambda: app.sm.get_screen("amount").next())
step(shot("05_confirm"))
step(lambda: app.launch_payment())
step(shot("06_simulator"))
def sim_success():
    from emergerpay.ui.simulator import UPISimulator
    for w in list(Window.children):
        if isinstance(w, UPISimulator): w._finish("success")
step(sim_success, 1.0)
step(shot("07_result_category_sheet"))
def pick_cat():
    from emergerpay.ui.category_sheet import CategorySheet
    for w in list(Window.children):
        if isinstance(w, CategorySheet):
            w.note.text = "Evening chai"
            w.save(w.sug.suggested.id)
step(pick_cat, 1.0)
step(shot("08_result_tagged"))
# second payment: fixed QR, no response -> status check
step(lambda: app.handle_qr_text("upi://pay?pa=store@ybl&pn=Big%20Store&am=249.50&cu=INR&mc=5411"))
step(shot("09_amount_fixed"))
step(lambda: app.sm.get_screen("amount").next())
step(lambda: app.launch_payment())
def sim_none():
    from emergerpay.ui.simulator import UPISimulator
    for w in list(Window.children):
        if isinstance(w, UPISimulator): w._finish("none")
step(sim_none, 1.0)
step(shot("10_status_check"))
step(lambda: app.answer_status(app.flow.payment_id, "paid"), 1.0)
def skip_cat():
    from emergerpay.ui.category_sheet import CategorySheet
    for w in list(Window.children):
        if isinstance(w, CategorySheet): w.skip()
step(skip_cat)
# third: person QR, failure
step(lambda: app.handle_qr_text("upi://pay?pa=priya.s@oksbi&pn=Priya"))
def amt3():
    kp = app.sm.get_screen("amount").keypad
    for k in "1200": kp.press(k)
    app.sm.get_screen("amount").next()
step(amt3)
step(lambda: app.launch_payment())
def sim_fail():
    from emergerpay.ui.simulator import UPISimulator
    for w in list(Window.children):
        if isinstance(w, UPISimulator): w._finish("failure")
step(sim_fail, 1.0)
step(shot("11_failed"))
step(lambda: (app.db.set_payee_favorite(1, True), app.db.set_payee_favorite(2, True), app.go("home", root=True)))
step(shot("12_home"))
step(lambda: app.pay_saved_payee(1))
step(shot("12b_pay_saved"))
step(lambda: app.go("history", root=True))
step(shot("13_history"))
step(lambda: app.open_detail(1))
step(shot("14_detail"))
step(lambda: app.go("insights", root=True))
step(shot("15_insights"))
step(lambda: app.go("settings", root=True))
step(shot("16_settings"))
step(lambda: app.go("categories"))
step(shot("17_categories"))
step(lambda: app.stop())

def run_steps(dt):
    if not steps: return
    fn, delay = steps.pop(0)
    try:
        fn()
    except Exception:
        import traceback; traceback.print_exc(); app.stop(); return
    Clock.schedule_once(run_steps, delay)

Clock.schedule_once(run_steps, 1.5)
app.run()
