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
            _main(on_picked, str(self._copy_uri(data.getData(), "picked_image.img")))

        self._handlers[PICK_IMAGE_REQUEST] = handler
        self.activity.startActivityForResult(intent, PICK_IMAGE_REQUEST)

    # ------------------------------------------------- shared receipts
    def _copy_uri(self, uri, name: str, max_bytes: int = MAX_SHARED_BYTES) -> Path:
        """Copy a content:// (or file://) stream into the app's folder so PIL/OCR can open it.

        Files from other apps are untrusted: the copy stops at max_bytes.
        """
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
