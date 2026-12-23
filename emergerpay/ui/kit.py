"""The 0.0.2 design system in Kivy: icons, cards, rows, chips, tiles, charts, keypad, bottom bar."""
from __future__ import annotations

from typing import Callable

from kivy.clock import Clock
from kivy.core.text import LabelBase
from kivy.graphics import Color, Ellipse, Line, Rectangle, RoundedRectangle
from kivy.graphics.texture import Texture
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty, ColorProperty, ListProperty, NumericProperty, StringProperty
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.stencilview import StencilView
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget

from . import theme as T
from .icons import ICON_FONT, icon

LabelBase.register(name="EMIcons", fn_regular=ICON_FONT)


def ic(name: str) -> str:
    """Markup for an icon inside a normal label: f"{ic('check')} Verified"."""
    ch = icon(name)
    return f"[font=EMIcons]{ch}[/font]" if ch else ""


Builder.load_string(r"""
#:import T emergerpay.ui.theme
#:import dp kivy.metrics.dp

<Icon>:
    font_name: 'EMIcons'
    text: root.glyph
    color: root.tint
    font_size: root.px
    size_hint: None, None
    size: root.px + dp(2), root.px + dp(2)
    halign: 'center'
    valign: 'middle'
    text_size: self.size

<Box>:
    canvas.before:
        Color:
            rgba: self.bg
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [self.radius]
        Color:
            rgba: self.border
        Line:
            rounded_rectangle: (self.x, self.y, self.width, self.height, self.radius)
            width: self.border_width

<IconTile>:
    size_hint: None, None
    size: root.box, root.box
    canvas.before:
        Color:
            rgba: (root.color[0], root.color[1], root.color[2], 1) if root.solid else (root.color[0], root.color[1], root.color[2], 0.13)
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [root.radius]
    Icon:
        name: root.name
        px: root.px
        tint: T.WHITE if root.solid else root.color
        center: root.center

<IconButton>:
    size_hint: None, None
    size: root.box, root.box
    canvas.before:
        Color:
            rgba: (T.TINT if self.state == 'down' else root.bg)
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(12)]
        Color:
            rgba: T.LINE if root.outlined else (0, 0, 0, 0)
        Line:
            rounded_rectangle: (self.x, self.y, self.width, self.height, dp(12))
            width: 1
    Icon:
        name: root.name
        px: root.px
        tint: root.tint
        center: root.center
    Widget:
        size_hint: None, None
        size: dp(8), dp(8)
        pos: root.right - dp(12), root.top - dp(12)
        opacity: 1 if root.dot else 0
        canvas:
            Color:
                rgba: T.WHITE
            Ellipse:
                pos: self.x - dp(2), self.y - dp(2)
                size: dp(12), dp(12)
            Color:
                rgba: T.GOLD
            Ellipse:
                pos: self.pos
                size: self.size

<Toggle>:
    size_hint: None, None
    size: dp(46), dp(28)
    canvas:
        Color:
            rgba: T.EMERALD if root.active else (0.80, 0.84, 0.83, 1)
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [self.height / 2]
        Color:
            rgba: T.WHITE
        Ellipse:
            pos: (self.right - dp(25) if root.active else self.x + dp(3)), self.y + dp(3)
            size: dp(22), dp(22)

<Pill>:
    size_hint: None, None
    height: dp(36)
    width: self.texture_size[0] + dp(28)
    font_size: T.FONT_SM
    bold: True
    markup: True
    color: T.WHITE if root.on else T.INK2
    canvas.before:
        Color:
            rgba: (T.EMERALD if root.on else T.WHITE)
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [self.height / 2]
        Color:
            rgba: (0, 0, 0, 0) if root.on else T.LINE
        Line:
            rounded_rectangle: (self.x, self.y, self.width, self.height, self.height / 2)
            width: 1

<CatTile>:
    orientation: 'vertical'
    size_hint_y: None
    height: dp(78)
    padding: 0, dp(10), 0, dp(8)
    spacing: dp(5)
    canvas.before:
        Color:
            rgba: T.WHITE if root.on else T.IVORY
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(16)]
        Color:
            rgba: root.color if root.on else (0, 0, 0, 0)
        Line:
            rounded_rectangle: (self.x + dp(1), self.y + dp(1), self.width - dp(2), self.height - dp(2), dp(15))
            width: dp(1.4)
    AnchorLayout:
        size_hint_y: None
        height: dp(36)
        IconTile:
            name: root.name
            color: root.color
            solid: root.on
            box: dp(34)
            px: dp(19)
            radius: dp(12)
    Label:
        text: root.label
        font_size: T.FONT_XS
        bold: True
        color: T.INK if root.on else T.INK2
        text_size: self.width - dp(4), None
        halign: 'center'
        shorten: True

<NumKey>:
    font_size: sp(22)
    color: T.INK
    bold: False
    canvas.before:
        Color:
            rgba: T.MIST if self.state == 'down' else root.bg
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(14)]
        Color:
            rgba: T.LINE if root.outlined else (0, 0, 0, 0)
        Line:
            rounded_rectangle: (self.x, self.y, self.width, self.height, dp(14))
            width: 1
""")


class Icon(Label):
    name = StringProperty("")
    glyph = StringProperty("")
    tint = ColorProperty(T.INK)
    px = NumericProperty(dp(20))

    def on_name(self, *_):
        self.glyph = icon(self.name)


LOGO = str(__import__("pathlib").Path(__file__).resolve().parents[1] / "assets" / "logo.png")


def logo_mark(size=dp(32)):
    """The EMerger logo (rounded square), size x size."""
    from kivy.uix.image import Image

    return Image(source=LOGO, size_hint=(None, None), size=(size, size), fit_mode="contain")


class Box(BoxLayout):
    """A rounded, filled, optionally outlined box."""
    bg = ColorProperty(T.WHITE)
    border = ColorProperty((0, 0, 0, 0))
    border_width = NumericProperty(1)
    radius = NumericProperty(T.CARD_RADIUS)


