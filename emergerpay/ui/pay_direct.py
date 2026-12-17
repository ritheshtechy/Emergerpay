"""'Pay directly in your UPI app' — the fallback when a UPI app declines a
payment started by EMerger Pay (Google Pay: "limit exceeded", PhonePe:
"declined for security reasons").

UPI apps restrict payments that other apps hand to them. Opening the UPI
app normally, as if from the home screen, has no such restriction. We
record the payment as pending, copy the UPI ID, open the app; when the user
comes back we ask whether it went through and then let them tag it.
"""

from __future__ import annotations

from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.stacklayout import StackLayout
from kivy.utils import escape_markup as esc

from ..core.upi import format_inr, parse_amount
from . import theme as T
from .screens import app, muted, txt
from .widgets import AppButton, BottomSheet, Card, Chip, secondary, toast


class PayDirectSheet(BottomSheet):
    def __init__(self, **kw):
        super().__init__(auto_dismiss=True, **kw)
        a = app()
        f = a.flow
        p = f.scan.payload
        self.apps = a.platform.installed_upi_apps() or []
        pref = f.upi_app or a.db.get_setting("preferred_upi_app", "") or ""
        self.choice = pref if any(u.key == pref for u in self.apps) else (self.apps[0].key if self.apps else "")

        box = BoxLayout(orientation="vertical", padding=[dp(18), dp(18), dp(18), dp(12)], spacing=dp(10),
                        size_hint_y=None)
        box.bind(minimum_height=box.setter("height"))
        box.bind(height=lambda *_: setattr(self, "content_height", box.height))
        box.add_widget(txt("[b]Pay directly in your UPI app[/b]", size=T.FONT_LG))
        box.add_widget(muted(
            "UPI apps sometimes decline payments started from another app (Google Pay may say the limit was "
            "reached, PhonePe may say declined for security reasons). No money is taken when that happens. "
            "Paying inside the UPI app itself works normally."))

        card = Card()
        card.add_widget(muted("Pay"))
        card.add_widget(txt(f"[b]{format_inr(parse_amount(f.amount_text))}[/b]", size=T.FONT_XL))
        card.add_widget(muted(f"to [b]{esc(p.display_name)}[/b]"))
        card.add_widget(txt(f"UPI ID: [b]{esc(p.pa)}[/b]"))
        copy = secondary(text="Copy UPI ID")
        copy.bind(on_release=lambda *_: self.copy(p.pa))
        card.add_widget(copy)
        box.add_widget(card)

        scan_only = p.is_merchant and a.svc.direct_payment_reason(p) in ("qr_only", "declined_before")
        if scan_only:
            steps = ("[b]How to pay:[/b] in the UPI app tap [b]Scan[/b] and scan this merchant's QR. If you used a "
                     "photo, tap the gallery icon on the scanner and pick the same photo. Paying by UPI ID or "
                     "link isn't allowed for this merchant. Then come back here.")
        else:
            steps = ("[b]How to pay:[/b] in the UPI app scan the same QR (camera, or the gallery icon on the "
                     "scanner for a photo), or choose Pay UPI ID and paste the copied ID. Then come back here.")
        box.add_widget(muted(steps))
        if self.apps:
            box.add_widget(txt("[b]Open[/b]"))
            chips = StackLayout(size_hint_y=None, spacing=dp(8))
            chips.bind(minimum_height=chips.setter("height"))
            for u in self.apps:
                c = Chip(text=u.name, group="directapp", value=u.key, allow_no_selection=False,
                         state="down" if u.key == self.choice else "normal")
                c.bind(on_release=lambda ch: setattr(self, "choice", ch.value))
                chips.add_widget(c)
            box.add_widget(chips)
            go = AppButton(text="Open app" if scan_only else "Copy UPI ID and open app")
            go.bind(on_release=lambda *_: self.go())
            box.add_widget(go)
        else:
            box.add_widget(txt("No UPI app found on this phone.", color=T.DANGER))
        cancel = secondary(text="Cancel")
        cancel.bind(on_release=lambda *_: self.dismiss())
        box.add_widget(cancel)

        sv = ScrollView(do_scroll_x=False, bar_width=dp(3))
        sv.add_widget(box)
        self.add_widget(sv)

    def copy(self, text: str) -> None:
        from kivy.core.clipboard import Clipboard

        try:
            Clipboard.copy(text)
            toast("UPI ID copied")
        except Exception:
            toast(f"Couldn't copy. UPI ID: {text}")

    def go(self) -> None:
        chosen = next((u for u in self.apps if u.key == self.choice), None)
        if chosen is None:
            toast("Choose a UPI app")
            return
        self.dismiss()
        app().pay_directly(chosen)
