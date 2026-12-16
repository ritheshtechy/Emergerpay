"""EMerger Pay entry point (Buildozer packages this file)."""

import os

os.environ.setdefault("KIVY_LOG_MODE", "PYTHON")

from emergerpay.ui.app import run  # noqa: E402

if __name__ == "__main__":
    run()