def card(**kw) -> Box:
    """White card with the thin warm outline (the design's lists and cards)."""
    kw.setdefault("orientation", "vertical")
    kw.setdefault("size_hint_y", None)
    kw.setdefault("padding", dp(16))
    kw.setdefault("spacing", dp(8))
    b = Box(bg=T.WHITE, border=T.LINE, **kw)
    b.bind(minimum_height=b.setter("height"))
    return b


class IconTile(Widget):
    name = StringProperty("")
    color = ColorProperty(T.EMERALD)
    solid = BooleanProperty(False)
    box = NumericProperty(dp(42))
    px = NumericProperty(dp(21))
    radius = NumericProperty(dp(14))


class IconButton(ButtonBehavior, Widget):
    name = StringProperty("")
    box = NumericProperty(dp(40))
    px = NumericProperty(dp(19))
    tint = ColorProperty(T.INK)
    bg = ColorProperty(T.WHITE)
    outlined = BooleanProperty(True)
    dot = BooleanProperty(False)


class Toggle(ButtonBehavior, Widget):
    active = BooleanProperty(False)

    def on_release(self):
        self.active = not self.active


class Pill(ButtonBehavior, Label):
    """Filter chip: white with an outline; filled emerald when on. Optional colour dot."""
    on = BooleanProperty(False)
    value = StringProperty("")


def pill(text: str, on: bool = False, dot=None, value: str = "") -> Pill:
    mark = ""
    if dot is not None:
        c = T.WHITE if on else dot
        hexc = "".join(f"{int(x * 255):02x}" for x in c[:3])
        mark = f"[size={int(sp(20))}][color={hexc}]•[/color][/size] "
    return Pill(text=mark + text, on=on, value=value)


class CatTile(ButtonBehavior, BoxLayout):
    name = StringProperty("tag")
    label = StringProperty("")
    color = ColorProperty(T.EMERALD)
    on = BooleanProperty(False)
    value = NumericProperty(0)


class NumKey(ButtonBehavior, Label):
    bg = ColorProperty(T.IVORY)
    outlined = BooleanProperty(False)
    key = StringProperty("")


class NumPad(GridLayout):
    """1-9, '.', 0, ⌫ in the design's soft keys. on_key(key) gets "0".."9", "." or "back"."""

    def __init__(self, on_key: Callable[[str], None], decimal: bool = True, outlined: bool = False, **kw):
        super().__init__(cols=3, spacing=dp(6), size_hint_y=None, **kw)
        self.bind(minimum_height=self.setter("height"))
        for k in ["1", "2", "3", "4", "5", "6", "7", "8", "9", "." if decimal else "", "0", "back"]:
            if not k:
                self.add_widget(Widget(size_hint_y=None, height=dp(48)))
                continue
            key = NumKey(text=ic("backspace") if k == "back" else k, markup=True, key=k, size_hint_y=None,
                         height=dp(48), bg=T.WHITE if outlined else T.IVORY, outlined=outlined)
            key.bind(on_release=lambda b: on_key(b.key))
            self.add_widget(key)


def amount_typed(current: str, key: str, max_len: int = 7) -> str:
    """The text of an amount after pressing a key (keeps at most two decimals)."""
    if key == "back":
        return current[:-1]
    if key == ".":
        return current if "." in current else (current or "0") + "."
    if "." in current and len(current.split(".")[1]) >= 2:
        return current
    if current == "0":
        current = ""
    digits = current.replace(".", "")
    return current + key if len(digits) < max_len else current


class HScroll(ScrollView):
    """A horizontal row of chips that scrolls sideways."""

    def __init__(self, height=dp(40), spacing=dp(8), padding=(0, 0), **kw):
        super().__init__(do_scroll_y=False, do_scroll_x=True, size_hint_y=None, height=height,
                         bar_width=0, effect_cls="ScrollEffect", **kw)
        self.row = BoxLayout(size_hint=(None, 1), spacing=spacing, padding=[padding[0], 0, padding[1], 0])
        self.row.bind(minimum_width=self.row.setter("width"))
        super().add_widget(self.row)

    def add(self, w):
        self.row.add_widget(w)


class Seg(Box):
    """Segmented control: [ Personal | Business ]."""

    def __init__(self, options: list[tuple[str, str]], value: str, on_pick: Callable[[str], None],
                 dark: bool = False, height=dp(42), **kw):
        super().__init__(bg=(1, 1, 1, 0.14) if dark else T.SEG_BG, radius=height / 2 if dark else dp(14),
                         size_hint_y=None, height=height, padding=dp(3), spacing=dp(2), **kw)
        for key, label in options:
            on = key == value
            b = SegButton(text=label, on=on, dark=dark, value=key)
            b.bind(on_release=lambda x: on_pick(x.value))
            self.add_widget(b)


class SegButton(ButtonBehavior, Label):
    on = BooleanProperty(False)
    dark = BooleanProperty(False)
    value = StringProperty("")

    def __init__(self, **kw):
        super().__init__(bold=True, font_size=T.FONT_SM, **kw)
        self.bind(pos=self._draw, size=self._draw, on=self._draw)
        self._draw()

    def _draw(self, *_):
        self.color = (T.DEEP if self.on else ((1, 1, 1, 0.78) if self.dark else T.INK2))
        self.canvas.before.clear()
        if self.on:
            with self.canvas.before:
                Color(rgba=T.WHITE)
                RoundedRectangle(pos=self.pos, size=self.size, radius=[self.height / 2 if self.dark else dp(11)])


# ------------------------------------------------------------------ text helpers
def label(text: str = "", size=T.FONT, color=T.INK, bold: bool = False, halign: str = "left",
          shorten: bool = False, **kw) -> Label:
    """A label that wraps to its width and sizes its own height (or one shortened line)."""
    w = Label(text=text, font_size=size, color=color, bold=bold, halign=halign, valign="middle", markup=True,
              size_hint_y=None, **kw)
    if shorten:
        w.shorten, w.shorten_from = True, "right"
        w.height = size * 1.45
        w.bind(size=lambda *_: setattr(w, "text_size", (w.width, None)))
    else:
        w.bind(width=lambda *_: setattr(w, "text_size", (w.width, None)),
               texture_size=lambda *_: setattr(w, "height", max(w.texture_size[1], dp(2))))
    return w


