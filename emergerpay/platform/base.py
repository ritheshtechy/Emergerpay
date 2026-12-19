"""Interface every platform implements. Callbacks are always delivered on the Kivy main thread."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable


# callback(response_string_or_None, cancelled_without_data)


@dataclass
class SharedItem:
    """A receipt shared to EMerger from another app."""

    image_path: str | None = None
    text: str = ""
    error: str = ""          # why the shared item couldn't be used (e.g. too large)


MAX_SHARED_BYTES = 25 * 1024 * 1024    # no receipt screenshot is anywhere near this
MAX_SHARED_TEXT = 20_000


class Platform:
    name = "base"

    def data_dir(self) -> Path:
        raise NotImplementedError

    def export_dir(self) -> Path:
        return self.data_dir() / "exports"

    # ---- UPI handoff (FR-12) -----------------------------------------
    # ---- permissions / scanning ---------------------------------------
    def pick_image(self, on_picked: Callable[[str | None], None]) -> None:
        raise NotImplementedError

    def set_share_handler(self, handler) -> None:
        """handler(SharedItem) is called for receipts shared while the app is open."""

    def take_shared(self) -> SharedItem | None:
        """The receipt shared when the app was opened from the Share menu, if any."""
        return None

    def read_text(self, path: str, on_done: Callable[[str, str, str], None]) -> None:
        """Read the text in an image; calls on_done(text, error, layout) on the UI thread."""
        on_done("", "Reading screenshots isn't available on this device", "")

    # ---- security ------------------------------------------------------
    def set_secure_screen(self, on: bool) -> None:
        """Hide the app's content from screenshots, screen recording and the recent-apps view."""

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

    def open_url(self, url: str) -> bool:
        """Open a web page in the browser (the ad links)."""
        import webbrowser

        try:
            return webbrowser.open(url)
        except Exception:
            return False

    def move_to_background(self) -> bool:
        """Back pressed on a root screen. Return True if handled (app stays alive)."""
        return False
