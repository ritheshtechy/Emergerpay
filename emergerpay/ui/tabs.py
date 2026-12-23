"""The four main tabs of the 0.0.2 design: Home, History, Insights, Settings."""
from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, timedelta
from decimal import Decimal

from kivy.clock import Clock
from kivy.metrics import dp, sp
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.widget import Widget
from kivy.utils import escape_markup as esc

from ..core.insights import (PAID, all_time_total, compare_bar, month_bounds, month_key, monthly_budget,
                             monthly_summary, shift_month, spend_series)
from . import kit as K
from . import theme as T
from .i18n import _
from .screens import BaseScreen, app, payment_row
from .widgets import AppButton


def _short(v) -> str:
    """₹2.1k-style labels inside the bars."""
    v = float(v)
    if v >= 100000:
        return f"₹{v / 100000:.1f}L".replace(".0L", "L")
    if v >= 1000:
        return f"₹{v / 1000:.{0 if v >= 10000 else 1}f}k".replace(".0k", "k")
    return f"₹{v:.0f}"


def _rs(v) -> str:
    return K.money(v, decimals=False)


# ======================================================================= home
class HomeScreen(BaseScreen):
    title = "EMerger"
    back = False
    nav = True
    tab = "home"
    logo = True

    def __init__(self, **kw):
        super().__init__(**kw)
        self.slide = 0
        self.period = "day"
        self.bar: int | None = None
        self.top_month = 0          # months back for "Top spends"
        search = K.IconButton(name="search", px=dp(19))
        search.bind(on_release=lambda *_: app().open_search())
        self.header.set_actions(search)

    def refresh(self):
        a = app()
        b = self.body
        b.clear_widgets()
        for tip in self._tips():
            b.add_widget(tip)
        self.carousel = K.SmoothCarousel(size_hint=(1, 1), pos_hint={"x": 0, "y": 0})
        for build in (self._dash_total, self._dash_bars, self._dash_top):
            self.carousel.add_widget(build())
        self.carousel.index = self.slide
        self.dots = K.Dots(3, self._go_slide)
        self.dots.select(self.slide)
        self.carousel.bind(index=lambda c, i: self._on_slide(i))
        # card with a round arrow on each side edge; tap to go to the previous / next dashboard
        deck = FloatLayout(size_hint_y=None, height=dp(268))
        deck.add_widget(self.carousel)
        self.prev_arrow, self.next_arrow = K.SlideArrow("left"), K.SlideArrow("right")
        self.prev_arrow.bind(on_release=lambda *_: self._step(-1))
        self.next_arrow.bind(on_release=lambda *_: self._step(1))
        for arrow in (self.prev_arrow, self.next_arrow):
            deck.add_widget(arrow)

        def place(*_, prev=self.prev_arrow, nxt=self.next_arrow):
            # this deck's own arrows (an older deck from a previous redraw must not move the new ones)
            mid = deck.y + deck.height / 2 - dp(16)
            prev.pos = (deck.x - dp(16), mid)                  # half over the card edge
            nxt.pos = (deck.x + deck.width - dp(17), mid)        # x + width: "right" can lag a layout pass
        deck.bind(pos=place, size=place)
        self.deck = deck
        place()
        self._show_arrows()
        b.add_widget(deck)
        hold = AnchorLayout(size_hint_y=None, height=dp(16))
        hold.add_widget(self.dots)
        b.add_widget(hold)

        b.add_widget(K.section_head(_("Recent expenses"), _("See all"), lambda: a.go("history", root=True)))
        recent = a.db.list_payments(limit=5)
        if recent:
            b.add_widget(K.list_card([payment_row(p, a.open_detail) for p in recent]))
        else:
            b.add_widget(K.empty_state("scan", _("No expenses yet"),
                                       "Share a UPI payment to EMerger, or add a cash expense."))

    # ---------------------------------------------------------------- tips
    def _tips(self):
        a = app()
        out = []
        if a.compromised_warning:
            out.append(K.Tip("alert", "[b]Security warning:[/b] this phone looks rooted. Other apps may be able "
                                      "to read your data.", tone="danger"))
        open_ = a.svc.open_payments()
        if open_:
            t = K.Tip("clock", f"[b]{len(open_)} payment(s)[/b] waiting for a status. Tap to answer.", tone="warn")
            t.bind(on_release=lambda *_: a.ask_status(open_[0].id))
            out.append(t)
        unc = a.svc.uncategorized()
        if unc:
            t = K.Tip("tag", f"[b]{len(unc)} {_('Uncategorized')}[/b]: tap to pick a category so your summary "
                             "is right.")
            t.bind(on_release=lambda *_: a.open_category_sheet(unc[0].id))
            out.append(t)
        return out

    # ---------------------------------------------------------- dashboards
    def _go_slide(self, i):
        i = max(0, min(len(self.carousel.slides) - 1, i))
        self.slide = i
        self.carousel.load_slide(self.carousel.slides[i])

    def _step(self, d):
        self._go_slide((self.carousel.index or 0) + d)

    def _on_slide(self, i):
        self.slide = i or 0
        self.dots.select(self.slide)
        self._show_arrows()

    def _show_arrows(self):
        self.prev_arrow.show(self.slide > 0)
        self.next_arrow.show(self.slide < len(self.carousel.slides) - 1)

    def _dash_total(self):
        a = app()
        now = a.svc.now()
        s = monthly_summary(a.db, month_key(now))
        card = K.HeroCard(spacing=dp(4))
        top = BoxLayout(size_hint_y=None, height=dp(24))
        top.add_widget(K.label(f"{now:%B} spent", size=sp(13), color=(1, 1, 1, 0.82)))
        chip = K.Box(bg=(1, 1, 1, 0.16), radius=dp(11), size_hint=(None, None), height=dp(22), padding=[dp(9), 0])
        cl = Label(text=f"[b]{s.count} expense{'' if s.count == 1 else 's'}[/b]", markup=True,
                   font_size=sp(11.5), color=T.WHITE)
        cl.bind(texture_size=lambda w, v: setattr(chip, "width", v[0] + dp(18)))
        chip.add_widget(cl)
        top.add_widget(AnchorLayout(anchor_x="right", size_hint_x=None, width=dp(120)))
        top.children[0].add_widget(chip)
        card.add_widget(top)
        card.add_widget(Widget())
        card.add_widget(K.label(K.big_money(s.total), size=sp(40), bold=True))
        card.add_widget(Widget())
        # bottom row: personal / business on the left, everything since install on the right
        all_total, _all_n = all_time_total(a.db)
        bottom = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(8))
        split = Label(text=f"Personal {_rs(s.personal_total)} · Business {_rs(s.business_total)}",
                      font_size=sp(12.5), color=(1, 1, 1, 0.82), halign="left", valign="bottom")
        split.bind(size=lambda w, v: setattr(w, "text_size", v))
        bottom.add_widget(split)
        overall = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(112))
        cap = Label(text=_("All time"), font_size=sp(11), color=(1, 1, 1, 0.72), halign="right", valign="bottom")
        cap.bind(size=lambda w, v: setattr(w, "text_size", v))
        amt = Label(text=f"[b]{_rs(all_total)}[/b]", markup=True, font_size=sp(16), color=T.WHITE,
                    halign="right", valign="bottom", shorten=True, shorten_from="right")
        amt.bind(size=lambda w, v: setattr(w, "text_size", v))
        overall.add_widget(cap)
        overall.add_widget(amt)
        self.all_time_label = amt
        bottom.add_widget(overall)
        card.add_widget(bottom)
        limit = monthly_budget(a.db)
        if limit:
            card.add_widget(K.spacer(dp(6)))
            row = BoxLayout(size_hint_y=None, height=dp(18))
            row.add_widget(K.label("Monthly budget", size=sp(12), color=(1, 1, 1, 0.9)))
            row.add_widget(K.label(f"{_rs(s.total)} of {_rs(limit)}", size=sp(12), color=(1, 1, 1, 0.9),
                                   halign="right"))
            card.add_widget(row)
            card.add_widget(K.Track(frac=float(s.total / limit), tint=(0.85, 0.71, 0.42, 1),
                                    back=(1, 1, 1, 0.18), height=dp(8)))
        return _slide(card)

    def _dash_bars(self):
        a = app()
        series = spend_series(a.db, self.period, a.svc.now())
        sel = self.bar if self.bar is not None and self.bar < len(series.values) else None
        card = K.HeroCard(spacing=dp(6))
        top = BoxLayout(size_hint_y=None, height=dp(50), spacing=dp(8))
        left = BoxLayout(orientation="vertical")
        left.add_widget(K.label(series.full[sel] if sel is not None else series.title, size=sp(12),
                                color=(1, 1, 1, 0.8)))
        amount = series.values[sel] if sel is not None else series.total
        left.add_widget(K.label(f"[b]{_rs(amount)}[/b]", size=sp(26), color=T.WHITE))
        top.add_widget(left)
        seg = K.Seg([("day", "Daily"), ("week", "Weekly"), ("month", "Monthly")], self.period, self._pick_period,
                    dark=True, height=dp(30), size_hint_x=None, width=dp(186))
        hold = AnchorLayout(size_hint_x=None, width=dp(186), anchor_y="top")
        hold.add_widget(seg)
        top.add_widget(hold)
        card.add_widget(top)
        card.add_widget(K.BarChart(series.values, series.labels, sel, self._pick_bar, _short, series.future))
        row = BoxLayout(size_hint_y=None, height=dp(34), spacing=dp(8))
        if sel is None:
            text, way = "Tap a bar to compare it with the one before.", ""
        else:
            text, way = compare_bar(series, sel)
            text = text.replace(series.names[sel], f"[b]{series.names[sel]}[/b]", 1)
            text = text.replace(" higher ", " [b]higher[/b] ").replace(" lower ", " [b]lower[/b] ")
        tile_col = {"up": (0.94, 0.80, 0.51, 1), "down": (0.61, 0.91, 0.77, 1)}.get(way, T.WHITE)
        tile = K.Box(bg=(1, 1, 1, 0.14), radius=dp(8), size_hint=(None, None), size=(dp(24), dp(24)))
        anchor = AnchorLayout()
        anchor.add_widget(K.Icon(name={"up": "trend_up", "down": "trend_down"}.get(way, "info"), px=dp(14),
                                 tint=tile_col))
        tile.add_widget(anchor)
        hold = AnchorLayout(size_hint_x=None, width=dp(24))
        hold.add_widget(tile)
        row.add_widget(hold)
        row.add_widget(K.label(text, size=sp(11.5), color=(1, 1, 1, 0.88)))
        card.add_widget(row)
        return _slide(card)

    def _pick_period(self, period):
        self.period, self.bar = period, None
        self._redraw_slide(1)

    def _pick_bar(self, i):
        """Tap a bar: show its amount. Tap the same bar again: hide it."""
        self.bar = None if i == self.bar else i
        self._redraw_slide(1)

    def _redraw_slide(self, i):
        """Redraw just one dashboard (a tap must answer at once, not rebuild the whole screen)."""
        build = (self._dash_total, self._dash_bars, self._dash_top)[i]
        self.slide = i
        self.carousel.replace_slide(i, build())

    def _dash_top(self):
        a = app()
        month = shift_month(month_key(a.svc.now()), -self.top_month)
        s = monthly_summary(a.db, month, top_n=3)
        card = K.HeroCard(spacing=dp(10))
        top = BoxLayout(size_hint_y=None, height=dp(28))
        top.add_widget(K.label("[b]Top spends[/b]", size=sp(15), color=T.WHITE))
        nav = BoxLayout(size_hint_x=None, width=dp(130), spacing=dp(2))
        prev = K.IconButton(name="left", box=dp(26), px=dp(14), tint=T.WHITE, bg=(1, 1, 1, 0.14), outlined=False)
        prev.bind(on_release=lambda *_: self._shift_top(1))
        nxt = K.IconButton(name="right", box=dp(26), px=dp(14), tint=T.WHITE, bg=(1, 1, 1, 0.14), outlined=False,
                           disabled=self.top_month == 0, opacity=0.3 if self.top_month == 0 else 1)
        nxt.bind(on_release=lambda *_: self._shift_top(-1))
        start = month_bounds(month)[0]
        nav.add_widget(AnchorLayout(size_hint_x=None, width=dp(28)))
        nav.children[0].add_widget(prev)
        nav.add_widget(Label(text=f"[b]{start:%b %Y}[/b]", markup=True, font_size=sp(12), color=T.WHITE))
        nav.add_widget(AnchorLayout(size_hint_x=None, width=dp(28)))
        nav.children[0].add_widget(nxt)
        top.add_widget(nav)
        card.add_widget(top)
        cols = BoxLayout(spacing=dp(14))
        cats = [c for c in s.by_category if c.category_id is not None][:3]
        cat_col = BoxLayout(orientation="vertical", spacing=dp(6))
        cat_col.add_widget(K.label("TOP CATEGORIES", size=sp(10.5), color=(1, 1, 1, 0.65), bold=True))
        for i, c in enumerate(cats):
            _icon, colour, _s = T.cat_style(a.db.get_category(c.category_id))
            cat_col.add_widget(_ranked(i + 1, c.name, _rs(c.amount), colour))
        if not cats:
            cat_col.add_widget(K.label("No data yet", size=sp(12), color=(1, 1, 1, 0.6)))
        cat_col.add_widget(Widget())
        pay_col = BoxLayout(orientation="vertical", spacing=dp(6))
        pay_col.add_widget(K.label("TOP PAYEES", size=sp(10.5), color=(1, 1, 1, 0.65), bold=True))
        for i, p in enumerate(s.top_payees[:3]):
            pay_col.add_widget(_ranked(i + 1, p.name, _rs(p.amount), (1, 1, 1, 0.18)))
        if not s.top_payees:
            pay_col.add_widget(K.label("No data yet", size=sp(12), color=(1, 1, 1, 0.6)))
        pay_col.add_widget(Widget())
        cols.add_widget(cat_col)
        cols.add_widget(pay_col)
        card.add_widget(cols)
        return _slide(card)

    def _shift_top(self, d):
        self.top_month = max(0, min(11, self.top_month + d))
        self._redraw_slide(2)

    def _rebuild(self, slide):
        self.slide = slide
        self.refresh()


