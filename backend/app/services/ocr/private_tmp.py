"""Finding F1: keep OCR temp images in one private folder and wipe it, instead of the shared Windows temp directory.
LIMITS: tempfile.tempdir is process-wide, so run OCR jobs one at a time (the worker already does); the folder is still plaintext
on disk while a page is processed; wiping is best effort on SSDs. Use BitLocker. Not wired into pipeline.py yet."""
import os
import shutil
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path


def _wipe(folder: Path) -> None:
    for f in folder.rglob("*"):
        if f.is_file():
            try:
                size = f.stat().st_size
                with open(f, "r+b") as fh:
                    fh.write(b"\x00" * size)
                    fh.flush()
                    os.fsync(fh.fileno())
            except OSError:
                pass
    shutil.rmtree(folder, ignore_errors=True)


@contextmanager
def private_temp(base: Path):
    base.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="ocr-", dir=base))
    try:
        os.chmod(folder, 0o700)
    except OSError:
        pass
    old = tempfile.tempdir
    tempfile.tempdir = str(folder)
    try:
        yield folder
    finally:
        tempfile.tempdir = old
        _wipe(folder)


def sweep_stale(base: Path, older_than_s: int = 0) -> int:
    """Call at startup: remove folders left by a crash."""
    n = 0
    if base.exists():
        for d in base.glob("ocr-*"):
            if d.is_dir() and time.time() - d.stat().st_mtime >= older_than_s:
                _wipe(d)
                n += 1
    return n
