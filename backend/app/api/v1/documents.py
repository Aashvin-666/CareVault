import asyncio
import io
import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from PIL import Image, ImageOps
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import current_user, owned_profile
from app.core.audit import audit
from app.core.config import settings
from app.database.session import SessionLocal, get_db
from app.models import (
    CATEGORIES,
    Document,
    DocumentFile,
    DocumentPage,
    ExtractedField,
    ExtractionJob,
    Profile,
    User,
)
from app.services.documents.storage import read_plain, save_original
from app.services.documents.validate import UploadRejected, sanitize_name, validate_bytes

router = APIRouter(prefix="/api/v1")
NOSTORE = {"Cache-Control": "no-store"}

def owned_doc(db: Session, user: User, doc_id: str) -> Document:
    d = db.get(Document, doc_id)
    if not d:
        raise HTTPException(404, "Document not found")
    owned_profile(db, user, d.profile_id)
    return d

def _job_dict(j: ExtractionJob) -> dict:
    return {"job_id": j.id, "document_id": j.document_id, "stage": j.stage, "progress": j.progress,
            "status": j.status, "error_category": j.error_category, "engine_used": j.engine_used,
            "started_at": j.started_at and j.started_at.isoformat(),
            "completed_at": j.completed_at and j.completed_at.isoformat()}

@router.post("/profiles/{pid}/documents/upload", status_code=201)
async def upload(pid: str, file: UploadFile = File(...), title: str = Form(""),
                 category: str = Form("Unknown"), u: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    owned_profile(db, u, pid)
    if category not in CATEGORIES:
        raise HTTPException(422, "Invalid category")
    chunks, size = [], 0
    while chunk := await file.read(1024 * 1024):
        size += len(chunk)
        if size > settings.max_upload_bytes:
            raise HTTPException(413, "File too large")
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise HTTPException(422, "Empty file")
    try:
        det = validate_bytes(data, file.content_type, settings.max_pixels, settings.max_pages)
    except UploadRejected as e:
        raise HTTPException(e.status, e.msg)
    original = sanitize_name(file.filename)
    stored, digest = save_original(data, det.ext)
    doc = Document(profile_id=pid, title=(title.strip() or original)[:200], category=category, status="queued")
    db.add(doc); db.commit()
    db.add(DocumentFile(document_id=doc.id, stored_name=stored, original_name=original,
                        mime=det.mime, sha256=digest, size=len(data)))
    job = ExtractionJob(document_id=doc.id); db.add(job); db.commit()
    audit(db, "document_uploaded", u.id)
    return {"document_id": doc.id, "job_id": job.id, "status": doc.status}

@router.get("/documents/{did}")
def get_doc(did: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    d = owned_doc(db, u, did)
    f = db.query(DocumentFile).filter_by(document_id=did).first()
    pages = db.query(DocumentPage).filter_by(document_id=did).order_by(DocumentPage.page_no).all()
    return {"id": d.id, "title": d.title, "category": d.category, "status": d.status,
            "mime": f and f.mime, "sha256": f and f.sha256,
            "pages": [{"page": p.page_no, "width": p.width, "height": p.height, "source": p.source} for p in pages]}

@router.get("/documents/{did}/pages/{n}/image")
def page_image(did: str, n: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_doc(db, u, did)
    f = db.query(DocumentFile).filter_by(document_id=did).first()
    if not f:
        raise HTTPException(404, "No file")
    data = read_plain(f.stored_name)
    if f.mime == "application/pdf":
        import fitz
        pdf = fitz.open(stream=data, filetype="pdf")
        if n < 1 or n > pdf.page_count:
            raise HTTPException(404, "No such page")
        return Response(pdf[n - 1].get_pixmap(dpi=200).tobytes("png"), media_type="image/png", headers=NOSTORE)
    if n != 1:
        raise HTTPException(404, "No such page")
    buf = io.BytesIO()
    with Image.open(io.BytesIO(data)) as im:
        ImageOps.exif_transpose(im).convert("RGB").save(buf, "PNG")
    return Response(buf.getvalue(), media_type="image/png", headers=NOSTORE)

def _field(f: ExtractedField) -> dict:
    return {"id": f.id, "page": f.page, "label": f.label, "raw_text": f.raw_text,
            "normalized_value": f.normalized_value, "bbox": json.loads(f.bbox), "engine": f.engine,
            "confidence": f.confidence, "timestamp_utc": f.timestamp_utc.isoformat(),
            "verification_status": f.verification_status, "user_correction": f.user_correction}

@router.get("/documents/{did}/fields")
def fields(did: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_doc(db, u, did)
    rows = db.query(ExtractedField).filter_by(document_id=did).order_by(ExtractedField.page, ExtractedField.timestamp_utc).all()
    return [_field(r) for r in rows]

class ReviewIn(BaseModel):
    action: str
    corrected_value: str | None = None

ACTIONS = {"accept": "user_confirmed", "correct": "corrected_by_user", "reject": "rejected",
           "uncertain": "requires_review", "require_review": "requires_review"}

@router.post("/fields/{fid}/review")
def review(fid: str, body: ReviewIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    f = db.get(ExtractedField, fid)
    if not f:
        raise HTTPException(404, "Field not found")
    owned_doc(db, u, f.document_id)
    if body.action not in ACTIONS:
        raise HTTPException(422, f"action must be one of {sorted(ACTIONS)}")
    if body.action == "correct":
        if not (body.corrected_value or "").strip():
            raise HTTPException(422, "corrected_value required")
        f.user_correction = body.corrected_value.strip()
    f.verification_status = ACTIONS[body.action]
    db.commit()
    audit(db, f"field_{body.action}", u.id)
    return _field(f)

@router.post("/documents/{did}/reprocess", status_code=202)
def reprocess(did: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    d = owned_doc(db, u, did)
    j = ExtractionJob(document_id=did); d.status = "queued"
    db.add(j); db.commit()
    return {"job_id": j.id}

@router.post("/jobs/{jid}/retry", status_code=202)
def retry(jid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    j = db.get(ExtractionJob, jid)
    if not j:
        raise HTTPException(404, "Job not found")
    owned_doc(db, u, j.document_id)
    if j.status != "failed":
        raise HTTPException(409, "Only failed jobs can be retried")
    j.status, j.stage, j.progress, j.error_category = "queued", "queued", 0, None
    db.commit()
    return _job_dict(j)

def user_jobs(db: Session, user: User) -> list[dict]:
    rows = db.scalars(select(ExtractionJob).join(Document, Document.id == ExtractionJob.document_id)
                      .join(Profile, Profile.id == Document.profile_id)
                      .where(Profile.user_id == user.id).order_by(ExtractionJob.created_at.desc()).limit(50))
    return [_job_dict(j) for j in rows]

@router.get("/jobs")
def jobs(u: User = Depends(current_user), db: Session = Depends(get_db)):
    return user_jobs(db, u)

@router.get("/jobs/stream")
async def stream(request: Request, u: User = Depends(current_user)):
    uid = u.id
    async def gen():
        last: dict[str, tuple] = {}
        while not await request.is_disconnected():
            with SessionLocal() as db:
                user = db.get(User, uid)
                snap = user_jobs(db, user) if user else []
            for j in snap:
                key = (j["stage"], j["progress"], j["status"])
                if last.get(j["job_id"]) != key:
                    last[j["job_id"]] = key
                    yield f"data: {json.dumps(j)}\n\n"
            await asyncio.sleep(1)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={**NOSTORE, "X-Accel-Buffering": "no"})
