import hashlib
import os
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.crypto import MAGIC, decrypt_bytes, encrypt_bytes
from app.models import DocumentFile


def docs_dir() -> Path:
    p = settings.storage_dir / "documents"
    p.mkdir(parents=True, exist_ok=True)
    return p

def save_original(data: bytes, ext: str) -> tuple[str, str]:
    """Stores the original ENCRYPTED (AES-256-GCM, bound to its file name). Hash is of the plaintext."""
    name = f"{uuid.uuid4()}.{ext}"
    (docs_dir() / name).write_bytes(encrypt_bytes(data, name.encode()))
    return name, hashlib.sha256(data).hexdigest()

def path_for(stored_name: str) -> Path:
    p = (docs_dir() / stored_name).resolve()
    if docs_dir().resolve() not in p.parents:
        raise ValueError("path traversal blocked")
    return p

def read_plain(stored_name: str) -> bytes:
    raw = path_for(stored_name).read_bytes()
    return decrypt_bytes(raw, stored_name.encode()) if raw[:4] == MAGIC else raw

def secure_delete(p: Path) -> None:
    """Best effort overwrite then delete. On SSDs/journaling disks the encryption (key loss) is the real protection."""
    try:
        size = p.stat().st_size
        with open(p, "r+b") as f:
            f.write(os.urandom(size)); f.flush(); os.fsync(f.fileno())
    except OSError:
        pass
    p.unlink(missing_ok=True)

def migrate_plaintext() -> int:
    n = 0
    for p in docs_dir().iterdir():
        raw = p.read_bytes()
        if raw[:4] != MAGIC:
            p.write_bytes(encrypt_bytes(raw, p.name.encode())); n += 1
    return n

def remove_files(db: Session, document_ids: list[str]) -> None:
    for f in db.scalars(select(DocumentFile).where(DocumentFile.document_id.in_(document_ids))):
        try:
            secure_delete(path_for(f.stored_name))
        except ValueError:
            pass
