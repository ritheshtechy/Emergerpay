"""Ads: a small banner on every page and one popup a day.

What's shown is decided online, so the ads can be changed without updating the app:

* With Supabase set up (config.SUPABASE_URL/KEY, supabase/setup.sql), from the
  "ads" table: one row per slot ("banner", "popup") with image_url, link,
  seconds and enabled. Pictures live in the project's public "ads" bucket.
* Otherwise from a small JSON file on myjobhunter.in (ADS_URL):

    {
      "enabled": true,
      "banner": {"image": "https://myjobhunter.in/emerger/banner.png",
                 "link": "https://myjobhunter.in/"},
      "popup":  {"image": "https://myjobhunter.in/emerger/popup.png",
                 "link": "https://myjobhunter.in/jobs", "seconds": 10}
    }

Until that file has been read (first start, offline, file missing) the ads
built into the app are shown. Nothing about the user or their expenses is sent:
the app only downloads the file and the images.
"""
from __future__ import annotations

import json
import logging
import shutil
import threading
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

log = logging.getLogger(__name__)

ADS_URL = "https://myjobhunter.in/emerger/ads.json"
# Images and links must be on these sites (https only).
ALLOWED_HOSTS = {"myjobhunter.in", "www.myjobhunter.in"}
DEFAULT_LINK = "https://myjobhunter.in/"
REFRESH_EVERY = 6 * 3600           # check the ad file at most every 6 hours
MAX_JSON_BYTES = 32 * 1024
MAX_IMAGE_BYTES = 1024 * 1024
MAX_IMAGE_PIXELS = 4_000_000
POPUP_SECONDS = 10
TIMEOUT = 10

BUILTIN = Path(__file__).resolve().parents[1] / "assets" / "ads"


@dataclass
class Ad:
    image: str           # local file to show
    link: str            # opened when tapped


@dataclass
class AdSet:
    enabled: bool
    banner: Ad | None
    popup: Ad | None
    seconds: int = POPUP_SECONDS


def builtin_ads() -> AdSet:
    return AdSet(True, Ad(str(BUILTIN / "banner.png"), DEFAULT_LINK),
                 Ad(str(BUILTIN / "popup.png"), DEFAULT_LINK), POPUP_SECONDS)


def safe_url(url) -> str | None:
    """An https link on myjobhunter.in, else None."""
    if not isinstance(url, str) or len(url) > 500:
        return None
    try:
        u = urlparse(url.strip())
    except ValueError:
        return None
    if u.scheme != "https" or (u.hostname or "").lower() not in ALLOWED_HOSTS or u.username or u.password:
        return None
    if u.port not in (None, 443):
        return None
    return url.strip()


def safe_link(url) -> str | None:
    """Any plain https link (where tapping an ad from the Supabase table may go)."""
    if not isinstance(url, str) or len(url) > 500:
        return None
    try:
        u = urlparse(url.strip())
    except ValueError:
        return None
    if u.scheme != "https" or not u.hostname or u.username or u.password or u.port not in (None, 443):
        return None
    return url.strip()


def image_url_ok(url, hosts) -> str | None:
    """An https picture address on one of `hosts`."""
    ok = safe_link(url)
    if ok is None or (urlparse(ok).hostname or "").lower() not in hosts:
        return None
    return ok


def ads_from_rows(rows: list[dict], image_hosts) -> dict:
    """The Supabase "ads" table -> the same shape as parse_ads()."""
    out = {"enabled": False, "banner": None, "popup": None, "seconds": POPUP_SECONDS}
    for row in rows[:10]:
        slot = row.get("slot")
        if slot not in ("banner", "popup") or row.get("enabled") is not True:
            continue
        image = image_url_ok(row.get("image_url"), image_hosts)
        if image is None:
            continue
        out["enabled"] = True
        out[slot] = {"image": image, "link": safe_link(row.get("link")) or DEFAULT_LINK}
        if slot == "popup":
            try:
                out["seconds"] = max(3, min(30, int(row.get("seconds") or POPUP_SECONDS)))
            except (TypeError, ValueError):
                pass
    return out


def parse_ads(raw: bytes) -> dict:
    """Check the ad file. Returns {"enabled", "banner": {image, link}|None, "popup": ..., "seconds"}."""
    if len(raw) > MAX_JSON_BYTES:
        raise ValueError("ad file too big")
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("ad file is not an object")
    out = {"enabled": data.get("enabled", True) is not False, "banner": None, "popup": None,
           "seconds": POPUP_SECONDS}
    for slot in ("banner", "popup"):
        item = data.get(slot)
        if not isinstance(item, dict):
            continue
        image = safe_url(item.get("image"))
        if image is None:
            continue
        out[slot] = {"image": image, "link": safe_url(item.get("link")) or DEFAULT_LINK}
        if slot == "popup":
            try:
                out["seconds"] = max(3, min(30, int(item.get("seconds", POPUP_SECONDS))))
            except (TypeError, ValueError):
                pass
    return out


