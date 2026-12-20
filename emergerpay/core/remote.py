"""Read-only access to the EMerger Supabase project (latest version + ads).

The app READS two small tables (app_release, ads) with the project's public key, and
calls four profile functions (supabase/profiles.sql) that store only the user's name,
email, 5-digit code and daily counts of app opens and expenses added. No amounts,
payees, UPI IDs, notes or screenshots are ever sent.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from urllib.parse import quote, urlparse

MAX_BYTES = 64 * 1024
TIMEOUT = 10


@dataclass(frozen=True)
class Remote:
    url: str          # https://<project>.supabase.co
    key: str          # public (publishable / anon) key

    @property
    def host(self) -> str:
        return (urlparse(self.url).hostname or "").lower()

    def storage_prefix(self) -> str:
        return f"{self.url}/storage/v1/object/public/"


def check_project_url(url: str) -> str:
    """A plain https project address, without path, user, port or query."""
    url = (url or "").strip().rstrip("/")
    u = urlparse(url)
    if u.scheme != "https" or not u.hostname or u.username or u.password or u.port not in (None, 443) \
            or u.path not in ("", "/") or u.query or u.fragment:
        raise ValueError("SUPABASE_URL must look like https://<project-id>.supabase.co")
    return f"https://{u.hostname.lower()}"


def configured() -> Remote | None:
    """The Supabase project from config.py (or EMP_SUPABASE_URL / EMP_SUPABASE_KEY), if set."""
    from .. import config

    url = os.environ.get("EMP_SUPABASE_URL", config.SUPABASE_URL)
    key = os.environ.get("EMP_SUPABASE_KEY", config.SUPABASE_KEY)
    if not url or not key:
        return None
    if key.startswith("sb_secret_") or _is_service_role(key):
        raise ValueError("Use the PUBLIC (publishable/anon) Supabase key in the app, never the secret key")
    return Remote(check_project_url(url), key.strip())


def _is_service_role(key: str) -> bool:
    """Legacy keys are JWTs: refuse one whose role is service_role."""
    parts = key.split(".")
    if len(parts) != 3:
        return False
    import base64

    try:
        pad = parts[1] + "=" * (-len(parts[1]) % 4)
        return json.loads(base64.urlsafe_b64decode(pad)).get("role") == "service_role"
    except (ValueError, UnicodeDecodeError, AttributeError):
        return False


def https_get(url: str, headers: dict | None = None, limit: int = MAX_BYTES) -> bytes:
    """GET an https URL with certificate checks and a size cap. Redirects must stay on https."""
    import urllib.request

    from .sync import _ssl_context

    if urlparse(url).scheme != "https":
        raise ValueError("only https is allowed")
    req = urllib.request.Request(url, headers={"User-Agent": "EMerger-app", **(headers or {})})
    with urllib.request.urlopen(req, timeout=TIMEOUT, context=_ssl_context()) as r:  # nosec B310 - https only
        if urlparse(r.geturl()).scheme != "https":
            raise ValueError("redirected away from https")
        body = r.read(limit + 1)
    if len(body) > limit:
        raise ValueError("response too big")
    return body


def https_post_json(url: str, payload, headers: dict | None = None, limit: int = MAX_BYTES):
    """POST JSON to an https URL (certificate checks, no redirects off https, size cap); returns the JSON reply."""
    import urllib.request

    from .sync import _ssl_context

    if urlparse(url).scheme != "https":
        raise ValueError("only https is allowed")
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "User-Agent": "EMerger-app", "Content-Type": "application/json", "Accept": "application/json",
        **(headers or {})})
    with urllib.request.urlopen(req, timeout=TIMEOUT, context=_ssl_context()) as r:  # nosec B310 - https only
        if urlparse(r.geturl()).scheme != "https":
            raise ValueError("redirected away from https")
        reply = r.read(limit + 1)
    if len(reply) > limit:
        raise ValueError("response too big")
    return json.loads(reply.decode("utf-8")) if reply.strip() else None


def fetch_rows(remote: Remote, table: str, select: str, get=https_get) -> list[dict]:
    """Rows of a public table via the REST API (read-only)."""
    if not table.isidentifier() or not all(c.isidentifier() for c in select.split(",")):
        raise ValueError("bad table or column name")
    url = f"{remote.url}/rest/v1/{quote(table)}?select={quote(select, safe=',')}"
    headers = {"apikey": remote.key, "Accept": "application/json"}
    if remote.key.count(".") == 2:            # legacy anon key (a JWT) also goes here
        headers["Authorization"] = f"Bearer {remote.key}"
    rows = json.loads(get(url, headers).decode("utf-8"))
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ValueError("unexpected reply from Supabase")
    return rows
