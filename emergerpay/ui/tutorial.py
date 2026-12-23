"""The tutorial: example screens with arrows (how to add an expense), then a tour of Home.

Part 1 (TutorialScreen): slides with drawn example screens: a UPI app's payment
success screen, the Android share list, EMerger's confirm sheet and the + button,
each with a bouncing arrow on the button to tap.

Part 2 (CoachMarks): over the real Home screen, the page dims except one button at a
time (dashboards, +, History, Insights, Settings), with an arrow and a short note.

Shown once after the profile is created; again from Settings → About → App tutorial.
"""
from __future__ import annotations

from kivy.graphics import Color, Line, Rectangle, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.uix.widget import Widget

from . import kit as K
from . import theme as T
from .screens import BaseScreen, app
from .widgets import AppButton, secondary


# ------------------------------------------------------------------ drawing helpers
def _txt(text, size=sp(11), color=T.INK, bold=False, halign="center", h=None):
    lbl = Label(text=f"[b]{text}[/b]" if bold else text, markup=True, font_size=size, color=color,
                halign=halign, valign="middle", size_hint_y=None, height=h or size * 1.6)
    lbl.bind(size=lambda w, v: setattr(w, "text_size", v))
    return lbl


def _phone(*children, bg=T.WHITE) -> AnchorLayout:
    """A small phone outline holding an example screen."""
    outer = AnchorLayout(size_hint_y=None, height=dp(372))
    frame = K.Box(bg=(0.09, 0.11, 0.10, 1), radius=dp(30), size_hint=(None, None), size=(dp(232), dp(364)),
                  padding=dp(7))
    screen = K.Box(bg=bg, radius=dp(24), orientation="vertical", padding=[dp(12), dp(14), dp(12), dp(12)],
                   spacing=dp(6))
    for c in children:
        screen.add_widget(c)
    frame.add_widget(screen)
    outer.add_widget(frame)
    return outer


def _ring(widget, colour=None) -> K.Box:
    """Gold outline around the thing to tap."""
    ring = K.Box(bg=(0, 0, 0, 0), border=colour or T.GOLD, border_width=dp(2), radius=dp(14),
                 size_hint=widget.size_hint, padding=dp(3))
    if widget.size_hint_y is None:
        ring.height = widget.height + dp(6)
    if widget.size_hint_x is None:
        ring.width = widget.width + dp(6)
    ring.add_widget(widget)
    return ring


def _button(text, bg=T.EMERALD, fg=T.WHITE, h=dp(30), icon_name="") -> K.Box:
    b = K.Box(bg=bg, radius=dp(10), size_hint_y=None, height=h, border=T.LINE if bg == T.WHITE else (0, 0, 0, 0))
    a = AnchorLayout()
    row = BoxLayout(size_hint=(None, None), height=h, spacing=dp(5))
    if icon_name:
        row.add_widget(K.Icon(name=icon_name, px=sp(13), tint=fg, size_hint=(None, None), size=(dp(14), h)))
    t = Label(text=f"[b]{text}[/b]", markup=True, font_size=sp(11.5), color=fg, size_hint=(None, None), height=h)
    t.bind(texture_size=lambda w, v: (setattr(w, "width", v[0]),
                                      setattr(row, "width", v[0] + (dp(19) if icon_name else 0))))
    row.add_widget(t)
    a.add_widget(row)
    b.add_widget(a)
    return b


def _arrow_row(columns: int, at: int, direction="down", h=dp(40)) -> GridLayout:
    """A row split into equal columns with an arrow in column `at` (pointing at what's below)."""
    g = GridLayout(cols=columns, size_hint_y=None, height=h)
    for i in range(columns):
        cell = AnchorLayout()
        if i == at:
            cell.add_widget(K.PointerArrow(direction, length=h - dp(6)))
        g.add_widget(cell)
    return g


