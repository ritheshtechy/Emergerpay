"""One-tap update: download the new APK inside the app and check it before installing.

The file comes from the release's https link (GitHub Releases). Before it is handed to Android's
installer it must:
  - be a real APK (a zip file with AndroidManifest.xml), between 1 MB and 300 MB;
  - match the SHA-256 written in Supabase for that release (app_release.apk_sha256), when given.
Android then refuses any update not signed with the same key as the installed app, so a swapped
file can never replace EMerger.
"""
from __future__ import annotations

import hashlib
import re
import zipfile
from pathlib import Path
from urllib.parse import urlparse

MIN_BYTES = 1_000_000
MAX_BYTES = 300_000_000
CHUNK = 256 * 1024
TIMEOUT = 30
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


class Cancelled(Exception):
    pass


def clean_sha256(value) -> str:
    """The hash in lower case, or "" when missing or not a SHA-256."""
    v = str(value or "").strip().lower()
    return v if _HEX64.match(v) else ""


def updates_dir(cache_dir: Path) -> Path:
    return Path(cache_dir) / "updates"


def apk_path(cache_dir: Path, version: str) -> Path:
    safe = re.sub(r"[^0-9.]", "", version)[:20] or "new"
    return updates_dir(cache_dir) / f"EMerger-{safe}.apk"


def remove_old(cache_dir: Path, keep: Path | None = None) -> None:
    """Delete downloaded APKs (after updating, or before a new download)."""
    d = updates_dir(cache_dir)
    if not d.is_dir():
        return
    for f in d.iterdir():
        if f.is_file() and f != keep:
            try:
                f.unlink()
            except OSError:
                pass


def check_apk(path: Path, sha256: str = "") -> None:
    """Raises ValueError when the file is not the APK we expect."""
    size = path.stat().st_size
    if not MIN_BYTES <= size <= MAX_BYTES:
        raise ValueError("The download is incomplete. Please try again.")
    if sha256:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(CHUNK), b""):
                h.update(block)
        if h.hexdigest() != sha256:
            raise ValueError("The download doesn't match the official update. Please try again.")
    try:
        with zipfile.ZipFile(path) as z:
            if "AndroidManifest.xml" not in z.namelist():
                raise ValueError("The download is not an Android app.")
    except zipfile.BadZipFile:
        raise ValueError("The download is damaged. Please try again.") from None


def download(url: str, dest: Path, sha256: str = "", on_progress=None, cancelled=lambda: False,
             opener=None) -> Path:
    """Download url to dest (via a .part file), check it, return dest.

    on_progress(done_bytes, total_bytes or 0). cancelled() -> True stops (raises Cancelled).
    A file already downloaded and matching is reused.
    """
    if urlparse(url).scheme != "https":
        raise ValueError("only https is allowed")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        try:
            check_apk(dest, sha256)
            if on_progress:
                on_progress(dest.stat().st_size, dest.stat().st_size)
            return dest
        except (OSError, ValueError):
            dest.unlink(missing_ok=True)
    part = dest.with_suffix(".part")
    if opener is None:
        import urllib.request

        from .sync import _ssl_context

        def opener(u):
            req = urllib.request.Request(u, headers={"User-Agent": "EMerger-app"})
            return urllib.request.urlopen(req, timeout=TIMEOUT, context=_ssl_context())  # nosec B310
    try:
        with opener(url) as r:
            final = r.geturl() if hasattr(r, "geturl") else url
            if urlparse(final).scheme != "https":
                raise ValueError("redirected away from https")
            try:
                total = int(r.headers.get("Content-Length") or 0)
            except (TypeError, ValueError, AttributeError):
                total = 0
            if total > MAX_BYTES:
                raise ValueError("The update file is too big.")
            done = 0
            with open(part, "wb") as f:
                while True:
                    if cancelled():
                        raise Cancelled()
                    block = r.read(CHUNK)
                    if not block:
                        break
                    done += len(block)
                    if done > MAX_BYTES:
                        raise ValueError("The update file is too big.")
                    f.write(block)
                    if on_progress:
                        on_progress(done, total)
        if total and done != total:
            raise ValueError("The download stopped early. Please try again.")
        check_apk(part, sha256)
        part.replace(dest)
        return dest
    finally:
        part.unlink(missing_ok=True)