def _fetch(url: str, limit: int, hosts=frozenset(ALLOWED_HOSTS)) -> bytes:
    import urllib.request

    from .sync import _ssl_context

    if image_url_ok(url, hosts) is None:
        raise ValueError(f"not an allowed address: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "EMerger-app"})
    with urllib.request.urlopen(req, timeout=TIMEOUT, context=_ssl_context()) as r:  # nosec B310 - https on allowed hosts only
        final = r.geturl()
        if image_url_ok(final, hosts) is None:
            raise ValueError(f"redirected to a non-allowed address: {final}")
        body = r.read(limit + 1)
    if len(body) > limit:
        raise ValueError("download too big")
    return body


def _clean_png(src: Path, dst: Path) -> None:
    """Re-save a downloaded image as a plain PNG (checks it, drops anything else in the file)."""
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    with Image.open(src) as im:
        if im.format not in ("PNG", "JPEG", "WEBP", "GIF"):
            raise ValueError(f"unsupported image type {im.format}")
        im.load()
        im = im.convert("RGBA")
    if im.width > 1600:
        im = im.resize((1600, max(1, round(im.height * 1600 / im.width))))
    im.save(dst, "PNG")


class AdStore:
    """Keeps the current ads in <data_dir>/ads and refreshes them in the background."""

    def __init__(self, folder: Path, url: str = ADS_URL, fetch=None, remote=None, rows=None):
        """remote: a core.remote.Remote (Supabase) — then the "ads" table is used instead of `url`.
        fetch(url, limit) and rows(remote) can be replaced in tests."""
        self.dir = Path(folder)
        self.url = url
        self.remote = remote
        self.image_hosts = frozenset(ALLOWED_HOSTS | ({remote.host} if remote else set()))
        self._fetch = fetch or (lambda u, limit: _fetch(u, limit, self.image_hosts))
        self._rows = rows or self._supabase_rows
        self._lock = threading.Lock()
        self._busy = False

    @staticmethod
    def _supabase_rows(remote) -> list[dict]:
        from .remote import fetch_rows

        return fetch_rows(remote, "ads", "slot,image_url,link,seconds,enabled")

    def _load_meta(self) -> dict:
        if self.remote is not None:
            return ads_from_rows(self._rows(self.remote), self.image_hosts)
        return parse_ads(self._fetch(self.url, MAX_JSON_BYTES))

    # --------------------------------------------------------- what to show
    def current(self) -> AdSet:
        meta = self._meta()
        if not meta:
            return builtin_ads()
        if not meta.get("enabled", True):
            return AdSet(False, None, None)
        base = builtin_ads()
        ads = {}
        for slot in ("banner", "popup"):
            f = self.dir / f"{slot}.png"
            info = meta.get(slot)
            ads[slot] = Ad(str(f), info["link"]) if info and f.exists() else getattr(base, slot)
        return AdSet(True, ads["banner"], ads["popup"], int(meta.get("seconds", POPUP_SECONDS)))

    def _meta(self) -> dict | None:
        try:
            return json.loads((self.dir / "ads.json").read_text())
        except (OSError, ValueError):
            return None

    # ------------------------------------------------------------ refreshing
    def due(self, now: float | None = None) -> bool:
        try:
            last = (self.dir / "checked").stat().st_mtime
        except OSError:
            return True
        return (now or time.time()) - last >= REFRESH_EVERY

    def refresh(self, on_done=None, force: bool = False) -> bool:
        """Download the ad file (and new images) in the background. False if not needed now."""
        if not (self.url or self.remote) or (not force and not self.due()):
            return False
        with self._lock:
            if self._busy:
                return False
            self._busy = True
        threading.Thread(target=self._refresh, args=(on_done,), daemon=True).start()
        return True

    def refresh_now(self) -> bool:
        """Same as refresh, in this thread (tests). True when the ads changed."""
        return self._update()

    def _refresh(self, on_done):
        changed = False
        try:
            changed = self._update()
        except Exception as e:  # noqa: BLE001 - offline, bad file...: keep the ads we have
            log.info("ads not updated: %s", e)
        finally:
            with self._lock:
                self._busy = False
            if on_done:
                on_done(changed)

    def _update(self) -> bool:
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / "checked").touch()
        meta = self._load_meta()
        old = self._meta() or {}
        for slot in ("banner", "popup"):
            info = meta.get(slot)
            target = self.dir / f"{slot}.png"
            if not info:
                target.unlink(missing_ok=True)
                continue
            if (old.get(slot) or {}).get("image") == info["image"] and target.exists():
                continue
            tmp = self.dir / f"{slot}.download"
            clean = self.dir / f"{slot}.new.png"
            tmp.write_bytes(self._fetch(info["image"], MAX_IMAGE_BYTES))
            try:
                _clean_png(tmp, clean)
            finally:
                tmp.unlink(missing_ok=True)
            shutil.move(str(clean), str(target))
        (self.dir / "ads.json").write_text(json.dumps(meta))
        return meta != old


def popup_due(last_shown: str | None, today: date | None = None) -> bool:
    """The popup is shown once a day."""
    return (last_shown or "") != (today or date.today()).isoformat()
