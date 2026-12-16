"""Desktop stand-in for a real UPI app, so the full flow can be exercised.

It shows what would be sent to the UPI app and lets you pick the response
the app returns. On Android this is never used.
"""

from __future__ import annotations

import secrets
from urllib.parse import parse_qs, urlsplit

from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView

from . import theme as T
from .widgets import AppButton, secondary


class UPISimulator(ModalView):
    def __init__(self, uri: str, app_name: str, on_result, **kw):
        super().__init__(size_hint=(0.92, None), height=dp(470), auto_dismiss=False, background="",
                         background_color=(1, 1, 1, 1), **kw)
        self.on_result = on_result
        q = {k: v[0] for k, v in parse_qs(urlsplit(uri).query).items()}
        self.tr = q.get("tr", "")
        box = BoxLayout(orientation="vertical", padding=dp(18), spacing=dp(10))

        def lbl(text, **k):
            w = Label(text=text, color=k.pop("color", T.INK), markup=True, halign="center",
                      size_hint_y=None, **k)
            w.bind(width=lambda *_: setattr(w, "text_size", (w.width, None)),
                   texture_size=lambda *_: setattr(w, "height", w.texture_size[1]))
            return w

        box.add_widget(lbl(f"[b]{app_name}[/b]  (simulated)", font_size=T.FONT_LG))
        box.add_widget(lbl(f"Paying [b]{q.get('pn', '')}[/b]\n{q.get('pa', '')}", font_size=T.FONT))
        box.add_widget(lbl(f"[b]Rs {q.get('am', '')}[/b]", font_size=T.FONT_XL))
        box.add_widget(lbl(f"Ref {self.tr}   {q.get('tn', '')}", color=T.MUTED, font_size=T.FONT_SM))
        box.add_widget(lbl("Your UPI PIN would be entered here, inside the UPI app.\n"
                           "Choose what the UPI app returns:", color=T.MUTED, font_size=T.FONT_SM))
        for text, kind, style in (
            ("Success", "success", "primary"),
            ("Failure", "failure", "danger"),
            ("Back out (cancel)", "cancel", "secondary"),
            ("No response", "none", "secondary"),
        ):
            if style == "primary":
                b = AppButton(text=text)
            elif style == "danger":
                b = AppButton(text=text, bg=T.DANGER)
            else:
                b = secondary(text=text)
            b.bind(on_release=lambda _b, k=kind: self._finish(k))
            box.add_widget(b)
        self.add_widget(box)

    def _finish(self, kind: str) -> None:
        self.dismiss()
        if kind == "success":
            txn = "SIM" + secrets.token_hex(6).upper()
            self.on_result(f"txnId={txn}&responseCode=00&Status=SUCCESS&txnRef={self.tr}", False)
        elif kind == "failure":
            self.on_result(f"txnId=&responseCode=ZM&Status=FAILURE&txnRef={self.tr}", False)
        elif kind == "cancel":
            self.on_result("Status=CANCELLED", True)
        else:
            self.on_result(None, True)