def _circle_icon(letter, colour, label, on=False) -> BoxLayout:
    col = BoxLayout(orientation="vertical", spacing=dp(3))
    hold = AnchorLayout(size_hint_y=None, height=dp(44))
    if letter == "LOGO":                       # EMerger's own icon in the share list
        ring = K.Box(bg=(0, 0, 0, 0), border=T.GOLD, border_width=dp(1.6), radius=dp(14),
                     size_hint=(None, None), size=(dp(48), dp(48)), padding=dp(4))
        ring.add_widget(K.logo_mark(dp(40)))
        hold.add_widget(ring)
        col.add_widget(hold)
        col.add_widget(_txt(label, sp(9.5), T.INK, bold=True, h=dp(14)))
        return col
    disc = Widget(size_hint=(None, None), size=(dp(40), dp(40)))
    with disc.canvas:
        Color(rgba=colour)
        disc._e = RoundedRectangle(radius=[dp(20)])
        if on:
            Color(rgba=T.GOLD)
            disc._ring = Line(width=dp(1.6))
    def place(w, *_):
        w._e.pos, w._e.size = w.pos, w.size
        if on:
            w._ring.ellipse = (w.x - dp(4), w.y - dp(4), w.width + dp(8), w.height + dp(8))
    disc.bind(pos=place, size=place)
    hold.add_widget(disc)
    t = Label(text=f"[b]{letter}[/b]", markup=True, font_size=sp(17), color=T.WHITE)
    disc.add_widget(t)
    disc.bind(pos=lambda w, v: setattr(t, "center", w.center))
    col.add_widget(hold)
    col.add_widget(_txt(label, sp(9.5), T.INK if on else T.INK2, bold=on, h=dp(14)))
    return col


# ------------------------------------------------------------------ the example screens
def _upi_success() -> AnchorLayout:
    tick = AnchorLayout(size_hint_y=None, height=dp(64))
    disc = K.Box(bg=(0.16, 0.62, 0.36, 1), radius=dp(30), size_hint=(None, None), size=(dp(58), dp(58)))
    a = AnchorLayout()
    a.add_widget(K.Icon(name="check", px=dp(32), tint=T.WHITE))
    disc.add_widget(a)
    tick.add_widget(disc)
    buttons = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(8))
    buttons.add_widget(_ring(_button("Share", T.WHITE, T.INK, icon_name="share")))
    buttons.add_widget(_button("Done", (0.16, 0.62, 0.36, 1)))
    return _phone(
        _txt("Your UPI app", sp(10), T.INK3),
        Widget(size_hint_y=None, height=dp(6)),
        tick,
        _txt("Payment successful", sp(12), T.INK2),
        _txt("₹250", sp(30), T.INK, bold=True, h=dp(40)),
        _txt("Paid to [b]Raju Tea Stall[/b]", sp(11.5)),
        _txt("20 Dec 2026, 1:15 PM", sp(10), T.INK3),
        _txt("UPI ref: 634598700011", sp(10), T.INK3),
        Widget(),
        _arrow_row(2, 0),
        buttons,
    )


def _share_sheet() -> AnchorLayout:
    dim = K.Box(bg=(0.88, 0.90, 0.89, 1), radius=dp(12), orientation="vertical", size_hint_y=None, height=dp(86),
                padding=dp(8))
    dim.add_widget(_txt("Payment successful", sp(10), T.INK3))
    dim.add_widget(_txt("₹250", sp(20), T.INK3, bold=True, h=dp(28)))
    dim.add_widget(_txt("Raju Tea Stall", sp(10), T.INK3))
    sheet = K.Box(bg=T.WHITE, border=T.LINE, radius=dp(14), orientation="vertical", padding=[dp(6), dp(8)],
                  spacing=dp(2))
    sheet.add_widget(_txt("Share with", sp(11.5), T.INK, bold=True))
    row1 = GridLayout(cols=4, size_hint_y=None, height=dp(66))
    for letter, colour, name, on in (("M", (0.26, 0.52, 0.96, 1), "Messages", False),
                                     ("@", (0.86, 0.27, 0.22, 1), "Mail", False),
                                     ("LOGO", T.EMERALD, "EMerger", True),
                                     ("D", (0.98, 0.74, 0.02, 1), "Drive", False)):
        row1.add_widget(_circle_icon(letter, colour, name, on))
    row2 = GridLayout(cols=4, size_hint_y=None, height=dp(66))
    for letter, colour, name in (("C", (0.55, 0.58, 0.60, 1), "Copy"), ("B", (0.13, 0.59, 0.95, 1), "Bluetooth"),
                                 ("N", (0.40, 0.23, 0.72, 1), "Nearby"), ("+", (0.62, 0.65, 0.66, 1), "More")):
        row2.add_widget(_circle_icon(letter, colour, name))
    sheet.add_widget(_arrow_row(4, 2, h=dp(30)))
    sheet.add_widget(row1)
    sheet.add_widget(row2)
    return _phone(dim, sheet, bg=(0.93, 0.94, 0.93, 1))