def _slide(card) -> BoxLayout:
    holder = BoxLayout(padding=[0, 0, dp(1), 0])
    holder.add_widget(card)
    return holder


def _ranked(rank: int, name: str, amount: str, colour) -> BoxLayout:
    row = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(8))
    badge = K.Box(bg=colour, radius=dp(7), size_hint=(None, None), size=(dp(20), dp(20)))
    badge.add_widget(Label(text=f"[b]{rank}[/b]", markup=True, font_size=sp(11), color=T.WHITE))
    hold = AnchorLayout(size_hint_x=None, width=dp(20))
    hold.add_widget(badge)
    row.add_widget(hold)
    col = BoxLayout(orientation="vertical")
    n = Label(text=f"[b]{esc(name)}[/b]", markup=True, font_size=sp(12.5), color=T.WHITE, halign="left",
              valign="bottom", shorten=True)
    n.bind(size=lambda w, v: setattr(w, "text_size", v))
    m = Label(text=amount, font_size=sp(11), color=(1, 1, 1, 0.72), halign="left", valign="top")
    m.bind(size=lambda w, v: setattr(w, "text_size", v))
    col.add_widget(n)
    col.add_widget(m)
    row.add_widget(col)
    return row


# ==================================================================== history
SORTS = OrderedDict([("new", "Newest"), ("old", "Oldest"), ("high", "Highest"), ("low", "Lowest")])