def small(text: str = "", color=T.INK2, **kw) -> Label:
    return label(text, size=T.FONT_SM, color=color, **kw)


def spacer(h=dp(8)) -> Widget:
    return Widget(size_hint_y=None, height=h)


def money(amount, decimals: bool = True) -> str:
    from ..core.upi import format_inr

    s = format_inr(amount)
    return s if decimals else s[:-3]


def big_money(amount, ink="ffffff", faded="ffffffa6") -> str:
    """'₹6,368' with a smaller, faded '.00' (the dashboard's big number)."""
    s = money(amount)
    whole, cents = s[:-3], s[-3:]
    return f"[color={ink}]{whole}[/color][size={int(sp(20))}][color={faded}]{cents}[/color][/size]"


# ------------------------------------------------------------------ hero card
_HERO_TEX = None


def hero_texture() -> Texture:
    """Emerald -> night gradient with a soft gold glow top-right (drawn once, stretched)."""
    global _HERO_TEX
    if _HERO_TEX is None:
        w = h = 48
        top, bottom, gold = T.EMERALD, T.NIGHT, T.GOLD
        buf = bytearray()
        for y in range(h):                       # rows as blitted: first row ends up at the top
            yn = 1 - y / (h - 1)
            for x in range(w):
                xn = x / (w - 1)
                t = min(1.0, max(0.0, 0.85 * (1 - yn) + 0.15 * xn))
                c = [top[i] + (bottom[i] - top[i]) * t for i in range(3)]
                d = ((1 - xn) ** 2 + (1 - yn) ** 2) ** 0.5
                a = max(0.0, 1 - d / 0.8) * 0.30
                c = [c[i] * (1 - a) + gold[i] * a for i in range(3)]
                buf += bytes(int(v * 255) for v in c)
        tex = Texture.create(size=(w, h), colorfmt="rgb")
        tex.blit_buffer(bytes(buf), colorfmt="rgb", bufferfmt="ubyte")
        tex.mag_filter = tex.min_filter = "linear"
        _HERO_TEX = tex
    return _HERO_TEX


class HeroCard(BoxLayout):
    """The deep-green dashboard card."""

    def __init__(self, **kw):
        kw.setdefault("orientation", "vertical")
        kw.setdefault("padding", [dp(18), dp(16)])
        super().__init__(**kw)
        with self.canvas.before:
            Color(1, 1, 1, 1)
            self._bg = RoundedRectangle(texture=hero_texture(), radius=[T.HERO_RADIUS])
        self.bind(pos=self._move, size=self._move)

    def _move(self, *_):
        self._bg.pos, self._bg.size = self.pos, self.size


class TickBox(ButtonBehavior, Widget):
    """Square tick box (emerald when ticked)."""
    active = BooleanProperty(False)

    def __init__(self, **kw):
        kw.setdefault("size_hint", (None, None))
        kw.setdefault("size", (dp(24), dp(24)))
        super().__init__(**kw)
        self.mark = Icon(name="check", px=dp(17), tint=T.WHITE, size_hint=(None, None), size=self.size)
        self.add_widget(self.mark)
        self.bind(pos=self._draw, size=self._draw, active=self._draw)
        self._draw()

    def on_release(self):
        self.active = not self.active

    def _draw(self, *_):
        self.canvas.before.clear()
        with self.canvas.before:
            Color(rgba=T.EMERALD if self.active else T.WHITE)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(6)])
            Color(rgba=T.EMERALD if self.active else T.INK3)
            Line(rounded_rectangle=(self.x, self.y, self.width, self.height, dp(6)), width=1.3)
        self.mark.center = self.center
        self.mark.opacity = 1 if self.active else 0


class PointerArrow(Widget):
    """A thick gold arrow that gently bounces towards what it points at.

    direction: where the arrow POINTS ("down", "up", "left", "right").
    """

    def __init__(self, direction: str = "down", length=dp(46), color=None, **kw):
        horizontal = direction in ("left", "right")
        kw.setdefault("size_hint", (None, None))
        kw.setdefault("size", (length, dp(30)) if horizontal else (dp(30), length))
        super().__init__(**kw)
        self.direction, self.color = direction, color or T.GOLD
        self.offset = 0.0
        self.bind(pos=self._draw, size=self._draw)
        self._draw()
        from kivy.animation import Animation

        self._anim = (Animation(offset=dp(7), duration=0.45, t="in_out_sine")
                      + Animation(offset=0, duration=0.45, t="in_out_sine"))
        self._anim.repeat = True
        self._anim.bind(on_progress=lambda *_: self._draw())
        self._anim.start(self)

    def stop(self):
        self._anim.cancel(self)

    def _draw(self, *_):
        from kivy.graphics import Triangle

        x, y, w, h, o = self.x, self.y, self.width, self.height, self.offset
        head = dp(13)
        self.canvas.clear()
        with self.canvas:
            Color(rgba=self.color)
            if self.direction == "down":
                cx = x + w / 2
                Line(points=[cx, y + h - o, cx, y + head - o + dp(2)], width=dp(2.6), cap="round")
                Triangle(points=[cx - head, y + head - o, cx + head, y + head - o, cx, y - o])
            elif self.direction == "up":
                cx = x + w / 2
                Line(points=[cx, y + o, cx, y + h - head + o - dp(2)], width=dp(2.6), cap="round")
                Triangle(points=[cx - head, y + h - head + o, cx + head, y + h - head + o, cx, y + h + o])
            elif self.direction == "left":
                cy = y + h / 2
                Line(points=[x + w - o, cy, x + head - o + dp(2), cy], width=dp(2.6), cap="round")
                Triangle(points=[x + head - o, cy - head, x + head - o, cy + head, x - o, cy])
            else:
                cy = y + h / 2
                Line(points=[x + o, cy, x + w - head + o - dp(2), cy], width=dp(2.6), cap="round")
                Triangle(points=[x + w - head + o, cy - head, x + w - head + o, cy + head, x + w + o, cy])