def _confirm_sheet() -> AnchorLayout:
    field = lambda cap, val: _field(cap, val)  # noqa: E731
    cats = GridLayout(cols=4, size_hint_y=None, height=dp(84), spacing=dp(4))
    for name, icon_name, colour, on in (("Grocery", "cart", "#5E9B57", False), ("Fuel", "fuel", "#8E4A7B", False),
                                        ("Food", "food", "#D9663F", True), ("Snacks", "cookie", "#C98A2E", False),
                                        ("Medicine", "pill", "#3A9E86", False), ("P2P", "users", "#4C6FBF", False),
                                        ("More", "dots", "#6B7280", False), ("New", "plus", "#0E5A4D", False)):
        tint = T.hx(colour)
        tile = K.Box(bg=T.MIST if on else T.IVORY, border=T.EMERALD if on else (0, 0, 0, 0), radius=dp(9),
                     orientation="vertical", padding=[0, dp(3)])
        ic = AnchorLayout(size_hint_y=None, height=dp(18))
        ic.add_widget(K.Icon(name=icon_name, px=dp(14), tint=tint))
        tile.add_widget(ic)
        tile.add_widget(_txt(name, sp(8.5), T.INK, bold=on, h=dp(13)))
        cats.add_widget(tile)
    return _phone(
        _txt("Add from receipt", sp(12.5), T.INK, bold=True, halign="left"),
        _txt("₹250.00", sp(24), T.INK, bold=True, h=dp(32)),
        field("Paid to", "Raju Tea Stall"),
        field("Date & time", "20 Dec 2026, 01:15 PM"),
        _txt("Category", sp(10.5), T.INK, bold=True, halign="left", h=dp(16)),
        cats,
        Widget(),
        _arrow_row(1, 0, h=dp(26)),
        _ring(_button("Confirm", h=dp(28))),
    )


def _field(caption, value) -> K.Box:
    f = K.Box(bg=T.IVORY, radius=dp(10), orientation="vertical", size_hint_y=None, height=dp(38),
              padding=[dp(8), dp(3)])
    f.add_widget(_txt(caption, sp(8.5), T.INK3, halign="left", h=dp(13)))
    f.add_widget(_txt(value, sp(11), T.INK, halign="left", h=dp(18)))
    return f


