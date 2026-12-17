"""Interface every platform implements. Callbacks are always delivered on the Kivy main thread."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ..core.upi_apps import UPIApp

# callback(response_string_or_None, cancelled_without_data)
UPIResultCallback = Callable[[str | None, bool], None]


@dataclass
class SharedItem:
    """A receipt shared to EMerger Pay from another app."""

    image_path: str | None = None
    text: str = ""


class Platform:
    name = "base"
    supports_upi_result = True   # False on iOS: status must be user-confirmed
    supports_camera_scan = True

    def data_dir(self) -> Path:
        raise NotImplementedError

    def export_dir(self) -> Path:
        return self.data_dir() / "exports"

    # ---- UPI handoff (FR-12) -----------------------------------------
    def installed_upi_apps(self) -> list[UPIApp]:
        raise NotImplementedError

    def launch_upi(self, uri: str, app: UPIApp | None, on_result: UPIResultCallback) -> bool:
        """Launch the UPI app. Return False if no UPI app can handle it."""
        raise NotImplementedError

    def open_upi_app(self, app: UPIApp) -> bool:
        """Open a UPI app normally (its home screen), not as a payment hand-off."""
        return False

    def open_url(self, url: str) -> None:
        import webbrowser

        webbrowser.open(url)

    # ---- permissions / scanning ---------------------------------------
    def request_camera(self, on_done: Callable[[bool], None]) -> None:
        on_done(True)

    def pick_image(self, on_picked: Callable[[str | None], None]) -> None:
        raise NotImplementedError

    def set_share_handler(self, handler) -> None:
        """handler(SharedItem) is called for receipts shared while the app is open."""

    def take_shared(self) -> SharedItem | None:
        """The receipt shared when the app was opened from the Share menu, if any."""
        return None

    def ocr_image(self, path: str) -> str:
        """Text in an image (blocking; run off the UI thread). "" if it can't be read."""
        return ""

    def set_torch(self, on: bool, camera_widget=None) -> bool:
        return False

    def camera_rotation(self) -> int:
        """Degrees the camera preview must be rotated to appear upright."""
        return 0

    # ---- security ------------------------------------------------------
    def set_secure_screen(self, on: bool) -> None:
        """Block screenshots (FLAG_SECURE) on sensitive screens."""

    def is_device_compromised(self) -> bool:
        return False

    def biometric_available(self) -> bool:
        return False

    def authenticate_device(self, on_done: Callable[[bool], None]) -> None:
        on_done(False)

    # ---- notifications / sharing -------------------------------------
    def notify(self, title: str, body: str) -> None:
        pass

    def request_notifications(self) -> None:
        pass

    def schedule_alarms(self, alarms) -> None:
        """Hand reminders (core.reminders.Alarm) to the OS so they fire while the app is closed."""

    def share_file(self, path: Path, mime: str) -> str | None:
        """Share an exported file; returns the name saved in Downloads, if any."""
        return None

    def vibrate(self) -> None:
        pass

    def move_to_background(self) -> bool:
        """Back pressed on a root screen. Return True if handled (app stays alive)."""
        return False