class PageScroll(ScrollView):
    """Up-and-down page scroller that lets sideways swipes through at once.

    Kivy's ScrollView holds every touch for a moment to see if it is a scroll, and a
    slightly slanted sideways swipe often ends up scrolling the page. Here a touch that
    is clearly moving sideways goes straight to the widget under the finger (the
    dashboard carousel), so swiping feels immediate.
    """

    sideways = NumericProperty(dp(8))

    def on_scroll_move(self, touch):
        uid = self._get_uid()
        ud = touch.ud.get(uid)
        if ud and ud.get("mode") == "unknown" and self._touch is touch and not self.do_scroll_x:
            dx, dy = abs(touch.x - touch.ox), abs(touch.y - touch.oy)
            if dx > self.sideways and dx > dy * 1.3:
                ud["frames"] = Clock.frames - 3          # hand over now, not after the wait
                # The touch is in our parent's coordinates; _change_touch_mode wants window ones.
                # (Kivy's own to_local + to_window pair drops the scroll offset: the slides then got
                # a finger position shifted by how far the page can scroll.)
                touch.push()
                parent = self.parent
                touch.apply_transform_2d(lambda x, y: parent.to_window(x, y, initial=False) if parent
                                         else (x, y))
                self._change_touch_mode()
                touch.pop()
                return True
        return super().on_scroll_move(touch)


class SwipeDeck(StencilView):
    """Slides side by side; swipe or call load_next / load_previous / load_slide.

    Replaces Kivy's Carousel, which holds every touch for a moment and then hands a tap
    to the widgets inside a tenth of a second late, with the wrong position: buttons on
    a slide (the bar chart, Daily/Weekly/Monthly) then missed most taps. Here a touch goes
    to the slide's widgets at once; the deck only takes over when the finger clearly
    slides sideways, and then cancels the press of whatever was under it.
    """

    index = NumericProperty(0)
    offset = NumericProperty(0.0)          # px the slides are dragged by

    def __init__(self, **kw):
        self.min_move = kw.pop("min_move", 0.1)          # share of the width that turns the page
        self.anim_move_duration = kw.pop("anim_move_duration", 0.28)
        self.threshold = kw.pop("threshold", dp(8))
        for k in ("direction", "loop", "anim_cancel_duration", "anim_type", "scroll_timeout", "scroll_distance"):
            kw.pop(k, None)                              # Carousel options, not needed here
        super().__init__(**kw)
        self.slides: list = []
        self._anim = None
        self.bind(pos=self._layout, size=self._layout, index=self._layout, offset=self._layout)

    # ---------------------------------------------------------------- slides
    def add_widget(self, widget, *args, **kw):
        widget.size_hint = (None, None)
        self.slides.append(widget)
        super().add_widget(widget)
        self._layout()

    def replace_slide(self, i: int, widget) -> None:
        """Swap slide i for a new widget in place (no other slide is rebuilt)."""
        old = self.slides[i]
        widget.size_hint = (None, None)
        self.remove_widget(old)
        self.slides[i] = widget
        super().add_widget(widget)
        self._layout()

    def _layout(self, *_):
        w = self.width
        for i, s in enumerate(self.slides):
            s.size = self.size
            s.pos = (self.x + (i - self.index) * w + self.offset, self.y)

    # ------------------------------------------------------------ navigation
    def _go(self, i: int, animate: bool = True) -> None:
        i = max(0, min(len(self.slides) - 1, int(i)))
        from kivy.animation import Animation

        if self._anim is not None:
            self._anim.cancel(self)
        # keep the slides where they are on screen while index jumps, then glide to 0
        self.offset += (i - self.index) * self.width
        self.index = i
        if not animate or not self.offset:
            self.offset = 0
            return
        self._anim = Animation(offset=0, duration=self.anim_move_duration, t="out_cubic")
        self._anim.start(self)

    def load_slide(self, slide) -> None:
        if slide in self.slides:
            self._go(self.slides.index(slide))

    def load_next(self) -> None:
        self._go(self.index + 1)

    def load_previous(self) -> None:
        self._go(self.index - 1)

    # --------------------------------------------------------------- touches
    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos):
            return False
        if self._anim is not None:
            self._anim.cancel(self)
            self._go(self.index, animate=False)
        touch.ud[self._key()] = {"dx": 0.0, "dy": 0.0, "mode": "unknown"}
        touch.grab(self)
        super().on_touch_down(touch)         # the slide's buttons get the press straight away
        return True

    def _key(self) -> str:
        return f"swipedeck.{self.uid}"

    def on_touch_move(self, touch):
        ud = touch.ud.get(self._key())
        if touch.grab_current is not self or ud is None:
            return super().on_touch_move(touch) if ud is None else False
        ud["dx"] += touch.dx
        ud["dy"] += touch.dy
        if ud["mode"] == "unknown" and abs(ud["dx"]) > self.threshold and abs(ud["dx"]) > abs(ud["dy"]):
            ud["mode"] = "swipe"
            self._cancel_presses(touch)
        if ud["mode"] == "swipe":
            dx = ud["dx"]
            at_edge = (self.index == 0 and dx > 0) or (self.index == len(self.slides) - 1 and dx < 0)
            self.offset = dx * (0.3 if at_edge else 1.0)   # a little give at the first / last slide
            return True
        return False

    def _cancel_presses(self, touch):
        """Take the touch away from buttons on the slide: a swipe is not a tap."""
        for ref in list(touch.grab_list):
            w = ref()
            if w is None or w is self:
                continue
            touch.ungrab(w)
            if isinstance(w, ButtonBehavior):
                w.state = "normal"

    def on_touch_up(self, touch):
        ud = touch.ud.get(self._key())
        if touch.grab_current is not self or ud is None:
            return super().on_touch_up(touch) if ud is None else False
        touch.ungrab(self)
        if ud["mode"] == "swipe":
            dx, w = ud["dx"], max(self.width, 1)
            step = -1 if dx < -self.min_move * w else (1 if dx > self.min_move * w else 0)
            self.offset = dx if not ((self.index == 0 and dx > 0) or
                                     (self.index == len(self.slides) - 1 and dx < 0)) else self.offset
            self._go(self.index - step)
        return True


