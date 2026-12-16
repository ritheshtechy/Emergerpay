"""Android background service: posts the daily uncategorized reminder and
pending-payment re-asks (FR-18, section 5 rule 3) while the app is closed.

Declared in buildozer.spec as ``services = Reminders:emergerpay/platform/reminder_service.py``.
"""

from __future__ import annotations

import os
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from emergerpay.core.reminders import due_reminders  # noqa: E402
from emergerpay.core.service import PaymentService  # noqa: E402
from emergerpay.core.storage import Storage  # noqa: E402

CHECK_EVERY = 15 * 60


def notify(title: str, body: str) -> None:
    from plyer import notification  # type: ignore

    notification.notify(title=title, message=body, app_name="EMerger Pay", toast=False)


def run() -> None:
    db_path = Path(os.environ.get("ANDROID_PRIVATE", ".")) / "emergerpay.db"
    sent: set[str] = set()
    while True:
        db = Storage(db_path)
        try:
            svc = PaymentService(db)
            reminders = due_reminders(svc)
            now = datetime.now()
            for r in reminders:
                tag = f"{r.key}:{r.when:%Y%m%d}"
                if r.when <= now and tag not in sent:
                    notify(r.title, r.body)
                    sent.add(tag)
            if not reminders:
                return  # nothing left to remind about; stop the service
        finally:
            db.close()
        time.sleep(CHECK_EVERY)


if __name__ == "__main__":
    run()
