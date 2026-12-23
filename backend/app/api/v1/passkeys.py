"""Passkey + recovery-code routes. UNVERIFIED (never run against a real browser). Feature flag MEDPLAIN_PASSKEYS=1, default OFF.
Passkeys are an ADDITION to Argon2id password login, never a replacement."""
import json
import os
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.routes import _start_session
from app.auth.deps import check_rate, current_user, reset_rate
from app.core import recovery
from app.core.audit import audit
from app.core.hostguard import split_host
from app.core.webauthn_lite import (
    ChallengeStore,
    WebAuthnError,
    b64u,
    unb64u,
    verify_assertion,
    verify_registration,
)
from app.database.session import get_db
from app.models import User
from app.models_auth_ext import PasskeyCredential, RecoveryCodeSet

try:
    from app.api.v1.stepup import require_step_up
except ImportError:                                   # step-up wiring not applied
    def require_step_up(scope: str):
        return lambda: None

router = APIRouter(prefix="/api/v1")
_challenges = ChallengeStore()


def _on() -> None:
    if os.environ.get("MEDPLAIN_PASSKEYS", "0") != "1":
        raise HTTPException(404, "Not found")


def _rp(request: Request) -> tuple[str, str]:
    host = request.headers.get("host", "")
    return split_host(host), f"{request.url.scheme}://{host}"


class RegFinish(BaseModel):
    attestation_object: str
    client_data_json: str
    label: str = "Passkey"


@router.post("/auth/passkeys/register/begin")
def reg_begin(request: Request, u: User = Depends(current_user), _s: None = Depends(require_step_up("security_settings")),
              db: Session = Depends(get_db)):
    _on()
    rp_id, _ = _rp(request)
    ch = _challenges.issue(u.id, "register")
    have = db.scalars(select(PasskeyCredential.credential_id).where(PasskeyCredential.user_id == u.id)).all()
    return {"challenge": b64u(ch), "rp": {"id": rp_id, "name": "CareVault"},
            "user": {"id": b64u(u.id.encode()), "name": u.username, "displayName": u.username},
            "pubKeyCredParams": [{"type": "public-key", "alg": -7}], "timeout": 120000, "attestation": "none",
            "authenticatorSelection": {"userVerification": "required", "residentKey": "preferred"},
            "excludeCredentials": [{"type": "public-key", "id": c} for c in have]}


@router.post("/auth/passkeys/register/finish", status_code=201)
def reg_finish(b: RegFinish, request: Request, u: User = Depends(current_user), db: Session = Depends(get_db)):
    _on()
    rp_id, origin = _rp(request)
    try:
        ch = _challenges.consume(u.id, "register")
        reg = verify_registration(unb64u(b.attestation_object), unb64u(b.client_data_json), ch, origin, rp_id)
    except WebAuthnError as e:
        audit(db, "passkey_register_failed", u.id)
        raise HTTPException(400, str(e)) from e
    if db.scalar(select(PasskeyCredential.id).where(PasskeyCredential.credential_id == reg["credential_id"])):
        raise HTTPException(409, "This passkey is already registered")
    db.add(PasskeyCredential(user_id=u.id, credential_id=reg["credential_id"], public_key=reg["public_key"],
                             sign_count=reg["sign_count"], label=b.label[:60]))
    db.commit()
    audit(db, "passkey_registered", u.id)
    return {"ok": True}


class LoginBegin(BaseModel):
    username: str


class LoginFinish(BaseModel):
    username: str
    credential_id: str
    client_data_json: str
    authenticator_data: str
    signature: str


@router.post("/auth/passkeys/login/begin")
def login_begin(b: LoginBegin, request: Request, db: Session = Depends(get_db)):
    _on()
    check_rate(f"pk:{b.username.lower()}", 10, 300)
    rp_id, _ = _rp(request)
    u = db.scalar(select(User).where(User.username == b.username))
    ids = db.scalars(select(PasskeyCredential.credential_id).where(PasskeyCredential.user_id == u.id)).all() if u else []
    ch = _challenges.issue(b.username.lower(), "login")
    return {"challenge": b64u(ch), "rpId": rp_id, "timeout": 120000, "userVerification": "required",
            "allowCredentials": [{"type": "public-key", "id": c} for c in ids]}


@router.post("/auth/passkeys/login/finish")
def login_finish(b: LoginFinish, request: Request, response: Response, db: Session = Depends(get_db)):
    _on()
    key = f"pk:{b.username.lower()}"
    check_rate(key + ":finish", 10, 300)
    rp_id, origin = _rp(request)
    u = db.scalar(select(User).where(User.username == b.username))
    cred = db.scalar(select(PasskeyCredential).where(PasskeyCredential.credential_id == b.credential_id,
                                                      PasskeyCredential.user_id == (u.id if u else "")))
    try:
        ch = _challenges.consume(b.username.lower(), "login")
        if not u or not cred:
            raise WebAuthnError("Unknown passkey")
        cred.sign_count = verify_assertion(unb64u(b.client_data_json), unb64u(b.authenticator_data), unb64u(b.signature),
                                           cred.public_key, cred.sign_count, ch, origin, rp_id)
    except WebAuthnError as e:
        audit(db, "passkey_login_failed", u.id if u else None)
        raise HTTPException(401, "Passkey sign-in failed") from e
    cred.last_used_at = datetime.now(UTC)
    db.commit()
    reset_rate(key + ":finish")
    audit(db, "login_passkey", u.id)
    return _start_session(db, u, response)


@router.post("/auth/recovery/generate")
def rec_generate(u: User = Depends(current_user), _s: None = Depends(require_step_up("security_settings")),
                 db: Session = Depends(get_db)):
    _on()
    codes, records = recovery.generate()
    row = db.get(RecoveryCodeSet, u.id)
    if row:
        row.records_json = json.dumps(records)
    else:
        db.add(RecoveryCodeSet(user_id=u.id, records_json=json.dumps(records)))
    db.commit()
    audit(db, "recovery_codes_generated", u.id)
    return {"codes": codes, "note": "Shown once. Store them offline. Each works one time. Generating a new set replaces this one."}


class RecoveryLogin(BaseModel):
    username: str
    code: str


@router.post("/auth/recovery/login")
def rec_login(b: RecoveryLogin, response: Response, db: Session = Depends(get_db)):
    _on()
    key = f"rec:{b.username.lower()}"
    check_rate(key, 5, 900)
    u = db.scalar(select(User).where(User.username == b.username))
    row = db.get(RecoveryCodeSet, u.id) if u else None
    records = json.loads(row.records_json) if row else []
    if not (u and row and recovery.consume(records, b.code)):
        audit(db, "recovery_login_failed", u.id if u else None)
        raise HTTPException(401, "Invalid recovery code")
    row.records_json = json.dumps(records)
    db.commit()
    reset_rate(key)
    audit(db, "login_recovery_code", u.id)
    out = _start_session(db, u, response)
    return {**out, "recovery_codes_left": recovery.remaining(records)} if isinstance(out, dict) else out
