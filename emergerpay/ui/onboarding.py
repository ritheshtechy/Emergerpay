"""First run: create your profile and accept the terms, then the tutorial.

Also the Terms & Conditions / Privacy Policy pages and Settings → Profile.
"""
from __future__ import annotations

from kivy.metrics import dp, sp
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.widget import Widget
from kivy.utils import escape_markup as esc

from ..core import legal
from ..core import profile as P
from . import kit as K
from . import theme as T
from .screens import BaseScreen, app
from .widgets import AppButton, confirm_dialog, danger_button, secondary, toast

EMERALD_HEX = "0e5a4d"


def _logo_tile(box=dp(56)) -> Widget:
    tile = K.Box(bg=T.WHITE, radius=dp(16), size_hint=(None, None), size=(box, box))
    a = AnchorLayout()
    a.add_widget(Label(text="[b]E[/b]", markup=True, font_size=box * 0.5, color=T.EMERALD))
    tile.add_widget(a)
    return tile


def _hero(title: str, text: str) -> K.HeroCard:
    card = K.HeroCard(size_hint_y=None, spacing=dp(10), padding=[dp(20), dp(20)])
    hold = BoxLayout(size_hint_y=None, height=dp(56))
    hold.add_widget(_logo_tile())
    hold.add_widget(Widget())
    card.add_widget(hold)
    card.add_widget(K.label(f"[b]{title}[/b]", size=sp(23), color=T.WHITE))
    card.add_widget(K.label(text, size=sp(13.5), color=(1, 1, 1, 0.85)))
    card.bind(minimum_height=card.setter("height"))
    return card


def consent_row(on_change) -> tuple[BoxLayout, K.TickBox]:
    """[ ] I have read and accept the Terms & Conditions and Privacy Policy (links open the pages)."""
    row = BoxLayout(size_hint_y=None, spacing=dp(12), padding=[dp(2), 0])
    box = K.TickBox()
    hold = AnchorLayout(size_hint_x=None, width=dp(28), anchor_y="top", padding=[0, dp(4), 0, 0])
    hold.add_widget(box)
    row.add_widget(hold)
    txt = Label(text=f"I have read and accept the [ref=terms][color={EMERALD_HEX}][b][u]Terms & Conditions"
                     f"[/u][/b][/color][/ref] and the [ref=privacy][color={EMERALD_HEX}][b][u]Privacy Policy"
                     f"[/u][/b][/color][/ref].",
                markup=True, font_size=sp(13.5), color=T.INK, halign="left", valign="top", size_hint_y=None)
    txt.bind(width=lambda w, v: setattr(w, "text_size", (v, None)),
             texture_size=lambda w, v: (setattr(w, "height", v[1]),
                                        setattr(row, "height", max(dp(32), v[1] + dp(6)))))
    txt.bind(on_ref_press=lambda w, ref: app().go("terms_page" if ref == "terms" else "privacy_page"))

    # tapping the plain words ticks the box too; tapping a link opens the page
    txt.bind(on_touch_down=lambda w, t: _tick_from_text(w, t, box))
    row.add_widget(txt)
    box.bind(active=lambda w, v: on_change(v))
    return row, box


def _tick_from_text(label: Label, touch, box) -> bool:
    if not label.collide_point(*touch.pos):
        return False
    # a link was tapped: let the label open it
    tx, ty = touch.pos[0] - label.center_x + label.texture_size[0] / 2, \
        label.center_y + label.texture_size[1] / 2 - touch.pos[1]
    for boxes in label.refs.values():
        for x1, y1, x2, y2 in boxes:
            if x1 <= tx <= x2 and y1 <= ty <= y2:
                return False
    box.active = not box.active
    return True


def _collect_note() -> K.Tip:
    return K.Tip("shield", "[b]Only what's needed.[/b] We collect your name, email, and how many times you open the "
                           "app and add expenses each day. Never your payments, amounts, UPI IDs or screenshots: "
                           "those stay on your phone.")


