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


def jstr(value) -> str:
    """Text from a Java call as a Python str.

    pyjnius already turns a returned java.lang.String (also when declared as
    CharSequence or Object) into a Python str, which has no .toString();
    other Java objects (SpannableString, Integer...) still need toString().
    """
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        return str(value.toString())
    except Exception:
        return str(value)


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
        activity.bind(on_activity_result=self._on_activity_result, on_new_intent=self._on_new_intent)
        self._share_handler: Callable | None = None
        # Java helpers from android/emergerpay-helpers.aar (alarms, notifications, file sharing).
        self.Reminders = autoclass("org.emerger.helpers.Reminders")
        self.ExportProvider = autoclass("org.emerger.helpers.ExportProvider")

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
                label = jstr(found.get(i).loadLabel(pm)) or pkg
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
            # Preferred app was uninstalled: fall back to the chooser.
            app = None
            intent = self._upi_intent(uri)
            if intent.resolveActivity(pm) is None:
                return False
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
                            parts.append(f"{jstr(key)}={jstr(val)}")
                        response = "&".join(parts) or None
            cancelled = result_code != RESULT_OK and not response
            _main(on_result, response, cancelled)

        self._handlers[UPI_REQUEST] = handler
        self.activity.startActivityForResult(intent, UPI_REQUEST)
        return True

    def open_upi_app(self, app: UPIApp) -> bool:
        intent = self.activity.getPackageManager().getLaunchIntentForPackage(app.android_package)
        if intent is None:
            return False
        intent.addFlags(self.Intent.FLAG_ACTIVITY_NEW_TASK)
        self.activity.startActivity(intent)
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
            _main(on_picked, str(self._copy_uri(data.getData(), "picked_image.img")))

        self._handlers[PICK_IMAGE_REQUEST] = handler
        self.activity.startActivityForResult(intent, PICK_IMAGE_REQUEST)

    # ------------------------------------------------- shared receipts
    def _copy_uri(self, uri, name: str) -> Path:
        """Copy a content:// (or file://) stream into the app's folder so PIL/OCR can open it."""
        stream = self.activity.getContentResolver().openInputStream(uri)
        out = self.data_dir() / name
        out.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(out, "wb") as fh:
                buf = bytearray(65536)
                while True:
                    n = stream.read(buf)
                    if n == -1:
                        break
                    fh.write(bytes(buf[:n]))
        finally:
            stream.close()
        return out

    def set_share_handler(self, handler: Callable) -> None:
        """handler(SharedItem) is called on the UI thread for every receipt shared to the app."""
        self._share_handler = handler

    def take_shared(self, intent=None):
        """Read a "Share" sent to EMerger Pay (receipt image and/or text), once."""
        from .base import SharedItem

        intent = intent if intent is not None else self.activity.getIntent()
        if intent is None or jstr(intent.getAction()) != self.Intent.ACTION_SEND:
            return None
        text = jstr(intent.getStringExtra(self.Intent.EXTRA_TEXT))
        uri = intent.getParcelableExtra(self.Intent.EXTRA_STREAM)
        if uri is not None:
            from jnius import cast  # type: ignore

            # Returned as a plain Parcelable; Android's ContentResolver needs a Uri.
            uri = cast("android.net.Uri", uri)
        if uri is None:
            clip = intent.getClipData()
            if clip is not None and clip.getItemCount() > 0:
                uri = clip.getItemAt(0).getUri()
        image = None
        if uri is not None:
            try:
                image = str(self._copy_uri(uri, "shared_receipt.img"))
            except Exception:
                log.exception("could not read the shared image")
        # Consume it so a restart or rotation doesn't import it again.
        self.activity.setIntent(self.Intent())
        if not image and not text:
            return None
        return SharedItem(image_path=image, text=text)

    def _on_new_intent(self, intent):
        # A share arriving while the app is already open.
        try:
            item = self.take_shared(intent)
        except Exception:
            log.exception("reading shared item failed")
            return
        if item is not None and self._share_handler is not None:
            _main(self._share_handler, item)

    def ocr_image(self, path: str) -> str:
        """Read the text in a screenshot on the phone (Google ML Kit, offline). Call off the UI thread."""
        try:
            InputImage = self.autoclass("com.google.mlkit.vision.common.InputImage")
            TextRecognition = self.autoclass("com.google.mlkit.vision.text.TextRecognition")
            Options = self.autoclass("com.google.mlkit.vision.text.latin.TextRecognizerOptions")
            Tasks = self.autoclass("com.google.android.gms.tasks.Tasks")
            File = self.autoclass("java.io.File")
            image = InputImage.fromFilePath(self.activity, self.Uri.fromFile(File(path)))
            client = TextRecognition.getClient(Options.DEFAULT_OPTIONS)
            try:
                result = getattr(Tasks, "await")(client.process(image))   # "await" is a Python keyword
                return jstr(result.getText())
            finally:
                client.close()
        finally:
            # Android aborts the app if a thread that used Java exits still attached.
            import threading

            if threading.current_thread() is not threading.main_thread():
                try:
                    from jnius import detach  # type: ignore

                    detach()
                except Exception:
                    pass

    def set_torch(self, on: bool, camera_widget=None) -> bool:
        # While the scanner preview is open the camera is held by Kivy, so the
        # torch must be switched through that camera's own parameters.
        try:
            core = getattr(camera_widget, "_camera", None)
            cam = getattr(core, "_android_camera", None)
            if cam is not None:
                params = cam.getParameters()
                modes = params.getSupportedFlashModes()
                want = "torch" if on else "off"
                if modes is None or not modes.contains(want):
                    return False
                params.setFlashMode(want)
                cam.setParameters(params)
                return True
            Context = self.autoclass("android.content.Context")
            cm = self.activity.getSystemService(Context.CAMERA_SERVICE)
            cm.setTorchMode(cm.getCameraIdList()[0], bool(on))
            return True
        except Exception:
            log.info("Torch unavailable", exc_info=True)
            return False

    def camera_rotation(self) -> int:
        """Degrees to rotate the back camera preview for the current display."""
        try:
            Camera = self.autoclass("android.hardware.Camera")
            info = self.autoclass("android.hardware.Camera$CameraInfo")()
            Camera.getCameraInfo(0, info)
            rotation = self.activity.getWindowManager().getDefaultDisplay().getRotation()
            degrees = [0, 90, 180, 270][rotation]
            return (info.orientation - degrees + 360) % 360
        except Exception:
            return 90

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
    def request_notifications(self) -> None:
        """Android 13+ needs runtime permission before any notification shows."""
        try:
            Build = self.autoclass("android.os.Build$VERSION")
            if Build.SDK_INT < 33:
                return
            from android.permissions import check_permission, request_permissions  # type: ignore

            perm = "android.permission.POST_NOTIFICATIONS"
            if not check_permission(perm):
                request_permissions([perm])
        except Exception:
            log.exception("notification permission request failed")

    def notify(self, title: str, body: str) -> None:
        try:
            self.Reminders.notifyNow(self.activity, 2, title, body)
        except Exception:
            log.exception("notification failed")

    def schedule_alarms(self, alarms) -> None:
        """Replace all scheduled reminders with ``alarms`` (core.reminders.Alarm)."""
        try:
            self.Reminders.cancelAll(self.activity)
            for a in alarms:
                self.Reminders.schedule(self.activity, a.id, int(a.when.timestamp() * 1000), a.title, a.body)
        except Exception:
            log.exception("could not schedule reminders")

    def share_file(self, path: Path, mime: str) -> str | None:
        """Save a copy to Downloads and open the share sheet. Returns the Downloads name."""
        saved = None
        try:
            saved = self.ExportProvider.saveToDownloads(self.activity, str(path), mime)
        except Exception:
            log.exception("save to Downloads failed")
        try:
            uri = self.ExportProvider.uriFor(self.activity, str(path))
            intent = self.Intent(self.Intent.ACTION_SEND)
            intent.setType(mime)
            from jnius import cast  # type: ignore

            intent.putExtra(self.Intent.EXTRA_STREAM, cast("android.os.Parcelable", uri))
            ClipData = self.autoclass("android.content.ClipData")
            intent.setClipData(ClipData.newRawUri("", uri))
            intent.addFlags(self.Intent.FLAG_GRANT_READ_URI_PERMISSION)
            String = self.autoclass("java.lang.String")
            self.activity.startActivity(self.Intent.createChooser(intent, String("Share export")))
        except Exception:
            log.exception("share failed")
        return saved

    def move_to_background(self) -> bool:
        self.activity.moveTaskToBack(True)
        return True

    def vibrate(self) -> None:
        try:
            from plyer import vibrator  # type: ignore

            vibrator.vibrate(0.05)
        except Exception:
            pass
