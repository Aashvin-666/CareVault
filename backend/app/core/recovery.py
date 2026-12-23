"""Recovery codes: 10 single-use codes shown once; only salted scrypt hashes are stored."""
import hashlib
import hmac
import secrets

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _hash(code: str, salt: bytes) -> str:
    norm = code.replace("-", "").replace(" ", "").upper().encode()
    return hashlib.scrypt(norm, salt=salt, n=2**14, r=8, p=1, dklen=32).hex()


def generate(count: int = 10) -> tuple[list[str], list[dict]]:
    codes, records = [], []
    for _ in range(count):
        raw = "".join(secrets.choice(ALPHABET) for _ in range(12))
        code = "-".join(raw[i:i + 4] for i in range(0, 12, 4))
        salt = secrets.token_bytes(16)
        codes.append(code)
        records.append({"salt": salt.hex(), "hash": _hash(code, salt), "used": False})
    return codes, records


def consume(records: list[dict], attempt: str) -> bool:
    ok = False
    for r in records:  # check all so timing does not reveal the position
        match = hmac.compare_digest(_hash(attempt, bytes.fromhex(r["salt"])), r["hash"])
        if match and not r["used"] and not ok:
            r["used"] = True
            ok = True
    return ok


def remaining(records: list[dict]) -> int:
    return sum(1 for r in records if not r["used"])
