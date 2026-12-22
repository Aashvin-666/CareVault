import hashlib

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog


def audit(db: Session, action: str, user_id: str | None = None, detail: str = "") -> None:
    """Hash-chained entry. Never pass passwords, tokens or PHI in detail."""
    last = db.scalar(select(AuditLog).order_by(AuditLog.id.desc()).limit(1))
    prev = last.entry_hash if last else ""
    h = hashlib.sha256(f"{prev}|{user_id}|{action}|{detail}".encode()).hexdigest()
    db.add(AuditLog(user_id=user_id, action=action, detail=detail, prev_hash=prev, entry_hash=h))
    db.commit()


def verify_chain(db: Session) -> dict:
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id)).all()
    prev = ""
    for r in rows:
        want = hashlib.sha256(f"{prev}|{r.user_id}|{r.action}|{r.detail}".encode()).hexdigest()
        if r.prev_hash != prev or r.entry_hash != want:
            return {"ok": False, "first_bad_id": r.id, "entries": len(rows)}
        prev = r.entry_hash
    return {"ok": True, "entries": len(rows)}
