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
    p.mod, p.bound, p.granted, p.J = mod, bound, granted, autoclass
    yield p
    for name in ("android", "android.permissions", "android.runnable"):
        sys.modules.pop(name, None)


def install(plat, *apps):
    lst = plat.J("android.app.ApplicationPackageManager").installed
    lst.clear()
    for pkg, label, kind in apps:
        lst.add([pkg, label, kind])


def test_lists_known_and_unknown_upi_apps(plat):
    # WhatsApp/bank apps are not in our known list; their label comes back as
    # a Java String (pyjnius -> Python str) or another CharSequence.
    install(plat, ("com.phonepe.app", "PhonePe", "string"), ("com.whatsapp", "WhatsApp", "string"),
            ("com.bank.app", "My Bank", "builder"), ("com.google.android.apps.nbu.paisa.user", "GPay", "string"))
    apps = plat.installed_upi_apps()
    assert [a.name for a in apps] == ["Google Pay", "PhonePe", "WhatsApp", "My Bank"]
    assert apps[2].android_package == "com.whatsapp"


def test_no_upi_apps(plat):
    install(plat)
    assert plat.installed_upi_apps() == []
    assert plat.launch_upi("upi://pay?pa=a@b", None, lambda *a: None) is False


def launch_and_return(plat, result_code, extras):
    install(plat, ("com.phonepe.app", "PhonePe", "string"))
    got = []
    assert plat.launch_upi("upi://pay?pa=a.b@ybl&am=1", None, lambda r, c: got.append((r, c)))
    act = plat.activity
    assert act.lastRequest == plat.mod.UPI_REQUEST and act.lastStarted.action == "chooser"
    data = None
    if extras is not None:
        data = plat.J("android.content.Intent")()
        for k, v in extras.items():
            data.putExtra(k, v)
    plat.bound["on_activity_result"](plat.mod.UPI_REQUEST, result_code, data)
    return got[0]


def test_result_in_response_extra(plat):
    r, cancelled = launch_and_return(plat, -1, {"response": "txnId=T1&Status=SUCCESS&txnRef=R1"})
    assert r == "txnId=T1&Status=SUCCESS&txnRef=R1" and not cancelled


def test_result_as_separate_extras_with_numbers(plat):
    # Paytm-style: no "response" extra, values are Strings and Integers.
    r, cancelled = launch_and_return(plat, -1, {"Status": "SUCCESS", "txnId": "T9", "responseCode": 0})
    assert "Status=SUCCESS" in r and "txnId=T9" in r and "responseCode=0" in r and not cancelled


def test_user_backed_out_without_data(plat):
    assert launch_and_return(plat, 0, None) == (None, True)


def test_preferred_app_and_fallback(plat):
    from emergerpay.core.upi_apps import BY_KEY

    install(plat, ("com.phonepe.app", "PhonePe", "string"))
    plat.launch_upi("upi://pay?pa=a@b", BY_KEY["phonepe"], lambda *a: None)
    assert plat.activity.lastStarted.pkg == "com.phonepe.app"
    plat.launch_upi("upi://pay?pa=a@b", BY_KEY["gpay"], lambda *a: None)   # not installed
    assert plat.activity.lastStarted.action == "chooser"


def test_pick_image_copies_content(plat):
    got = []
    plat.pick_image(got.append)
    data = plat.J("android.content.Intent")().setData(plat.J("android.net.Uri").parse("content://img/1"))
    plat.bound["on_activity_result"](plat.mod.PICK_IMAGE_REQUEST, -1, data)
    assert got and Path(got[0]).read_bytes() == bytes([1, 2, 3, 4, 5])


def test_share_alarms_notify(plat, tmp_path):
    from datetime import datetime

    from emergerpay.core.reminders import Alarm

    f = tmp_path / "emergerpay_2026-12.csv"
    f.write_text("x")
    assert plat.share_file(f, "text/csv") == "emergerpay_2026-12.csv"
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
    plat.set_secure_screen(True)
    assert plat.activity.window.flags & 8192
    plat.set_secure_screen(False)
    assert not plat.activity.window.flags & 8192
    assert plat.is_device_compromised() in (False, True)
    assert plat.move_to_background() is True


def test_camera_helpers(plat):
    assert plat.camera_rotation() == 90
    cam = plat.J("android.hardware.Camera")()
    widget = types.SimpleNamespace(_camera=types.SimpleNamespace(_android_camera=cam))
    assert plat.set_torch(True, widget) and cam.params.flash == "torch"
    assert plat.set_torch(True) is True      # no preview open: CameraManager path


def test_permissions(plat):
    plat.request_notifications()
    assert "android.permission.POST_NOTIFICATIONS" in plat.granted
    got = []
    plat.request_camera(got.append)
    assert got == [True]


def test_dirs(plat):
    assert plat.data_dir().name == "emp_files" and plat.export_dir().name == "exports"


def test_open_upi_app_normally(plat):
    from emergerpay.core.upi_apps import BY_KEY

    install(plat, ("com.phonepe.app", "PhonePe", "string"))
    assert plat.open_upi_app(BY_KEY["phonepe"]) is True
    started = plat.activity.lastStarted
    assert started.action == "main" and started.pkg == "com.phonepe.app" and started.flags & 0x10000000
    assert plat.open_upi_app(BY_KEY["gpay"]) is False      # not installed
