"""Reusable widgets."""

from __future__ import annotations

from typing import Callable

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import (
    BooleanProperty, ColorProperty, ListProperty, NumericProperty, ObjectProperty, StringProperty,
)
from kivy.uix.behaviors import ButtonBehavior, ToggleButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.uix.popup import Popup
from kivy.uix.widget import Widget

from .kit import IconTile
from . import theme as T
from .keys import keypad_append

_KV_CLASSES = (IconTile,)   # used by name in the rules below

Builder.load_string(r"""
#:import T emergerpay.ui.theme
#:import dp kivy.metrics.dp
#:import sp kivy.metrics.sp
#:import Window kivy.core.window.Window

<Txt@Label>:
    color: T.INK
    font_size: T.FONT
    text_size: self.width, None
    size_hint_y: None
    height: self.texture_size[1]
    halign: 'left'
    valign: 'middle'
    markup: True

<Muted@Txt>:
    color: T.MUTED
    font_size: T.FONT_SM

<Title@Txt>:
    font_size: T.FONT_LG
    bold: True

<Card>:
    orientation: 'vertical'
    padding: T.PAD
    spacing: dp(8)
    size_hint_y: None
    height: self.minimum_height
    canvas.before:
        Color:
            rgba: self.bg
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [T.CARD_RADIUS]
        Color:
            rgba: self.border
        Line:
            rounded_rectangle: (self.x, self.y, self.width, self.height, T.CARD_RADIUS)
            width: 1

<AppButton>:
    size_hint_y: None
    height: T.TAP
    font_size: T.FONT
    bold: True
    color: self.fg
    halign: 'center'
    valign: 'middle'
    text_size: self.width - dp(16), None
    canvas.before:
        Color:
            rgba: (self.bg[0]*0.85, self.bg[1]*0.85, self.bg[2]*0.85, self.bg[3]) if self.state == 'down' else (self.bg if not self.disabled else (0.8, 0.82, 0.85, 1))
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [T.RADIUS]
        Color:
            rgba: self.border
        Line:
            rounded_rectangle: (self.x, self.y, self.width, self.height, T.RADIUS)
            width: 1.2

<Chip>:
    size_hint: None, None
    height: dp(40)
    width: self.texture_size[0] + dp(28)
    font_size: T.FONT_SM
    color: T.WHITE if self.state == 'down' else T.INK
    canvas.before:
        Color:
            rgba: self.accent if self.state == 'down' else T.WHITE
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(20)]
        Color:
            rgba: self.accent
        Line:
            rounded_rectangle: (self.x, self.y, self.width, self.height, dp(20))
            width: 1.2

<Avatar>:
    size_hint: None, None
    size: dp(42), dp(42)
    canvas.before:
        Color:
            rgba: self.bg
        Ellipse:
            pos: self.pos
            size: self.size
    Label:
        center: root.center
        text: root.text[:1].upper() if root.text else '?'
        color: T.WHITE
        bold: True
        font_size: dp(18)

<Badge>:
    size_hint: None, None
    size: self.texture_size[0] + dp(14), dp(22)
    font_size: dp(11)
    bold: True
    color: self.fg
    canvas.before:
        Color:
            rgba: self.bg
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(11)]

<Header>:
    size_hint_y: None
    height: dp(56)
    padding: dp(6), 0, dp(12), 0
    spacing: dp(4)
    canvas.before:
        Color:
            rgba: T.WHITE
        Rectangle:
            pos: self.pos
            size: self.size
        Color:
            rgba: T.LINE
        Line:
            points: [self.x, self.y, self.right, self.y]
    AppButton:
        text: '<'
        size_hint: None, 1
        width: dp(48) if root.back else 0
        opacity: 1 if root.back else 0
        disabled: not root.back
        bg: 0, 0, 0, 0
        fg: T.INK
        font_size: dp(22)
        on_release: app.go_back()
    Label:
        text: root.title
        color: T.INK
        bold: True
        font_size: T.FONT_LG
        text_size: self.size
        halign: 'left'
        valign: 'middle'
        padding: dp(8 if not root.back else 0), 0

<PaymentRow>:
    size_hint_y: None
    height: dp(66)
    padding: dp(14), dp(10)
    spacing: dp(12)
    canvas.before:
        Color:
            rgba: T.TINT if self.state == 'down' else (0, 0, 0, 0)
        Rectangle:
            pos: self.pos
            size: self.size
        Color:
            rgba: T.DIVIDER if root.divider else (0, 0, 0, 0)
        Line:
            points: [self.x + dp(14), self.top, self.right - dp(14), self.top]
    AnchorLayout:
        size_hint_x: None
        width: dp(42)
        IconTile:
            name: root.icon_name
            color: root.accent
    BoxLayout:
        orientation: 'vertical'
        Label:
            text: root.name
            color: T.INK
            bold: True
            font_size: sp(14.5)
            text_size: self.size
            halign: 'left'
            valign: 'bottom'
            shorten: True
            shorten_from: 'right'
            markup: True
        Label:
            text: root.subtitle
            color: T.INK2
            font_size: sp(12)
            text_size: self.size
            halign: 'left'
            valign: 'top'
            shorten: True
            markup: True
    BoxLayout:
        orientation: 'vertical'
        size_hint_x: None
        width: dp(118)
        Label:
            text: root.amount
            color: T.INK if not root.struck else T.INK3
            bold: True
            strikethrough: root.struck
            font_size: sp(14.5)
            text_size: self.size
            halign: 'right'
            valign: 'bottom'
        Label:
            text: root.status_text
            color: root.status_fg
            bold: True
            markup: True
            font_size: sp(11)
            text_size: self.size
            halign: 'right'
            valign: 'top'

<KeyButton>:
    font_size: dp(26)
    color: T.INK
    canvas.before:
        Color:
            rgba: (0.9, 0.93, 0.95, 1) if self.state == 'down' else (0, 0, 0, 0)
        RoundedRectangle:
            pos: self.x + dp(4), self.y + dp(4)
            size: self.width - dp(8), self.height - dp(8)
            radius: [dp(12)]

<Toast>:
    size_hint: None, None
    size: min(Window.width - dp(32), self.texture_size[0] + dp(32)), self.texture_size[1] + dp(24)
    text_size: Window.width - dp(64), None
    halign: 'center'
    color: T.WHITE
    font_size: T.FONT_SM
    canvas.before:
        Color:
            rgba: 0.1, 0.12, 0.16, 0.92
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(12)]

<BottomSheet>:
    size_hint: 1, None
    height: min(self.content_height + dp(24), Window.height * 0.9)
    pos_hint: {'bottom': 1, 'x': 0}
    background: ''
    background_color: 0, 0, 0, 0
    overlay_color: 0.027, 0.125, 0.106, 0.5

# The white sheet is drawn by this child panel: a ModalView paints its dimming
# overlay after its own canvas.before, which greyed out the whole sheet.
<SheetPanel>:
    canvas.before:
        Color:
            rgba: T.WHITE
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [T.SHEET_RADIUS, T.SHEET_RADIUS, 0, 0]
""")