SmoothCarousel = SwipeDeck      # older name


class SlideArrow(ButtonBehavior, Widget):
    """Round white button with a chevron, sitting on the edge of the dashboard card."""

    def __init__(self, direction: str, **kw):
        super().__init__(size_hint=(None, None), size=(dp(32), dp(32)), **kw)
        self.icon = Icon(name="left" if direction == "left" else "right", px=dp(17), tint=T.EMERALD,
                         size_hint=(None, None), size=self.size)
        with self.canvas.before:
            self._shade_c = Color(0, 0, 0, 0.12)
            self._shade = Ellipse()
            self._fill_c = Color(*T.WHITE)
            self._fill = Ellipse()
        self.add_widget(self.icon)
        self.bind(pos=self._draw, size=self._draw, state=self._draw)
        self._draw()

    def _draw(self, *_):
        self._shade.pos, self._shade.size = (self.x, self.y - dp(1.5)), self.size
        self._fill.pos, self._fill.size = self.pos, self.size
        self._fill_c.rgba = T.MIST if self.state == "down" else T.WHITE
        self.icon.center = self.center

    def show(self, on: bool):
        self.opacity = 1 if on else 0
        self.disabled = not on


class Dots(BoxLayout):
    """Page dots under the dashboards; tap to switch."""

    def __init__(self, count: int, on_pick: Callable[[int], None], **kw):
        super().__init__(size_hint=(None, None), height=dp(18), spacing=dp(6), **kw)
        self.on_pick = on_pick
        self.items = []
        for i in range(count):
            d = DotButton(index=i)
            d.bind(on_release=lambda x: self.on_pick(x.index))
            self.items.append(d)
            self.add_widget(d)
        self.bind(minimum_width=self.setter("width"))
        self.select(0)

    def select(self, i: int):
        for d in self.items:
            d.on = d.index == i
            d.width = dp(20) if d.on else dp(6)


class DotButton(ButtonBehavior, Widget):
    index = NumericProperty(0)
    on = BooleanProperty(False)

    def __init__(self, **kw):
        super().__init__(size_hint=(None, 1), width=dp(6), **kw)
        self.bind(pos=self._draw, size=self._draw, on=self._draw)

    def _draw(self, *_):
        self.canvas.clear()
        with self.canvas:
            Color(rgba=T.EMERALD if self.on else (0.80, 0.82, 0.80, 1))
            y = self.center_y - dp(3)
            RoundedRectangle(pos=(self.x, y), size=(self.width, dp(6)), radius=[dp(3)])


# ------------------------------------------------------------------ bar chart
class BarChart(BoxLayout):
    """White-on-green bars; tapping one selects it (on_pick(index or None))."""

    def __init__(self, values, labels, selected, on_pick, short_amount, future=None, **kw):
        super().__init__(spacing=dp(6), size_hint_y=None, height=dp(118), **kw)
        top = max([float(v) for v in values] + [0])
        for i, v in enumerate(values):
            col = BarColumn(index=i, frac=(float(v) / top if top else 0), on=i == selected, text=labels[i],
                            value_text=short_amount(v) if i == selected else "",
                            dim=bool(future and future[i]))
            col.bind(on_release=lambda c: on_pick(c.index))
            self.add_widget(col)


class BarColumn(ButtonBehavior, Widget):
    index = NumericProperty(0)
    frac = NumericProperty(0)
    on = BooleanProperty(False)
    dim = BooleanProperty(False)
    text = StringProperty("")
    value_text = StringProperty("")

    def __init__(self, **kw):
        super().__init__(**kw)
        self._lbl = Label(text=self.text, font_size=sp(10.5), bold=self.on,
                          color=(1, 1, 1, 1) if self.on else (1, 1, 1, 0.72))
        self._val = Label(text=self.value_text, font_size=sp(9.5), bold=True, color=T.NIGHT)
        self.add_widget(self._lbl)
        self.add_widget(self._val)
        self.bind(pos=self._draw, size=self._draw)

    def collide_point(self, x, y):
        """Only the bar itself (and its day label) answers a touch, not the empty space above it.
        Very short bars (a ₹0 day) keep a finger-sized target."""
        if not (self.x - dp(2) <= x <= self.right + dp(2)):
            return False
        bar_top = self.y + dp(18) + dp(5) + getattr(self, "_bar_h", dp(4))
        return self.y <= y <= max(bar_top + dp(6), self.y + dp(18) + dp(5) + dp(26))

    def _draw(self, *_):
        lab_h = dp(18)
        area = self.height - lab_h - dp(5)
        h = max(area * self.frac, dp(24) if self.on else dp(4)) if self.frac or self.on else dp(4)
        self._bar_h = h
        self.canvas.before.clear()
        with self.canvas.before:
            Color(rgba=(1, 1, 1, 1) if self.on else (1, 1, 1, 0.12 if self.dim else 0.28))
            RoundedRectangle(pos=(self.x, self.y + lab_h + dp(5)), size=(self.width, h), radius=[dp(8)])
        self._lbl.pos, self._lbl.size = (self.x - dp(6), self.y), (self.width + dp(12), lab_h)
        self._lbl.text_size = self._lbl.size
        self._lbl.halign = "center"
        self._val.pos = (self.x - dp(6), self.y + lab_h + dp(5) + h - dp(18))
        self._val.size = (self.width + dp(12), dp(16))


