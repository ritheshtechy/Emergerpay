"""myjobhunter.in ads: the online ad file decides what's shown; built-in ads otherwise."""
import io
import json
from datetime import date

import pytest

from emergerpay.core import ads
from emergerpay.core.ads import AdStore, builtin_ads, parse_ads, popup_due, safe_url

Image = pytest.importorskip("PIL.Image")


def png(color="red", size=(100, 20)):
    b = io.BytesIO()
    Image.new("RGB", size, color).save(b, "PNG")
    return b.getvalue()


def ad_file(**over):
    data = {"banner": {"image": "https://myjobhunter.in/b1.png", "link": "https://myjobhunter.in/jobs"},
            "popup": {"image": "https://myjobhunter.in/p1.png", "link": "https://myjobhunter.in/",
                      "seconds": 10}}
    data.update(over)
    return json.dumps(data).encode()


class Web:
    """Stands in for the internet."""

    def __init__(self, files):
        self.files, self.calls = files, []

    def __call__(self, url, limit):
        self.calls.append(url)
        body = self.files[url]
        if isinstance(body, Exception):
            raise body
        if len(body) > limit:
            raise ValueError("download too big")
        return body


URL = "https://myjobhunter.in/emerger/ads.json"


@pytest.mark.parametrize("url,ok", [
    ("https://myjobhunter.in/a.png", True),
    ("https://www.myjobhunter.in/a.png", True),
    ("http://myjobhunter.in/a.png", False),          # not https
    ("https://evil.com/a.png", False),
    ("https://myjobhunter.in.evil.com/a.png", False),
    ("https://user:pw@myjobhunter.in/a.png", False),
    ("https://myjobhunter.in:8443/a.png", False),
    ("javascript:alert(1)", False),
    (None, False),
])
def test_only_https_links_on_myjobhunter(url, ok):
    assert (safe_url(url) is not None) == ok


def test_parse_ads_drops_bad_entries():
    meta = parse_ads(ad_file(banner={"image": "https://evil.com/x.png"},
                             popup={"image": "https://myjobhunter.in/p.png", "link": "https://evil.com",
                                    "seconds": 999}))
    assert meta["banner"] is None                                    # image from another site
    assert meta["popup"]["link"] == ads.DEFAULT_LINK                 # bad link -> the home page
    assert meta["seconds"] == 30                                     # capped
    with pytest.raises(ValueError):
        parse_ads(b"x" * (ads.MAX_JSON_BYTES + 1))
    with pytest.raises(ValueError):
        parse_ads(b"[1, 2]")


def test_builtin_ads_until_the_file_is_read(tmp_path):
    cur = AdStore(tmp_path, URL, fetch=Web({})).current()
    assert cur.enabled and cur.banner and cur.popup and cur.seconds == 10
    assert cur.banner.image == builtin_ads().banner.image
    assert open(cur.banner.image, "rb").read(4) == b"\x89PNG"


def test_downloads_new_ads_and_keeps_them(tmp_path):
    web = Web({URL: ad_file(), "https://myjobhunter.in/b1.png": png("red"),
               "https://myjobhunter.in/p1.png": png("blue", (100, 120))})
    store = AdStore(tmp_path, URL, fetch=web)
    assert store.refresh_now() is True
    cur = store.current()
    assert cur.banner.image == str(tmp_path / "banner.png") and cur.banner.link == "https://myjobhunter.in/jobs"
    assert Image.open(cur.popup.image).size == (100, 120)
    # Same file again: nothing downloaded again.
    web.calls.clear()
    assert store.refresh_now() is False
    assert web.calls == [URL]
    # A new banner image: only that one is downloaded.
    web.files[URL] = ad_file(banner={"image": "https://myjobhunter.in/b2.png", "link": "https://myjobhunter.in/"})
    web.files["https://myjobhunter.in/b2.png"] = png("green")
    web.calls.clear()
    assert store.refresh_now() is True
    assert web.calls == [URL, "https://myjobhunter.in/b2.png"]
    assert Image.open(store.current().banner.image).convert("RGB").getpixel((1, 1)) == (0, 128, 0)


def test_ads_can_be_switched_off_from_the_website(tmp_path):
    store = AdStore(tmp_path, URL, fetch=Web({URL: json.dumps({"enabled": False}).encode()}))
    store.refresh_now()
    cur = store.current()
    assert not cur.enabled and cur.banner is None and cur.popup is None


def test_offline_or_broken_file_keeps_the_last_ads(tmp_path):
    web = Web({URL: ad_file(), "https://myjobhunter.in/b1.png": png(), "https://myjobhunter.in/p1.png": png()})
    store = AdStore(tmp_path, URL, fetch=web)
    store.refresh_now()
    before = store.current()
    web.files[URL] = OSError("offline")
    with pytest.raises(OSError):
        store.refresh_now()
    web.files[URL] = b"{not json"
    with pytest.raises(ValueError):
        store.refresh_now()
    assert store.current() == before


def test_not_an_image_is_rejected(tmp_path):
    web = Web({URL: ad_file(), "https://myjobhunter.in/b1.png": b"<html>not an image</html>",
               "https://myjobhunter.in/p1.png": png()})
    store = AdStore(tmp_path, URL, fetch=web)
    with pytest.raises(Exception):
        store.refresh_now()
    assert store.current().banner.image == builtin_ads().banner.image
    assert not list(tmp_path.glob("*.download"))


def test_checks_at_most_every_few_hours(tmp_path):
    store = AdStore(tmp_path, URL, fetch=Web({URL: json.dumps({}).encode()}))
    assert store.due()
    store.refresh_now()
    assert not store.due()
    assert store.due(now=(tmp_path / "checked").stat().st_mtime + ads.REFRESH_EVERY + 1)


def test_popup_once_a_day():
    today = date(2026, 12, 18)
    assert popup_due(None, today)
    assert not popup_due("2026-12-18", today)
    assert popup_due("2026-12-17", today)
