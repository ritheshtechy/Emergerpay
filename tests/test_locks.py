"""0.0.4: PIN lock and fingerprint lock are separate; either, both or neither."""
from emergerpay.core.security import AppLock
from emergerpay.core.storage import Storage


def test_no_lock():
    lock = AppLock(Storage())
    assert not lock.enabled and not lock.pin_enabled and not lock.biometric
    assert lock.verify("anything")


def test_fingerprint_only_needs_no_pin():
    lock = AppLock(Storage())
    lock.set_biometric(True)
    assert lock.enabled and lock.biometric and not lock.pin_enabled
    assert not lock.verify("4826") and not lock.matches("4826")     # no PIN to unlock with


def test_pin_only_and_both():
    lock = AppLock(Storage())
    lock.set_pin("4826")
    assert lock.enabled and lock.pin_enabled and not lock.biometric
    lock.set_biometric(True)
    assert lock.pin_enabled and lock.biometric and lock.verify("4826")


def test_pin_off_keeps_fingerprint_and_disable_turns_both_off():
    lock = AppLock(Storage())
    lock.set_pin("4826")
    lock.set_biometric(True)
    lock.disable_pin()
    assert not lock.pin_enabled and lock.biometric and lock.enabled
    lock.set_pin("4826")
    lock.disable()
    assert not lock.enabled and not lock.biometric and not lock.pin_enabled