# ------------------------------------------------------------------ donut
class Donut(Widget):
    """Ring of category shares; segments = [(colour, fraction), ...]; optional text in the middle."""
    segments = ListProperty([])
    ring = NumericProperty(dp(20))

    def __init__(self, middle: list[tuple[str, float, tuple]] | None = None, **kw):
        super().__init__(**kw)
        self.middle = []
        for text, size, colour in middle or []:
            lbl = Label(text=text, markup=True, font_size=size, color=colour, halign="center")
            self.add_widget(lbl)
            self.middle.append(lbl)
        self.bind(pos=self._draw, size=self._draw, segments=self._draw)

    def _draw(self, *_):
        self.canvas.before.clear()
        r = min(self.width, self.height) / 2 - self.ring / 2 - dp(2)
        cx, cy = self.center
        with self.canvas.before:
            Color(rgba=T.TRACK)
            Line(circle=(cx, cy, r), width=self.ring / 2)
            start = 0.0
            for colour, frac in self.segments:
                sweep = 360 * frac
                if sweep >= 1.5:
                    Color(rgba=colour)
                    Line(circle=(cx, cy, r, start + 0.8, start + sweep - 0.8), width=self.ring / 2, cap="none")
                start += sweep
        # stack the middle text around the centre
        heights = [lbl.font_size * 1.3 for lbl in self.middle]
        y = cy + sum(heights) / 2
        for lbl, h in zip(self.middle, heights):
            y -= h
            lbl.size = (self.width, h)
            lbl.text_size = lbl.size
            lbl.valign = "middle"
            lbl.pos = (self.x, y)


# ------------------------------------------------------------------ split bar
class SplitBar(Widget):
    """UPI vs Cash share (History summary)."""
    parts = ListProperty([])          # [(colour, fraction), ...]

    def __init__(self, **kw):
        super().__init__(size_hint_y=None, height=dp(7), **kw)
        self.bind(pos=self._draw, size=self._draw, parts=self._draw)

    def _draw(self, *_):
        self.canvas.clear()
        with self.canvas:
            Color(rgba=T.TRACK)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(4)])
            x = self.x
            for colour, frac in self.parts:
                w = self.width * frac
                if w > 0:
                    Color(rgba=colour)
                    RoundedRectangle(pos=(x, self.y), size=(w, self.height), radius=[dp(4)])
                x += w


class Track(Widget):
    """Thin progress track (category share, budget)."""
    frac = NumericProperty(0)
    tint = ColorProperty(T.EMERALD)
    back = ColorProperty(T.TRACK)

    def __init__(self, **kw):
        kw.setdefault("height", dp(5))
        super().__init__(size_hint_y=None, **kw)
        self.bind(pos=self._draw, size=self._draw, frac=self._draw)

    def _draw(self, *_):
        self.canvas.clear()
        with self.canvas:
            Color(rgba=self.back)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[self.height / 2])
            if self.frac > 0:
                Color(rgba=self.tint)
                RoundedRectangle(pos=self.pos, size=(max(self.height, self.width * min(1, self.frac)), self.height),
                                 radius=[self.height / 2])


# ------------------------------------------------------------------ bottom bar
class BottomBar(FloatLayout):
    """Home · History · (+) · Insights · Settings. Only the bar and the + button take touches."""
    active = StringProperty("home")
    BAR_H = dp(72)

    def __init__(self, active: str, on_tab: Callable[[str], None], on_add: Callable[[], None], **kw):
        super().__init__(size_hint=(1, None), height=self.BAR_H + dp(26), active=active, **kw)
        self.on_tab, self.on_add = on_tab, on_add
        self.tabs: dict[str, TabButton] = {}
        self.bar = BoxLayout(size_hint=(1, None), height=self.BAR_H, pos_hint={"x": 0, "y": 0},
                             padding=[dp(6), dp(4), dp(6), dp(8)])
        with self.bar.canvas.before:
            Color(rgba=(1, 1, 1, 0.97))
            self._bg = Rectangle()
            Color(rgba=T.LINE)
            self._line = Line(width=1)
        self.bar.bind(pos=self._move, size=self._move)
        for key, text, name in (("home", "Home", "home"), ("history", "History", "history"), ("", "", ""),
                                ("insights", "Insights", "insights"), ("settings", "Settings", "settings")):
            if not key:
                self.bar.add_widget(Widget(size_hint_x=None, width=dp(76)))
                continue
            t = TabButton(key=key, text=text, name=name, on=key == active)
            t.bind(on_release=lambda b: self.on_tab(b.key))
            self.tabs[key] = t
            self.bar.add_widget(t)
        self.add_widget(self.bar)
        self.fab = Fab()
        self.fab.bind(on_release=lambda *_: self.on_add())
        self.add_widget(self.fab)
        self.bind(pos=self._place, size=self._place)

    def _move(self, *_):
        self._bg.pos, self._bg.size = self.bar.pos, self.bar.size
        self._line.points = [self.bar.x, self.bar.top, self.bar.right, self.bar.top]

    def _place(self, *_):
        self.fab.center_x = self.center_x
        self.fab.y = self.y + self.BAR_H - dp(30)

    def on_touch_down(self, touch):
        if self.fab.collide_point(*touch.pos):
            return self.fab.on_touch_down(touch)
        if self.bar.collide_point(*touch.pos):
            return self.bar.on_touch_down(touch)
        return False                      # the clear area above the bar: let it through


class Fab(ButtonBehavior, AnchorLayout):
    """The round-cornered + button (keeps the + centred by layout)."""

    def __init__(self, **kw):
        super().__init__(size_hint=(None, None), size=(dp(58), dp(58)), anchor_x="center", anchor_y="center", **kw)
        self.plus = Icon(name="plus", px=dp(28), tint=T.WHITE)
        self.add_widget(self.plus)
        self.bind(pos=self._draw, size=self._draw, state=self._draw)

    def _draw(self, *_):
        self.canvas.before.clear()
        with self.canvas.before:
            Color(rgba=T.IVORY)
            RoundedRectangle(pos=(self.x - dp(5), self.y - dp(5)), size=(self.width + dp(10), self.height + dp(10)),
                             radius=[dp(24)])
            Color(rgba=T.DEEP if self.state == "down" else T.EMERALD)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(20)])


