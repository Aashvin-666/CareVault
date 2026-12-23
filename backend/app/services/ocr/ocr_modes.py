"""Chooses in-process OCR (default, unchanged behaviour) or the resource-capped sandbox (MEDPLAIN_SANDBOX=1). UNVERIFIED."""
import json
import os
import sys
from pathlib import Path

WORKER = Path(__file__).with_name("ocr_worker.py")


def sandbox_on() -> bool:
    return os.environ.get("MEDPLAIN_SANDBOX", "0") == "1"


def pages(data: bytes, mime: str, progress):
    """Yield (page_no, width, height, lines, engine, is_native). `progress(stage, pct)` updates the job."""
    from app.services.ocr import pipeline as P
    if not sandbox_on():
        for page_no, img, native in P.load_page_images(data, mime):
            progress("preprocess", 20 + 10 * page_no)
            if native:
                yield page_no, img.width, img.height, native, "pymupdf-native", True
            else:
                progress("ocr", 50)
                yield page_no, img.width, img.height, P.ocr_lines(P.preprocess(img)), "tesseract", False
        return
    from app.services.sandbox import run_limited
    progress("ocr", 40)
    header = json.dumps({"mime": mime, "max_pages": int(os.environ.get("MEDPLAIN_MAX_PAGES", "100"))}).encode() + b"\n"
    r = run_limited([sys.executable, "-I", str(WORKER)], header + data, timeout=float(os.environ.get("MEDPLAIN_OCR_TIMEOUT", "300")),
                    mem_mb=2048, cpu_s=280, max_out=64_000_000, fsize_mb=256, max_processes=4)
    if not r.ok:
        if b"OCR_UNAVAILABLE" in r.stderr:
            raise P.OcrUnavailable(r.stderr.decode(errors="replace")[:120])
        raise RuntimeError(f"sandboxed OCR failed: {r.reason}")
    for p in json.loads(r.stdout)["pages"]:
        lines = [P.Line(ln["text"], tuple(ln["bbox"]), ln["confidence"]) for ln in p["lines"]]
        yield p["page"], p["width"], p["height"], lines, p["engine"], p["native"]
