"""'Update available' notice."""
from __future__ import annotations

from kivy.app import App
from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView

from ..core.updates import REQUIRED
from . import theme as T
from .widgets import AppButton, secondary


def _label(text, size, color, bold=False):
    w = Label(text=text, font_size=size, color=color, bold=bold, markup=True, halign="left",
              valign="top", size_hint_y=None)
    w.bind(width=lambda *_: setattr(w, "text_size", (w.width, None)),
           texture_size=lambda *_: setattr(w, "height", w.texture_size[1]))
    return w


class UpdatePopup(ModalView):
    """Optional: 'Later' or 'Download update'. Required: can't be closed until updated."""

    def __init__(self, release, current: str, status: str, **kw):
        super().__init__(auto_dismiss=False, size_hint=(0.9, None), background="",
                         background_color=(0, 0, 0, 0.6), **kw)
        self.release, self.required = release, status == REQUIRED
        box = BoxLayout(orientation="vertical", spacing=dp(12), padding=dp(20), size_hint_y=None)
        box.bind(minimum_height=box.setter("height"))
        with box.canvas.before:
            Color(rgba=(1, 1, 1, 1))
            bg = RoundedRectangle(radius=[dp(18)])
        box.bind(pos=lambda w, p: setattr(bg, "pos", p), size=lambda w, s: setattr(bg, "size", s))

        title = "Please update EMerger" if self.required else "Update available"
        box.add_widget(_label(f"[b]{title}[/b]", T.FONT_LG, T.INK))
        size = f" · about {release.size_mb} MB" if release.size_mb else ""
        box.add_widget(_label(f"Version {release.latest} is ready (you have {current}){size}.",
                              T.FONT, T.MUTED))
        if release.notes:
            from kivy.utils import escape_markup

            box.add_widget(_label(f"[b]What's new[/b]\n{escape_markup(release.notes)}", T.FONT_SM, T.INK))
        if self.required:
            box.add_widget(_label("This version is no longer supported. Download the update to keep "
                                  "using EMerger. Your expenses are kept.", T.FONT_SM, T.DANGER))
        else:
            box.add_widget(_label("Install it over this version: your expenses are kept.", T.FONT_SM, T.MUTED))

        row = BoxLayout(size_hint_y=None, height=T.TAP, spacing=dp(10))
        if not self.required:
            later = secondary(text="Later")
            later.bind(on_release=lambda *_: self.dismiss())
            row.add_widget(later)
        get = AppButton(text="Download update")
        get.bind(on_release=lambda *_: self.download())
        row.add_widget(get)
        box.add_widget(row)
        self.add_widget(box)
        box.bind(height=lambda *_: setattr(self, "height", box.height))

    def download(self):
        App.get_running_app().platform.open_url(self.release.apk_url)
        if not self.required:
            self.dismiss()

    def skip(self):  # Android back button
        if not self.required:
            self.dismiss()
