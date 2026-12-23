"""Picking a category: your top six as picture tiles, then More and + New.

Used by Add from receipt, Cash expense and the category sheet, and by Settings › Categories.
The top six are simply the first six in your order (Settings › Categories).
"""
from __future__ import annotations

from typing import Callable

from kivy.graphics import Color, Line, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty, StringProperty
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout

from ..core.categories import COLOUR_CHOICES, ICON_CHOICES, TOP_COUNT
from . import kit as K
from . import theme as T
from .widgets import AppButton, BottomSheet, confirm_dialog, danger_button, toast

MORE_GREY = (0.42, 0.45, 0.50, 1)


def _app():
    from kivy.app import App

    return App.get_running_app()


def category_picker(selected: int | None, on_pick: Callable[[int], None],
                    on_new: Callable[[], None] | None = None) -> GridLayout:
    """[top 6 tiles] [More] [+ New]: two rows of four.

    A category chosen from More shows on the More tile (highlighted), so the top six never move."""
    a = _app()
    top = a.db.top_categories(TOP_COUNT)
    grid = GridLayout(cols=4, spacing=dp(8), size_hint_y=None)
    grid.bind(minimum_height=grid.setter("height"))
    for cat in top:
        icon_name, colour, short = T.cat_style(cat)
        t = K.CatTile(name=icon_name, label=short, color=colour, on=cat.id == selected, value=cat.id)
        t.bind(on_release=lambda tile: on_pick(tile.value))
        grid.add_widget(t)
    chosen = None
    if selected is not None and all(c.id != selected for c in top):
        chosen = a.db.get_category(selected)
    if chosen is not None:
        icon_name, colour, short = T.cat_style(chosen)
        more = K.CatTile(name=icon_name, label=short, color=colour, on=True, value=chosen.id)
    else:
        more = K.CatTile(name="dots", label="More", color=MORE_GREY)
    more.bind(on_release=lambda *_: MoreSheet(selected, on_pick).open())
    grid.add_widget(more)
    new = K.CatTile(name="plus", label="New", color=T.EMERALD)
    new.bind(on_release=lambda *_: (on_new or (lambda: CategoryEditor(on_saved=lambda c: on_pick(c.id)).open()))())
    grid.add_widget(new)
    return grid


class MoreSheet(BottomSheet):
    """Every other category as picture tiles; tap one to use it."""

    def __init__(self, selected, on_pick, **kw):
        super().__init__(auto_dismiss=True, **kw)
        from kivy.uix.scrollview import ScrollView

        self.selected, self.on_pick = selected, on_pick
        self.box = BoxLayout(orientation="vertical", padding=[dp(18), dp(8), dp(18), dp(18)], spacing=dp(10),
                             size_hint_y=None)
        self.box.bind(minimum_height=self.box.setter("height"))
        self.box.bind(height=lambda *_: setattr(self, "content_height", self.box.height))
        sv = ScrollView(do_scroll_x=False, bar_width=0)
        sv.add_widget(self.box)
        self.add_widget(sv)
        self.render()

    def skip(self):
        self.dismiss()

    def render(self):
        a = _app()
        b = self.box
        b.clear_widgets()
        b.add_widget(K.sheet_head("More categories", on_close=self.dismiss))
        rest = a.db.list_categories()[TOP_COUNT:]
        grid = GridLayout(cols=4, spacing=dp(8), size_hint_y=None)
        grid.bind(minimum_height=grid.setter("height"))
        for cat in rest:
            icon_name, colour, short = T.cat_style(cat)
            t = K.CatTile(name=icon_name, label=short, color=colour, on=cat.id == self.selected, value=cat.id)
            t.bind(on_release=lambda tile: self._pick(tile.value))
            grid.add_widget(t)
        new = K.CatTile(name="plus", label="New", color=T.EMERALD)
        new.bind(on_release=lambda *_: CategoryEditor(on_saved=lambda c: self._pick(c.id)).open())
        grid.add_widget(new)
        b.add_widget(grid)
        from kivy.core.window import Window
        from kivy.uix.modalview import ModalView

        # Over a receipt or cash entry, leaving for Settings would hide it: just say where to go.
        others = [w for w in Window.children if isinstance(w, ModalView) and w is not self]
        if others:
            b.add_widget(K.small("To edit, delete or reorder categories: Settings › Preferences › Categories."))
        else:
            manage = K.LinkLabel(text="[b]Edit, delete or reorder categories[/b]", markup=True, color=T.EMERALD,
                                 font_size=sp(13), size_hint_y=None, height=dp(40))
            manage.bind(on_release=lambda *_: (self.dismiss(), a.go("categories")))
            b.add_widget(manage)

    def _pick(self, cid):
        self.dismiss()
        self.on_pick(cid)


class ChoiceTile(ButtonBehavior, AnchorLayout):
    """A picture (or colour) to choose for a category; ringed when chosen."""
    on = BooleanProperty(False)
    value = StringProperty("")

    def __init__(self, colour, icon_name: str = "", **kw):
        super().__init__(size_hint=(None, None), size=(dp(46), dp(46)), **kw)
        self.colour = colour
        if icon_name:
            self.add_widget(K.Icon(name=icon_name, px=dp(21), tint=colour))
        self.filled = not icon_name
        self.bind(pos=self._draw, size=self._draw, on=self._draw)
        self._draw()

    def _draw(self, *_):
        self.canvas.before.clear()
        with self.canvas.before:
            Color(rgba=self.colour if self.filled else T.soft(self.colour, 0.14))
            RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(14)])
            if self.on:
                Color(rgba=T.INK)
                Line(rounded_rectangle=(self.x - dp(3), self.y - dp(3), self.width + dp(6), self.height + dp(6),
                                        dp(16)), width=dp(1.6))