def _plus_menu() -> AnchorLayout:
    menu = K.Box(bg=T.WHITE, border=T.LINE, radius=dp(14), orientation="vertical", size_hint_y=None,
                 height=dp(118), padding=[dp(8), dp(8)], spacing=dp(6))
    menu.add_widget(_txt("Add an expense", sp(11.5), T.INK, bold=True, halign="left", h=dp(18)))
    for icon_name, title, sub in (("image", "Add from receipt", "Pick a saved screenshot"),
                                  ("cash", "Cash expense", "Amount, reason, category")):
        row = K.Box(bg=T.IVORY, radius=dp(10), size_hint_y=None, height=dp(38), padding=[dp(8), 0], spacing=dp(8))
        hold = AnchorLayout(size_hint_x=None, width=dp(22))
        hold.add_widget(K.Icon(name=icon_name, px=dp(16), tint=T.EMERALD))
        row.add_widget(hold)
        col = BoxLayout(orientation="vertical", padding=[0, dp(3)])
        col.add_widget(_txt(title, sp(10.5), T.INK, bold=True, halign="left", h=dp(16)))
        col.add_widget(_txt(sub, sp(8.5), T.INK3, halign="left", h=dp(13)))
        row.add_widget(col)
        menu.add_widget(row)
    bar = K.Box(bg=T.WHITE, border=T.LINE, radius=dp(12), size_hint_y=None, height=dp(48), padding=[dp(4), 0])
    for i, (icon_name, name) in enumerate((("home", "Home"), ("history", "History"), ("", ""),
                                           ("insights", "Insights"), ("settings", "Settings"))):
        cell = BoxLayout(orientation="vertical", padding=[0, dp(4)])
        if icon_name:
            ic = AnchorLayout(size_hint_y=None, height=dp(22))
            ic.add_widget(K.Icon(name=icon_name, px=dp(15), tint=T.EMERALD if i == 0 else T.INK3))
            cell.add_widget(ic)
            cell.add_widget(_txt(name, sp(8.5), T.INK3, h=dp(13)))
        else:
            fab = AnchorLayout()
            btn = K.Box(bg=T.EMERALD, radius=dp(12), size_hint=(None, None), size=(dp(38), dp(38)))
            a = AnchorLayout()
            a.add_widget(K.Icon(name="plus", px=dp(20), tint=T.WHITE))
            btn.add_widget(a)
            fab.add_widget(_ring(btn))
            cell.add_widget(fab)
        bar.add_widget(cell)
    return _phone(
        _txt("EMerger", sp(12.5), T.INK, bold=True, halign="left"),
        Widget(),
        menu,
        Widget(size_hint_y=None, height=dp(4)),
        _arrow_row(5, 2, h=dp(36)),
        bar,
    )


def _ready() -> AnchorLayout:
    rows = []
    for icon_name, title, sub in (("insights", "Dashboards", "Swipe; tap a bar for its amount"),
                                  ("grid", "Categories", "Your top six, with pictures"),
                                  ("target", "Budgets", "Alerts at 80%"),
                                  ("fingerprint", "App lock", "Fingerprint, PIN or both")):
        row = K.Box(bg=T.IVORY, radius=dp(12), size_hint_y=None, height=dp(46), padding=[dp(10), 0],
                    spacing=dp(10))
        hold = AnchorLayout(size_hint_x=None, width=dp(26))
        hold.add_widget(K.Icon(name=icon_name, px=dp(18), tint=T.EMERALD))
        row.add_widget(hold)
        col = BoxLayout(orientation="vertical", padding=[0, dp(5)])
        col.add_widget(_txt(title, sp(11.5), T.INK, bold=True, halign="left", h=dp(18)))
        col.add_widget(_txt(sub, sp(9.5), T.INK3, halign="left", h=dp(14)))
        row.add_widget(col)
        rows.append(row)
    party = AnchorLayout(size_hint_y=None, height=dp(54))
    disc = K.Box(bg=T.MIST, radius=dp(26), size_hint=(None, None), size=(dp(52), dp(52)))
    a = AnchorLayout()
    a.add_widget(K.Icon(name="party", px=dp(26), tint=T.EMERALD))
    disc.add_widget(a)
    party.add_widget(disc)
    return _phone(party, _txt("You're ready!", sp(15), T.INK, bold=True, h=dp(24)), *rows, Widget())


SLIDES = [
    (_upi_success, "Pay in any UPI app",
     "Pay as usual in Google Pay, PhonePe, Paytm, BHIM or your bank's app. On the payment success screen, "
     "tap [b]Share[/b]."),
    (_share_sheet, "Tap EMerger",
     "In the share list, tap [b]EMerger[/b]. It opens as its own app, and after you save you stay on "
     "EMerger's Home. Don't see it? Tap [b]More[/b] in the list."),
    (_confirm_sheet, "Check and Confirm",
     "EMerger reads the amount, who you paid, the date and time. Tap a [b]category[/b]: your top six come "
     "first, the rest are under [b]More[/b], and [b]New[/b] adds your own. Then [b]Confirm[/b]."),
    (_plus_menu, "Screenshot or cash? Tap +",
     "Tap the green [b]+[/b] button to add a screenshot you saved earlier, or a [b]Cash expense[/b] with the "
     "amount, what it was for and a category."),
    (_ready, "That's it!",
     "Next, a quick tour shows the important buttons on the Home screen. You can watch this tutorial again "
     "any time from Settings › About."),
]


