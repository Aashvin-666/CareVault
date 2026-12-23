from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import (
    COOKIE,
    check_rate,
    current_session,
    current_user,
    owned_profile,
    reset_rate,
)
from app.core.audit import audit
from app.core.config import DISCLAIMER, settings
from app.core.profile_crypto import erase_if_present
from app.core.security import hash_password, new_token, token_hash, verify_password
from app.database.session import get_db, integrity_check
from app.models import CATEGORIES, AuthSession, Document, Profile, User
from app.schemas import Creds, DocumentIn, DocumentOut, ProfileIn, ProfileOut
from app.services.documents.storage import remove_files

router = APIRouter(prefix="/api/v1")

@router.get("/health")
def health():
    return {"status": "ok", "stage": 2}

@router.get("/capabilities")
def capabilities():
    return {"mode": "A_desktop_local", "bind": settings.host,
            "mobile_pairing": "not_ready", "ocr": "tesseract_required_for_scans",
            "encryption_at_rest": "partial", "disclaimer": DISCLAIMER}

def _start_session(db, user, response) -> dict:
    tok, csrf = new_token(), new_token()
    exp = datetime.now(UTC) + timedelta(hours=settings.session_hours)
    db.add(AuthSession(user_id=user.id, token_hash=token_hash(tok), csrf_token=csrf, expires_at=exp))
    db.commit()
    response.set_cookie(COOKIE, tok, httponly=True, samesite="strict",
                        secure=settings.cookie_secure, max_age=settings.session_hours * 3600)
    return {"username": user.username, "csrf_token": csrf}

@router.get("/auth/status")
def auth_status(db: Session = Depends(get_db)):
    return {"setup_complete": db.scalar(select(User.id).limit(1)) is not None}

@router.post("/auth/setup", status_code=201)
def setup(c: Creds, response: Response, db: Session = Depends(get_db)):
    if db.scalar(select(User.id).limit(1)):
        raise HTTPException(409, "Setup already complete")
    u = User(username=c.username, password_hash=hash_password(c.password))
    db.add(u); db.commit()
    db.add(Profile(user_id=u.id, display_name="Me", relationship_label="self")); db.commit()
    audit(db, "setup", u.id)
    return _start_session(db, u, response)

@router.post("/auth/login")
def login(c: Creds, request: Request, response: Response, db: Session = Depends(get_db)):
    key = f"login:{c.username.lower()}"
    check_rate(key, settings.max_login_attempts, settings.lockout_seconds)
    u = db.scalar(select(User).where(User.username == c.username))
    if not u or not verify_password(u.password_hash, c.password):
        audit(db, "login_failed", None)
        raise HTTPException(401, "Invalid credentials")
    reset_rate(key)
    audit(db, "login", u.id)
    return _start_session(db, u, response)

@router.post("/auth/logout")
def logout(response: Response, s: AuthSession = Depends(current_session), db: Session = Depends(get_db)):
    s.revoked = True; db.commit()
    audit(db, "logout", s.user_id)
    response.delete_cookie(COOKIE)
    return {"ok": True}

@router.get("/auth/me")
def me(u: User = Depends(current_user), s: AuthSession = Depends(current_session)):
    return {"username": u.username, "csrf_token": s.csrf_token}

@router.get("/profiles", response_model=list[ProfileOut])
def list_profiles(u: User = Depends(current_user), db: Session = Depends(get_db)):
    return db.scalars(select(Profile).where(Profile.user_id == u.id)).all()

@router.post("/profiles", response_model=ProfileOut, status_code=201)
def create_profile(p: ProfileIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    row = Profile(user_id=u.id, **p.model_dump()); db.add(row); db.commit()
    return row

@router.put("/profiles/{pid}", response_model=ProfileOut)
def update_profile(pid: str, p: ProfileIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    row = owned_profile(db, u, pid)
    for k, v in p.model_dump().items():
        setattr(row, k, v)
    db.commit()
    return row

@router.delete("/profiles/{pid}", status_code=204)
def delete_profile(pid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    row = owned_profile(db, u, pid)
    remove_files(db, list(db.scalars(select(Document.id).where(Document.profile_id == pid))))
    db.delete(row); db.commit()
    audit(db, "profile_deleted", u.id)
    erase_if_present(pid)

def _doc_out(d: Document) -> DocumentOut:
    return DocumentOut(id=d.id, profile_id=d.profile_id, title=d.title, category=d.category,
                       tags=[t for t in d.tags.split(",") if t], status=d.status,
                       document_date=d.document_date, created_at=d.created_at)

def _check_cat(c: str):
    if c not in CATEGORIES:
        raise HTTPException(422, f"category must be one of {CATEGORIES}")

@router.get("/profiles/{pid}/documents", response_model=list[DocumentOut])
def list_docs(pid: str, q: str | None = None, category: str | None = None,
              u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_profile(db, u, pid)
    stmt = select(Document).where(Document.profile_id == pid).order_by(Document.created_at.desc())
    if category:
        stmt = stmt.where(Document.category == category)
    if q:
        stmt = stmt.where(Document.title.ilike(f"%{q}%"))
    return [_doc_out(d) for d in db.scalars(stmt)]

@router.post("/profiles/{pid}/documents", response_model=DocumentOut, status_code=201)
def create_doc(pid: str, d: DocumentIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_profile(db, u, pid); _check_cat(d.category)
    row = Document(profile_id=pid, title=d.title, category=d.category,
                   tags=",".join(t.strip() for t in d.tags if t.strip()), document_date=d.document_date)
    db.add(row); db.commit()
    return _doc_out(row)

@router.delete("/profiles/{pid}/documents/{did}", status_code=204)
def delete_doc(pid: str, did: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_profile(db, u, pid)
    row = db.get(Document, did)
    if not row or row.profile_id != pid:
        raise HTTPException(404, "Document not found")
    remove_files(db, [did])
    db.delete(row); db.commit()
    audit(db, "document_deleted", u.id)

@router.get("/security/status")
def security_status(u: User = Depends(current_user)):
    return {"bind": settings.host, "local_only": not settings.lan_mode,
            "integrity_check": integrity_check(), "password_hashing": "argon2id",
            "encryption_at_rest": "partial: documents, OCR text and selected fields (see docs/phi-surface-audit.md)",
            "external_lookups": "disabled"}
