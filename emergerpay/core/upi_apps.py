"""Known UPI apps: Android package names and iOS URL schemes (FR-12, section 5)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class UPIApp:
    key: str
    name: str
    android_package: str
    ios_scheme: str
    install_url: str


UPI_APPS: list[UPIApp] = [
    UPIApp("gpay", "Google Pay", "com.google.android.apps.nbu.paisa.user", "gpay",
           "https://play.google.com/store/apps/details?id=com.google.android.apps.nbu.paisa.user"),
    UPIApp("phonepe", "PhonePe", "com.phonepe.app", "phonepe",
           "https://play.google.com/store/apps/details?id=com.phonepe.app"),
    UPIApp("paytm", "Paytm", "net.one97.paytm", "paytmmp",
           "https://play.google.com/store/apps/details?id=net.one97.paytm"),
    UPIApp("bhim", "BHIM", "in.org.npci.upiapp", "bhim",
           "https://play.google.com/store/apps/details?id=in.org.npci.upiapp"),
    UPIApp("amazonpay", "Amazon Pay", "in.amazon.mShop.android.shopping", "amazonpay",
           "https://play.google.com/store/apps/details?id=in.amazon.mShop.android.shopping"),
    UPIApp("cred", "CRED", "com.dreamplug.androidapp", "credpay",
           "https://play.google.com/store/apps/details?id=com.dreamplug.androidapp"),
]

BY_KEY = {a.key: a for a in UPI_APPS}
BY_PACKAGE = {a.android_package: a for a in UPI_APPS}


def app_name(key_or_package: str) -> str:
    app = BY_KEY.get(key_or_package) or BY_PACKAGE.get(key_or_package)
    return app.name if app else (key_or_package or "UPI app")