class TutorialScreen(BaseScreen):
    title = "How to use EMerger"
    back = False
    ads = False
    scroll = False

    def __init__(self, **kw):
        super().__init__(**kw)
        self.first_run = False
        skip = K.LinkLabel(text="[b]Skip[/b]", markup=True, color=T.EMERALD, font_size=sp(14), size_hint=(None, None),
                           size=(dp(54), dp(40)))
        skip.bind(on_release=lambda *_: self.finish(tour=False))
        self.header.set_actions(skip)

    def refresh(self):
        b = self.body
        b.clear_widgets()
        self.carousel = K.SmoothCarousel()
        for n, (build, title, text) in enumerate(SLIDES, 1):
            self.carousel.add_widget(self._slide(n, build, title, text))
        self.carousel.bind(index=lambda c, i: self._moved())
        b.add_widget(self.carousel)
        self.dots = K.Dots(len(SLIDES), lambda i: self.carousel.load_slide(self.carousel.slides[i]))
        hold = AnchorLayout(size_hint_y=None, height=dp(20))
        hold.add_widget(self.dots)
        b.add_widget(hold)
        self.back_btn = secondary(text="Back")
        self.back_btn.bind(on_release=lambda *_: self.carousel.load_previous())
        self.next_btn = AppButton(text="Next")
        self.next_btn.bind(on_release=lambda *_: self.next())
        self.set_footer(self.back_btn, self.next_btn)
        self.back_btn.size_hint_x, self.next_btn.size_hint_x = 1, 2
        self._moved()

    def _slide(self, n, build, title, text) -> BoxLayout:
        s = BoxLayout(orientation="vertical", spacing=dp(6), padding=[dp(2), 0])
        s.add_widget(build())
        s.add_widget(K.label(f"STEP {n} OF {len(SLIDES)}" if n < len(SLIDES) else "ALL DONE", size=sp(11.5),
                             color=T.GOLD, bold=True, halign="center"))
        s.add_widget(K.label(f"[b]{title}[/b]", size=sp(20), halign="center"))
        s.add_widget(K.label(text, size=sp(14), color=T.INK2, halign="center"))
        s.add_widget(Widget())
        return s

    def _moved(self):
        i = self.carousel.index or 0
        self.dots.select(i)
        last = i == len(SLIDES) - 1
        self.next_btn.text = "Show me around" if last else "Next"
        self.back_btn.disabled = i == 0
        self.back_btn.opacity = 0.4 if i == 0 else 1

    def next(self):
        if (self.carousel.index or 0) >= len(SLIDES) - 1:
            self.finish(tour=True)
        else:
            self.carousel.load_next()

    def finish(self, tour: bool):
        app().tutorial_finished(tour)


