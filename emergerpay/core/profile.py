"""The user's profile (name + email, no login), their 5-digit code, and usage counts.

What leaves the phone, and only to the EMerger Supabase project:
    * name and email (to send news about app updates),
    * the 5-digit code and the date the terms were accepted,
    * per day: how many times the app was opened and how many expenses were added
      (counts only: never an amount, payee, UPI ID, note or screenshot).

The phone keeps a random secret token. Supabase stores only its SHA-256, and every
call (update, usage, delete) must present the token, so nobody else can read, change
or delete someone's profile with the public key. See supabase/profiles.sql.
"""
from __future__ import annotations

import json
import logging
import re
import secrets
import threading
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta

log = logging.getLogger(__name__)

TERMS_VERSION = "2026-12-23"      # bump when the terms or privacy policy change: users accept again
PROFILE_KEY = "profile"
USAGE_KEY = "usage_days"          # {"2026-12-20": [opens, entries, banner views, ...], ...}
SENT_KEY = "usage_sent"           # what Supabase already has, same shape
TUTORIAL_KEY = "tutorial_done"
KEEP_DAYS = 60
KEEP_ON_WIPE = (PROFILE_KEY, USAGE_KEY, SENT_KEY, TUTORIAL_KEY)

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


@dataclass
class Profile:
    name: str
    email: str
    code: str                     # 5 digits, 10000-99999
    token: str                    # secret, never shown
    terms_version: str = TERMS_VERSION
    accepted_at: str = ""         # ISO time the user ticked "I accept"
    registered: bool = False      # Supabase has confirmed the code
    dirty: bool = False           # name/email changed since the last upload

    @property
    def accepted_current_terms(self) -> bool:
        return self.terms_version == TERMS_VERSION


# ------------------------------------------------------------------ checks
def clean_name(name: str) -> str:
    """Trimmed name, or ValueError with a message for the user."""
    name = " ".join((name or "").split())
    if len(name) < 2:
        raise ValueError("Enter your name")
    if len(name) > 60:
        raise ValueError("Name is too long (60 letters at most)")
    if any(c in name for c in "<>{}[]\\/@"):
        raise ValueError("Name can't contain < > { } [ ] \\ / @")
    return name


def clean_email(email: str) -> str:
    email = (email or "").strip().lower()
    if not email:
        raise ValueError("Enter your email address")
    if len(email) > 120 or not _EMAIL.match(email):
        raise ValueError("Enter a valid email address, like name@gmail.com")
    return email


def new_code() -> str:
    return str(secrets.randbelow(90000) + 10000)


def valid_code(code) -> bool:
    return isinstance(code, str) and len(code) == 5 and code.isdigit() and code[0] != "0"


# ------------------------------------------------------------------ storage
def load(db) -> Profile | None:
    raw = db.get_setting(PROFILE_KEY)
    if not raw:
        return None
    try:
        data = json.loads(raw)
        return Profile(**{k: data[k] for k in Profile.__dataclass_fields__ if k in data})
    except (ValueError, TypeError, KeyError):
        log.warning("profile setting unreadable; asking again")
        return None


def save(db, p: Profile) -> None:
    db.set_setting(PROFILE_KEY, json.dumps(asdict(p)))


def create(db, name: str, email: str, accepted: bool, now: datetime | None = None) -> Profile:
    """A new profile on the phone (the code is confirmed with Supabase afterwards)."""
    if not accepted:
        raise ValueError("Please tick the box to accept the Terms & Conditions and Privacy Policy")
    p = Profile(clean_name(name), clean_email(email), new_code(), secrets.token_urlsafe(32),
                TERMS_VERSION, (now or datetime.now()).replace(microsecond=0).isoformat())
    save(db, p)
    return p


def edit(db, p: Profile, name: str, email: str) -> Profile:
    p.name, p.email = clean_name(name), clean_email(email)
    p.dirty = True
    save(db, p)
    return p


def accept_terms(db, p: Profile, now: datetime | None = None) -> Profile:
    p.terms_version = TERMS_VERSION
    p.accepted_at = (now or datetime.now()).replace(microsecond=0).isoformat()
    p.dirty = True
    save(db, p)
    return p


def forget(db) -> None:
    """Remove the profile and usage counts from the phone."""
    for key in (PROFILE_KEY, USAGE_KEY, SENT_KEY):
        db.set_setting(key, None)


# -------------------------------------------------------------- usage counts
# What is counted per day (counts only). Ads: how many times the banner / popup ad was on
# screen, and how many times it was tapped. Rows saved by 0.0.4 or older have the first two.
FIELDS = ("opens", "entries", "banner_views", "popup_views", "banner_clicks", "popup_clicks")


def _days(db, key) -> dict[str, list[int]]:
    try:
        data = json.loads(db.get_setting(key) or "{}")
        out = {}
        for d, v in data.items():
            if isinstance(v, list) and 2 <= len(v) <= len(FIELDS):
                out[d] = [int(x) for x in v] + [0] * (len(FIELDS) - len(v))
        return out
    except (ValueError, TypeError):
        return {}


