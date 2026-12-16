"""Interface every platform implements. Callbacks are always delivered on the Kivy main thread."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from ..core.upi_apps import UPIApp

# callback(response_string_or_None, cancelled_without_data)
UPIResultCallback = Callable[[str | None, bool], None]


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

    def open_url(self, url: str) -> None:
        import webbrowser

        webbrowser.open(url)

    # ---- permissions / scanning ---------------------------------------
    def request_camera(self, on_done: Callable[[bool], None]) -> None:
        on_done(True)

    def pick_image(self, on_picked: Callable[[str | None], None]) -> None:
        raise NotImplementedError

    def set_torch(self, on: bool) -> bool:
        return False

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

    def start_reminder_service(self) -> None:
        pass

    def share_file(self, path: Path, mime: str) -> None:
        pass

    def vibrate(self) -> None:
        pass
