from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import current_user
from app.core.audit import audit, verify_chain
from app.core.config import settings
from app.core.crypto import key_protection
from app.database.session import get_db
from app.models import AuditLog, User
from app.services import backup as B
from app.services.documents.storage import docs_dir, migrate_plaintext

router = APIRouter(prefix="/api/v1/security")

@router.get("/crypto-status")
def crypto_status(u: User = Depends(current_user)):
    return {"documents": "AES-256-GCM", "extracted_text_fields": "AES-256-GCM (extracted_fields only)",
            "key_protection": key_protection(),
            "database_file": "NOT encrypted (SQLCipher not used). Lab values, medicine entries and metadata are readable by anyone with access to the file.",
            "backups": "AES-256-GCM, key from Argon2id(passphrase)"}

@router.get("/audit")
def audit_list(u: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(100)).all()
    return {"chain": verify_chain(db), "entries": [{"id": r.id, "ts": r.ts.isoformat(), "action": r.action} for r in rows]}

@router.post("/encrypt-existing")
def encrypt_existing(u: User = Depends(current_user), db: Session = Depends(get_db)):
    n = migrate_plaintext(); audit(db, "encrypt_existing", u.id)
    return {"files_encrypted": n}

class BackupIn(BaseModel):
    passphrase: str = Field(min_length=10, max_length=200)

@router.post("/backup")
def backup(b: BackupIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        blob = B.create_backup(settings.db_path, docs_dir(), b.passphrase)
    except B.BackupError as e:
        raise HTTPException(422, str(e))
    audit(db, "backup_created", u.id)
    return Response(blob, media_type="application/octet-stream",
                    headers={"Content-Disposition": 'attachment; filename="medplain.mpbackup"', "Cache-Control": "no-store"})

@router.post("/backup/verify")
async def backup_verify(file: UploadFile = File(...), passphrase: str = Form(...), u: User = Depends(current_user)):
    blob = await file.read()
    try:
        files = B.open_backup(blob, passphrase)
    except B.BackupError as e:
        raise HTTPException(422, str(e))
    return {"ok": True, "files": len(files), "note": "Restore must be done with the app stopped: restore.ps1"}
