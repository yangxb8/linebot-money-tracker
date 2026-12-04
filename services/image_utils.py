"""Small helpers for binary image payloads."""

from __future__ import annotations

from io import BytesIO
from typing import Optional


def detect_image_mime(image_bytes: bytes) -> Optional[str]:
    """Return a known image MIME type, or None when the payload is unrecognized."""
    if not image_bytes:
        return None
    if image_bytes.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if image_bytes.startswith(b'\x89PNG\r\n\x1a\n') or image_bytes.startswith(b'\x89PNG'):
        return 'image/png'
    if image_bytes.startswith(b'GIF87a') or image_bytes.startswith(b'GIF89a'):
        return 'image/gif'
    if len(image_bytes) >= 12 and image_bytes.startswith(b'RIFF') and image_bytes[8:12] == b'WEBP':
        return 'image/webp'
    return None


def guess_mime_type(image_bytes: bytes) -> str:
    return detect_image_mime(image_bytes) or 'image/jpeg'


def ensure_png_bytes(image_bytes: bytes) -> bytes:
    """
    Normalize image bytes to PNG.

    Gemini image models may return JPEG/WebP even when the reference was PNG.
    Downstream report storage/delivery and validation assume PNG.
    """
    mime = detect_image_mime(image_bytes)
    if mime == 'image/png':
        return image_bytes
    if mime is None:
        raise ValueError('Unrecognized image payload; cannot convert to PNG')

    from PIL import Image

    with Image.open(BytesIO(image_bytes)) as img:
        # Preserve alpha when present; otherwise RGB is enough for report cards.
        if img.mode in ('RGBA', 'LA') or (img.mode == 'P' and 'transparency' in img.info):
            converted = img.convert('RGBA')
        else:
            converted = img.convert('RGB')
        out = BytesIO()
        converted.save(out, format='PNG')
        return out.getvalue()