class HistoryScreen(BaseScreen):
    """Summary, live search, quick filters, payments grouped by day."""

    title = "History"
    back = False
    nav = True
    tab = "history"

    def __init__(self, **kw):
        super().__init__(**kw)
        self.f_type = "all"           # all / upi / cash
        self.f_cat: int | None = None
        self.f_uncat = False
        self.f_min: Decimal | None = None
        self.f_max: Decimal | None = None
        self.f_payee: int | None = None
        self.sort = "new"
        self.query = ""
        self._ev = None
        export = K.IconButton(name="export", px=dp(19))
        export.bind(on_release=lambda *_: app().go("data_page"))
        self.header.set_actions(export)
        row = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(10))
        self.search = K.SearchBox(self._typed)
        row.add_widget(self.search)
        self.filter_btn = K.IconButton(name="filter", box=dp(46), px=dp(19))
        self.filter_btn.bind(on_release=lambda *_: self.open_filters())
        row.add_widget(self.filter_btn)
        self.fixed.add_widget(row)
        self.chips = K.HScroll(height=dp(38))
        self.fixed.add_widget(self.chips)
        self.fixed.add_widget(K.spacer(dp(2)))

    # ------------------------------------------------------------- filters
    @property
    def filtered(self) -> bool:
        return bool(self.f_type != "all" or self.f_cat is not None or self.f_uncat or self.query.strip()
                    or self.f_min is not None or self.f_max is not None or self.f_payee is not None)

    def reset_filters(self):
        self.f_type, self.f_cat, self.f_uncat, self.sort = "all", None, False, "new"
        self.f_min = self.f_max = self.f_payee = None
        self.search.input.text = ""
        self.query = ""

    def _typed(self, text):
        self.query = text
        if self._ev:
            self._ev.cancel()
        self._ev = Clock.schedule_once(lambda dt: self.render_list(), 0.25)

    def payments(self):
        a = app()
        items = a.db.list_payments(search=self.query.strip(), category_id=self.f_cat, uncategorized=self.f_uncat,
                                   min_amount=self.f_min, max_amount=self.f_max, payee_id=self.f_payee, limit=500)
        if self.f_type == "cash":
            items = [p for p in items if p.upi_app == "Cash"]
        elif self.f_type == "upi":
            items = [p for p in items if p.upi_app != "Cash"]
        if self.sort == "old":
            items = list(reversed(items))
        elif self.sort == "high":
            items = sorted(items, key=lambda p: p.amount, reverse=True)
        elif self.sort == "low":
            items = sorted(items, key=lambda p: p.amount)
        return items

    def refresh(self):
        self.render_chips()
        self.render_list()

    def render_chips(self):
        a = app()
        row = self.chips.row
        row.clear_widgets()

        def add(text, on, fn, dot=None):
            c = K.pill(text, on=on, dot=dot)
            c.bind(on_release=lambda *_: (fn(), self.refresh()))
            row.add_widget(c)

        plain = self.f_cat is None and not self.f_uncat
        add("All", self.f_type == "all" and plain, lambda: self._set(type_="all", cat=None))
        add("UPI", self.f_type == "upi" and plain, lambda: self._set(type_="upi", cat=None))
        add("Cash", self.f_type == "cash" and plain, lambda: self._set(type_="cash", cat=None))
        if a.svc.uncategorized() or self.f_uncat:
            add(_("Uncategorized"), self.f_uncat, lambda: self._set(type_="all", cat=None, uncat=not self.f_uncat))
        for cat in a.db.list_categories()[:10]:
            _i, colour, short = T.cat_style(cat)
            add(short, self.f_cat == cat.id, lambda c=cat: self._set(type_="all", cat=None if self.f_cat == c.id
                                                                     else c.id), dot=colour)
        self.filter_btn.dot = self.f_type != "all" or self.f_cat is not None or self.sort != "new" \
            or self.f_min is not None or self.f_max is not None or self.f_uncat

    def _set(self, type_="all", cat=None, uncat=False):
        self.f_type, self.f_cat, self.f_uncat = type_, cat, uncat

    def render_list(self):
        b = self.body
        b.clear_widgets()
        items = self.payments()
        if not items:
            if self.filtered:
                clear = AppButton(text="Clear filters", bg=T.MIST, fg=T.DEEP, size_hint=(None, None),
                                  width=dp(150), height=dp(40))
                clear.bind(on_release=lambda *_: (self.reset_filters(), self.refresh()))
                hold = AnchorLayout(size_hint_y=None, height=dp(44))
                hold.add_widget(clear)
                b.add_widget(K.empty_state("search", "No payments match",
                                           "Try a different search or clear the filters.", hold))
            else:
                b.add_widget(K.empty_state("history", "Nothing here yet",
                                           "Your payments will appear here, grouped by day."))
            return
        b.add_widget(self._summary(items))
        # Rows are built a page at a time (whole days, about 40 rows): building all of a year's
        # rows at once took seconds. More pages load as you scroll near the end.
        self._items, self._next = items, 0
        self._more = None
        self._append_page()
        if not getattr(self, "_scroll_bound", False):
            self._scroll_bound = True
            self.scroller.bind(scroll_y=lambda w, v: self._near_end(v))

    PAGE = 40

    def _near_end(self, scroll_y):
        if scroll_y < 0.15 and getattr(self, "_items", None) and self._next < len(self._items):
            if not getattr(self, "_loading", False):
                self._loading = True
                Clock.schedule_once(lambda dt: self._append_page(), 0)

    def _append_page(self):
        a = app()
        b = self.body
        self._loading = False
        items, start = self._items, self._next
        if start >= len(items):
            return
        if self._more is not None and self._more.parent is not None:
            b.remove_widget(self._more)
        end = min(len(items), start + self.PAGE)
        if self.sort in ("new", "old"):
            day_of = lambda p: (p.initiated_at or datetime.min).date()   # noqa: E731
            while end < len(items) and day_of(items[end]) == day_of(items[end - 1]):
                end += 1                                    # finish the day
            days: OrderedDict = OrderedDict()
            for p in items[start:end]:
                days.setdefault(day_of(p), []).append(p)
            today = a.svc.now().date()
            for day, ps in days.items():
                if day == today:
                    head = f"Today · {day:%a, %d %b}"
                elif day == today - timedelta(days=1):
                    head = f"Yesterday · {day:%a, %d %b}"
                else:
                    head = f"{day:%a, %d %b}" if day.year == today.year else f"{day:%a, %d %b %Y}"
                total = sum((p.amount for p in ps if p.status in PAID), Decimal("0"))
                b.add_widget(K.overline(head, _rs(total)))
                b.add_widget(K.list_card([payment_row(p, a.open_detail) for p in ps]))
        else:
            if start == 0:
                b.add_widget(K.overline("Highest first" if self.sort == "high" else "Lowest first",
                                        f"{len(items)} payments"))
            b.add_widget(K.list_card([payment_row(p, a.open_detail, with_date=True) for p in items[start:end]]))
        self._next = end
        if end < len(items):
            self._more = K.LinkLabel(text=f"[b]Show more ({len(items) - end})[/b]", markup=True, color=T.EMERALD,
                                     font_size=sp(13.5), size_hint_y=None, height=dp(44))
            self._more.bind(on_release=lambda *_: self._append_page())
            b.add_widget(self._more)

    def _summary(self, items):
        paid = [p for p in items if p.status in PAID]
        total = sum((p.amount for p in paid), Decimal("0"))
        cash = sum((p.amount for p in paid if p.upi_app == "Cash"), Decimal("0"))
        upi = total - cash
        c = K.card(spacing=dp(6), padding=[dp(16), dp(14)])
        top = BoxLayout(size_hint_y=None, height=dp(50))
        left = BoxLayout(orientation="vertical")
        left.add_widget(K.small("Matching payments" if self.filtered else "All payments"))
        left.add_widget(K.label(f"[b]{K.money(total)}[/b]", size=sp(24)))
        top.add_widget(left)
        top.add_widget(K.label(f"{len(items)} payment{'' if len(items) == 1 else 's'}", size=sp(12.5),
                               color=T.INK2, halign="right", size_hint_x=None, width=dp(110)))
        c.add_widget(top)
        bar = K.SplitBar(parts=[(T.EMERALD, float(upi / total) if total else 0),
                                (T.GOLD, float(cash / total) if total else 0)])
        c.add_widget(bar)
        c.add_widget(K.label(f"[color=0e5a4d]•[/color] UPI [b]{_rs(upi)}[/b]      "
                             f"[color=c9a25b]•[/color] Cash [b]{_rs(cash)}[/b]", size=sp(11.5), color=T.INK2))
        return c

    def open_filters(self):
        from .sheets import FilterSheet

        FilterSheet(self).open()

    def focus_search(self):
        Clock.schedule_once(lambda dt: setattr(self.search.input, "focus", True), 0.3)


