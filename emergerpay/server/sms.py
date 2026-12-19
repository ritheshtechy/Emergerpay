"""Sending OTP codes by SMS.

EMP_SMS_PROVIDER selects the sender:
  * ``console`` (development only): keeps codes in memory and logs them.
    The server refuses to start with it in production, because it would
    write every login code to the server logs.
  * ``msg91``: MSG91's OTP API (a DLT-registered Indian SMS gateway).
    Needs MSG91_AUTH_KEY and MSG91_TEMPLATE_ID (your DLT-approved OTP
    template, with the code as its OTP variable). NOTE: written to MSG91's
    published v5 OTP API but not tested here against a live account: send
    one test OTP before going live.
"""

from __future__ import annotations

import json
import logging
import os
import urllib.parse
import urllib.request
from typing import Protocol

log = logging.getLogger("emergerpay.sms")


class SMSError(RuntimeError):
    pass


class SMSSender(Protocol):
    def send_otp(self, mobile: str, code: str) -> None: ...


def otp_text(code: str) -> str:
    return f"{code} is your EMerger login code. It expires in 5 minutes. Do not share it with anyone."


class ConsoleSender:
    """Development only: never use in production (codes end up in logs)."""

    production_safe = False

    def __init__(self) -> None:
        self.outbox: list[tuple[str, str]] = []

    def send_otp(self, mobile: str, code: str) -> None:
        self.outbox.append((mobile, otp_text(code)))
        log.warning("DEV SMS to +91%s: %s", mobile, otp_text(code))


class MSG91Sender:
    production_safe = True
    URL = "https://control.msg91.com/api/v5/otp"

    def __init__(self, auth_key: str, template_id: str, timeout: float = 10.0):
        if not auth_key or not template_id:
            raise SMSError("MSG91_AUTH_KEY and MSG91_TEMPLATE_ID must be set")
        self.auth_key, self.template_id, self.timeout = auth_key, template_id, timeout

    def send_otp(self, mobile: str, code: str) -> None:
        query = urllib.parse.urlencode({"template_id": self.template_id, "mobile": f"91{mobile}", "otp": code})
        req = urllib.request.Request(f"{self.URL}?{query}", data=b"{}", method="POST")
        req.add_header("authkey", self.auth_key)
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # nosec B310: fixed https URL
                body = json.loads(resp.read() or b"{}")
        except Exception as e:  # never log the code or the key
            raise SMSError(f"SMS provider error: {type(e).__name__}") from e
        if str(body.get("type", "")).lower() != "success":
            raise SMSError(f"SMS provider refused the message: {body.get('message', 'unknown error')}")


def get_sms_sender() -> SMSSender:
    provider = os.environ.get("EMP_SMS_PROVIDER", "console").lower()
    if provider == "console":
        return ConsoleSender()
    if provider == "msg91":
        return MSG91Sender(os.environ.get("MSG91_AUTH_KEY", ""), os.environ.get("MSG91_TEMPLATE_ID", ""))
    raise SMSError(f"Unknown EMP_SMS_PROVIDER '{provider}'")
