"""Step-up re-authentication routes. UNVERIFIED: written against my copy of the auth helpers.
Feature flag MEDPLAIN_STEPUP=1 (default OFF). When off, nothing changes and no route is gated."""
import os

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth.deps import check_rate, current_session, current_user, reset_rate
from app.core import stepup
from app.core.audit import audit
from app.core.security import verify_password
from app.database.session import get_db
from app.models import AuthSession, User

router = APIRouter(prefix="/api/v1")
_state: dict[str, dict] = {}     # session token hash -> {scope: granted_at}; memory only, lost on restart by design


def enabled() -> bool:
    return os.environ.get("MEDPLAIN_STEPUP", "0") == "1"


class StepUpIn(BaseModel):
    password: str
    scope: str


@router.get("/security/step-up/status")
def status():
    return {"enabled": enabled(), "scopes": sorted(stepup.SCOPES), "max_age_seconds": stepup.MAX_AGE}


@router.post("/security/step-up")
def step_up(b: StepUpIn, u: User = Depends(current_user), s: AuthSession = Depends(current_session),
            db: Session = Depends(get_db)):
    if not enabled():
        raise HTTPException(404, "Step-up is not enabled")
    if b.scope not in stepup.SCOPES:
        raise HTTPException(422, f"scope must be one of {sorted(stepup.SCOPES)}")
    check_rate(f"stepup:{u.id}", 5, 300)
    if not verify_password(u.password_hash, b.password):
        audit(db, "step_up_failed", u.id, b.scope)
        raise HTTPException(401, "Password is incorrect")
    reset_rate(f"stepup:{u.id}")
    stepup.grant(_state.setdefault(s.token_hash, {}), b.scope)
    audit(db, "step_up_granted", u.id, b.scope)
    return {"ok": True, "scope": b.scope, "valid_seconds": stepup.MAX_AGE[b.scope]}


def require_step_up(scope: str):
    def dep(s: AuthSession = Depends(current_session)) -> None:
        if not enabled():
            return
        try:
            stepup.require(_state.setdefault(s.token_hash, {}), scope)
        except stepup.StepUpRequired as e:
            raise HTTPException(401, {"code": "step_up_required", "scope": scope, "message": str(e)}) from e
    return dep
