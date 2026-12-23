import io
import json
import os
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.services.sandbox import run_limited

WORKER = Path(__file__).resolve().parents[1] / "app" / "services" / "ocr" / "ocr_worker.py"
posix = pytest.mark.skipif(os.name == "nt", reason="Windows Job Object path needs a Windows run")


def png_bytes():
    im = Image.new("RGB", (400, 120), "white")
    ImageDraw.Draw(im).text((10, 40), "Paracetamol 650 mg", fill="black")
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def run(data, mime="image/png"):
    h = json.dumps({"mime": mime, "max_pages": 5}).encode() + b"\n"
    return run_limited([sys.executable, "-I", str(WORKER)], h + data, timeout=60, mem_mb=2048, cpu_s=50, fsize_mb=64, max_processes=4)


@posix
def test_worker_returns_pages_or_a_clean_ocr_unavailable_marker():
    r = run(png_bytes())
    if r.ok:
        page = json.loads(r.stdout)["pages"][0]
        assert page["width"] == 400 and page["engine"] == "tesseract" and isinstance(page["lines"], list)
    else:
        assert b"OCR_UNAVAILABLE" in r.stderr


@posix
def test_garbage_input_fails_closed():
    r = run(b"not an image at all")
    assert not r.ok and r.stdout == b""


@posix
def test_decompression_bomb_is_refused():
    b = io.BytesIO()
    Image.new("L", (9000, 9000)).save(b, "PNG")
    assert not run(b.getvalue()).ok


def test_worker_has_no_app_imports():
    src = WORKER.read_text()
    assert "from app" not in src and "import app" not in src


@posix
def test_child_can_write_only_up_to_its_file_cap(tmp_path):
    ok = run_limited([sys.executable, "-I", "-c", f"open({str(tmp_path / 'a')!r},'wb').write(b'x'*1000)"], fsize_mb=1)
    bad = run_limited([sys.executable, "-I", "-c", f"open({str(tmp_path / 'b')!r},'wb').write(b'x'*(3*1024*1024))"], fsize_mb=1)
    assert ok.ok and not bad.ok
