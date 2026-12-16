"""Android implementation via pyjnius (python-for-android).

UPI handoff (PRD section 5): we fire an ACTION_VIEW intent for the
``upi://pay`` URI with startActivityForResult. The UPI app returns its
result as the ``response`` string extra (``txnId=..&Status=SUCCESS&..``).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable

from kivy.clock import Clock

from ..core.upi_apps import BY_PACKAGE, UPI_APPS, UPIApp
from .base import Platform, UPIResultCallback

log = logging.getLogger("emergerpay.android")

UPI_REQUEST = 4721
DEVICE_AUTH_REQUEST = 4722
PICK_IMAGE_REQUEST = 4723
RESULT_OK = -1


def _main(fn, *args):
    Clock.schedule_once(lambda dt: fn(*args), 0)


class AndroidPlatform(Platform):
    name = "android"

    def __init__(self) -> None:
        from android import activity  # type: ignore
        from jnius import autoclass  # type: ignore

        self.autoclass = autoclass
        self.activity = autoclass("org.kivy.android.PythonActivity").mActivity
        self.Intent = autoclass("android.content.Intent")
        self.Uri = autoclass("android.net.Uri")
        self._handlers: dict[int, Callable] = {}
        activity.bind(on_activity_result=self._on_activity_result)
        # Allow file:// URIs for sharing exports without a FileProvider.
        StrictMode = autoclass("android.os.StrictMode")
        StrictMode.setVmPolicy(autoclass("android.os.StrictMode$VmPolicy$Builder")().build())

    # -------------------------------------------------------------- dirs
    def data_dir(self) -> Path:
        return Path(self.activity.getFilesDir().getAbsolutePath())

    def export_dir(self) -> Path:
        ext = self.activity.getExternalFilesDir(None)
        return Path(ext.getAbsolutePath() if ext else self.data_dir()) / "exports"

    # ------------------------------------------------------ activity result
    def _on_activity_result(self, request_code, result_code, data):
        handler = self._handlers.pop(request_code, None)
        if handler is None:
            return
        try:
            handler(result_code, data)
        except Exception:  # pragma: no cover - never crash the activity
            log.exception("activity result handler failed")

    # ------------------------------------------------------------- UPI
    def _upi_intent(self, uri: str):
        intent = self.Intent(self.Intent.ACTION_VIEW)
        intent.setData(self.Uri.parse(uri))
        return intent

    def installed_upi_apps(self) -> list[UPIApp]:
        pm = self.activity.getPackageManager()
        found = pm.queryIntentActivities(self._upi_intent("upi://pay?pa=test@upi&pn=t&am=1&cu=INR"), 0)
        apps: list[UPIApp] = []
        seen = set()
        for i in range(found.size()):
            info = found.get(i).activityInfo
            pkg = info.packageName
            if pkg in seen:
                continue
            seen.add(pkg)
            known = BY_PACKAGE.get(pkg)
            if known:
                apps.append(known)
            else:
                label = str(found.get(i).loadLabel(pm).toString())
                apps.append(UPIApp(pkg, label, pkg, "", ""))
        order = {a.key: n for n, a in enumerate(UPI_APPS)}
        return sorted(apps, key=lambda a: order.get(a.key, 99))

    def launch_upi(self, uri: str, app: UPIApp | None, on_result: UPIResultCallback) -> bool:
        intent = self._upi_intent(uri)
        if app is not None:
            intent.setPackage(app.android_package)
        pm = self.activity.getPackageManager()
        if intent.resolveActivity(pm) is None:
            if app is None:
                return False
            intent = self._upi_intent(uri)  # preferred app gone: fall back to chooser
        if app is None:
            String = self.autoclass("java.lang.String")
            intent = self.Intent.createChooser(intent, String("Pay with"))

        def handler(result_code, data):
            response = None
            if data is not None:
                response = data.getStringExtra("response")
                if not response:
                    extras = data.getExtras()
                    if extras is not None:
                        parts = []
                        for key in extras.keySet().toArray():
                            val = extras.get(key)
                            parts.append(f"{key}={val.toString() if val is not None else ''}")
                        response = "&".join(parts) or None
            cancelled = result_code != RESULT_OK and not response
            _main(on_result, response, cancelled)

        self._handlers[UPI_REQUEST] = handler
        self.activity.startActivityForResult(intent, UPI_REQUEST)
        return True

    def open_url(self, url: str) -> None:
        intent = self._upi_intent(url)
        self.activity.startActivity(intent)

    # ------------------------------------------------------- permissions
    def request_camera(self, on_done: Callable[[bool], None]) -> None:
        from android.permissions import Permission, check_permission, request_permissions  # type: ignore

        if check_permission(Permission.CAMERA):
            on_done(True)
            return
        request_permissions([Permission.CAMERA], lambda perms, grants: _main(on_done, bool(grants and grants[0])))

    def pick_image(self, on_picked: Callable[[str | None], None]) -> None:
        intent = self.Intent(self.Intent.ACTION_GET_CONTENT)
        intent.setType("image/*")

        def handler(result_code, data):
            if result_code != RESULT_OK or data is None or data.getData() is None:
                _main(on_picked, None)
                return
            uri = data.getData()
            # Copy content:// stream to a temp file PIL can open.
            stream = self.activity.getContentResolver().openInputStream(uri)
            out = self.data_dir() / "picked_qr.img"
            with open(out, "wb") as fh:
                buf = bytearray(65536)
                while True:
                    n = stream.read(buf)
                    if n == -1:
                        break
                    fh.write(bytes(buf[:n]))
            stream.close()
            _main(on_picked, str(out))

        self._handlers[PICK_IMAGE_REQUEST] = handler
        self.activity.startActivityForResult(intent, PICK_IMAGE_REQUEST)

    def set_torch(self, on: bool) -> bool:
        try:
            Context = self.autoclass("android.content.Context")
            cm = self.activity.getSystemService(Context.CAMERA_SERVICE)
            cm.setTorchMode(cm.getCameraIdList()[0], bool(on))
            return True
        except Exception:
            log.info("Torch unavailable while camera preview is open")
            return False

    # ---------------------------------------------------------- security
    def set_secure_screen(self, on: bool) -> None:
        from android.runnable import run_on_ui_thread  # type: ignore

        LayoutParams = self.autoclass("android.view.WindowManager$LayoutParams")
        window = self.activity.getWindow()

        @run_on_ui_thread
        def apply():
            if on:
                window.addFlags(LayoutParams.FLAG_SECURE)
            else:
                window.clearFlags(LayoutParams.FLAG_SECURE)

        apply()

    def is_device_compromised(self) -> bool:
        Build = self.autoclass("android.os.Build")
        if Build.TAGS and "test-keys" in str(Build.TAGS):
            return True
        for p in ("/system/bin/su", "/system/xbin/su", "/sbin/su", "/system/app/Superuser.apk",
                  "/data/local/xbin/su", "/data/local/bin/su", "/system/sd/xbin/su"):
            if Path(p).exists():
                return True
        return False

    def _keyguard(self):
        Context = self.autoclass("android.content.Context")
        return self.activity.getSystemService(Context.KEYGUARD_SERVICE)

    def biometric_available(self) -> bool:
        try:
            return bool(self._keyguard().isDeviceSecure())
        except Exception:
            return False

    def authenticate_device(self, on_done: Callable[[bool], None]) -> None:
        """Device biometrics / screen lock via the system confirm-credential screen."""
        intent = self._keyguard().createConfirmDeviceCredentialIntent("Unlock EMerger Pay", "")
        if intent is None:
            on_done(False)
            return
        self._handlers[DEVICE_AUTH_REQUEST] = lambda rc, data: _main(on_done, rc == RESULT_OK)
        self.activity.startActivityForResult(intent, DEVICE_AUTH_REQUEST)

    # ---------------------------------------------- notifications/sharing
    def notify(self, title: str, body: str) -> None:
        try:
            from plyer import notification  # type: ignore

            notification.notify(title=title, message=body, app_name="EMerger Pay", toast=False)
        except Exception:
            log.exception("notification failed")

    def start_reminder_service(self) -> None:
        try:
            service = self.autoclass("org.emerger.emergerpay.ServiceReminders")
            service.start(self.activity, "")
        except Exception:
            log.exception("could not start reminder service")

    def share_file(self, path: Path, mime: str) -> None:
        File = self.autoclass("java.io.File")
        intent = self.Intent(self.Intent.ACTION_SEND)
        intent.setType(mime)
        intent.putExtra(self.Intent.EXTRA_STREAM, self.Uri.fromFile(File(str(path))))
        intent.addFlags(self.Intent.FLAG_GRANT_READ_URI_PERMISSION)
        String = self.autoclass("java.lang.String")
        self.activity.startActivity(self.Intent.createChooser(intent, String("Share export")))

    def vibrate(self) -> None:
        try:
            from plyer import vibrator  # type: ignore

            vibrator.vibrate(0.05)
        except Exception:
            pass
