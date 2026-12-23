"""Runs emergerpay/platform/android.py for real (pyjnius + a desktop JVM) against
stand-in Android classes in tests/android_fakes/ that keep the SDK's names and
declared return types. Catches Python<->Java conversion bugs, such as calling
.toString() on a value pyjnius already turned into a Python str, which closed
the app on the Settings and Confirm screens.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest

FAKES = Path(__file__).parent / "android_fakes"

if shutil.which("javac") is None:
    pytest.skip("needs a JDK", allow_module_level=True)
try:
    import jnius_config
except ImportError:
    pytest.skip("needs pyjnius (pip install pyjnius)", allow_module_level=True)


@pytest.fixture(scope="module")
def plat(tmp_path_factory):
    out = tmp_path_factory.mktemp("fakes")
    subprocess.run(["javac", "-nowarn", "-d", str(out), *map(str, FAKES.rglob("*.java"))],
                   check=True, capture_output=True)
    if "jnius" not in sys.modules:
        jnius_config.set_classpath(str(out))
    from jnius import autoclass

    # The python-for-android modules android.py imports.
    bound = {}
    android = types.ModuleType("android")
    android.activity = types.SimpleNamespace(bind=lambda **kw: bound.update(kw))
    perms = types.ModuleType("android.permissions")
    granted = set()
    perms.Permission = types.SimpleNamespace(CAMERA="android.permission.CAMERA")
    perms.check_permission = lambda p: p in granted
    perms.request_permissions = lambda ps, cb=None: (granted.update(ps), cb and cb(ps, [True] * len(ps)))
    runnable = types.ModuleType("android.runnable")
    runnable.run_on_ui_thread = lambda f: f
    sys.modules.update({"android": android, "android.permissions": perms, "android.runnable": runnable})

    import emergerpay.platform.android as mod

    mod._main = lambda fn, *a: fn(*a)   # deliver callbacks synchronously
    p = mod.AndroidPlatform()
    p.java_context = "system"   # desktop JVM: the test thread has no context class loader
    p.mod, p.bound, p.granted, p.J = mod, bound, granted, autoclass
    yield p
    for name in ("android", "android.permissions", "android.runnable"):
        sys.modules.pop(name, None)


def test_pick_image_copies_content(plat):
    got = []
    plat.pick_image(got.append)
    data = plat.J("android.content.Intent")().setData(plat.J("android.net.Uri").parse("content://img/1"))
    plat.bound["on_activity_result"](plat.mod.PICK_IMAGE_REQUEST, -1, data)
    assert got and Path(got[0]).read_bytes() == bytes([1, 2, 3, 4, 5])


def test_share_alarms_notify(plat, tmp_path):
    from datetime import datetime

    from emergerpay.core.reminders import Alarm

    f = tmp_path / "emerger_2026-12.csv"
    f.write_text("x")
    assert plat.share_file(f, "text/csv") == "emerger_2026-12.csv"
    sent = plat.activity.lastStarted
    assert sent.action == "chooser" and sent.chooserOf.streamExtra is not None
    log = plat.J("org.emerger.helpers.Reminders").log
    log.clear()
    plat.schedule_alarms([Alarm(1, "Tag your spends", "2 payments", datetime(2026, 12, 17, 21, 0))])
    plat.notify("Budget alert", "80% used")
    assert [str(x) for x in log.toArray()][0] == "cancelAll" and log.size() == 3


def test_security_and_window(plat):
    assert plat.biometric_available() is True
    got = []
    plat.authenticate_device(got.append)
    plat.bound["on_activity_result"](plat.mod.DEVICE_AUTH_REQUEST, -1, None)
    assert got == [True]
    assert plat.is_device_compromised() in (False, True)
    assert plat.move_to_background() is True


def test_notification_permission(plat):
    plat.request_notifications()
    assert "android.permission.POST_NOTIFICATIONS" in plat.granted


def test_dirs(plat):
    assert plat.data_dir().name == "emp_files" and plat.export_dir().name == "exports"


def test_shared_receipt_image_and_text(plat):
    Intent = plat.J("android.content.Intent")
    shared = Intent("android.intent.action.SEND")
    shared.setType("image/*")
    from jnius import cast

    uri = plat.J("android.net.Uri").parse("content://gpay/receipt.png")
    shared.putExtra("android.intent.extra.STREAM", cast("android.os.Parcelable", uri))
    shared.putExtra("android.intent.extra.TEXT", "Paid ₹40 to Metro Cafe")
    plat.activity.setIntent(shared)
    item = plat.take_shared()
    assert item.text == "Paid ₹40 to Metro Cafe" and Path(item.image_path).read_bytes() == bytes([1, 2, 3, 4, 5])
    assert plat.take_shared() is None                     # consumed: not imported twice


def test_share_while_app_open_calls_handler(plat):
    got = []
    plat.set_share_handler(got.append)
    Intent = plat.J("android.content.Intent")
    shared = Intent("android.intent.action.SEND")
    shared.putExtra("android.intent.extra.TEXT", "Paid ₹5 to X")
    plat.bound["on_new_intent"](shared)
    assert got and got[0].text == "Paid ₹5 to X" and got[0].image_path is None
    plat.bound["on_new_intent"](Intent("android.intent.action.MAIN"))   # not a share: ignored
    assert len(got) == 1


def test_read_text_with_ml_kit_callback(plat, tmp_path):
    """The screenshot is read through the Java helper's callback (implemented in Python)."""
    ocr = plat.J("org.emerger.helpers.ReceiptOcr")
    ocr.nextText = "Paid to\nAsma briyani king\n₹1"
    ocr.nextError = None
    got = []
    plat.read_text(str(tmp_path / "r.png"), lambda text, err, layout: got.append((text, err)))
    assert got == [("Paid to\nAsma briyani king\n₹1", "")]
    assert ocr.lastPath.endswith("r.png")
    assert not plat._ocr_pending                     # callback released after use