class Card(BoxLayout):
    bg = ColorProperty(T.WHITE)
    border = ColorProperty(T.LINE)


class AppButton(ButtonBehavior, Label):
    bg = ColorProperty(T.BRAND)
    fg = ColorProperty(T.WHITE)
    border = ColorProperty((0, 0, 0, 0))


def secondary(**kw) -> AppButton:
    """White button with the soft outline (Cancel, Later...)."""
    return AppButton(bg=T.WHITE, fg=T.DEEP, border=T.LINE, **kw)


def tonal(**kw) -> AppButton:
    """Soft green button (Add category...)."""
    return AppButton(bg=T.MIST, fg=T.DEEP, **kw)


def danger_button(**kw) -> AppButton:
    """White button with red text (Delete)."""
    return AppButton(bg=T.WHITE, fg=T.DANGER, border=T.DANGER_LINE, **kw)


class Chip(ToggleButtonBehavior, Label):
    accent = ColorProperty(T.BRAND)
    value = ObjectProperty(None)


class Avatar(Widget):
    text = StringProperty("")
    bg = ColorProperty(T.BRAND)


class Badge(Label):
    fg = ColorProperty(T.INK)
    bg = ColorProperty(T.LINE)


class Header(BoxLayout):
    title = StringProperty("")
    back = BooleanProperty(True)


class PaymentRow(ButtonBehavior, BoxLayout):
    name = StringProperty("")
    subtitle = StringProperty("")
    amount = StringProperty("")
    status_text = StringProperty("")
    status_fg = ColorProperty(T.OK)
    status_bg = ColorProperty((0, 0, 0, 0))
    accent = ColorProperty(T.EMERALD)
    icon_name = StringProperty("tag")
    struck = BooleanProperty(False)
    divider = BooleanProperty(False)
    payment_id = NumericProperty(0)


class KeyButton(ButtonBehavior, Label):
    pass


class Keypad(BoxLayout):
    """Numeric keypad for INR amounts (FR-8) or PIN entry."""

    value = StringProperty("")
    decimals = BooleanProperty(True)
    max_len = NumericProperty(9)

    def __init__(self, **kw):
        super().__init__(orientation="vertical", spacing=dp(2), **kw)
        rows = [["1", "2", "3"], ["4", "5", "6"], ["7", "8", "9"], ["." if self.decimals else "", "0", "<"]]
        for r in rows:
            line = BoxLayout(spacing=dp(2))
            for key in r:
                b = KeyButton(text=key if key != "<" else "Del", font_size=dp(26) if key != "<" else dp(18))
                b.disabled = key == ""
                b.bind(on_release=lambda _b, k=key: self.press(k))
                line.add_widget(b)
            self.add_widget(line)

    def press(self, key: str) -> None:
        self.value = keypad_append(self.value, key, decimals=self.decimals, max_len=self.max_len)


class Toast(Label):
    pass


_toasts: list = []


