"""Supabase (read-only): update notices and ads managed online."""
import base64
import io
import json
from datetime import date

import pytest

from emergerpay.core import remote as R
from emergerpay.core.ads import AdStore, ads_from_rows, builtin_ads
from emergerpay.core.updates import (OPTIONAL, REQUIRED, Release, UpdateChecker, parse_version, prompt_due,
                                     prompt_key, release_from_row)

PROJECT = R.Remote("https://abcd.supabase.co", "sb_publishable_test")
STORE = "https://abcd.supabase.co/storage/v1/object/public/ads/"


# ------------------------------------------------------------------ settings
@pytest.mark.parametrize("url", ["http://abcd.supabase.co", "https://abcd.supabase.co/rest/v1",
                                 "https://u:p@abcd.supabase.co", "https://abcd.supabase.co:8443", "abcd"])
def test_project_url_must_be_plain_https(url):
    with pytest.raises(ValueError):
        R.check_project_url(url)


def test_switched_off_means_off(monkeypatch):
    monkeypatch.setenv("EMP_SUPABASE_URL", "")
    assert R.configured() is None


def test_build_settings_are_a_public_https_project():
    from emergerpay import config

    if config.SUPABASE_URL:
        assert R.check_project_url(config.SUPABASE_URL) == config.SUPABASE_URL
        assert config.SUPABASE_KEY.startswith(("sb_publishable_", "eyJ"))
        assert not config.SUPABASE_KEY.startswith("sb_secret_") and not R._is_service_role(config.SUPABASE_KEY)


def _jwt(role):
    body = base64.urlsafe_b64encode(json.dumps({"role": role}).encode()).decode().rstrip("=")
    return f"eyJhbGciOiJIUzI1NiJ9.{body}.sig"


@pytest.mark.parametrize("key", ["sb_secret_abc", _jwt("service_role")])
def test_secret_key_refused(monkeypatch, key):
    monkeypatch.setenv("EMP_SUPABASE_URL", "https://abcd.supabase.co")
    monkeypatch.setenv("EMP_SUPABASE_KEY", key)
    with pytest.raises(ValueError):
        R.configured()


@pytest.mark.parametrize("key", ["sb_publishable_abc", _jwt("anon")])
def test_public_key_accepted(monkeypatch, key):
    monkeypatch.setenv("EMP_SUPABASE_URL", "https://ABCD.supabase.co/")
    monkeypatch.setenv("EMP_SUPABASE_KEY", key)
    r = R.configured()
    assert r.url == "https://abcd.supabase.co" and r.host == "abcd.supabase.co"


def test_fetch_rows_sends_only_the_public_key():
    seen = {}

    def get(url, headers):
        seen.update(url=url, headers=headers)
        return b'[{"slot": "banner"}]'

    assert R.fetch_rows(PROJECT, "ads", "slot,image_url", get=get) == [{"slot": "banner"}]
    assert seen["url"] == "https://abcd.supabase.co/rest/v1/ads?select=slot,image_url"
    assert seen["headers"] == {"apikey": "sb_publishable_test", "Accept": "application/json"}
    legacy = R.Remote("https://abcd.supabase.co", _jwt("anon"))
    R.fetch_rows(legacy, "ads", "slot", get=get)
    assert seen["headers"]["Authorization"] == f"Bearer {_jwt('anon')}"


@pytest.mark.parametrize("table,select", [("ads;drop", "slot"), ("ads", "slot,*"), ("ads", "a b")])
def test_fetch_rows_refuses_odd_names(table, select):
    with pytest.raises(ValueError):
        R.fetch_rows(PROJECT, table, select, get=lambda u, h: b"[]")


def test_fetch_rows_refuses_unexpected_replies():
    with pytest.raises(ValueError):
        R.fetch_rows(PROJECT, "ads", "slot", get=lambda u, h: b'{"message": "error"}')


def test_https_get_refuses_http():
    with pytest.raises(ValueError):
        R.https_get("http://abcd.supabase.co/rest/v1/ads")


# -------------------------------------------------------------------- versions
def test_parse_version():
    assert parse_version("0.8.0") == (0, 8, 0)
    assert parse_version("1.10.2") > parse_version("1.9.9")
    for bad in ("v1", "1.2", "1.2.3.4", "", None, "1.x.0"):
        assert parse_version(bad) is None


def rel(latest="0.9.0", minimum="0.0.0", url="https://github.com/x/releases/latest/download/EMerger.apk"):
    return release_from_row({"latest_version": latest, "min_version": minimum, "apk_url": url,
                             "notes": "Faster", "size_mb": 35})


def test_update_status():
    r = rel("0.9.0", "0.8.0")
    assert r.status("0.9.0") is None and r.status("1.0.0") is None
    assert r.status("0.8.5") == OPTIONAL
    assert r.status("0.7.2") == REQUIRED


@pytest.mark.parametrize("row", [
    {"latest_version": "v9", "apk_url": "https://x.y/a.apk"},
    {"latest_version": "1.0.0", "apk_url": "http://x.y/a.apk"},
    {"latest_version": "1.0.0", "apk_url": "javascript:alert(1)"},
    {"latest_version": "1.0.0", "min_version": "x", "apk_url": "https://x.y/a.apk"},
])
def test_bad_release_rows_refused(row):
    with pytest.raises(ValueError):
        release_from_row(row)


