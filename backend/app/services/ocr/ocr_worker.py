"""Standalone OCR worker, run in the resource-capped sandbox. IMPORTS NOTHING FROM app (no database, no keys, no settings).
stdin: one JSON header line {"mime": ..., "max_pages": N} then the raw document bytes. stdout: JSON {"pages": [...]}.
Exit codes: 3 too many pages, 4 OCR unavailable (stderr says OCR_UNAVAILABLE). UNVERIFIED: logic copied from pipeline.py."""
import io
import json
import os
import shutil
import sys

from PIL import Image, ImageFilter, ImageOps

Image.MAX_IMAGE_PIXELS = 50_000_000


def preprocess(img):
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


def ocr_lines(img):
    try:
        import pytesseract
    except ImportError:
        print("OCR_UNAVAILABLE pytesseract not installed", file=sys.stderr)
        sys.exit(4)
    cmd = os.environ.get("TESSERACT_CMD", "").strip()
    default = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    if cmd:
        pytesseract.pytesseract.tesseract_cmd = cmd
    elif not shutil.which("tesseract") and os.path.exists(default):
        pytesseract.pytesseract.tesseract_cmd = default
    try:
        d = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
    except pytesseract.TesseractNotFoundError:
        print("OCR_UNAVAILABLE tesseract executable not found", file=sys.stderr)
        sys.exit(4)
    W, H = img.size
    groups = {}
    for i, t in enumerate(d["text"]):
        if t.strip() and float(d["conf"][i]) >= 0:
            groups.setdefault((d["block_num"][i], d["par_num"][i], d["line_num"][i]), []).append(i)
    out = []
    for idx in groups.values():
        x0 = min(d["left"][i] for i in idx)
        y0 = min(d["top"][i] for i in idx)
        x1 = max(d["left"][i] + d["width"][i] for i in idx)
        y1 = max(d["top"][i] + d["height"][i] for i in idx)
        conf = sum(float(d["conf"][i]) for i in idx) / len(idx) / 100
        out.append({"text": " ".join(d["text"][i] for i in idx), "bbox": [x0 / W, y0 / H, (x1 - x0) / W, (y1 - y0) / H], "confidence": round(conf, 3)})
    return out


def native_lines(page):
    W, H = page.rect.width, page.rect.height
    groups = {}
    for x0, y0, x1, y1, word, b, ln, _ in page.get_text("words"):
        groups.setdefault((b, ln), []).append((x0, y0, x1, y1, word))
    out = []
    for ws in groups.values():
        x0 = min(w[0] for w in ws)
        y0 = min(w[1] for w in ws)
        x1 = max(w[2] for w in ws)
        y1 = max(w[3] for w in ws)
        out.append({"text": " ".join(w[4] for w in ws), "bbox": [x0 / W, y0 / H, (x1 - x0) / W, (y1 - y0) / H], "confidence": None})
    return out


def main() -> int:
    header, _, data = sys.stdin.buffer.read().partition(b"\n")
    h = json.loads(header)
    max_pages, pages = int(h.get("max_pages", 200)), []
    if h["mime"] == "application/pdf":
        import fitz
        doc = fitz.open(stream=data, filetype="pdf")
        if len(doc) > max_pages:
            print("too many pages", file=sys.stderr)
            return 3
        for i, page in enumerate(doc, 1):
            native = native_lines(page)
            pix = page.get_pixmap(dpi=200)
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            if native:
                pages.append({"page": i, "width": img.width, "height": img.height, "native": True, "engine": "pymupdf-native", "lines": native})
            else:
                pages.append({"page": i, "width": img.width, "height": img.height, "native": False, "engine": "tesseract", "lines": ocr_lines(preprocess(img))})
    else:
        with Image.open(io.BytesIO(data)) as im:
            img = ImageOps.exif_transpose(im).convert("RGB")
        pages.append({"page": 1, "width": img.width, "height": img.height, "native": False, "engine": "tesseract", "lines": ocr_lines(preprocess(img))})
    sys.stdout.write(json.dumps({"pages": pages}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
