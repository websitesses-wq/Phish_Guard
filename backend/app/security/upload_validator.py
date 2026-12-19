"""Strict screenshot upload validation before passing bytes to PaddleOCR."""

from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image, UnidentifiedImageError

from ..config import settings

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"

ALLOWED_MIMES = frozenset({"image/png", "image/jpeg", "image/jpg"})
ALLOWED_FORMATS = frozenset({"PNG", "JPEG"})


class UploadValidationError(ValueError):
    def __init__(self, code: str, message: str, field: str = "file") -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.field = field


@dataclass(frozen=True)
class ValidatedImage:
    raw_bytes: bytes
    fmt: str
    width: int
    height: int
    size_bytes: int


def validate_screenshot_bytes(data: bytes, content_type: str | None = None) -> ValidatedImage:
    """Validate file size, magic bytes, MIME, integrity, and pixel dimensions."""
    if not data:
        raise UploadValidationError("EMPTY_SCREENSHOT", "Please select a PNG or JPEG screenshot to analyze.")
    if len(data) > settings.max_upload_bytes:
        max_mb = settings.max_upload_bytes / (1024 * 1024)
        raise UploadValidationError(
            "SCREENSHOT_TOO_LARGE",
            f"Screenshot exceeds the maximum allowed size of {max_mb:.0f} MB.",
        )

    # Check magic signature first; never trust filename extensions.
    is_png = data.startswith(PNG_MAGIC)
    is_jpeg = data.startswith(JPEG_MAGIC)
    if not (is_png or is_jpeg):
        raise UploadValidationError(
            "INVALID_SCREENSHOT",
            "The uploaded file is not a valid PNG or JPEG image (file signature mismatch).",
        )

    if content_type and content_type.lower() not in ALLOWED_MIMES and content_type.lower() != "application/octet-stream":
        raise UploadValidationError(
            "INVALID_SCREENSHOT_MIME",
            "Only PNG and JPEG screenshots are supported.",
        )

    # Guard against decompression bombs via Pillow pixel cap.
    Image.MAX_IMAGE_PIXELS = settings.max_image_pixels
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.verify()
        with Image.open(io.BytesIO(data)) as img:
            fmt = (img.format or "").upper()
            width, height = img.size
            if fmt not in ALLOWED_FORMATS:
                raise UploadValidationError(
                    "INVALID_SCREENSHOT",
                    "Only PNG and JPEG images are supported.",
                )
            if width < 16 or height < 16:
                raise UploadValidationError(
                    "SCREENSHOT_TOO_SMALL",
                    "Image dimensions are too small for text extraction (minimum 16x16 pixels).",
                )
            if width > settings.max_image_width or height > settings.max_image_height:
                raise UploadValidationError(
                    "SCREENSHOT_DIMENSIONS_EXCEEDED",
                    f"Image dimensions ({width}x{height}) exceed the maximum of {settings.max_image_width}x{settings.max_image_height}.",
                )
            if width * height > settings.max_image_pixels:
                raise UploadValidationError(
                    "SCREENSHOT_DIMENSIONS_EXCEEDED",
                    "Image total pixel count exceeds the configured safety limit.",
                )
            # Force decode check so corrupt truncated payloads fail here cleanly.
            img.load()
    except UploadValidationError:
        raise
    except Image.DecompressionBombError as exc:
        raise UploadValidationError(
            "SCREENSHOT_DIMENSIONS_EXCEEDED",
            "Image exceeds the safe pixel-decoding limit.",
        ) from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise UploadValidationError(
            "CORRUPT_SCREENSHOT",
            "The uploaded image appears corrupted or unreadable.",
        ) from exc

    return ValidatedImage(
        raw_bytes=data,
        fmt=fmt,
        width=width,
        height=height,
        size_bytes=len(data),
    )