class TabButton(ButtonBehavior, BoxLayout):
    key = StringProperty("")
    text = StringProperty("")
    name = StringProperty("")
    on = BooleanProperty(False)

    def __init__(self, **kw):
        super().__init__(orientation="vertical", spacing=dp(2), padding=[0, dp(4), 0, 0], **kw)
        tint = T.EMERALD if self.on else T.INK3
        self.pill = Widget(size_hint=(None, None), size=(dp(48), dp(28)))
        holder = BoxLayout(size_hint_y=None, height=dp(28))
        holder.add_widget(Widget())
        holder.add_widget(self.pill)
        holder.add_widget(Widget())
        self.icon = Icon(name=self.name, px=dp(21), tint=tint)
        self.pill.add_widget(self.icon)
        self.add_widget(holder)
        self.add_widget(Label(text=self.text, font_size=sp(11), bold=True, color=tint, size_hint_y=None,
                              height=dp(16)))
        self.pill.bind(pos=self._draw, size=self._draw)

    def _draw(self, *_):
        self.pill.canvas.before.clear()
        if self.on:
            with self.pill.canvas.before:
                Color(rgba=T.MIST)
                RoundedRectangle(pos=self.pill.pos, size=self.pill.size, radius=[dp(14)])
        self.icon.center = self.pill.center


# ------------------------------------------------------------------ rows, tips, fields
class SettingRow(ButtonBehavior, BoxLayout):
    """[tile] Title / subtitle ........ value  >"""

    def __init__(self, icon_name: str, title: str, subtitle: str = "", value: str = "", chevron: bool = True,
                 right=None, tile_colour=None, **kw):
        h = dp(64) if subtitle else dp(56)
        super().__init__(size_hint_y=None, height=h, padding=[dp(14), dp(8)], spacing=dp(12), **kw)
        self.divider = False
        if icon_name:
            hold = AnchorLayout(size_hint_x=None, width=dp(34))
            hold.add_widget(IconTile(name=icon_name, color=tile_colour or T.EMERALD, box=dp(34), px=dp(18),
                                     radius=dp(11)))
            self.add_widget(hold)
        texts = BoxLayout(orientation="vertical")
        t = Label(text=title, bold=True, color=T.INK, font_size=sp(14.5), halign="left", markup=True,
                  valign="bottom" if subtitle else "middle", shorten=True)
        t.bind(size=lambda w, v: setattr(w, "text_size", v))
        texts.add_widget(t)
        if subtitle:
            st = Label(text=subtitle, color=T.INK2, font_size=sp(12.5), halign="left", valign="top", shorten=True,
                       markup=True)
            st.bind(size=lambda w, v: setattr(w, "text_size", v))
            texts.add_widget(st)
        self.add_widget(texts)
        if value:
            v = Label(text=value, color=T.INK2, font_size=sp(13), size_hint_x=None, halign="right", valign="middle",
                      markup=True)
            v.bind(texture_size=lambda w, s: setattr(w, "width", min(s[0], dp(150))))
            v.bind(size=lambda w, s: setattr(w, "text_size", s))
            self.add_widget(v)
        if right is not None:
            hold = AnchorLayout(size_hint_x=None, width=right.width, anchor_x="right")
            hold.add_widget(right)
            self.add_widget(hold)
        if chevron:
            hold = AnchorLayout(size_hint_x=None, width=dp(18))
            hold.add_widget(Icon(name="right", px=dp(16), tint=T.INK3))
            self.add_widget(hold)
        self.bind(pos=self._draw, size=self._draw, state=self._draw)

    def _draw(self, *_):
        self.canvas.before.clear()
        with self.canvas.before:
            if self.state == "down":
                Color(rgba=T.TINT)
                Rectangle(pos=self.pos, size=self.size)
            if self.divider:
                Color(rgba=T.DIVIDER)
                Line(points=[self.x + dp(14), self.top, self.right - dp(14), self.top], width=1)


def list_card(rows) -> Box:
    """White card holding rows separated by thin lines."""
    c = Box(bg=T.WHITE, border=T.LINE, orientation="vertical", size_hint_y=None, padding=[0, dp(4)])
    c.bind(minimum_height=c.setter("height"))
    for i, r in enumerate(rows):
        if i and hasattr(r, "divider"):
            r.divider = True
            if hasattr(r, "_draw"):
                r._draw()
        c.add_widget(r)
    return c


class Tip(ButtonBehavior, Box):
    """Soft tinted strip with an icon: hints and warnings on Home."""

    def __init__(self, icon_name: str, text: str, tone: str = "tint", **kw):
        bg, ink, line = {"tint": (T.TINT, T.INK2, (0.79, 0.85, 0.82, 1)),
                         "warn": (T.AMBER_BG, T.AMBER_INK, (0.93, 0.85, 0.66, 1)),
                         "danger": (T.DANGER_BG, T.DANGER, T.DANGER_LINE)}[tone]
        super().__init__(bg=bg, border=line, radius=dp(16), size_hint_y=None, padding=[dp(12), dp(10)],
                         spacing=dp(10), **kw)
        hold = AnchorLayout(size_hint_x=None, width=dp(30))
        tile = Box(bg=T.WHITE, radius=dp(10), size_hint=(None, None), size=(dp(30), dp(30)))
        anchor = AnchorLayout()
        anchor.add_widget(Icon(name=icon_name, px=dp(16), tint=T.EMERALD if tone == "tint" else ink))
        tile.add_widget(anchor)
        hold.add_widget(tile)
        self.add_widget(hold)
        self.lbl = label(text, size=T.FONT_SM, color=ink)
        self.add_widget(self.lbl)
        self.lbl.bind(height=lambda *_: setattr(self, "height", max(dp(50), self.lbl.height + dp(20))))
        self.height = dp(50)


def empty_state(icon_name: str, title: str, text: str = "", action=None) -> Box:
    c = Box(bg=T.WHITE, border=T.LINE, radius=dp(22), orientation="vertical", size_hint_y=None,
            padding=[dp(20), dp(26)], spacing=dp(6))
    c.bind(minimum_height=c.setter("height"))
    hold = AnchorLayout(size_hint_y=None, height=dp(70))
    hold.add_widget(IconTile(name=icon_name, color=T.EMERALD, box=dp(64), px=dp(30), radius=dp(22)))
    c.add_widget(hold)
    c.add_widget(label(f"[b]{title}[/b]", size=sp(15), halign="center"))
    if text:
        c.add_widget(label(text, size=T.FONT_SM, color=T.INK2, halign="center"))
    if action is not None:
        c.add_widget(spacer(dp(4)))
        c.add_widget(action)
    return c