def test_read_text_reports_ml_kit_error(plat, tmp_path):
    ocr = plat.J("org.emerger.helpers.ReceiptOcr")
    ocr.nextError = "MlKitException: model not available"
    got = []
    plat.read_text(str(tmp_path / "r.png"), lambda text, err, layout: got.append((text, err)))
    ocr.nextError = None
    assert got == [("", "MlKitException: model not available")]


def test_read_text_passes_line_heights(plat, tmp_path):
    ocr = plat.J("org.emerger.helpers.ReceiptOcr")
    ocr.nextText, ocr.nextLayout, ocr.nextError = "Paid to\nCafe\n150", "28\tPaid to\n30\tCafe\n96\t150\n", None
    got = []
    plat.read_text(str(tmp_path / "r.png"), lambda *a: got.append(a))
    ocr.nextLayout = ""
    assert got == [("Paid to\nCafe\n150", "", "28\tPaid to\n30\tCafe\n96\t150\n")]


def test_secure_screen_flag(plat):
    plat.set_secure_screen(True)
    assert plat.activity.window.flags & 8192
    plat.set_secure_screen(False)
    assert not plat.activity.window.flags & 8192


def test_shared_file_too_large_is_refused(plat, monkeypatch):
    Intent = plat.J("android.content.Intent")
    shared = Intent("android.intent.action.SEND")
    from jnius import cast

    shared.putExtra("android.intent.extra.STREAM",
                    cast("android.os.Parcelable", plat.J("android.net.Uri").parse("content://x/huge.png")))
    plat.activity.setIntent(shared)
    monkeypatch.setattr(plat.mod, "MAX_SHARED_BYTES", 3)          # the fake stream is 5 bytes
    real = plat._copy_uri
    monkeypatch.setattr(plat, "_copy_uri", lambda uri, name: real(uri, name, max_bytes=3))
    item = plat.take_shared()
    assert item.image_path is None and "too large" in item.error


def test_share_from_the_receiver_activity(plat, tmp_path):
    """ShareActivity copied the screenshot into the cache and passed the path: we take it."""
    import os

    cache = Path(plat.activity.getCacheDir().getAbsolutePath()) / "shared"
    cache.mkdir(parents=True, exist_ok=True)
    src = cache / "receipt_1.img"
    src.write_bytes(b"PNG..")
    Intent = plat.J("android.content.Intent")
    shared = Intent("android.intent.action.SEND")
    shared.putExtra("org.emerger.SHARED_PATH", str(src))
    plat.activity.setIntent(shared)
    item = plat.take_shared()
    assert item and Path(item.image_path).read_bytes() == b"PNG.." and not src.exists()
    assert plat.take_shared() is None
    # a path outside our own cache is never read
    outside = tmp_path / "secret.img"
    outside.write_bytes(b"x")
    shared = Intent("android.intent.action.SEND")
    shared.putExtra("org.emerger.SHARED_PATH", str(outside))
    plat.activity.setIntent(shared)
    item = plat.take_shared()
    assert item.image_path is None and item.error and os.path.exists(outside)
    # an error from the receiver is shown
    shared = Intent("android.intent.action.SEND")
    shared.putExtra("org.emerger.SHARED_ERROR", "This file is too large to be a receipt screenshot.")
    plat.activity.setIntent(shared)
    assert "too large" in plat.take_shared().error


