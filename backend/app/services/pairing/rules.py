import hashlib
import ipaddress
import secrets
from datetime import datetime, timedelta, timezone

CODE_TTL = 120
MAX_ATTEMPTS = 5

def new_code() -> str:
    return f"{secrets.randbelow(10**8):08d}"

def code_hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()

def expiry(now: datetime | None = None) -> datetime:
    return (now or datetime.now(timezone.utc)) + timedelta(seconds=CODE_TTL)

def code_usable(used: bool, expires_at: datetime, now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return (not used) and expires_at > now

def is_loopback(ip: str | None) -> bool:
    try:
        return ipaddress.ip_address(ip or "").is_loopback
    except ValueError:
        return False

def is_private(ip: str | None) -> bool:
    try:
        a = ipaddress.ip_address(ip or "")
        return a.is_private and not a.is_loopback and not a.is_unspecified
    except ValueError:
        return False

def check_access(ip: str | None, scheme: str, lan_enabled: bool) -> tuple[bool, str]:
    """Loopback always allowed. Everything else needs: LAN mode on, private subnet, HTTPS."""
    if is_loopback(ip):
        return True, "loopback"
    if not lan_enabled:
        return False, "LAN access is disabled"
    if not is_private(ip):
        return False, "Only private-network clients are allowed"
    if scheme != "https":
        return False, "HTTPS is required for network access"
    return True, "private_lan_https"
