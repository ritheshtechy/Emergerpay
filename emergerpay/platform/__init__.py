"""Platform bridge: Android (pyjnius) or desktop simulator."""

from __future__ import annotations

import os

from .base import Platform


def get_platform() -> Platform:
    try:
        from kivy.utils import platform as kv_platform
    except ImportError:  # pragma: no cover
        kv_platform = "linux"
    if kv_platform == "android" and os.environ.get("EMP_FORCE_DESKTOP") != "1":
        from .android import AndroidPlatform

        return AndroidPlatform()
    from .desktop import DesktopPlatform

    return DesktopPlatform()