# =================================================================== insights
class InsightsScreen(BaseScreen):
    """Donut, takeaway, categories ranked, for Personal or Business."""

    title = "Insights"
    back = False
    nav = True
    tab = "insights"

    def __init__(self, **kw):
        super().__init__(**kw)
        self.month = None
        self.scope = "personal"
        export = K.IconButton(name="export", px=dp(19))
        export.bind(on_release=lambda *_: app().go("data_page"))
        self.header.set_actions(export)

    def refresh(self):
        a = app()
        now_month = month_key(a.svc.now())
        self.month = self.month or now_month
        b = self.body
        b.clear_widgets()
        nav = BoxLayout(size_hint_y=None, height=dp(44))
        prev = K.IconButton(name="left", box=dp(40), px=dp(18))
        prev.bind(on_release=lambda *_: self._shift(-1))
        nxt = K.IconButton(name="right", box=dp(40), px=dp(18), disabled=self.month >= now_month,
                           opacity=0.4 if self.month >= now_month else 1)
        nxt.bind(on_release=lambda *_: self._shift(1))
        nav.add_widget(AnchorLayout(size_hint_x=None, width=dp(40)))
        nav.children[0].add_widget(prev)
        nav.add_widget(Label(text=f"[b]{month_bounds(self.month)[0]:%B %Y}[/b]", markup=True, color=T.INK,
                             font_size=sp(16)))
        nav.add_widget(AnchorLayout(size_hint_x=None, width=dp(40)))
        nav.children[0].add_widget(nxt)
        b.add_widget(nav)
        b.add_widget(K.Seg([("personal", "Personal"), ("business", "Business")], self.scope, self._scope))

        rows, total, count = self._breakdown()
        card = K.card(spacing=dp(10))
        donut_box = AnchorLayout(size_hint_y=None, height=dp(184))
        donut = K.Donut(size_hint=(None, None), size=(dp(176), dp(176)),
                        segments=[(colour, float(amt / total)) for _n, amt, _c, colour, _i in rows] if total else [],
                        middle=[("Total spent", sp(12), T.INK2), (f"[b]{_rs(total)}[/b]", sp(22), T.INK),
                                (f"{count} payment{'' if count == 1 else 's'}", sp(12), T.INK2)])
        donut_box.add_widget(donut)
        card.add_widget(donut_box)
        card.add_widget(self._takeaway(rows, total))
        b.add_widget(card)

        b.add_widget(K.section_head("By category"))
        if not rows:
            e = K.card(padding=[dp(20), dp(20)])
            e.add_widget(K.label("No categories yet", size=T.FONT_SM, color=T.INK2, halign="center"))
            b.add_widget(e)
            return
        lines = []
        for name, amt, n, colour, icon_name in rows:
            lines.append(_cat_line(name, amt, float(amt / total) if total else 0, colour, icon_name))
        b.add_widget(K.list_card(lines))

    def _shift(self, d):
        self.month = shift_month(self.month, d)
        self.refresh()

    def _scope(self, scope):
        self.scope = scope
        self.refresh()

    def _breakdown(self):
        """[(name, amount, count, colour, icon)], total, count for the month and scope."""
        a = app()
        start, end = month_bounds(self.month)
        want_business = self.scope == "business"
        by: dict = {}
        total, count = Decimal("0"), 0
        for p in a.db.list_payments(statuses=PAID, date_from=start, date_to=end):
            exp = a.db.get_expense(p.id)
            if bool(exp and exp.business_flag) != want_business:
                continue
            cat = a.db.get_category(p.category_id)
            icon_name, colour, _short = T.cat_style(cat)
            key = cat.name if cat else _("Uncategorized")
            entry = by.setdefault(key, [Decimal("0"), 0, colour, icon_name])
            entry[0] += p.amount
            entry[1] += 1
            total += p.amount
            count += 1
        rows = sorted(((k, v[0], v[1], v[2], v[3]) for k, v in by.items()), key=lambda r: r[1], reverse=True)
        return rows, total, count

    def _takeaway(self, rows, total):
        a = app()
        if not rows:
            text = "Add a few expenses and your spending breakdown will show up here."
        else:
            name, amt = rows[0][0], rows[0][1]
            text = f"[b]{esc(name)}[/b] is your biggest spend: {_rs(amt)} ({float(amt / total):.0%})."
            prev = monthly_summary(a.db, shift_month(self.month, -1)).total if self.scope == "personal" else None
            if prev:
                diff = total - prev
                if diff:
                    text += f" That's {_rs(abs(diff))} {'more' if diff > 0 else 'less'} than last month."
        box = K.Box(bg=T.AMBER_BG, radius=dp(18), size_hint_y=None, padding=[dp(14), dp(12)], spacing=dp(12))
        tile = K.Box(bg=T.WHITE, radius=dp(10), size_hint=(None, None), size=(dp(30), dp(30)))
        anchor = AnchorLayout()
        anchor.add_widget(K.Icon(name="bulb", px=dp(17), tint=(0.79, 0.51, 0.06, 1)))
        tile.add_widget(anchor)
        hold = AnchorLayout(size_hint_x=None, width=dp(30), anchor_y="top")
        hold.add_widget(tile)
        box.add_widget(hold)
        lbl = K.label(text, size=sp(13), color=T.AMBER_INK)
        box.add_widget(lbl)
        lbl.bind(height=lambda *_: setattr(box, "height", max(dp(54), lbl.height + dp(24))))
        box.height = dp(54)
        return box


