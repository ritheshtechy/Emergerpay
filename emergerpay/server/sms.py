"""Pluggable SMS sender for OTPs.

Set EMP_SMS_PROVIDER=console (default) to log OTPs, or implement a provider
class for your DLT-registered Indian SMS gateway (MSG91, Gupshup, Twilio...).
"""

from __future__ import annotations

import logging
import os
from typing import Protocol

log = logging.getLogger("emergerpay.sms")


class SMSSender(Protocol):
    def send(self, mobile: str, text: str) -> None: ...


class ConsoleSender:
    def __init__(self) -> None:
        self.outbox: list[tuple[str, str]] = []

    def send(self, mobile: str, text: str) -> None:
        self.outbox.append((mobile, text))
        log.warning("SMS to +91%s: %s", mobile, text)


def get_sms_sender() -> SMSSender:
    provider = os.environ.get("EMP_SMS_PROVIDER", "console")
    if provider == "console":
        return ConsoleSender()
    raise RuntimeError(f"SMS provider '{provider}' is not configured. Implement it in emergerpay/server/sms.py")