# ===================================================================== first run
class OnboardScreen(BaseScreen):
    """Create your profile (name + email + I accept), then see your 5-digit code.

    If the terms changed since the user accepted them, only the 'I accept' part is shown."""

    title = "Welcome"
    back = False
    ads = False

    def __init__(self, **kw):
        super().__init__(**kw)
        self.step = "form"
        self.error = ""
        self.name_box, self.name_in = K.soft_input("e.g. Priya Kumar", caption="Your name", max_len=60)
        self.mail_box, self.mail_in = K.soft_input("e.g. priya@gmail.com", caption="Email address", max_len=120,
                                                   input_type="mail")
        self.accepted = False

    def on_pre_enter(self, *a):
        p = P.load(app().db)
        if p is None:
            self.mode = "new"
        elif not p.accepted_current_terms:
            self.mode = "terms"
        else:
            self.mode = "done"
            self.step = "done"
        super().on_pre_enter(*a)

    def refresh(self):
        b = self.body
        b.clear_widgets()
        self.header.title = {"new": "Welcome", "terms": "Updated terms"}.get(self.mode, "Your profile")
        if self.step == "done" or self.mode == "done":
            return self._done()
        if self.mode == "terms":
            b.add_widget(_hero("We've updated our terms",
                               "Please read the new Terms & Conditions and Privacy Policy and accept them to "
                               "keep using EMerger."))
        else:
            b.add_widget(_hero("Welcome to EMerger",
                               "Track every UPI payment and cash expense. Your expenses stay on your phone."))
            b.add_widget(K.section_head("Create your profile"))
            b.add_widget(K.small("No password and no login: just your name and email. We'll use your email to "
                                 "tell you about app updates."))
            b.add_widget(self._detached(self.name_box))
            b.add_widget(self._detached(self.mail_box))
        b.add_widget(_collect_note())
        row, self.check = consent_row(self._ticked)
        self.check.active = self.accepted
        b.add_widget(row)
        if self.error:
            b.add_widget(K.label(self.error, size=sp(13), color=T.DANGER))
        go = AppButton(text="Create my profile" if self.mode == "new" else "Accept and continue")
        go.bind(on_release=lambda *_: self.submit())
        self.go_btn = go
        self._dim()
        self.set_footer(go)

    @staticmethod
    def _detached(w):
        if w.parent is not None:
            w.parent.remove_widget(w)
        return w

    def _ticked(self, v):
        self.accepted = v
        if v and self.error.startswith("Please tick"):
            self.error = ""
            self.refresh()
        self._dim()

    def _dim(self):
        if hasattr(self, "go_btn"):
            self.go_btn.opacity = 1 if self.accepted else 0.55

    def submit(self):
        a = app()
        try:
            if self.mode == "terms":
                if not self.accepted:
                    raise ValueError("Please tick the box to accept the Terms & Conditions and Privacy Policy")
                P.accept_terms(a.db, P.load(a.db))
                a.sync_profile()
                a.onboarding_finished()
                return
            P.clean_name(self.name_in.text)          # name and email first, then the tick
            P.clean_email(self.mail_in.text)
            P.create(a.db, self.name_in.text, self.mail_in.text, self.accepted)
        except ValueError as e:
            self.error = str(e)
            self.refresh()
            return
        self.error = ""
        self.step = "done"
        a.sync_profile()
        self.refresh()

    def _done(self):
        a = app()
        b = self.body
        p = P.load(a.db)
        self.header.title = "Your profile"
        if p is None:
            self.step = "form"
            return self.refresh()
        b.add_widget(_hero(f"Hi {esc(p.name.split()[0])}, you're all set",
                           "Your profile is ready. Next, a short tutorial shows how to add your first expense."))
        b.add_widget(code_card(p))
        b.add_widget(K.small("Keep this code: it identifies you if you ever contact us. No password needed.",
                             halign="center"))
        go = AppButton(text="Start the tutorial")
        go.bind(on_release=lambda *_: a.start_tutorial(first_run=True))
        self.set_footer(go)

    def synced(self):
        if self.step == "done":
            self.refresh()


def code_card(p: P.Profile) -> K.Box:
    c = K.card(spacing=dp(4), padding=[dp(16), dp(16)])
    c.add_widget(K.label("Your EMerger code", size=sp(13), color=T.INK2, halign="center"))
    c.add_widget(K.label(f"[b]{p.code[:2]} {p.code[2:]}[/b]", size=sp(40), color=T.EMERALD, halign="center"))
    status = (f"[color=2e7d32]{K.ic('check')} Confirmed[/color]" if p.registered else
              "Saved on this phone · confirmed when you're online")
    c.add_widget(K.label(status, size=sp(12), color=T.INK3, halign="center"))
    return c


# ===================================================================== legal pages
def _app_text(text: str) -> str:
    """Escape markup; the app font has no → arrow, so show › instead."""
    return esc(text).replace("→", "›")



class LegalPage(BaseScreen):
    back = True
    ads = False
    doc = staticmethod(legal.terms)
    intro = ""

    def refresh(self):
        b = self.body
        b.clear_widgets()
        b.add_widget(K.small(self.intro))
        for head, paras in self.doc():
            c = K.card(spacing=dp(8), padding=[dp(16), dp(14)])
            c.add_widget(K.label(f"[b]{esc(head)}[/b]", size=sp(15)))
            for para in paras:
                if para.startswith("• "):
                    row = BoxLayout(size_hint_y=None, spacing=dp(8))
                    dot = Label(text="•", font_size=sp(15), color=T.EMERALD, size_hint=(None, None),
                                size=(dp(10), dp(20)))
                    hold = AnchorLayout(size_hint_x=None, width=dp(10), anchor_y="top")
                    hold.add_widget(dot)
                    row.add_widget(hold)
                    lbl = K.label(_app_text(para[2:]), size=sp(13.5), color=T.INK2)
                    lbl.bind(height=lambda w, h, r=row: setattr(r, "height", h))
                    row.add_widget(lbl)
                    c.add_widget(row)
                else:
                    c.add_widget(K.label(_app_text(para), size=sp(13.5), color=T.INK2))
            b.add_widget(c)


