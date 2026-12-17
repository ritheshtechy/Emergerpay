"""Decode QR codes from images (camera frames or gallery import, FR-3/FR-4).

Tries pyzbar (bundled on Android via the python-for-android recipe) and
falls back to OpenCV's QR detector when available.
"""

from __future__ import annotations

from pathlib import Path


class DecoderUnavailable(RuntimeError):
    pass


def decode_pil(image) -> list[str]:
    """Return all QR payloads found in a PIL image."""
    errors = []
    try:
        from pyzbar import pyzbar  # type: ignore

        found = pyzbar.decode(image.convert("L"))
        return [r.data.decode("utf-8", "replace") for r in found if r.type == "QRCODE"]
    except ImportError as e:  # pyzbar missing or libzbar not installed
        errors.append(str(e))
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore

        arr = np.array(image.convert("RGB"))[:, :, ::-1]
        ok, texts, _, _ = cv2.QRCodeDetector().detectAndDecodeMulti(arr)
        return [t for t in texts if t] if ok else []
    except ImportError as e:
        errors.append(str(e))
    raise DecoderUnavailable("No QR decoder available (install libzbar0 + pyzbar, or opencv-python): "
                             + "; ".join(errors))


def decode_rgba(pixels: bytes, width: int, height: int) -> list[str]:
    from PIL import Image

    return decode_pil(Image.frombytes("RGBA", (width, height), pixels))


def decode_gray(data: bytes, width: int, height: int) -> list[str]:
    """Decode a grayscale frame, e.g. the Y plane of an Android NV21 camera frame."""
    from PIL import Image

    return decode_pil(Image.frombytes("L", (width, height), bytes(data[: width * height])))


def decode_file(path: str | Path) -> list[str]:
    from PIL import Image

    with Image.open(path) as img:
        return decode_pil(img)


def first_upi(payloads: list[str]) -> str | None:
    """Prefer a upi:// payload if an image contains several QR codes."""
    for p in payloads:
        if p.strip().lower().startswith("upi:"):
            return p
    return payloads[0] if payloads else None
