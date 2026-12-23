"""Profile, consent, 5-digit code, usage counts and the Supabase calls (with a fake server)."""
from datetime import date, datetime

import pytest

from emergerpay.core import legal
from emergerpay.core import profile as P
from emergerpay.core.remote import Remote
from emergerpay.core.service import PaymentService
from emergerpay.core.storage import Storage

REMOTE = Remote("https://example.supabase.co", "sb_publishable_test")


class FakeSupabase:
    """Pretends to be the four functions in supabase/profiles.sql."""

    def __init__(self, taken=(), offline=False):
        self.users = {}             # token -> dict
        self.usage = {}
        self.taken = set(taken)
        self.offline = offline
        self.calls = []

    def __call__(self, url, payload, headers):
        if self.offline:
            raise OSError("no network")
        fn = url.rsplit("/", 1)[1]
        assert headers["apikey"] == REMOTE.key
        self.calls.append((fn, payload))
        tok = payload["p_token"]
        if fn == "register_user":
            if tok in self.users:
                return self.users[tok]["code"]
            code = payload["p_code"]
            if code in self.taken:
                code = "54321"
            self.taken.add(code)
            self.users[tok] = {"code": code, "name": payload["p_name"], "email": payload["p_email"]}
            return code
        if fn == "update_profile":
            if tok not in self.users:
                return False
            self.users[tok].update(name=payload["p_name"], email=payload["p_email"])
            return True
        if fn == "report_usage":
            for row in payload["p_days"]:
                assert set(row) == {"day", *P.FIELDS}                # counts only, nothing else
                assert all(isinstance(row[f], int) for f in P.FIELDS)
                self.usage[(tok, row["day"])] = (row["opens"], row["entries"])
            return len(payload["p_days"])
        if fn == "delete_profile":
            self.users.pop(tok, None)
            self.usage = {k: v for k, v in self.usage.items() if k[0] != tok}
            return True
        raise AssertionError(fn)


@pytest.fixture
def db():
    return Storage()


def test_names_and_emails_are_checked():
    assert P.clean_name("  Priya   Kumar ") == "Priya Kumar"
    assert P.clean_email(" Priya@Gmail.COM ") == "priya@gmail.com"
    for bad in ("", "a", "x" * 61, "<script>"):
        with pytest.raises(ValueError):
            P.clean_name(bad)
    for bad in ("", "priya", "priya@", "priya@gmail", "a b@c.in", "x" * 120 + "@g.com"):
        with pytest.raises(ValueError):
            P.clean_email(bad)


def test_profile_needs_the_tick(db):
    with pytest.raises(ValueError, match="tick"):
        P.create(db, "Priya", "priya@gmail.com", accepted=False)
    assert P.load(db) is None


def test_create_gives_a_five_digit_code_and_secret_token(db):
    p = P.create(db, "Priya", "priya@gmail.com", accepted=True, now=datetime(2026, 12, 20, 10, 0))
    assert P.valid_code(p.code) and 10000 <= int(p.code) <= 99999
    assert len(p.token) >= 32 and not p.registered
    assert p.accepted_current_terms and p.accepted_at == "2026-12-20T10:00:00"
    assert P.load(db) == p
    assert all(P.valid_code(P.new_code()) for _ in range(500))


def test_register_keeps_code_or_takes_the_one_supabase_gives(db):
    p = P.create(db, "Priya", "priya@gmail.com", True)
    server = FakeSupabase(taken={p.code})
    synced = P.sync(db, REMOTE, "0.0.3", post=server)
    assert synced.registered and synced.code == "54321"
    assert P.load(db).code == "54321"
    P.sync(db, REMOTE, "0.0.3", post=server)          # nothing new: no second registration
    assert [c[0] for c in server.calls] == ["register_user"]


def test_offline_keeps_everything_for_later(db):
    p = P.create(db, "Priya", "priya@gmail.com", True)
    P.count(db, "opens")
    with pytest.raises(P.Offline):
        P.sync(db, REMOTE, post=FakeSupabase(offline=True))
    assert P.load(db).code == p.code and not P.load(db).registered
    assert P.unsent(db)
    server = FakeSupabase()
    P.sync(db, REMOTE, post=server)
    assert P.load(db).registered and not P.unsent(db)


def test_edit_is_uploaded_once(db):
    P.create(db, "Priya", "priya@gmail.com", True)
    server = FakeSupabase()
    P.sync(db, REMOTE, post=server)
    P.edit(db, P.load(db), "Priya K", "pk@gmail.com")
    assert P.load(db).dirty
    P.sync(db, REMOTE, post=server)
    assert not P.load(db).dirty
    tok = P.load(db).token
    assert server.users[tok]["name"] == "Priya K" and server.users[tok]["email"] == "pk@gmail.com"


def test_update_on_unknown_phone_registers_again(db):
    P.create(db, "Priya", "priya@gmail.com", True)
    P.sync(db, REMOTE, post=FakeSupabase())
    P.edit(db, P.load(db), "Priya K", "pk@gmail.com")
    fresh = FakeSupabase()                       # e.g. the owner reset the table
    P.sync(db, REMOTE, post=fresh)
    assert [c[0] for c in fresh.calls][:2] == ["update_profile", "register_user"]
    assert P.load(db).registered


