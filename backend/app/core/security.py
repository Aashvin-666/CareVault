import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_ph = PasswordHasher()

def hash_password(pw: str) -> str:
    return _ph.hash(pw)

def verify_password(h: str, pw: str) -> bool:
    try:
        return _ph.verify(h, pw)
    except (VerificationError, InvalidHashError):
        return False

def new_token() -> str:
    return secrets.token_urlsafe(32)

def token_hash(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()
