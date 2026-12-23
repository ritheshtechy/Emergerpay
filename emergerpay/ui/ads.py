"""The myjobhunter.in ads: a slim banner at the top of every page and a daily popup."""
from __future__ import annotations

import weakref

from kivy.app import App
from kivy.clock import Clock
from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView

from . import theme as T
from .widgets import AppButton

_banners: "weakref.WeakSet[AdBanner]" = weakref.WeakSet()
BANNER_MAX_HEIGHT = dp(64)


def app():
    return App.get_running_app()


def refresh_banners() -> None:
    """New ads downloaded: show them on every page."""
    for b in list(_banners):
        b.update()


class AdImage(ButtonBehavior, Image):
    pass


def count(what: str) -> None:
    """Today's ad counts (sent with the profile's daily counts; see core/profile.FIELDS)."""
    a = app()
    if a is None or getattr(a, "db", None) is None:
        return
    try:
        from ..core import profile

        profile.count(a.db, what)
    except Exception:  # noqa: BLE001 - counting must never break the ad
        pass


class AdBanner(BoxLayout):
    """Slim ad strip under the page title. Taps open the ad's link."""

    def __init__(self, **kw):
        super().__init__(size_hint_y=None, height=0, padding=[dp(12), dp(6), dp(12), 0], **kw)
        self.image = AdImage(fit_mode="contain")
        self.image.bind(on_release=lambda *_: self.open())
        self.add_widget(self.image)
        self.link = ""
        self._source = None
        self.bind(width=lambda *_: self._fit())
        self.image.bind(texture_size=lambda *_: self._fit())
        _banners.add(self)
        self.update()

    def update(self) -> None:
        a = app()
        ad = a.ads.current().banner if a and getattr(a, "ads", None) and a.ads.current().enabled else None
        if ad is None:
            self.link, self.opacity, self.height, self.disabled = "", 0, 0, True
            return
        self.link, self.opacity, self.disabled = ad.link, 1, False
        if ad.image == self._source:
            self.image.reload()           # same file, new picture
        else:
            self._source = self.image.source = ad.image
        self._fit()

    def _fit(self) -> None:
        if self.disabled:
            return
        tw, th = self.image.texture_size
        width = self.width - dp(24)
        h = width * th / tw if tw and th else dp(52)
        self.height = min(BANNER_MAX_HEIGHT, max(dp(36), h)) + dp(6)

    @property
    def showing(self) -> bool:
        return bool(self.link) and not self.disabled and self.opacity > 0

    def seen(self) -> None:
        """The page with this banner came on screen: one banner view."""
        if self.showing:
            count("banner_views")

    def open(self) -> None:
        if self.link:
            count("banner_clicks")
            app().platform.open_url(self.link)


class AdPopup(ModalView):
    """Once a day: the popup ad. It can be closed after a countdown (10 s by default)."""

    def __init__(self, ad, seconds: int = 10, **kw):
        super().__init__(auto_dismiss=False, size_hint=(0.88, None), background_color=(0, 0, 0, 0.6),
                         background="", **kw)
        self.ad = ad
        self.left = max(0, int(seconds))
        box = BoxLayout(orientation="vertical", spacing=dp(8), padding=dp(10))
        with box.canvas.before:
            Color(rgba=(1, 1, 1, 1))
            bg = RoundedRectangle(radius=[dp(16)])
        box.bind(pos=lambda w, p: setattr(bg, "pos", p), size=lambda w, s: setattr(bg, "size", s))

        top = BoxLayout(size_hint_y=None, height=dp(40))
        tag = Label(text="[b]Ad[/b] · myjobhunter.in", markup=True, color=T.MUTED,
                    font_size=T.FONT_SM, halign="left", valign="middle")
        tag.bind(size=lambda w, sz: setattr(w, "text_size", sz))
        top.add_widget(tag)
        self.close_btn = AppButton(text="", size_hint_x=None, width=dp(130), height=dp(38),
                                   font_size=T.FONT_SM)
        self.close_btn.bind(on_release=lambda *_: self.close())
        top.add_widget(self.close_btn)
        box.add_widget(top)

        self.image = AdImage(source=ad.image, fit_mode="contain")
        self.image.bind(on_release=lambda *_: self._open_link())
        holder = AnchorLayout()
        holder.add_widget(self.image)
        box.add_widget(holder)
        self.add_widget(box)
        self.bind(width=lambda *_: self._fit())
        self.image.bind(texture_size=lambda *_: self._fit())
        self._tick(0)
        self._ev = Clock.schedule_interval(self._tick, 1) if self.left else None

    def _open_link(self):
        count("popup_clicks")
        app().platform.open_url(self.ad.link)

    def on_open(self):
        count("popup_views")

    def _fit(self):
        tw, th = self.image.texture_size
        w = self.width - dp(20)
        img_h = w * th / tw if tw and th else w * 1.25
        from kivy.core.window import Window

        self.height = min(Window.height * 0.9, img_h + dp(40) + dp(28))

    def _tick(self, dt):
        if dt:
            self.left = max(0, self.left - 1)
        b = self.close_btn
        if self.left:
            # Not "disabled" (that paints it grey): close() ignores taps until 0.
            b.text = f"Close in {self.left}"
            b.bg, b.fg, b.border = (0, 0, 0, 0), T.MUTED, T.LINE
        else:
            b.text = "Close"
            b.bg, b.fg, b.border = T.BRAND, T.WHITE, (0, 0, 0, 0)
            if getattr(self, "_ev", None) is not None:
                self._ev.cancel()
                self._ev = None
        return True

    def close(self):
        if self.left:
            return
        self.dismiss()

    def skip(self):  # Android back: only once the countdown is over
        self.close()
