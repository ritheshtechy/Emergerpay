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

from .base import Platform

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

    def read_text(self, path: str, on_done) -> None:
        """Desktop: Tesseract if installed (in a thread); otherwise the user types the details."""
        import threading

        from kivy.clock import Clock

        def work():
            try:
                import pytesseract  # type: ignore
                from PIL import Image

                with Image.open(path) as img:
                    text, err = pytesseract.image_to_string(img), ""
            except Exception as e:
                text, err = "", f"{type(e).__name__}: {e}"
            Clock.schedule_once(lambda dt: on_done(text, err, ""), 0)

        threading.Thread(target=work, daemon=True).start()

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