class TermsPage(LegalPage):
    title = "Terms & Conditions"
    doc = staticmethod(legal.terms)
    intro = f"Last updated {legal.LAST_UPDATED}. Please read these terms before using EMerger."


class PrivacyPolicyPage(LegalPage):
    title = "Privacy policy"
    doc = staticmethod(legal.privacy)
    intro = f"Last updated {legal.LAST_UPDATED}. What we collect, why, and your choices."


# ===================================================================== settings
class ProfilePage(BaseScreen):
    """Settings → Profile: see and change name / email, your code, delete your profile."""

    title = "Profile"
    back = True
    ads = False

    def __init__(self, **kw):
        super().__init__(**kw)
        self.name_box, self.name_in = K.soft_input("Your name", caption="Name", max_len=60)
        self.mail_box, self.mail_in = K.soft_input("Email address", caption="Email", max_len=120,
                                                   input_type="mail")
        self.editing = False

    def on_pre_enter(self, *a):
        self.editing = False
        super().on_pre_enter(*a)

    def refresh(self):
        a = app()
        b = self.body
        b.clear_widgets()
        self.set_footer()
        p = P.load(a.db)
        if p is None:
            b.add_widget(K.empty_state("user", "No profile", "Create one to keep using EMerger."))
            return
        if self.editing:
            for w in (self.name_box, self.mail_box):
                if w.parent is not None:
                    w.parent.remove_widget(w)
                b.add_widget(w)
            cancel = secondary(text="Cancel")
            cancel.bind(on_release=lambda *_: self._edit(False))
            save = AppButton(text="Save")
            save.bind(on_release=lambda *_: self.save())
            self.set_footer(cancel, save)
            return
        card = K.card(spacing=dp(2), padding=[dp(16), dp(14)])
        top = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(12))
        avatar = K.Box(bg=T.MIST, radius=dp(26), size_hint=(None, None), size=(dp(52), dp(52)))
        an = AnchorLayout()
        an.add_widget(Label(text=f"[b]{esc(p.name[:1].upper())}[/b]", markup=True, font_size=sp(22),
                            color=T.EMERALD))
        avatar.add_widget(an)
        top.add_widget(avatar)
        col = BoxLayout(orientation="vertical")
        for text, size, colour in ((f"[b]{esc(p.name)}[/b]", sp(16), T.INK), (esc(p.email), sp(13), T.INK2)):
            l_ = Label(text=text, markup=True, font_size=size, color=colour, halign="left", valign="middle",
                       shorten=True)
            l_.bind(size=lambda w, v: setattr(w, "text_size", v))
            col.add_widget(l_)
        top.add_widget(col)
        card.add_widget(top)
        b.add_widget(card)
        b.add_widget(code_card(p))
        edit = K.SettingRow("pencil", "Change name or email", "")
        edit.bind(on_release=lambda *_: self._edit(True))
        terms = K.SettingRow("file", "Terms & Conditions", f"Accepted {p.accepted_at[:10]}")
        terms.bind(on_release=lambda *_: a.go("terms_page"))
        priv = K.SettingRow("shield", "Privacy policy", "What we collect and why")
        priv.bind(on_release=lambda *_: a.go("privacy_page"))
        b.add_widget(K.list_card([edit, terms, priv]))
        b.add_widget(K.spacer(dp(6)))
        delete = danger_button(text="Delete my profile")
        delete.bind(on_release=lambda *_: confirm_dialog(
            "Delete your profile?",
            "Your name, email, code and usage counts will be deleted from our server. Your expenses on this "
            "phone are kept. You'll need to create a new profile to keep using EMerger.",
            a.delete_profile, yes="Delete", danger=True))
        b.add_widget(delete)
        b.add_widget(K.small("Deleting needs an internet connection.", halign="center"))

    def _edit(self, on: bool):
        p = P.load(app().db)
        if on and p:
            self.name_in.text, self.mail_in.text = p.name, p.email
        self.editing = on
        self.refresh()

    def save(self):
        a = app()
        p = P.load(a.db)
        if p is None:
            return
        try:
            P.edit(a.db, p, self.name_in.text, self.mail_in.text)
        except ValueError as e:
            toast(str(e))
            return
        a.sync_profile()
        toast("Profile saved")
        self._edit(False)

    def synced(self):
        if not self.editing:
            self.refresh()


ONBOARD_SCREENS = {"onboard": OnboardScreen, "terms_page": TermsPage, "privacy_page": PrivacyPolicyPage,
                   "profile_page": ProfilePage}