class CategoryEditor(BottomSheet):
    """New category, or edit one: name, picture, colour, personal/business; delete."""

    def __init__(self, cat=None, on_saved: Callable | None = None, **kw):
        super().__init__(auto_dismiss=True, **kw)
        from kivy.uix.scrollview import ScrollView

        self.cat, self.on_saved = cat, on_saved
        icon_name, colour, _short = T.cat_style(cat) if cat else ("tag", T.hx(COLOUR_CHOICES[0]), "")
        self.icon = icon_name if icon_name in ICON_CHOICES else "tag"
        self.colour = (cat.color if cat and cat.color.startswith("#") else
                       COLOUR_CHOICES[len(_app().db.list_categories(include_hidden=True)) % len(COLOUR_CHOICES)])
        if cat and cat.color not in COLOUR_CHOICES:
            self.colour = "#" + "".join(f"{int(v * 255):02X}" for v in colour[:3])
        self.business = bool(cat and cat.business)
        self.name_box, self.name_in = K.soft_input("e.g. Tea, Petrol, Rent", caption="Name", max_len=30,
                                                   text=cat.name if cat else "")
        self.box = BoxLayout(orientation="vertical", padding=[dp(18), dp(8), dp(18), dp(18)], spacing=dp(12),
                             size_hint_y=None)
        self.box.bind(minimum_height=self.box.setter("height"))
        self.box.bind(height=lambda *_: setattr(self, "content_height", self.box.height))
        sv = ScrollView(do_scroll_x=False, bar_width=0)
        sv.add_widget(self.box)
        self.add_widget(sv)
        self.render()

    def skip(self):
        self.dismiss()

    def render(self):
        from .screens import detached

        b = self.box
        b.clear_widgets()
        b.add_widget(K.sheet_head("Edit category" if self.cat else "New category", on_close=self.dismiss))
        preview = BoxLayout(size_hint_y=None, height=dp(64), spacing=dp(12))
        hold = AnchorLayout(size_hint_x=None, width=dp(56))
        hold.add_widget(K.IconTile(name=self.icon, color=T.hx(self.colour), box=dp(52), px=dp(26), radius=dp(16)))
        preview.add_widget(hold)
        preview.add_widget(detached(self.name_box))
        b.add_widget(preview)
        b.add_widget(K.label("[b]Picture[/b]", size=sp(13.5)))
        icons = GridLayout(cols=6, spacing=dp(8), size_hint_y=None, padding=[dp(3), dp(3)])
        icons.bind(minimum_height=icons.setter("height"))
        for name in ICON_CHOICES:
            t = ChoiceTile(T.hx(self.colour), name, on=name == self.icon, value=name)
            t.bind(on_release=lambda w: self._set("icon", w.value))
            icons.add_widget(t)
        b.add_widget(icons)
        b.add_widget(K.label("[b]Colour[/b]", size=sp(13.5)))
        colours = GridLayout(cols=6, spacing=dp(8), size_hint_y=None, padding=[dp(3), dp(3)])
        colours.bind(minimum_height=colours.setter("height"))
        for hexv in COLOUR_CHOICES:
            t = ChoiceTile(T.hx(hexv), on=hexv.upper() == self.colour.upper(), value=hexv)
            t.bind(on_release=lambda w: self._set("colour", w.value))
            colours.add_widget(t)
        b.add_widget(colours)
        kind = K.Seg([("personal", "Personal"), ("business", "Business")],
                     "business" if self.business else "personal", lambda v: self._set("business", v == "business"))
        b.add_widget(kind)
        save = AppButton(text="Save" if self.cat else "Add category")
        save.bind(on_release=lambda *_: self.save())
        b.add_widget(save)
        if self.cat:
            delete = danger_button(text="Delete category")
            delete.bind(on_release=lambda *_: confirm_dialog(
                "Delete this category?", "Past expenses keep it. Adding the same name again brings it back.",
                self.delete, yes="Delete", danger=True))
            b.add_widget(delete)

    def _set(self, attr, value):
        setattr(self, attr, value)
        self.render()

    def save(self):
        a = _app()
        try:
            if self.cat is None:
                cat = a.svc.add_category(self.name_in.text, icon=self.icon, color=self.colour,
                                         business=self.business)
            else:
                cat = a.svc.edit_category(self.cat.id, self.name_in.text, icon=self.icon, color=self.colour,
                                          business=self.business)
        except ValueError as e:
            toast(str(e))
            return
        self.dismiss()
        toast(f"Saved '{cat.name}'")
        if self.on_saved:
            self.on_saved(cat)

    def delete(self):
        a = _app()
        try:
            a.svc.remove_category(self.cat.id)
        except ValueError as e:
            toast(str(e))
            return
        self.dismiss()
        toast(f"Deleted '{self.cat.name}'")
        if self.on_saved:
            self.on_saved(None)
