"""Unit tests for image mime detection / PNG normalization."""

from __future__ import annotations

from io import BytesIO

import pytest
from PIL import Image

from services.image_utils import detect_image_mime, ensure_png_bytes, guess_mime_type


def _jpeg_bytes() -> bytes:
    buf = BytesIO()
    Image.new('RGB', (8, 8), color=(10, 20, 30)).save(buf, format='JPEG')
    return buf.getvalue()


def _png_bytes() -> bytes:
    buf = BytesIO()
    Image.new('RGB', (8, 8), color=(10, 20, 30)).save(buf, format='PNG')
    return buf.getvalue()


def test_detect_image_mime_known_formats():
    assert detect_image_mime(_jpeg_bytes()) == 'image/jpeg'
    assert detect_image_mime(_png_bytes()) == 'image/png'
    assert detect_image_mime(b'not-image') is None
    assert detect_image_mime(b'') is None


def test_guess_mime_type_defaults_unknown_to_jpeg():
    assert guess_mime_type(b'xyz') == 'image/jpeg'


def test_ensure_png_bytes_converts_jpeg():
    png = ensure_png_bytes(_jpeg_bytes())
    assert png.startswith(b'\x89PNG')
    assert detect_image_mime(png) == 'image/png'


def test_ensure_png_bytes_rejects_unrecognized():
    with pytest.raises(ValueError):
        ensure_png_bytes(b'not-an-image')
