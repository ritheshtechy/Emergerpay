"""Local app lock (FR-2) - a device PIN separate from (and never equal to) the UPI PIN.

We only ever store a salted PBKDF2 hash. The UPI PIN is never requested,
read or stored anywhere in EMerger.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time

from .storage import Storage

ITERATIONS = 200_000
MAX_ATTEMPTS = 5
# Each further round of 5 wrong PINs locks for longer (seconds).
LOCKOUT_STEPS = [30, 120, 600, 1800, 3600]
LOCKOUT_SECONDS = LOCKOUT_STEPS[0]


def _hash(pin: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, ITERATIONS).hex()


def validate_pin(pin: str) -> None:
    if not pin.isdigit() or not 4 <= len(pin) <= 6:
        raise ValueError("App lock PIN must be 4 to 6 digits")
    if len(set(pin)) == 1 or pin in "0123456789" or pin in "9876543210":
        raise ValueError("Choose a less obvious PIN")


class AppLock:
    def __init__(self, db: Storage, clock=time.time):
        self.db = db
        self.clock = clock

    # Two independent locks: an EMerger PIN, and the phone's fingerprint (with the phone's own
    # screen lock as its fallback). Either, both, or neither.
    @property
    def pin_enabled(self) -> bool:
        return self.db.get_setting("lock_hash") is not None

    @property
    def biometric(self) -> bool:
        return self.db.get_setting("lock_biometric") == "1"

    @property
    def enabled(self) -> bool:
        """EMerger asks to unlock when it opens (PIN lock, fingerprint lock, or both)."""
        return self.pin_enabled or self.biometric

    @property
    def pin_length(self) -> int:
        """Digits in the PIN, or 0 if unknown (a PIN set before lengths were stored)."""
        return int(self.db.get_setting("lock_len", "0") or 0)

    def matches(self, pin: str) -> bool:
        """Check a PIN without counting a failed attempt."""
        if not self.pin_enabled:
            return not self.enabled
        salt = bytes.fromhex(self.db.get_setting("lock_salt") or "")
        return hmac.compare_digest(_hash(pin, salt), self.db.get_setting("lock_hash") or "")

    def set_biometric(self, on: bool) -> None:
        self.db.set_setting("lock_biometric", "1" if on else "0")

    def set_pin(self, pin: str) -> None:
        validate_pin(pin)
        salt = secrets.token_bytes(16)
        self.db.set_setting("lock_salt", salt.hex())
        self.db.set_setting("lock_hash", _hash(pin, salt))
        self.db.set_setting("lock_len", str(len(pin)))
        self.db.set_setting("lock_failures", "0")

    def disable_pin(self) -> None:
        """Turn off the PIN lock only (a fingerprint lock stays)."""
        for k in ("lock_salt", "lock_hash", "lock_failures", "lock_until", "lock_len", "lock_strikes"):
            self.db.set_setting(k, None)

    def disable(self) -> None:
        """Turn off both locks."""
        self.disable_pin()
        self.db.set_setting("lock_biometric", None)

    def locked_out_for(self) -> int:
        until = float(self.db.get_setting("lock_until", "0") or 0)
        return max(0, int(until - self.clock()))

    def verify(self, pin: str) -> bool:
        if not self.pin_enabled:
            return not self.enabled
        if self.locked_out_for():
            return False
        if self.matches(pin):
            self.db.set_setting("lock_len", str(len(pin)))
            self.db.set_setting("lock_failures", "0")
            self.db.set_setting("lock_strikes", "0")
            return True
        fails = int(self.db.get_setting("lock_failures", "0") or 0) + 1
        self.db.set_setting("lock_failures", str(fails))
        if fails >= MAX_ATTEMPTS:
            strikes = int(self.db.get_setting("lock_strikes", "0") or 0)
            wait = LOCKOUT_STEPS[min(strikes, len(LOCKOUT_STEPS) - 1)]
            self.db.set_setting("lock_until", str(self.clock() + wait))
            self.db.set_setting("lock_strikes", str(strikes + 1))
            self.db.set_setting("lock_failures", "0")
        return False