def count(db, what: str, day: date | datetime | None = None) -> None:
    """Add one to today's count of `what` (one of FIELDS: an app open, a new expense, an ad seen
    or tapped)."""
    if what not in FIELDS:
        raise ValueError(f"unknown count {what!r}")
    day = day or date.today()
    if isinstance(day, datetime):
        day = day.date()
    days = _days(db, USAGE_KEY)
    row = days.setdefault(day.isoformat(), [0] * len(FIELDS))
    i = FIELDS.index(what)
    row[i] = min(row[i] + 1, 10000)
    cutoff = (day - timedelta(days=KEEP_DAYS)).isoformat()
    days = {d: v for d, v in days.items() if d >= cutoff}
    db.set_setting(USAGE_KEY, json.dumps(days, sort_keys=True))


def usage(db) -> dict[str, list[int]]:
    return _days(db, USAGE_KEY)


def unsent(db) -> dict[str, list[int]]:
    """Days whose counts Supabase doesn't have yet."""
    sent = _days(db, SENT_KEY)
    return {d: v for d, v in _days(db, USAGE_KEY).items() if sent.get(d) != v}


def mark_sent(db, days: dict[str, list[int]]) -> None:
    sent = _days(db, SENT_KEY)
    sent.update(days)
    keep = set(_days(db, USAGE_KEY))
    db.set_setting(SENT_KEY, json.dumps({d: v for d, v in sent.items() if d in keep}, sort_keys=True))


# ----------------------------------------------------------------- Supabase
class Offline(Exception):
    """No internet, or Supabase didn't answer."""


def rpc(remote, fn: str, args: dict, post=None):
    """Call one of the profile functions in supabase/profiles.sql."""
    from .remote import https_post_json

    if not fn.isidentifier():
        raise ValueError("bad function name")
    post = post or https_post_json
    headers = {"apikey": remote.key}
    if remote.key.count(".") == 2:          # legacy anon key (a JWT)
        headers["Authorization"] = f"Bearer {remote.key}"
    try:
        return post(f"{remote.url}/rest/v1/rpc/{fn}", args, headers)
    except (OSError, TimeoutError) as e:   # URLError is an OSError
        raise Offline(str(e)) from e


_SYNC_LOCK = threading.Lock()


def sync(db, remote, version: str = "", post=None) -> Profile | None:
    """Register / update the profile and send unsent usage counts. Returns the saved profile.

    Safe to call any time and from a thread (db is thread-safe); does nothing without a
    profile or a Supabase project. Raises Offline when there's no connection.
    """
    if not _SYNC_LOCK.acquire(blocking=False):
        return load(db)                    # another sync is running
    try:
        return _sync(db, remote, version, post)
    finally:
        _SYNC_LOCK.release()


def _apply(db, sent: Profile, **changes) -> Profile | None:
    """Store what Supabase confirmed, on top of the latest profile (it may have been edited meanwhile)."""
    cur = load(db)
    if cur is None or cur.token != sent.token:
        return cur                         # deleted or replaced while we were online
    for k, v in changes.items():
        setattr(cur, k, v)
    if (cur.name, cur.email, cur.terms_version) == (sent.name, sent.email, sent.terms_version):
        cur.dirty = False
    save(db, cur)
    return cur


def _sync(db, remote, version, post) -> Profile | None:
    p = load(db)
    if p is None or remote is None:
        return p
    if not p.registered:
        code = rpc(remote, "register_user", {
            "p_token": p.token, "p_name": p.name, "p_email": p.email, "p_code": p.code,
            "p_terms": p.terms_version, "p_version": version}, post)
        if not valid_code(code):
            raise ValueError("unexpected reply from Supabase")
        p = _apply(db, p, code=code, registered=True)
    elif p.dirty:
        ok = rpc(remote, "update_profile", {
            "p_token": p.token, "p_name": p.name, "p_email": p.email,
            "p_terms": p.terms_version, "p_version": version}, post)
        if ok is False:                    # Supabase no longer knows this phone: register again
            _apply(db, p, registered=False)
            return _sync(db, remote, version, post)
        p = _apply(db, p)
    if p is None:
        return None
    days = unsent(db)
    if days:
        rows = [{"day": d, **dict(zip(FIELDS, v))} for d, v in sorted(days.items())[-KEEP_DAYS:]]
        rpc(remote, "report_usage", {"p_token": p.token, "p_days": rows}, post)
        mark_sent(db, days)
    return p


def delete_remote(db, remote, post=None) -> None:
    """Delete the profile and its usage counts from Supabase, then from the phone.

    Raises Offline if Supabase can't be reached (nothing is deleted then)."""
    p = load(db)
    if p is not None and p.registered and remote is not None:
        rpc(remote, "delete_profile", {"p_token": p.token}, post)
    forget(db)


def sync_in_background(db, remote, version: str, done=None) -> threading.Thread:
    """Run sync() in a thread; done(profile, error) is called from that thread afterwards."""
    def work():
        result, error = None, None
        try:
            result = sync(db, remote, version)
        except Offline as e:
            error = e
        except Exception as e:            # never break the app over this
            log.exception("profile sync failed")
            error = e
        if done:
            done(result, error)

    t = threading.Thread(target=work, name="profile-sync", daemon=True)
    t.start()
    return t
