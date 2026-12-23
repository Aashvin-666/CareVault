"""Key management routes: list, rotate, erase. UNVERIFIED. Rotation and erasure need step-up (single use) when MEDPLAIN_STEPUP=1."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import rekey
from app.auth.deps import current_user, owned_profile
from app.core import envelope
from app.core import profile_crypto as PC
from app.core.audit import audit
from app.database.session import get_db
from app.models import Profile, User

try:
    from app.api.v1.stepup import require_step_up
except ImportError:                                   # step-up wiring not applied
    def require_step_up(scope: str):
        return lambda: None

router = APIRouter(prefix="/api/v1/security/profile-keys")


@router.get("")
def list_keys(u: User = Depends(current_user), db: Session = Depends(get_db)):
    ks = PC._store()
    PC._reload(ks)
    mine = {p.id for p in db.scalars(select(Profile).where(Profile.user_id == u.id))}
    return {"envelope_enabled": PC.enabled(),
            "profiles": [{"profile_id": pid, "erased": bool(e.get("erased")), "current_version": e.get("current"),
                          "versions_kept": len(e.get("versions", {}))} for pid, e in ks.data["profiles"].items() if pid in mine],
            "note": "Key material is never returned."}


@router.post("/{pid}/rotate")
def rotate(pid: str, u: User = Depends(current_user), db: Session = Depends(get_db),
           _su: None = Depends(require_step_up("key_rotation"))):
    owned_profile(db, u, pid)
    if not PC.enabled():
        raise HTTPException(409, "Per-profile keys are not enabled (MEDPLAIN_ENVELOPE=1)")
    try:
        PC.dek(pid)
    except envelope.KeyMissing:
        raise HTTPException(409, "This profile has no per-profile key yet; nothing to rotate")
    n = rekey.rotate_profile(rekey.SaDb(db.connection()), pid)
    db.commit()
    rekey.finish_rotation(pid)               # only after the re-encrypted rows are committed
    audit(db, "profile_key_rotated", u.id)
    return {"rows_reencrypted": n, "current_version": PC.dek(pid)[0]}


class EraseIn(BaseModel):
    confirm: str


@router.post("/{pid}/erase")
def erase(pid: str, b: EraseIn, u: User = Depends(current_user), db: Session = Depends(get_db),
          _su: None = Depends(require_step_up("crypto_erase"))):
    owned_profile(db, u, pid)
    if b.confirm != "ERASE":
        raise HTTPException(422, 'Type ERASE to confirm. This permanently destroys the key; the profile\'s protected text becomes unreadable.')
    try:
        PC.erase(pid)
    except envelope.KeyMissing:
        raise HTTPException(409, "This profile has no per-profile key")
    except envelope.KeyErased:
        raise HTTPException(409, "Already erased")
    audit(db, "profile_key_erased", u.id)
    return {"erased": True, "warning": "Copies of the key in older backups still work on those backups. Destroy old backups if you need full erasure."}
