"""Update notices: the app compares itself with the latest version in Supabase.

Table app_release (one row, see supabase/setup.sql):
    latest_version  newest version, e.g. "1.0.0"
    min_version     anything older must update (the notice can't be closed)
    apk_url         https link to the new APK (opened in the browser to download)
    notes           "what's new", shown in the notice
    size_mb         download size shown in the notice

Android doesn't let an app install updates by itself outside the Play Store: the
notice opens the download, and the user taps Install. The new APK must be signed
with the same key as the installed one.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

from .ads import safe_link

log = logging.getLogger(__name__)

CHECK_EVERY = 6 * 3600
OPTIONAL, REQUIRED = "optional", "required"


def parse_version(v) -> tuple[int, int, int] | None:
    try:
        parts = tuple(int(p) for p in str(v).strip().split("."))
    except ValueError:
        return None
    return parts if len(parts) == 3 and all(0 <= p < 100000 for p in parts) else None


@dataclass
class Release:
    latest: str
    minimum: str
    apk_url: str
    notes: str = ""
    size_mb: int = 0
    apk_sha256: str = ""      # checked before installing (one-tap update)

    def status(self, current: str) -> str | None:
        """None (up to date), OPTIONAL or REQUIRED for the installed version `current`."""
        have, latest, minimum = parse_version(current), parse_version(self.latest), parse_version(self.minimum)
        if have is None or latest is None or have >= latest:
            return None
        if minimum is not None and have < minimum:
            return REQUIRED
        return OPTIONAL


def release_from_row(row: dict) -> Release:
    latest = str(row.get("latest_version", ""))
    minimum = str(row.get("min_version") or "0.0.0")
    if parse_version(latest) is None or parse_version(minimum) is None:
        raise ValueError("bad version number in app_release")
    url = safe_link(row.get("apk_url"))
    if url is None:
        raise ValueError("apk_url must be an https link")
    notes = row.get("notes") or ""
    if not isinstance(notes, str):
        notes = ""
    try:
        size = max(0, min(500, int(row.get("size_mb") or 0)))
    except (TypeError, ValueError):
        size = 0
    from .apk_update import clean_sha256

    return Release(latest, minimum, url, notes.strip()[:500], size, clean_sha256(row.get("apk_sha256")))


def prompt_due(release: Release, current: str, last_prompt: str | None, today: date | None = None) -> bool:
    """Show the notice? Required: every time. Optional: once a day for each new version."""
    status = release.status(current)
    if status is None:
        return False
    if status == REQUIRED:
        return True
    return (last_prompt or "") != f"{release.latest}|{(today or date.today()).isoformat()}"


def prompt_key(release: Release, today: date | None = None) -> str:
    return f"{release.latest}|{(today or date.today()).isoformat()}"


class UpdateChecker:
    """Reads app_release in the background and remembers the last answer in <folder>/release.json."""

    def __init__(self, folder: Path, remote, rows=None):
        self.dir = Path(folder)
        self.remote = remote
        self._rows = rows or self._supabase_rows
        self._lock = threading.Lock()
        self._busy = False

    @staticmethod
    def _supabase_rows(remote) -> list[dict]:
        from .remote import fetch_rows

        try:
            return fetch_rows(remote, "app_release", "latest_version,min_version,apk_url,notes,size_mb,apk_sha256")
        except Exception:  # noqa: BLE001 - table made before 0.0.4 has no apk_sha256 column yet
            return fetch_rows(remote, "app_release", "latest_version,min_version,apk_url,notes,size_mb")

    def cached(self) -> Release | None:
        try:
            data = json.loads((self.dir / "release.json").read_text())
            return Release(**{k: v for k, v in data.items() if k in Release.__dataclass_fields__})
        except (OSError, ValueError, TypeError):
            return None

    def due(self, now: float | None = None) -> bool:
        try:
            last = (self.dir / "release.checked").stat().st_mtime
        except OSError:
            return True
        return (now or time.time()) - last >= CHECK_EVERY

    def check_now(self) -> Release | None:
        """Ask Supabase now (this thread). Raises when offline or the row is bad."""
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / "release.checked").touch()
        rows = self._rows(self.remote)
        if not rows:
            raise ValueError("app_release has no row")
        release = release_from_row(rows[0])
        (self.dir / "release.json").write_text(json.dumps(asdict(release)))
        return release

    def refresh(self, on_done, force: bool = False) -> bool:
        """Check in the background; on_done(release or None, error or None). False if skipped."""
        if self.remote is None or (not force and not self.due()):
            return False
        with self._lock:
            if self._busy:
                return False
            self._busy = True

        def work():
            release, error = None, None
            try:
                release = self.check_now()
            except Exception as e:  # noqa: BLE001 - offline etc.: keep the last answer
                error = e
                log.info("update check failed: %s", e)
            finally:
                with self._lock:
                    self._busy = False
            on_done(release, error)

        threading.Thread(target=work, daemon=True).start()
        return True