def toast(text: str, duration: float = 2.6) -> None:
    """A short message at the bottom; several at once stack instead of overlapping."""
    if any(w.text == text for w in _toasts):
        return                      # already on screen
    while len(_toasts) >= 2:        # at most two at once: drop the oldest
        Window.remove_widget(_toasts.pop(0))
    t = Toast(text=text)
    t.texture_update()
    Window.add_widget(t)
    _toasts.append(t)

    def place(*_):
        y = dp(90)
        for w in _toasts:
            w.center_x = Window.width / 2
            w.y = y
            y += w.height + dp(8)

    def remove(dt):
        Window.remove_widget(t)
        if t in _toasts:
            _toasts.remove(t)
            place()

    place()
    Clock.schedule_once(place, 0)
    Clock.schedule_once(lambda dt: Animation(opacity=0, d=0.3).start(t), duration)
    Clock.schedule_once(remove, duration + 0.4)


class SheetPanel(BoxLayout):
    pass


class BottomSheet(ModalView):
    content_height = NumericProperty(dp(300))

    def add_widget(self, widget, *args, **kwargs):
        # Wrap the content in a white panel (see <SheetPanel> above).
        if not isinstance(widget, SheetPanel):
            panel = SheetPanel()
            panel.add_widget(widget)
            widget = panel
        return super().add_widget(widget, *args, **kwargs)


def confirm_dialog(title: str, text: str, on_yes: Callable[[], None], yes: str = "OK",
                   no: str = "Cancel", danger: bool = False) -> Popup:
    from kivy.uix.label import Label as L

    box = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(12))
    msg = L(text=text, color=T.INK, text_size=(Window.width * 0.75, None), halign="left", markup=True)
    msg.bind(texture_size=lambda w, s: setattr(w, "height", s[1]))
    msg.size_hint_y = None
    box.add_widget(msg)
    row = BoxLayout(size_hint_y=None, height=T.TAP, spacing=dp(10))
    popup = Popup(title=title, content=box, size_hint=(0.9, None), height=dp(240), separator_color=T.BRAND,
                  title_color=T.INK, background="", background_color=T.WHITE, auto_dismiss=True)
    b_no = secondary(text=no)
    b_yes = AppButton(text=yes, bg=T.DANGER if danger else T.BRAND)
    b_no.bind(on_release=lambda *_: popup.dismiss())
    b_yes.bind(on_release=lambda *_: (popup.dismiss(), on_yes()))
    row.add_widget(b_no)
    row.add_widget(b_yes)
    box.add_widget(row)
    popup.open()
    return popup


class FilePickerPopup(Popup):
    """Desktop gallery import (FR-3 fallback)."""

    def __init__(self, on_picked: Callable[[str | None], None], filters: list[str] | None = None, **kw):
        from pathlib import Path

        from kivy.uix.filechooser import FileChooserListView

        self._cb = on_picked
        self._done = False
        box = BoxLayout(orientation="vertical", spacing=dp(8))
        fc = FileChooserListView(path=str(Path.home()), filters=filters or [])
        box.add_widget(fc)
        row = BoxLayout(size_hint_y=None, height=T.TAP, spacing=dp(8))
        cancel = secondary(text="Cancel")
        ok = AppButton(text="Open")
        cancel.bind(on_release=lambda *_: self.dismiss())
        ok.bind(on_release=lambda *_: self._finish(fc.selection[0] if fc.selection else None))
        row.add_widget(cancel)
        row.add_widget(ok)
        box.add_widget(row)
        super().__init__(title="Pick a QR image", content=box, size_hint=(0.95, 0.9), **kw)
        self.bind(on_dismiss=lambda *_: self._finish(None, dismiss=False))

    def _finish(self, path, dismiss: bool = True):
        if self._done:
            return
        self._done = True
        if dismiss:
            self.dismiss()
        self._cb(path)


class HBar(Widget):
    """A single horizontal bar for charts (FR-21)."""

    ratio = NumericProperty(0)
    color = ColorProperty(T.BRAND)
    track = ColorProperty(T.LINE)

    def __init__(self, **kw):
        super().__init__(**kw)
        from kivy.graphics import Color, RoundedRectangle

        with self.canvas:
            self._c1 = Color(rgba=self.track)
            self._r1 = RoundedRectangle(radius=[dp(5)])
            self._c2 = Color(rgba=self.color)
            self._r2 = RoundedRectangle(radius=[dp(5)])
        self.bind(pos=self._draw, size=self._draw, ratio=self._draw, color=self._draw, track=self._draw)

    def _draw(self, *_):
        self._c1.rgba = self.track
        self._c2.rgba = self.color
        self._r1.pos = self._r2.pos = self.pos
        self._r1.size = self.size
        self._r2.size = (max(dp(4), self.width * min(1.0, max(0.0, self.ratio))) if self.ratio > 0 else 0, self.height)


class ListBox(BoxLayout):
    """Vertical box that sizes to its children (for use in ScrollViews)."""

    padding_list = ListProperty([0, 0, 0, 0])

    def __init__(self, **kw):
        kw.setdefault("orientation", "vertical")
        kw.setdefault("size_hint_y", None)
        super().__init__(**kw)
        self.bind(minimum_height=self.setter("height"))
