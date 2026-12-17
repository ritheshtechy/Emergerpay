"""Desktop implementation used for development and demos.

There is no real UPI app on a desktop, so "launching" opens a simulated
UPI app sheet where you choose what the UPI app returns (success, failure,
cancel, or no response). Everything else in the flow is the real code.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Callable

from ..core.upi_apps import UPI_APPS, UPIApp
from .base import Platform, UPIResultCallback

log = logging.getLogger("emergerpay.desktop")


class DesktopPlatform(Platform):
    name = "desktop"

    def data_dir(self) -> Path:
        base = os.environ.get("EMP_DATA_DIR")
        if base:
            return Path(base)
        try:
            from kivy.app import App

            app = App.get_running_app()
            if app:
                return Path(app.user_data_dir)
        except ImportError:
            pass
        return Path.home() / ".emergerpay"

    def installed_upi_apps(self) -> list[UPIApp]:
        return UPI_APPS[:4]

    def launch_upi(self, uri: str, app: UPIApp | None, on_result: UPIResultCallback) -> bool:
        from ..ui.simulator import UPISimulator

        log.info("Launching UPI intent: %s (app=%s)", uri, app.key if app else "chooser")
        UPISimulator(uri=uri, app_name=app.name if app else "UPI app", on_result=on_result).open()
        return True

    def open_upi_app(self, app: UPIApp) -> bool:
        log.info("Opening %s (simulated). Pay there, then come back to EMerger Pay.", app.name)
        try:
            from ..ui.widgets import toast

            toast(f"{app.name} opened (simulated). Pay there, then come back.")
        except Exception:  # pragma: no cover
            pass
        return True

    def ocr_image(self, path: str) -> str:
        # Desktop: use Tesseract if installed; otherwise the user types the details.
        try:
            import pytesseract  # type: ignore
            from PIL import Image

            with Image.open(path) as img:
                return pytesseract.image_to_string(img)
        except Exception:
            return ""

    def pick_image(self, on_picked: Callable[[str | None], None]) -> None:
        from ..ui.widgets import FilePickerPopup

        FilePickerPopup(on_picked=on_picked, filters=["*.png", "*.jpg", "*.jpeg", "*.webp"]).open()

    def notify(self, title: str, body: str) -> None:
        log.info("NOTIFY %s: %s", title, body)
        try:
            from ..ui.widgets import toast

            toast(f"{title}: {body}")
        except Exception:  # pragma: no cover
            pass

    def schedule_alarms(self, alarms) -> None:
        for a in alarms:
            log.info("reminder %s at %s: %s", a.id, a.when, a.title)

    def share_file(self, path: Path, mime: str) -> str | None:
        log.info("Exported %s", path)
        return None
