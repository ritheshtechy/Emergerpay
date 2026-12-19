"""'What was this for?' bottom sheet (FR-16, FR-17, FR-18, section 8)."""

from __future__ import annotations

from typing import Callable

from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.stacklayout import StackLayout
from kivy.utils import escape_markup as esc
from kivy.utils import get_color_from_hex

from ..core.upi import format_inr
from . import theme as T
from .i18n import _
from .screens import app, field, muted, txt
from .widgets import AppButton, BottomSheet, Chip, secondary


class CategorySheet(BottomSheet):
    def __init__(self, payment_id: int, on_done: Callable[[bool], None] | None = None, **kw):
        super().__init__(auto_dismiss=False, **kw)
        self.payment_id = payment_id
        self.on_done = on_done
        a = app()
        self.p = a.db.get_payment(payment_id)
        self.exp = a.db.get_expense(payment_id)
        self.sug = a.svc.suggest_categories(payment_id)
        self._closed = False
        # Open "More" straight away if the current category is not among the top chips.
        cur = self.exp.category_id if self.exp else None
        self.show_more = cur is not None and all(c.id != cur for c in self.sug.chips)

        self.box = BoxLayout(orientation="vertical", padding=[dp(18), dp(18), dp(18), dp(12)], spacing=dp(10),
                             size_hint_y=None)
        self.box.bind(minimum_height=self.box.setter("height"))
        self.box.bind(height=lambda *_: setattr(self, "content_height", self.box.height))
        self.note = field(_("Note (optional)"), text=self.exp.note if self.exp else "", max_len=50)
        self.tags = field("Tags, comma separated", text=", ".join(self.exp.tags) if self.exp else "", max_len=80)
        cur_cat = a.db.get_category(self.exp.category_id) if self.exp else None
        self.business = self.exp.business_flag if self.exp else bool(cur_cat and cur_cat.business)
        # Scrolls when the expanded category list is taller than the screen.
        sv = ScrollView(do_scroll_x=False, bar_width=dp(3))
        sv.add_widget(self.box)
        self.add_widget(sv)
        self.render()

    def render(self):
        b = self.box
        b.clear_widgets()
        b.add_widget(txt(f"[b]{_('What was this for?')}[/b]", size=T.FONT_LG))
        b.add_widget(muted(f"{format_inr(self.p.amount)} to {esc(self.p.payee_name or self.p.payee_vpa)}"))
        if self.p.status.is_open:
            b.add_widget(muted("Status not confirmed yet: this will be saved as a draft.", color=T.WARN))
        selected = self.exp.category_id if self.exp else (self.sug.suggested.id if self.sug.suggested else None)
        if self.sug.suggested and not self.exp:
            b.add_widget(muted(f"Suggested: [b]{esc(self.sug.suggested.name)}[/b] · {self.sug.reason}"))
        b.add_widget(muted("Tap a category to save."))

        cats = self.sug.chips + (self.sug.more if self.show_more else [])
        stack = StackLayout(size_hint_y=None, spacing=dp(8))
        stack.bind(minimum_height=stack.setter("height"))
        for c in cats:
            chip = Chip(text=c.name, value=c.id, accent=get_color_from_hex(c.color),
                        state="down" if c.id == selected else "normal")
            chip.bind(on_release=lambda ch: self.save(ch.value))
            stack.add_widget(chip)
        if not self.show_more and self.sug.more:
            more = Chip(text=_("More") + " ...", accent=T.MUTED)
            more.bind(on_release=lambda *_: self._more())
            stack.add_widget(more)
        b.add_widget(stack)
        b.add_widget(self.note)
        b.add_widget(self.tags)
        kind = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(8))
        for label, val in (("Personal", False), ("Business", True)):
            ch = Chip(text=label, group=f"biz{self.payment_id}", allow_no_selection=False, value=val,
                      state="down" if self.business == val else "normal")
            ch.bind(on_release=lambda c: setattr(self, "business", c.value))
            kind.add_widget(ch)
        b.add_widget(kind)
        btns = BoxLayout(size_hint_y=None, height=T.TAP, spacing=dp(10))
        editing = self.exp is not None
        skip = secondary(text="Cancel" if editing else _("Skip"))
        skip.bind(on_release=lambda *_: self.skip())
        btns.add_widget(skip)
        if selected is not None:
            save = AppButton(text=_("Save"))
            save.bind(on_release=lambda *_: self.save(selected))
            btns.add_widget(save)
        b.add_widget(btns)
        if editing and self.exp.category_id is not None:
            clear = AppButton(text="Remove category", bg=(0, 0, 0, 0), fg=T.DANGER, font_size=T.FONT_SM)
            clear.bind(on_release=lambda *_: self.save(None))
            b.add_widget(clear)

    def _more(self):
        self.show_more = True
        self.render()

    def save(self, category_id):
        if self._closed:
            return
        a = app()
        tags = [t.strip() for t in self.tags.text.split(",") if t.strip()]
        cat = a.db.get_category(category_id)
        biz = self.business or bool(cat and cat.business)
        try:
            a.svc.categorize(self.payment_id, category_id, note=self.note.text, tags=tags, business=biz)
        except ValueError as e:
            from .widgets import toast

            toast(str(e))
            return
        self._closed = True
        self.dismiss()
        a.after_categorized(self.payment_id, category_id)
        if self.on_done:
            self.on_done(True)

    def skip(self):
        if self._closed:
            return
        self._closed = True
        app().svc.skip_category(self.payment_id)
        self.dismiss()
        if self.on_done:
            self.on_done(False)
