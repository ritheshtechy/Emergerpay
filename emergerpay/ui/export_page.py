"""Settings › Data › Export: pick dates (Day / Range / Month / Year, colour-coded weeks, typed dates)
and save a CSV or an A4 PDF statement."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from kivy.graphics import Color, Ellipse, Rectangle, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty, ObjectProperty
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label

from ..core import daterange as DR
from ..core.insights import PAID
from . import kit as K
from . import theme as T
from .screens import BaseScreen, app
from .widgets import AppButton, secondary, toast


def _rgb(h: str, a: float = 1.0):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)) + (a,)


# W1..W6: label colour and the soft row colour behind that week
WEEK_COLOURS = [(_rgb("2e8b73"), _rgb("e6f1ed")), (_rgb("c9a25b"), _rgb("fbf1de")), (_rgb("5b7fd1"), _rgb("e8eefb")),
                (_rgb("b45c8b"), _rgb("f6e6ef")), (_rgb("8a948f"), _rgb("efefef")), (_rgb("3f9aa8"), _rgb("e3f2f4"))]
RANGE_BAND = (T.EMERALD[0], T.EMERALD[1], T.EMERALD[2], 0.16)


class DayCell(ButtonBehavior, Label):
    """One day in the calendar: a dark circle on the first/last day, a band for the days between."""
    day = ObjectProperty(None)
    edge = BooleanProperty(False)      # first or last day of the range
    inside = BooleanProperty(False)    # between them
    other = BooleanProperty(False)     # belongs to the next / previous month

    def __init__(self, **kw):
        super().__init__(font_size=sp(13.5), **kw)
        self.bind(pos=self._draw, size=self._draw, edge=self._draw, inside=self._draw, other=self._draw)

    def _draw(self, *_):
        self.color = T.WHITE if self.edge else ((0.76, 0.79, 0.78, 1) if self.other else T.INK)
        self.bold = self.edge
        self.canvas.before.clear()
        with self.canvas.before:
            if self.inside or self.edge:
                Color(rgba=RANGE_BAND)
                Rectangle(pos=(self.x, self.center_y - dp(14)), size=(self.width, dp(28)))
            if self.edge:
                r = dp(15)
                Color(rgba=T.EMERALD)
                Ellipse(pos=(self.center_x - r, self.center_y - r), size=(2 * r, 2 * r))


class WeekRow(BoxLayout):
    def __init__(self, bg, **kw):
        super().__init__(size_hint_y=None, height=dp(38), **kw)
        with self.canvas.before:
            Color(rgba=bg)
            self._bg = RoundedRectangle(radius=[dp(10)])
        self.bind(pos=self._move, size=self._move)

    def _move(self, *_):
        self._bg.pos, self._bg.size = (self.x, self.y + dp(2)), (self.width, self.height - dp(4))


class WeekTag(ButtonBehavior, AnchorLayout):
    """'W2' chip at the start of a week row; tap to pick that week."""

    def __init__(self, text, colour, **kw):
        super().__init__(size_hint_x=None, width=dp(40), **kw)
        chip = K.Box(bg=colour, radius=dp(7), size_hint=(None, None), size=(dp(30), dp(20)))
        a = AnchorLayout()
        a.add_widget(Label(text=f"[b]{text}[/b]", markup=True, font_size=sp(10.5), color=T.WHITE))
        chip.add_widget(a)
        self.add_widget(chip)


class GridCell(ButtonBehavior, Label):
    """Month or year tile."""
    on = BooleanProperty(False)

    def __init__(self, **kw):
        super().__init__(font_size=sp(14), size_hint_y=None, height=dp(46), **kw)
        self.bind(pos=self._draw, size=self._draw, on=self._draw)

    def _draw(self, *_):
        self.color = T.WHITE if self.on else T.INK
        self.bold = self.on
        self.canvas.before.clear()
        with self.canvas.before:
            Color(rgba=T.EMERALD if self.on else T.IVORY)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(11)])


class ExportPage(BaseScreen):
    title = "Export"
    back = True
    ads = False

    def __init__(self, **kw):
        super().__init__(**kw)
        today = date.today()
        self.mode = "range"
        self.rng: DR.Range = DR.quick("this_month", today)
        self.anchor: date | None = None          # first tap of a range
        self.view = (today.year, today.month)    # month shown in the calendar
        self.view_year = today.year              # year shown in the Month tab
        self.from_box, self.from_in = K.soft_input("DD/MM/YYYY", caption="From", max_len=10)
        self.to_box, self.to_in = K.soft_input("DD/MM/YYYY", caption="To", max_len=10)
        for box in (self.from_box, self.to_box):
            box.bg, box.border = T.WHITE, T.LINE
        for ti, which in ((self.from_in, 0), (self.to_in, 1)):
            ti.input_type = "datetime"
            ti.bind(on_text_validate=lambda w, i=which: self._typed(i),
                    focus=lambda w, f, i=which: None if f else self._typed(i))

    def on_pre_enter(self, *a):
        self.anchor = None
        super().on_pre_enter(*a)

    # ------------------------------------------------------------ picking
    def set_range(self, rng: DR.Range, show: bool = True):
        self.rng = DR.ordered(*rng)
        if show:
            self.view = (self.rng[0].year, self.rng[0].month)
            self.view_year = self.rng[0].year
        self.refresh()

    def _mode(self, mode):
        self.mode, self.anchor = mode, None
        if mode == "day":
            self.rng = (self.rng[1], self.rng[1])
        self.refresh()

    def _tap_day(self, day: date):
        if self.mode == "day":
            self.set_range((day, day), show=False)
        elif self.anchor is None:
            self.anchor = day
            self.set_range((day, day), show=False)
        else:
            first, self.anchor = self.anchor, None
            self.set_range((first, day), show=False)
        if day.month != self.view[1]:
            self.view = (day.year, day.month)
            self.refresh()

    def _tap_week(self, week: list[date]):
        self.mode, self.anchor = "range", None
        self.set_range((week[0], week[-1]), show=False)

    def _tap_month(self, month: int):
        y = self.view_year
        if self.anchor is None:
            self.anchor = date(y, month, 1)
            self.set_range(DR.month_range(y, month), show=False)
        else:
            a, self.anchor = self.anchor, None
            self.set_range(DR.months_range(a.year, a.month, y, month), show=False)

    def _tap_year(self, year: int):
        if self.anchor is None:
            self.anchor = date(year, 1, 1)
            self.set_range(DR.year_range(year), show=False)
        else:
            a, self.anchor = self.anchor, None
            self.set_range(DR.year_range(a.year, year), show=False)

    def _typed(self, which: int):
        ti = (self.from_in, self.to_in)[which]
        if ti.text.strip() == DR.typed(self.rng[which]):
            return
        try:
            day = DR.parse_typed(ti.text)
        except ValueError as e:
            toast(str(e))
            ti.text = DR.typed(self.rng[which])
            return
        a, b = self.rng
        self.mode, self.anchor = "range", None
        self.set_range((day, b) if which == 0 else (a, day))

    def _shift(self, d: int):
        y, m = self.view
        m += d
        y, m = (y - 1, 12) if m < 1 else ((y + 1, 1) if m > 12 else (y, m))
        self.view = (y, m)
        self.refresh()

    # ------------------------------------------------------------ drawing
    def refresh(self):
        b = self.body
        b.clear_widgets()
        b.add_widget(K.Seg([("day", "Day"), ("range", "Range"), ("month", "Month"), ("year", "Year")], self.mode,
                           self._mode))
        if self.mode in ("day", "range"):
            row = BoxLayout(size_hint_y=None, height=self.from_box.height, spacing=dp(8))
            for box in (self.from_box, self.to_box):
                if box.parent is not None:
                    box.parent.remove_widget(box)
                row.add_widget(box)
            self.from_in.text, self.to_in.text = DR.typed(self.rng[0]), DR.typed(self.rng[1])
            if self.mode == "day":
                self.to_box.opacity, self.to_box.disabled = 0.4, True
            else:
                self.to_box.opacity, self.to_box.disabled = 1, False
            b.add_widget(row)
            b.add_widget(self._calendar())
        elif self.mode == "month":
            b.add_widget(self._months())
        else:
            b.add_widget(self._years())
        chips = BoxLayout(size_hint_y=None, height=dp(34), spacing=dp(6))
        today = date.today()
        for key, text in (("this_week", "This week"), ("this_month", "This month"), ("last_month", "Last month"),
                          ("this_year", "This year")):
            rng = DR.quick(key, today)
            p = K.pill(text, on=rng == self.rng)
            p.bind(on_release=lambda w, r=rng: self.set_range(r))
            chips.add_widget(p)
        b.add_widget(chips)
        b.add_widget(K.label(self._summary(), size=sp(13), color=T.INK2, halign="center"))
        csv = secondary(text="CSV")
        csv.bind(on_release=lambda *_: app().export_range("csv", self.rng))
        pdf = AppButton(text="Export PDF")
        pdf.bind(on_release=lambda *_: app().export_range("pdf", self.rng))
        self.set_footer(csv, pdf)
        csv.size_hint_x, pdf.size_hint_x = 1, 1.6

    def _summary(self) -> str:
        a, b = self.rng
        start, end = DR.bounds(self.rng)
        pays = app().db.list_payments(statuses=PAID, date_from=start, date_to=end)
        total = sum((p.amount for p in pays), Decimal("0"))
        days = (b - a).days + 1
        hint = "  ·  tap the last day" if self.anchor is not None and self.mode == "range" else ""
        return (f"[b]{DR.describe(self.rng)}[/b] · {days} day{'s' * (days != 1)} · {len(pays)} "
                f"expense{'s' * (len(pays) != 1)} · {K.money(total, decimals=False)}{hint}")

    def _calendar(self) -> K.Box:
        y, m = self.view
        c = K.card(spacing=dp(2), padding=[dp(10), dp(10)])
        head = BoxLayout(size_hint_y=None, height=dp(36), padding=[dp(6), 0])
        head.add_widget(K.label(f"[b]{date(y, m, 1):%B %Y}[/b]", size=sp(16)))
        for name, d in (("left", -1), ("right", 1)):
            btn = K.IconButton(name=name, box=dp(32), px=dp(16))
            btn.bind(on_release=lambda *_, dd=d: self._shift(dd))
            hold = AnchorLayout(size_hint_x=None, width=dp(38))
            hold.add_widget(btn)
            head.add_widget(hold)
        c.add_widget(head)
        names = BoxLayout(size_hint_y=None, height=dp(20))
        names.add_widget(BoxLayout(size_hint_x=None, width=dp(40)))
        for n in "MTWTFSS":
            names.add_widget(Label(text=n, font_size=sp(11), color=T.INK3))
        c.add_widget(names)
        a, b = self.rng
        for i, week in enumerate(DR.month_weeks(y, m)):
            colour, bg = WEEK_COLOURS[i % len(WEEK_COLOURS)]
            row = WeekRow(bg)
            tag = WeekTag(f"W{i + 1}", colour)
            tag.bind(on_release=lambda w, wk=week: self._tap_week(wk))
            row.add_widget(tag)
            for day in week:
                cell = DayCell(text=str(day.day), day=day, other=day.month != m,
                               edge=day in (a, b), inside=a < day < b)
                cell.bind(on_release=lambda w: self._tap_day(w.day))
                row.add_widget(cell)
            c.add_widget(row)
        c.add_widget(K.small("Each week has its own colour. Tap a [b]W[/b] label for that whole week, or tap a "
                             "date and then another for a range." if self.mode == "range" else
                             "Tap a day to export just that day."))
        return c

    def _grid_card(self, title: str, on_shift, cells: list[tuple[str, bool, callable]], help_text: str) -> K.Box:
        c = K.card(spacing=dp(8), padding=[dp(12), dp(10)])
        head = BoxLayout(size_hint_y=None, height=dp(36))
        head.add_widget(K.label(f"[b]{title}[/b]", size=sp(16)))
        if on_shift:
            for name, d in (("left", -1), ("right", 1)):
                btn = K.IconButton(name=name, box=dp(32), px=dp(16))
                btn.bind(on_release=lambda *_, dd=d: on_shift(dd))
                hold = AnchorLayout(size_hint_x=None, width=dp(38))
                hold.add_widget(btn)
                head.add_widget(hold)
        c.add_widget(head)
        g = GridLayout(cols=4, spacing=dp(6), size_hint_y=None)
        g.bind(minimum_height=g.setter("height"))
        for text, on, fn in cells:
            cell = GridCell(text=text, on=on)
            cell.bind(on_release=lambda w, f=fn: f())
            g.add_widget(cell)
        c.add_widget(g)
        c.add_widget(K.small(help_text))
        return c

    def _months(self) -> K.Box:
        y = self.view_year
        a, b = self.rng
        cells = []
        for mo in range(1, 13):
            first, last = DR.month_range(y, mo)
            cells.append((f"{date(y, mo, 1):%b}", a <= first and last <= b, lambda mo=mo: self._tap_month(mo)))

        def shift(d):
            self.view_year += d
            self.refresh()
        return self._grid_card(str(y), shift, cells, "Tap one month, or tap a second one for a range (Nov – Dec).")

    def _years(self) -> K.Box:
        a, b = self.rng
        this = date.today().year
        pays = app().db.list_payments()
        first = min((p.initiated_at.year for p in pays if p.initiated_at), default=this)
        years = list(range(min(first, this - 3), this + 1))
        cells = [(str(yr), a <= date(yr, 1, 1) and date(yr, 12, 31) <= b, lambda yr=yr: self._tap_year(yr))
                 for yr in years]
        return self._grid_card("Years", None, cells, "Tap one year, or tap a second one for a range.")


EXPORT_SCREENS = {"export_page": ExportPage}