def _cat_line(name, amount, frac, colour, icon_name) -> BoxLayout:
    col = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(58), padding=[dp(14), dp(9)], spacing=dp(6))
    col.divider = False
    top = BoxLayout(size_hint_y=None, height=dp(30), spacing=dp(10))
    hold = AnchorLayout(size_hint_x=None, width=dp(30))
    hold.add_widget(K.IconTile(name=icon_name, color=colour, box=dp(30), px=dp(16), radius=dp(10)))
    top.add_widget(hold)
    n = Label(text=f"[b]{esc(name)}[/b]", markup=True, color=T.INK, font_size=sp(13.5), halign="left",
              valign="middle", shorten=True)
    n.bind(size=lambda w, v: setattr(w, "text_size", v))
    top.add_widget(n)
    top.add_widget(Label(text=f"[b]{_rs(amount)}[/b]", markup=True, color=T.INK, font_size=sp(13.5),
                         size_hint_x=None, width=dp(84), halign="right"))
    top.add_widget(Label(text=f"{frac:.0%}", color=T.INK2, font_size=sp(12), size_hint_x=None, width=dp(36)))
    col.add_widget(top)
    track = BoxLayout(size_hint_y=None, height=dp(5), padding=[dp(40), 0, 0, 0])
    track.add_widget(K.Track(frac=frac, tint=colour))
    col.add_widget(track)
    return col