def section_head(title: str, link: str = "", on_link=None, right_text: str = "") -> BoxLayout:
    row = BoxLayout(size_hint_y=None, height=dp(30), padding=[dp(2), 0])
    t = Label(text=f"[b]{title}[/b]", markup=True, color=T.INK, font_size=sp(15), halign="left", valign="middle")
    t.bind(size=lambda w, v: setattr(w, "text_size", v))
    row.add_widget(t)
    if link:
        a = LinkLabel(text=f"[b]{link}[/b]", markup=True, color=T.EMERALD, font_size=sp(13), size_hint_x=None,
                      width=dp(80), halign="right", valign="middle")
        a.bind(size=lambda w, v: setattr(w, "text_size", v))
        if on_link:
            a.bind(on_release=lambda *_: on_link())
        row.add_widget(a)
    elif right_text:
        r = Label(text=right_text, color=T.INK2, font_size=sp(12.5), size_hint_x=None, width=dp(140),
                  halign="right", valign="middle")
        r.bind(size=lambda w, v: setattr(w, "text_size", v))
        row.add_widget(r)
    return row


class LinkLabel(ButtonBehavior, Label):
    pass


def overline(left: str, right: str = "") -> BoxLayout:
    """'YESTERDAY · FRI, 18 DEC ............ ₹470' (day headers)."""
    row = BoxLayout(size_hint_y=None, height=dp(30), padding=[dp(4), 0])
    a = Label(text=f"[b]{left.upper()}[/b]", markup=True, color=T.INK2, font_size=sp(12), halign="left",
              valign="bottom")
    a.bind(size=lambda w, v: setattr(w, "text_size", v))
    row.add_widget(a)
    if right:
        b = Label(text=f"[b]{right}[/b]", markup=True, color=T.INK2, font_size=sp(12), halign="right",
                  valign="bottom", size_hint_x=None, width=dp(120))
        b.bind(size=lambda w, v: setattr(w, "text_size", v))
        row.add_widget(b)
    return row


def soft_input(hint: str = "", text: str = "", caption: str = "", **kw):
    """The design's ivory field: small caption above, borderless text. Returns (box, TextInput)."""
    from kivy.uix.textinput import TextInput

    box = Box(bg=T.IVORY, radius=dp(14), orientation="vertical", size_hint_y=None,
              padding=[dp(14), dp(8), dp(14), dp(6)], spacing=0)
    if caption:
        box.add_widget(label(caption, size=sp(11.5), color=T.INK2))
    max_len = kw.pop("max_len", None)
    ti = TextInput(text=text, hint_text=hint, multiline=False, size_hint_y=None, height=dp(30),
                   background_normal="", background_active="", background_color=(0, 0, 0, 0),
                   foreground_color=T.INK, hint_text_color=T.INK3, cursor_color=T.EMERALD,
                   font_size=sp(15), padding=[0, dp(4), 0, dp(4)], write_tab=False, **kw)
    if max_len:
        ti.bind(text=lambda w, v: setattr(w, "text", v[:max_len]) if len(v) > max_len else None)
    box.add_widget(ti)
    box.height = dp(30) + (dp(40) if caption else dp(14))
    return box, ti


class SearchBox(Box):
    """White search field with a clear (x) button."""

    def __init__(self, on_text, hint: str = "Search payments", **kw):
        from kivy.uix.textinput import TextInput

        super().__init__(bg=T.WHITE, border=T.LINE, radius=dp(14), size_hint_y=None, height=dp(46),
                         padding=[dp(14), 0, dp(6), 0], spacing=dp(8), **kw)
        hold = AnchorLayout(size_hint_x=None, width=dp(20))
        hold.add_widget(Icon(name="search", px=dp(18), tint=T.INK3))
        self.add_widget(hold)
        self.input = TextInput(hint_text=hint, multiline=False, background_normal="", background_active="",
                               background_color=(0, 0, 0, 0), foreground_color=T.INK, hint_text_color=T.INK3,
                               cursor_color=T.EMERALD, font_size=sp(14), padding=[0, dp(13), 0, 0])
        self.add_widget(self.input)
        self.clear = IconButton(name="x", box=dp(34), px=dp(16), tint=T.INK3, outlined=False)
        self.clear.bind(on_release=lambda *_: setattr(self.input, "text", ""))
        hold2 = AnchorLayout(size_hint_x=None, width=dp(34))
        hold2.add_widget(self.clear)
        self.add_widget(hold2)
        self.input.bind(text=lambda w, v: (setattr(self.clear, "opacity", 1 if v else 0), on_text(v)))
        self.clear.opacity = 0


def sheet_head(title: str, on_close=None, right=None) -> BoxLayout:
    """Grab handle + 'Title ........ [x]' at the top of a sheet."""
    col = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(56), spacing=dp(6))
    grab = AnchorLayout(size_hint_y=None, height=dp(10))
    g = Widget(size_hint=(None, None), size=(dp(40), dp(4)))
    with g.canvas:
        Color(rgba=(0.84, 0.87, 0.86, 1))
        rr = RoundedRectangle(radius=[dp(2)], pos=g.pos, size=g.size)
    g.bind(pos=lambda w, v: setattr(rr, "pos", v), size=lambda w, v: setattr(rr, "size", v))
    grab.add_widget(g)
    col.add_widget(grab)
    row = BoxLayout(size_hint_y=None, height=dp(38))
    t = Label(text=f"[b]{title}[/b]", markup=True, color=T.INK, font_size=sp(18), halign="left", valign="middle")
    t.bind(size=lambda w, v: setattr(w, "text_size", v))
    row.add_widget(t)
    if right is not None:
        row.add_widget(right)
    if on_close is not None:
        x = IconButton(name="x", box=dp(34), px=dp(16))
        x.bind(on_release=lambda *_: on_close())
        hold = AnchorLayout(size_hint_x=None, width=dp(36))
        hold.add_widget(x)
        row.add_widget(hold)
    col.add_widget(row)
    return col
