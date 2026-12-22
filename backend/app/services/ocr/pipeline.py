import io
import json
from dataclasses import dataclass
from datetime import UTC, datetime

from PIL import Image, ImageFilter, ImageOps
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models import Document, DocumentFile, DocumentPage, ExtractedField, ExtractionJob
from app.services.documents.storage import read_plain


class OcrUnavailable(Exception):
    pass

@dataclass
class Line:
    text: str
    bbox: tuple[float, float, float, float]  # normalised x, y, w, h (0-1)
    confidence: float | None

def preprocess(img: Image.Image) -> Image.Image:
    """Grayscale, deskew-free denoise and contrast. Uses OpenCV when installed."""
    try:
        import cv2
        import numpy as np
        g = cv2.cvtColor(np.array(img.convert("RGB")), cv2.COLOR_RGB2GRAY)
        g = cv2.fastNlMeansDenoising(g, None, 10, 7, 21)
        g = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(g)
        coords = np.column_stack(np.where(cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1] > 0))
        if len(coords) > 100:
            angle = cv2.minAreaRect(coords.astype("float32"))[-1]
            angle = -(90 + angle) if angle < -45 else -angle
            if 0.3 < abs(angle) < 15:
                h, w = g.shape
                M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
                g = cv2.warpAffine(g, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        return Image.fromarray(g)
    except ImportError:
        return ImageOps.autocontrast(img.convert("L")).filter(ImageFilter.MedianFilter(3))

def ocr_lines(img: Image.Image) -> list[Line]:
    try:
        import pytesseract
    except ImportError as e:
        raise OcrUnavailable("pytesseract not installed") from e
    import os
    import shutil
    cmd = os.environ.get("TESSERACT_CMD", "").strip()
    default = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    if cmd:
        pytesseract.pytesseract.tesseract_cmd = cmd
    elif not shutil.which("tesseract") and os.path.exists(default):
        pytesseract.pytesseract.tesseract_cmd = default
    try:
        d = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
    except pytesseract.TesseractNotFoundError as e:
        raise OcrUnavailable("Tesseract executable not found") from e
    W, H = img.size
    groups: dict[tuple, list[int]] = {}
    for i, t in enumerate(d["text"]):
        if t.strip() and float(d["conf"][i]) >= 0:
            groups.setdefault((d["block_num"][i], d["par_num"][i], d["line_num"][i]), []).append(i)
    out = []
    for idx in groups.values():
        x0 = min(d["left"][i] for i in idx); y0 = min(d["top"][i] for i in idx)
        x1 = max(d["left"][i] + d["width"][i] for i in idx); y1 = max(d["top"][i] + d["height"][i] for i in idx)
        conf = sum(float(d["conf"][i]) for i in idx) / len(idx) / 100
        out.append(Line(" ".join(d["text"][i] for i in idx), (x0 / W, y0 / H, (x1 - x0) / W, (y1 - y0) / H), round(conf, 3)))
    return out

def _native_pdf_lines(page) -> list[Line]:
    W, H = page.rect.width, page.rect.height
    groups: dict[tuple, list] = {}
    for x0, y0, x1, y1, word, b, l, _ in page.get_text("words"):
        groups.setdefault((b, l), []).append((x0, y0, x1, y1, word))
    out = []
    for ws in groups.values():
        x0 = min(w[0] for w in ws); y0 = min(w[1] for w in ws)
        x1 = max(w[2] for w in ws); y1 = max(w[3] for w in ws)
        out.append(Line(" ".join(w[4] for w in ws), (x0 / W, y0 / H, (x1 - x0) / W, (y1 - y0) / H), None))
    return out

def load_page_images(data: bytes, mime: str):
    """Yield (page_no, PIL image or None, native_lines)."""
    if mime == "application/pdf":
        import fitz
        doc = fitz.open(stream=data, filetype="pdf")
        for i, page in enumerate(doc, 1):
            native = _native_pdf_lines(page)
            pix = page.get_pixmap(dpi=200)
            yield i, Image.open(io.BytesIO(pix.tobytes("png"))), native
    else:
        with Image.open(io.BytesIO(data)) as im:
            yield 1, ImageOps.exif_transpose(im).convert("RGB"), []

def _set(db: Session, job: ExtractionJob, stage: str, progress: int):
    job.stage, job.progress = stage, progress
    db.commit()

def run_job(db: Session, job_id: str) -> None:
    job = db.get(ExtractionJob, job_id)
    doc = db.get(Document, job.document_id)
    f = db.query(DocumentFile).filter_by(document_id=doc.id).one()
    job.status, job.started_at, job.attempts, job.error_category = "running", datetime.now(UTC), job.attempts + 1, None
    _set(db, job, "validate", 5)
    doc.status = "processing"
    try:
        data = read_plain(f.stored_name)
        db.execute(delete(ExtractedField).where(ExtractedField.document_id == doc.id))
        db.execute(delete(DocumentPage).where(DocumentPage.document_id == doc.id))
        engines = set(); n = 0
        for page_no, img, native in load_page_images(data, f.mime):
            _set(db, job, "preprocess", 20 + 10 * page_no)
            db.add(DocumentPage(document_id=doc.id, page_no=page_no, width=img.width, height=img.height,
                                source="native" if native else "ocr"))
            if native:
                lines, engine = native, "pymupdf-native"
            else:
                _set(db, job, "ocr", 50)
                lines, engine = ocr_lines(preprocess(img)), "tesseract"
            engines.add(engine)
            for ln in lines:
                db.add(ExtractedField(document_id=doc.id, page=page_no, raw_text=ln.text,
                                      bbox=json.dumps(ln.bbox), engine=engine, confidence=ln.confidence))
            n = page_no
        doc.page_count = n
        doc.status = "needs_review"
        job.status, job.stage, job.progress = "completed", "review", 100
        job.engine_used = ",".join(sorted(engines))
    except OcrUnavailable:
        doc.status, job.status, job.error_category = "ocr_failed", "failed", "ocr_unavailable"
    except Exception:  # noqa: BLE001 -- unexpected worker failures must leave an explicit failed job.
        db.rollback()
        doc = db.get(Document, job.document_id); job = db.get(ExtractionJob, job_id)
        doc.status, job.status, job.error_category = "ocr_failed", "failed", "processing_error"
    job.completed_at = datetime.now(UTC)
    db.commit()

def recover_interrupted(db: Session) -> int:
    rows = db.query(ExtractionJob).filter_by(status="running").all()
    for j in rows:
        j.status, j.stage, j.progress = "queued", "queued", 0
    db.commit()
    return len(rows)
