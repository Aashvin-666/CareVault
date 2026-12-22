import io

import pytest
from PIL import Image

from app.services.documents.validate import UploadRejected, sanitize_name, validate_bytes


def png(w=10, h=10):
    b = io.BytesIO(); Image.new("RGB", (w, h), "white").save(b, "PNG"); return b.getvalue()

def test_valid_png():
    assert validate_bytes(png(), "image/png", 1_000_000, 50).ext == "png"

def test_mime_spoof_rejected():
    with pytest.raises(UploadRejected) as e:
        validate_bytes(png(), "application/pdf", 1_000_000, 50)
    assert e.value.status == 415

def test_text_renamed_png_rejected():
    with pytest.raises(UploadRejected):
        validate_bytes(b"<script>alert(1)</script>", "image/png", 1_000_000, 50)

def test_pixel_limit():
    with pytest.raises(UploadRejected) as e:
        validate_bytes(png(200, 200), "image/png", 1000, 50)
    assert e.value.status == 413

def test_corrupt_image():
    with pytest.raises(UploadRejected):
        validate_bytes(png()[:40], "image/png", 1_000_000, 50)

def test_sanitize_name():
    assert sanitize_name("../../etc/passwd") == "passwd"
    assert sanitize_name("..\\..\\evil<>.png") == "evil.png"