def test_notes_and_size_are_capped():
    r = release_from_row({"latest_version": "1.0.0", "apk_url": "https://x.y/a.apk", "notes": "n" * 900,
                          "size_mb": 99999})
    assert len(r.notes) == 500 and r.size_mb == 500


def test_optional_notice_once_a_day_per_version_required_always():
    today = date(2026, 12, 19)
    r = rel("0.9.0", "0.0.0")
    assert prompt_due(r, "0.8.0", None, today)
    assert not prompt_due(r, "0.8.0", prompt_key(r, today), today)
    assert prompt_due(r, "0.8.0", prompt_key(r, date(2026, 12, 18)), today)
    assert prompt_due(rel("0.9.1"), "0.8.0", prompt_key(r, today), today)        # newer version: ask again
    must = rel("0.9.0", "0.9.0")
    assert prompt_due(must, "0.8.0", prompt_key(must, today), today)
    assert not prompt_due(r, "0.9.0", None, today)                              # up to date


def test_checker_remembers_the_last_answer(tmp_path):
    rows = [{"latest_version": "0.9.0", "min_version": "0.0.0", "apk_url": "https://x.y/a.apk",
             "notes": "", "size_mb": 35}]
    c = UpdateChecker(tmp_path, PROJECT, rows=lambda r: rows)
    assert c.cached() is None and c.due()
    assert c.check_now().latest == "0.9.0"
    assert not c.due()
    again = UpdateChecker(tmp_path, PROJECT, rows=lambda r: (_ for _ in ()).throw(OSError("offline")))
    assert again.cached() == Release("0.9.0", "0.0.0", "https://x.y/a.apk", "", 35)
    with pytest.raises(OSError):
        again.check_now()
    assert again.cached().latest == "0.9.0"                  # offline: keep what we knew


def test_checker_off_without_supabase(tmp_path):
    assert UpdateChecker(tmp_path, None).refresh(lambda r, e: None) is False


def test_empty_release_table(tmp_path):
    with pytest.raises(ValueError):
        UpdateChecker(tmp_path, PROJECT, rows=lambda r: []).check_now()


# ------------------------------------------------------------------------- ads
Image = pytest.importorskip("PIL.Image")


def png(color="red"):
    b = io.BytesIO()
    Image.new("RGB", (100, 20), color).save(b, "PNG")
    return b.getvalue()


HOSTS = {"abcd.supabase.co", "myjobhunter.in", "www.myjobhunter.in"}


def test_ads_from_rows():
    meta = ads_from_rows([
        {"slot": "banner", "image_url": STORE + "b.png", "link": "https://example.com/jobs", "enabled": True},
        {"slot": "popup", "image_url": STORE + "p.png", "link": "http://bad", "seconds": 99, "enabled": True},
    ], HOSTS)
    assert meta["enabled"] and meta["banner"]["link"] == "https://example.com/jobs"
    assert meta["popup"]["link"] == "https://myjobhunter.in/" and meta["seconds"] == 30


@pytest.mark.parametrize("rows", [
    [],                                                                                  # empty table
    [{"slot": "banner", "image_url": STORE + "b.png", "link": "https://x.y", "enabled": False}],
    [{"slot": "banner", "image_url": "https://evil.com/b.png", "link": "https://x.y", "enabled": True}],
    [{"slot": "other", "image_url": STORE + "b.png", "link": "https://x.y", "enabled": True}],
])
def test_ads_off_when_nothing_valid(rows):
    assert ads_from_rows(rows, HOSTS)["enabled"] is False


def test_ad_store_reads_supabase(tmp_path):
    files = {STORE + "b.png": png("red"), STORE + "p.png": png("blue")}
    rows = [{"slot": "banner", "image_url": STORE + "b.png", "link": "https://myjobhunter.in/a", "enabled": True},
            {"slot": "popup", "image_url": STORE + "p.png", "link": "https://myjobhunter.in/b", "seconds": 12,
             "enabled": True}]
    store = AdStore(tmp_path, remote=PROJECT, rows=lambda r: rows, fetch=lambda u, limit: files[u])
    assert store.image_hosts >= {"abcd.supabase.co", "myjobhunter.in"}
    assert store.refresh_now() is True
    cur = store.current()
    assert cur.enabled and cur.seconds == 12 and cur.popup.link == "https://myjobhunter.in/b"
    assert Image.open(cur.banner.image).convert("RGB").getpixel((1, 1)) == (255, 0, 0)
    for r in rows:
        r["enabled"] = False                                  # switched off in the dashboard
    store.refresh_now()
    assert store.current().enabled is False


def test_ad_store_supabase_offline_keeps_builtin(tmp_path):
    store = AdStore(tmp_path, remote=PROJECT, rows=lambda r: (_ for _ in ()).throw(OSError("offline")))
    with pytest.raises(OSError):
        store.refresh_now()
    assert store.current().banner.image == builtin_ads().banner.image


def test_default_image_download_only_from_allowed_hosts(tmp_path):
    store = AdStore(tmp_path, remote=PROJECT)
    with pytest.raises(ValueError):
        store._fetch("https://evil.com/x.png", 100)
