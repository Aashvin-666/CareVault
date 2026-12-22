import io
from dataclasses import dataclass

from PIL import Image

SIGNATURES = [
    (b"%PDF-", "application/pdf", "pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
]

class UploadRejected(Exception):
    def __init__(self, status: int, msg: str):
        self.status, self.msg = status, msg

@dataclass
class Detected:
    mime: str
    ext: str

def detect(head: bytes) -> Detected:
    for sig, mime, ext in SIGNATURES:
        if head.startswith(sig):
            return Detected(mime, ext)
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return Detected("image/webp", "webp")
    raise UploadRejected(415, "Unsupported or unrecognised file type")

def declared_ok(declared: str | None, d: Detected) -> bool:
    if not declared or declared == "application/octet-stream":
        return True
    return declared in (d.mime, "image/jpg") if d.ext == "jpg" else declared == d.mime

def sanitize_name(name: str | None) -> str:
    base = (name or "upload").replace("\\", "/").split("/")[-1]
    base = "".join(ch for ch in base if ch.isprintable() and ch not in '<>:"|?*\x00')
    return (base or "upload")[:150]

def validate_bytes(data: bytes, declared: str | None, max_pixels: int, max_pages: int) -> Detected:
    d = detect(data[:16])
    if not declared_ok(declared, d):
        raise UploadRejected(415, "File content does not match declared type")
    if d.ext == "pdf":
        try:
            import fitz
            doc = fitz.open(stream=data, filetype="pdf")
        except ImportError:
            return d
        except (RuntimeError, ValueError):
            raise UploadRejected(422, "Malformed PDF")
        if doc.needs_pass or doc.is_encrypted:
            raise UploadRejected(422, "Encrypted PDFs are not supported")
        if doc.page_count < 1 or doc.page_count > max_pages:
            raise UploadRejected(422, f"PDF must have 1-{max_pages} pages")
        return d
    prev = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.width * im.height > max_pixels:
                raise UploadRejected(413, "Image dimensions too large")
            im.verify()
    except UploadRejected:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise UploadRejected(413, "Image dimensions too large")
    except (OSError, SyntaxError, ValueError):
        raise UploadRejected(422, "Corrupt image")
    finally:
        Image.MAX_IMAGE_PIXELS = prev
    return d
