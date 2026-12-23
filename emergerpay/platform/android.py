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

from .base import MAX_SHARED_BYTES, MAX_SHARED_TEXT, Platform

log = logging.getLogger("emergerpay.android")

# The only messages ShareActivity sends (anything else is replaced: another app could start the
# main screen with its own text, e.g. a fake "account blocked, call ..." warning).
SHARE_ERRORS = ("This file is too large to be a receipt screenshot.", "Couldn't open the shared file.")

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
        self._fp_listeners: set = set()
        # Java helpers from android/emergerpay-helpers.aar (alarms, notifications, file sharing).
        self.Reminders = autoclass("org.emerger.helpers.Reminders")
        self.ExportProvider = autoclass("org.emerger.helpers.ExportProvider")
        self.ReceiptOcr = autoclass("org.emerger.helpers.ReceiptOcr")
        self._ocr_pending: set = set()
        self.java_context = "app"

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
    # ------------------------------------------------------- permissions
    def pick_image(self, on_picked: Callable[[str | None], None]) -> None:
        intent = self.Intent(self.Intent.ACTION_GET_CONTENT)
        intent.setType("image/*")

        def handler(result_code, data):
            if result_code != RESULT_OK or data is None or data.getData() is None:
                _main(on_picked, None)
                return
            try:
                _main(on_picked, str(self._copy_uri(data.getData(), "picked_image.img")))
            except Exception:  # noqa: BLE001 - too big, refused link, unreadable: nothing picked
                log.exception("could not read the picked image")
                _main(on_picked, None)

        self._handlers[PICK_IMAGE_REQUEST] = handler
        self.activity.startActivityForResult(intent, PICK_IMAGE_REQUEST)

    # ------------------------------------------------- shared receipts
    def _copy_uri(self, uri, name: str, max_bytes: int = MAX_SHARED_BYTES) -> Path:
        """Copy a content:// (or file://) stream into the app's folder so PIL/OCR can open it.

        Files from other apps are untrusted: the copy stops at max_bytes, and only content://
        links from other apps are read (see _foreign_content).
        """
        if not self._foreign_content(uri):
            raise ValueError("Couldn't open the shared file.")
        stream = self.activity.getContentResolver().openInputStream(uri)
        out = self.data_dir() / name
        out.parent.mkdir(parents=True, exist_ok=True)
        total = 0
        try:
            with open(out, "wb") as fh:
                buf = bytearray(65536)
                while True:
                    n = stream.read(buf)
                    if n == -1:
                        break
                    total += n
                    if total > max_bytes:
                        raise ValueError("This file is too large to be a receipt screenshot.")
                    fh.write(bytes(buf[:n]))
        except Exception:
            out.unlink(missing_ok=True)
            raise
        finally:
            stream.close()
        return out

    def _foreign_content(self, uri) -> bool:
        """A content:// link served by another app. Refuses file:// links and EMerger's own
        providers, so another app can't make EMerger import its own private files."""
        try:
            if jstr(uri.getScheme()).lower() != "content":
                return False
            authority = jstr(uri.getAuthority())
            if not authority:
                return False
            own = self.activity.getPackageName()
            info = self.activity.getPackageManager().resolveContentProvider(authority, 0)
            if info is not None and jstr(info.packageName) == jstr(own):
                return False
            return not authority.startswith(jstr(own) + ".")
        except Exception:
            log.exception("could not check the shared link")
            return False

    def _shared_copy(self, path: str) -> str | None:
        """Move the receiver's copy into our data folder: only a file ShareActivity wrote, in
        cache/shared/ (the main screen can be started by any app with made-up extras)."""
        import shutil

        shared = (Path(jstr(self.activity.getCacheDir().getAbsolutePath())) / "shared").resolve()
        src = Path(path).resolve()
        if src.parent != shared or not src.name.startswith("receipt_") or not src.is_file() \
                or src.stat().st_size > MAX_SHARED_BYTES:
            return None
        out = self.data_dir() / "shared_receipt.img"
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), out)
        return str(out)

    def set_share_handler(self, handler: Callable) -> None:
        """handler(SharedItem) is called on the UI thread for every receipt shared to the app."""
        self._share_handler = handler

    def take_shared(self, intent=None):
        """Read a "Share" sent to EMerger (receipt image and/or text), once."""
        from .base import SharedItem

        intent = intent if intent is not None else self.activity.getIntent()
        if intent is None or jstr(intent.getAction()) != self.Intent.ACTION_SEND:
            return None
        text = jstr(intent.getStringExtra(self.Intent.EXTRA_TEXT))[:MAX_SHARED_TEXT]
        # From ShareActivity (the Share-menu target): it already copied the screenshot into our
        # cache and opened us in our own task.
        copied = jstr(intent.getStringExtra("org.emerger.SHARED_PATH"))
        relayed_error = jstr(intent.getStringExtra("org.emerger.SHARED_ERROR"))
        if relayed_error and relayed_error not in SHARE_ERRORS:
            relayed_error = "Couldn't open the shared file."     # only our own wording is ever shown
        if copied or relayed_error:
            self.activity.setIntent(self.Intent())
            image = self._shared_copy(copied) if copied else None
            error = relayed_error or ("" if image or not copied else "Couldn't open the shared file.")
            if not image and not text and not error:
                return None
            return SharedItem(image_path=image, text=text, error=error)
        uri = intent.getParcelableExtra(self.Intent.EXTRA_STREAM)
        if uri is not None:
            from jnius import cast  # type: ignore

            # Returned as a plain Parcelable; Android's ContentResolver needs a Uri.
            uri = cast("android.net.Uri", uri)
        if uri is None:
            clip = intent.getClipData()
            if clip is not None and clip.getItemCount() > 0:
                uri = clip.getItemAt(0).getUri()
        image, error = None, ""
        if uri is not None:
            try:
                image = str(self._copy_uri(uri, "shared_receipt.img"))
            except ValueError as e:
                error = str(e)
            except Exception:
                log.exception("could not read the shared image")
                error = "Couldn't open the shared file."
        # Consume it so a restart or rotation doesn't import it again.
        self.activity.setIntent(self.Intent())
        if not image and not text and not error:
            return None
        return SharedItem(image_path=image, text=text, error=error)

    def _on_new_intent(self, intent):
        # A share arriving while the app is already open.
        try:
            item = self.take_shared(intent)
        except Exception:
            log.exception("reading shared item failed")
            return
        if item is not None and self._share_handler is not None:
            _main(self._share_handler, item)

    def _ocr_finished(self, callback, on_done, text: str, error: str, layout: str) -> None:
        self._ocr_pending.discard(callback)
        on_done(text, error, layout)

    def read_text(self, path: str, on_done: Callable[[str, str, str], None]) -> None:
        """Read the text in a screenshot with Google ML Kit, on the phone.

        on_done(text, error, layout) is called on the UI thread; layout has one
        "height<TAB>text" line per text line (the amount is the tallest number). ML Kit runs in the
        background itself; we start it from the UI thread because a Python
        background thread can't see classes packaged in the app on Android
        (that made every screenshot come back empty).
        """
        from jnius import PythonJavaClass, java_method  # type: ignore

        platform = self

        class _Done(PythonJavaClass):
            __javainterfaces__ = ["org/emerger/helpers/ReceiptOcr$Callback"]
            # "app": the app's class loader (on Android the system one can't see our classes).
            __javacontext__ = platform.java_context

            @java_method("(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V")
            def onResult(self, text, layout, error):
                text, layout, error = jstr(text), jstr(layout), jstr(error)
                # Release this callback only after the call returns: dropping the
                # last reference while Java is still inside onResult crashes.
                _main(platform._ocr_finished, self, on_done, text, error, layout)

        done = _Done()
        self._ocr_pending.add(done)   # keep the callback alive until ML Kit answers
        try:
            self.ReceiptOcr.read(self.activity, str(path), done)
        except Exception as e:
            self._ocr_pending.discard(done)
            log.exception("could not start reading the screenshot")
            _main(on_done, "", f"{type(e).__name__}: {e}", "")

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

    def fingerprint_status(self) -> str:
        try:
            code = int(self.autoclass("org.emerger.helpers.BiometricGate").status(self.activity))
        except Exception:
            log.exception("fingerprint status failed")
            return self.FP_NO_HARDWARE
        return {0: self.FP_OK, 1: self.FP_NONE_ENROLLED, 2: self.FP_NO_HARDWARE, 3: self.FP_UNSUPPORTED,
                4: self.FP_NO_SCREEN_LOCK}.get(code, self.FP_NO_HARDWARE)

    def authenticate_fingerprint(self, on_done: Callable[[bool], None]) -> None:
        """BiometricPrompt via org.emerger.helpers.BiometricGate; Android 8: the phone's unlock screen."""
        if self.fingerprint_status() == self.FP_UNSUPPORTED:
            self.authenticate_device(on_done)
            return
        from jnius import PythonJavaClass, java_method  # type: ignore

        platform = self

        class Listener(PythonJavaClass):
            __javainterfaces__ = ["org/emerger/helpers/BiometricGate$Listener"]
            __javacontext__ = "app"

            @java_method("(ILjava/lang/String;)V")
            def onResult(self, code, message):
                platform._fp_listeners.discard(self)
                if code == 2:                       # Android 9: "Use phone lock"
                    _main(platform.authenticate_device, on_done)
                else:
                    _main(on_done, code == 0)

        listener = Listener()
        self._fp_listeners.add(listener)            # keep it alive until Java calls back
        try:
            self.autoclass("org.emerger.helpers.BiometricGate").authenticate(
                self.activity, "Unlock EMerger", "Touch the fingerprint sensor", listener)
        except Exception:
            log.exception("fingerprint prompt failed")
            self._fp_listeners.discard(listener)
            self.authenticate_device(on_done)

    def authenticate_device(self, on_done: Callable[[bool], None]) -> None:
        """Device biometrics / screen lock via the system confirm-credential screen."""
        intent = self._keyguard().createConfirmDeviceCredentialIntent("Unlock EMerger", "")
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

    def notifications_enabled(self) -> bool | None:
        try:
            Context = self.autoclass("android.content.Context")
            nm = self.activity.getSystemService(Context.NOTIFICATION_SERVICE)
            from jnius import cast  # type: ignore

            return bool(cast("android.app.NotificationManager", nm).areNotificationsEnabled())
        except Exception:
            log.exception("could not read the notification setting")
            return None

    def open_notification_settings(self) -> None:
        try:
            Settings = self.autoclass("android.provider.Settings")
            intent = self.Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
            intent.putExtra(Settings.EXTRA_APP_PACKAGE, self.activity.getPackageName())
            intent.addFlags(self.Intent.FLAG_ACTIVITY_NEW_TASK)
            self.activity.startActivity(intent)
        except Exception:
            log.exception("could not open the notification settings")
            self.request_notifications()

    def configure_update_check(self, url: str, key: str, title_template: str, body: str) -> None:
        try:
            self.Reminders.configureUpdateCheck(self.activity, url, key, title_template, body)
        except Exception:
            log.exception("could not set up the update check")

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

    can_install_updates = True

    def cache_dir(self) -> Path:
        return Path(str(self.activity.getCacheDir().getAbsolutePath()))

    def install_apk(self, path: str) -> str:
        try:
            return str(self.autoclass("org.emerger.helpers.UpdateInstaller").install(self.activity, str(path)))
        except Exception:
            log.exception("could not open the installer")
            return "failed"

    def open_url(self, url: str) -> bool:
        try:
            Uri = self.autoclass("android.net.Uri")
            intent = self.Intent(self.Intent.ACTION_VIEW, Uri.parse(url))
            intent.addFlags(self.Intent.FLAG_ACTIVITY_NEW_TASK)
            self.activity.startActivity(intent)
            return True
        except Exception:
            log.exception("could not open %s", url)
            return False

    def move_to_background(self) -> bool:
        self.activity.moveTaskToBack(True)
        return True

    def vibrate(self) -> None:
        try:
            from plyer import vibrator  # type: ignore

            vibrator.vibrate(0.05)
        except Exception:
            pass