def test_usage_counts_only_counts(db):
    svc = PaymentService(db)
    P.count(db, "opens", date(2026, 12, 20))
    P.count(db, "opens", date(2026, 12, 20))
    svc.record_cash("60", reason="Tea")
    svc.record_receipt("250", "Raju Tea Stall", "raju@okaxis", "634598700011")
    today = svc.now().date().isoformat()
    assert P.usage(db)["2026-12-20"][0] == 2
    assert P.usage(db)[today][1] == 2
    P.create(db, "Priya", "priya@gmail.com", True)
    server = FakeSupabase()
    P.sync(db, REMOTE, post=server)
    sent = [c[1] for c in server.calls if c[0] == "report_usage"][0]
    assert sent.keys() == {"p_token", "p_days"}
    days = repr(sent["p_days"])
    for private in ("250", "Raju", "raju@okaxis", "634598700011", "Tea", "Cash"):
        assert private not in days


def test_old_days_are_dropped(db):
    P.count(db, "opens", date(2026, 1, 1))
    P.count(db, "opens", date(2026, 12, 20))
    assert list(P.usage(db)) == ["2026-12-20"]


def test_new_terms_must_be_accepted_again(db, monkeypatch):
    P.create(db, "Priya", "priya@gmail.com", True)
    monkeypatch.setattr(P, "TERMS_VERSION", "2027-01-01")
    p = P.load(db)
    assert not p.accepted_current_terms
    P.accept_terms(db, p)
    assert P.load(db).accepted_current_terms and P.load(db).dirty


def test_delete_removes_profile_everywhere(db):
    P.create(db, "Priya", "priya@gmail.com", True)
    P.count(db, "opens")
    server = FakeSupabase()
    P.sync(db, REMOTE, post=server)
    P.delete_remote(db, REMOTE, post=server)
    assert P.load(db) is None and not P.usage(db)
    assert not server.users and not server.usage


def test_delete_offline_deletes_nothing(db):
    P.create(db, "Priya", "priya@gmail.com", True)
    P.sync(db, REMOTE, post=FakeSupabase())
    with pytest.raises(P.Offline):
        P.delete_remote(db, REMOTE, post=FakeSupabase(offline=True))
    assert P.load(db) is not None


def test_delete_my_data_keeps_the_profile(db):
    P.create(db, "Priya", "priya@gmail.com", True)
    db.set_setting("language", "ta")
    PaymentService(db).record_cash("60", reason="Tea")
    db.wipe_all(keep=P.KEEP_ON_WIPE)
    assert P.load(db) is not None
    assert db.get_setting("language") is None
    assert not db.list_payments()


def test_legal_texts_cover_the_promises():
    from emergerpay import config

    priv = " ".join(" ".join(p) for _, p in legal.privacy())
    terms = " ".join(" ".join(p) for _, p in legal.terms())
    for must in ("name", "email", "opened the app", "expense entries", "never collect", "Delete my profile",
                 "Digital Personal Data Protection Act, 2023", "Grievance Officer", config.CONTACT_EMAIL,
                 config.CONTACT_NAME):
        assert must in priv, must
    for must in ("laws of India", "Grievance Officer", "not a bank", "I accept", config.CONTACT_EMAIL):
        assert must in terms, must


def test_tamil_is_coming_soon_and_falls_back_to_english():
    from emergerpay.ui import i18n

    assert "ta" in i18n.LANGUAGES and "ta" not in i18n.AVAILABLE
    i18n.set_language("ta")
    assert i18n.get_language() == "en"
    assert i18n._("Home") == "Home"


def test_ad_counts_per_day_and_sent(db):
    server = FakeSupabase()
    P.create(db, "Asha K", "asha@example.com", accepted=True)
    for what in ("banner_views", "banner_views", "popup_views", "banner_clicks", "popup_clicks"):
        P.count(db, what)
    today = date.today().isoformat()
    assert P.usage(db)[today] == [0, 0, 2, 1, 1, 1]
    P.sync(db, REMOTE, "0.0.5", post=server)
    sent = [c for c in server.calls if c[0] == "report_usage"][-1][1]["p_days"][-1]
    assert sent == {"day": today, "opens": 0, "entries": 0, "banner_views": 2, "popup_views": 1,
                    "banner_clicks": 1, "popup_clicks": 1}
    with pytest.raises(ValueError):
        P.count(db, "amount")                               # only the listed counts exist


def test_counts_saved_by_0_0_4_still_read(db):
    db.set_setting(P.USAGE_KEY, '{"2026-12-20": [3, 1]}')
    assert P.usage(db)["2026-12-20"] == [3, 1, 0, 0, 0, 0]
    P.count(db, "popup_clicks", date(2026, 12, 20))
    assert P.usage(db)["2026-12-20"] == [3, 1, 0, 0, 0, 1]
