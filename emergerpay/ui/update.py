"""'Update available' notice."""
from __future__ import annotations

import threading

from kivy.app import App
from kivy.clock import Clock
from kivy.graphics import Color, RoundedRectangle
from kivy.uix.widget import Widget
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


class _Bar(Widget):
    """A thin progress bar (0..1)."""

    def __init__(self, **kw):
        super().__init__(size_hint_y=None, height=dp(8), **kw)
        self.value = 0.0
        with self.canvas:
            Color(rgba=T.MIST)
            self._back = RoundedRectangle(radius=[dp(4)])
            Color(rgba=T.EMERALD)
            self._fill = RoundedRectangle(radius=[dp(4)])
        self.bind(pos=self._draw, size=self._draw)

    def set(self, value: float):
        self.value = max(0.0, min(1.0, value))
        self._draw()

    def _draw(self, *_):
        self._back.pos, self._back.size = self.pos, self.size
        self._fill.pos = self.pos
        self._fill.size = (max(self.height, self.width * self.value), self.height) if self.value > 0 else (0, 0)


class UpdatePopup(ModalView):
    """One tap: 'Update' downloads the new version inside the app, checks it, and opens Android's
    installer (one more tap there). Optional: 'Not now'. Required: can't be closed until updated."""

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

        self.status = _label("", T.FONT_SM, T.MUTED)
        self.status.bind(texture_size=lambda w, v: setattr(w, "height", v[1] if w.text else 0))
        self.bar = _Bar(opacity=0)
        self.progress = BoxLayout(orientation="vertical", spacing=dp(8), size_hint_y=None, height=0)
        self.progress.bind(minimum_height=self.progress.setter("height"))
        self._box = box
        self.row = BoxLayout(size_hint_y=None, height=T.TAP, spacing=dp(10))
        box.add_widget(self.row)
        self.add_widget(box)
        box.bind(height=lambda *_: setattr(self, "height", box.height))
        self._cancel = False
        self._path = None
        self._waiting_permission = False
        self._buttons("start")

    # ------------------------------------------------------------ buttons
    def _buttons(self, state: str):
        row = self.row
        row.clear_widgets()
        if state == "downloading":
            stop = secondary(text="Cancel")
            stop.bind(on_release=lambda *_: self.cancel())
            row.add_widget(stop)
            return
        if not self.required:
            later = secondary(text="Not now")
            later.bind(on_release=lambda *_: self.dismiss())
            row.add_widget(later)
        if state == "failed":
            web = secondary(text="Use browser")
            web.bind(on_release=lambda *_: self.browser())
            row.add_widget(web)
        label = {"start": "Update", "install": "Install", "failed": "Try again"}.get(state, "Update")
        go = AppButton(text=label)
        go.bind(on_release=lambda *_: self.update() if state != "install" else self.install())
        row.add_widget(go)

    def _say(self, text: str, colour=None):
        self.status.text = text
        self.status.color = colour or T.MUTED
        self._show_progress(bool(text) or self.bar.opacity > 0)

    def _show_progress(self, show: bool):
        """The bar and status line take no room until there is something to show."""
        p = self.progress
        if show and p.parent is None:
            p.add_widget(self.bar)
            p.add_widget(self.status)
            self._box.add_widget(p, index=1)        # just above the buttons
        elif not show and p.parent is not None:
            p.clear_widgets()
            self._box.remove_widget(p)

    # ------------------------------------------------------------ actions
    def update(self):
        a = App.get_running_app()
        if not getattr(a.platform, "can_install_updates", False):
            self.browser()
            return
        from ..core import apk_update

        cache = a.platform.cache_dir()
        dest = apk_update.apk_path(cache, self.release.latest)
        apk_update.remove_old(cache, keep=dest)
        self._cancel = False
        self.bar.opacity = 1
        self.bar.set(0)
        self._say("Downloading the update…")
        self._buttons("downloading")

        def progress(done, total):
            mb = done / 1_000_000
            text = (f"Downloading… {mb:.1f} of {total / 1_000_000:.0f} MB" if total
                    else f"Downloading… {mb:.1f} MB")
            Clock.schedule_once(lambda dt: (self.bar.set(done / total if total else 0.5), self._say(text)), 0)

        def work():
            try:
                path = apk_update.download(self.release.apk_url, dest, self.release.apk_sha256, progress,
                                           cancelled=lambda: self._cancel)
                Clock.schedule_once(lambda dt: self._downloaded(str(path)), 0)
            except apk_update.Cancelled:
                Clock.schedule_once(lambda dt: self._stopped(), 0)
            except ValueError as e:
                msg = str(e)
                Clock.schedule_once(lambda dt: self._failed(msg), 0)
            except Exception:  # noqa: BLE001 - offline, server error...
                Clock.schedule_once(lambda dt: self._failed(
                    "Couldn't download the update. Check your internet and try again."), 0)

        threading.Thread(target=work, daemon=True).start()

    def _downloaded(self, path: str):
        self._path = path
        self.bar.set(1)
        self._say("Downloaded and checked. Tap Install on the next screen.", T.EMERALD)
        self._buttons("install")
        self.install()

    def install(self):
        if not self._path:
            self.update()
            return
        result = App.get_running_app().platform.install_apk(self._path)
        if result == "need_permission":
            self._waiting_permission = True
            self._say("One time only: turn on [b]Allow from this source[/b] for EMerger, then come back. "
                      "The update continues by itself.", T.INK)
        elif result == "started":
            self._waiting_permission = False
            self._say("Tap [b]Install[/b] on Android's screen. Your expenses are kept.", T.EMERALD)
        else:
            self._failed("Couldn't open the installer.")

    def resumed(self):
        """Back from Android's settings (the 'install apps' switch): carry on."""
        if self._waiting_permission and self._path:
            self._waiting_permission = False
            self.install()

    def cancel(self):
        self._cancel = True

    def _stopped(self):
        self.bar.opacity = 0
        self._say("")
        self._buttons("start")

    def _failed(self, message: str):
        self.bar.opacity = 0
        self._say(message, T.DANGER)
        self._buttons("failed")

    def browser(self):
        App.get_running_app().platform.open_url(self.release.apk_url)
        if not self.required:
            self.dismiss()

    def download(self):          # older name, kept for callers
        self.update()

    def on_open(self):
        App.get_running_app()._update_popup = self

    def on_dismiss(self):
        self._cancel = True
        a = App.get_running_app()
        if getattr(a, "_update_popup", None) is self:
            a._update_popup = None

    def skip(self):  # Android back button
        if not self.required:
            self.dismiss()
