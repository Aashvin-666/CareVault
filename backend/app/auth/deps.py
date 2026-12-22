import time
from datetime import datetime, timezone
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database.session import get_db
from app.core.security import token_hash
from app.models import AuthSession, User, Profile

COOKIE = "mp_session"
SAFE = {"GET", "HEAD", "OPTIONS"}

def current_session(request: Request, db: Session = Depends(get_db)) -> AuthSession:
    tok = request.cookies.get(COOKIE)
    if not tok:
        raise HTTPException(401, "Not authenticated")
    s = db.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash(tok)))
    if not s or s.revoked:
        raise HTTPException(401, "Invalid session")
    exp = s.expires_at if s.expires_at.tzinfo else s.expires_at.replace(tzinfo=timezone.utc)
    if exp <= datetime.now(timezone.utc):
        raise HTTPException(401, "Session expired")
    if request.method not in SAFE and request.headers.get("x-csrf-token") != s.csrf_token:
        raise HTTPException(403, "CSRF check failed")
    return s

def current_user(s: AuthSession = Depends(current_session), db: Session = Depends(get_db)) -> User:
    u = db.get(User, s.user_id)
    if not u:
        raise HTTPException(401, "Invalid session")
    return u

def owned_profile(db: Session, user: User, profile_id: str) -> Profile:
    p = db.get(Profile, profile_id)
    if not p or p.user_id != user.id:
        raise HTTPException(404, "Profile not found")
    return p

_attempts: dict[str, list[float]] = {}

def check_rate(key: str, limit: int, window: int) -> None:
    now = time.time()
    hits = [t for t in _attempts.get(key, []) if now - t < window]
    if len(hits) >= limit:
        raise HTTPException(429, "Too many attempts. Try later.")
    hits.append(now)
    _attempts[key] = hits

def reset_rate(key: str) -> None:
    _attempts.pop(key, None)