# =================================================================== settings
class SettingsScreen(BaseScreen):
    """Security, Preferences, Data, About + version at the bottom."""

    title = "Settings"
    back = False
    nav = True
    tab = "settings"

    def refresh(self):
        from .. import __version__

        a = app()
        b = self.body
        b.clear_widgets()
        from ..core import profile as P

        rows = []
        prof = P.load(a.db)
        if prof is not None:
            pr = K.SettingRow("user", f"{esc(prof.name)}", f"Profile · Code {prof.code}")
            pr.bind(on_release=lambda *_: a.go("profile_page"))
            b.add_widget(K.list_card([pr]))
        for icon_name, title, sub, page in (
                ("lock", "Security", "PIN or fingerprint lock, screen privacy", "security_page"),
                ("settings", "Preferences", "Budget, categories, language, reminders", "prefs_page"),
                ("export", "Data", "Export to CSV or PDF, payees, delete", "data_page"),
                ("info", "About", "Tutorial, terms, privacy, updates", "about_page")):
            r = K.SettingRow(icon_name, title, sub)
            r.bind(on_release=lambda _r, pg=page: a.go(pg))
            rows.append(r)
        on = a.platform.notifications_enabled()
        if on is not None:                 # Android: can EMerger show notifications?
            n = K.SettingRow("bell", "Notifications",
                             "On: reminders and new versions" if on else "Off: tap to turn on",
                             value="On" if on else "Off", tile_colour=None if on else T.AMBER_INK)
            n.bind(on_release=lambda *_: a.platform.open_notification_settings())
            rows.insert(2, n)
        b.add_widget(K.list_card(rows))
        b.add_widget(K.spacer(dp(18)))
        b.add_widget(K.label(f"EMerger · Version {__version__}", size=sp(12.5), color=T.INK3, halign="center"))
        b.add_widget(K.label("We never ask for your UPI PIN or bank details.", size=sp(11.5), color=T.INK3,
                             halign="center"))