def test_fingerprint_status_and_prompt(plat):
    gate = plat.J("org.emerger.helpers.BiometricGate")
    for code, want in ((0, plat.FP_OK), (1, plat.FP_NONE_ENROLLED), (2, plat.FP_NO_HARDWARE),
                       (4, plat.FP_NO_SCREEN_LOCK)):
        gate.nextStatus = code
        assert plat.fingerprint_status() == want
    gate.nextStatus = 0
    got = []
    gate.nextCode = 0
    plat.authenticate_fingerprint(got.append)
    gate.nextCode = 1
    plat.authenticate_fingerprint(got.append)
    assert got == [True, False]


def test_one_tap_update_opens_the_installer(plat):
    inst = plat.J("org.emerger.helpers.UpdateInstaller")
    assert plat.can_install_updates
    for answer in ("started", "need_permission", "failed"):
        inst.next = answer
        assert plat.install_apk("/cache/updates/EMerger-0.0.5.apk") == answer
    assert inst.lastPath == "/cache/updates/EMerger-0.0.5.apk"
    assert str(plat.cache_dir()).endswith("cache")


def _share_stream(plat, link):
    from jnius import cast

    Intent = plat.J("android.content.Intent")
    shared = Intent("android.intent.action.SEND")
    shared.putExtra("android.intent.extra.STREAM", cast("android.os.Parcelable", plat.J("android.net.Uri").parse(link)))
    plat.activity.setIntent(shared)
    return plat.take_shared()


def test_shared_links_to_our_own_files_are_refused(plat):
    """Security 0.0.6: another app can't make EMerger import its own private files."""
    pm = plat.J("android.content.pm.PackageManager")
    pm.providers.put("org.emerger.emergerpay.exports", "org.emerger.emergerpay")
    pm.providers.put("com.example.otherprovider", "org.emerger.emergerpay")   # ours under any name
    pm.providers.put("com.google.android.apps.photos.contentprovider", "com.google.android.apps.photos")
    for link in ("file:///data/data/org.emerger.emergerpay/files/emergerpay.db",
                 "content://org.emerger.emergerpay.exports/emergerpay.db",
                 "content://com.example.otherprovider/x", "content:///nohost", "http://evil/x.png"):
        item = _share_stream(plat, link)
        assert item.image_path is None and item.error == "Couldn't open the shared file.", link
    item = _share_stream(plat, "content://com.google.android.apps.photos.contentprovider/1/receipt.png")
    assert item.image_path and not item.error          # a real share from another app still works


def test_made_up_share_details_are_ignored(plat, tmp_path):
    """Security 0.0.6: the launcher screen ignores paths and messages other apps make up."""
    Intent = plat.J("android.content.Intent")
    cache = Path(plat.activity.getCacheDir().getAbsolutePath())
    (cache / "updates").mkdir(parents=True, exist_ok=True)
    update = cache / "updates" / "EMerger-0.0.6.apk"
    update.write_bytes(b"PK..")
    shared = Intent("android.intent.action.SEND")
    shared.putExtra("org.emerger.SHARED_PATH", str(update))       # inside our cache, but not a share
    plat.activity.setIntent(shared)
    item = plat.take_shared()
    assert item.image_path is None and update.exists()
    shared = Intent("android.intent.action.SEND")
    shared.putExtra("org.emerger.SHARED_ERROR", "Your account is blocked. Call 98xxxxxx now.")
    plat.activity.setIntent(shared)
    assert plat.take_shared().error == "Couldn't open the shared file."


def test_background_update_check_is_configured(plat):
    rem = plat.J("org.emerger.helpers.Reminders")
    rem.log.clear()
    plat.configure_update_check("https://abcd.supabase.co", "sb_publishable_x", "EMerger {version} is ready", "Tap")
    assert list(rem.log) == ["update:https://abcd.supabase.co:EMerger {version} is ready"]
    assert plat.notifications_enabled() in (True, False, None)     # never raises