# ================================================================== tour of Home
class CoachMarks(ModalView):
    """Dims Home except one button at a time, with an arrow and a note. Next / Skip."""

    def __init__(self, steps, on_done=None, **kw):
        super().__init__(auto_dismiss=False, background_color=(0, 0, 0, 0), overlay_color=(0, 0, 0, 0),
                         size_hint=(1, 1), **kw)
        self.background = ""
        self.steps = [s for s in steps if s[0]() is not None]
        self.on_done = on_done
        self.i = 0
        self.layer = FloatLayout()
        self.add_widget(self.layer)
        self.bind(size=lambda *_: self.show(), pos=lambda *_: self.show())

    def skip(self):              # Android back button
        self.done()

    def done(self):
        for w in self.layer.walk():
            if isinstance(w, K.PointerArrow):
                w.stop()
        self.dismiss()
        if self.on_done:
            self.on_done()

    def next(self):
        self.i += 1
        if self.i >= len(self.steps):
            self.done()
        else:
            self.show()

    def show(self, *_):
        if not self.steps:
            return
        for w in self.layer.walk():
            if isinstance(w, K.PointerArrow):
                w.stop()
        self.layer.clear_widgets()
        target_fn, title, text = self.steps[self.i]
        target = target_fn()
        if target is None:
            return self.next()
        x, y = target.to_window(target.x, target.y)
        pad = dp(6)
        hx, hy, hw, hh = x - pad, y - pad, target.width + 2 * pad, target.height + 2 * pad
        W, H = self.width, self.height
        self.layer.canvas.before.clear()
        with self.layer.canvas.before:
            Color(0.02, 0.08, 0.07, 0.72)             # dim everything except the hole
            Rectangle(pos=(0, 0), size=(W, max(0, hy)))
            Rectangle(pos=(0, hy + hh), size=(W, max(0, H - hy - hh)))
            Rectangle(pos=(0, hy), size=(max(0, hx), hh))
            Rectangle(pos=(hx + hw, hy), size=(max(0, W - hx - hw), hh))
            Color(rgba=T.GOLD)
            Line(rounded_rectangle=(hx, hy, hw, hh, dp(14)), width=dp(2))

        bubble = K.card(spacing=dp(6), padding=[dp(16), dp(14)], size_hint=(None, None), width=min(W - dp(32),
                                                                                                    dp(360)))
        bubble.add_widget(K.label(f"{self.i + 1} of {len(self.steps)}", size=sp(11.5), color=T.GOLD, bold=True))
        bubble.add_widget(K.label(f"[b]{title}[/b]", size=sp(17)))
        bubble.add_widget(K.label(text, size=sp(13.5), color=T.INK2))
        row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))
        skip = secondary(text="Skip tour")
        skip.bind(on_release=lambda *_: self.done())
        last = self.i == len(self.steps) - 1
        nxt = AppButton(text="Got it!" if last else "Next")
        nxt.bind(on_release=lambda *_: self.next())
        if not last:
            row.add_widget(skip)
        row.add_widget(nxt)
        bubble.add_widget(K.spacer(dp(4)))
        bubble.add_widget(row)
        bubble.bind(minimum_height=bubble.setter("height"))
        bubble.do_layout()
        self.layer.add_widget(bubble)

        target_low = hy + hh / 2 < H / 2
        arrow = K.PointerArrow("down" if target_low else "up", length=dp(54))
        arrow.center_x = min(max(hx + hw / 2, dp(30)), W - dp(30))
        self.layer.add_widget(arrow)

        def place(*_):
            bubble.center_x = W / 2
            if target_low:
                arrow.y = hy + hh + dp(10)
                bubble.y = arrow.top + dp(8)
            else:
                arrow.top = hy - dp(10)
                bubble.top = arrow.y - dp(8)
            bubble.y = max(dp(12), min(bubble.y, H - bubble.height - dp(12)))
        bubble.bind(height=place)
        place()

    def on_touch_down(self, touch):
        super().on_touch_down(touch)
        return True              # nothing underneath reacts during the tour


def home_tour_steps(home) -> list:
    bar = getattr(home, "bottom_bar", None)
    return [
        (lambda: getattr(home, "deck", None), "Your dashboards",
         "Swipe left or right, or tap the round arrows: this month's total, a daily, weekly or monthly "
         "chart (tap a bar to see what you spent), and your top spends."),
        (lambda: bar.fab if bar else None, "Add an expense",
         "Tap + to add a payment screenshot you saved, or a cash expense. To add a payment right after paying, "
         "use Share in your UPI app."),
        (lambda: bar.tabs.get("history") if bar else None, "History",
         "Every expense, day by day. Search, filter by category or amount, and tap one to edit or delete it."),
        (lambda: bar.tabs.get("insights") if bar else None, "Insights",
         "See where your money goes each month, by category, personal and business."),
        (lambda: bar.tabs.get("settings") if bar else None, "Settings",
         "Your profile, fingerprint or PIN lock, categories, monthly budget, export, and this tutorial again."),
    ]


TUTORIAL_SCREENS = {"tutorial": TutorialScreen}
