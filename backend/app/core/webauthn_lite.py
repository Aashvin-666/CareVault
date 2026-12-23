"""Minimal WebAuthn (passkey) relying-party verification using only `cryptography` (already a dependency).
Supports ES256 (P-256) credentials, attestation 'none' semantics (the attestation statement is NOT verified or trusted),
user-presence + user-verification flags, challenge/origin/rpId binding and sign-counter regression checks.
UNVERIFIED against real browsers/authenticators: tests use a software authenticator I wrote. If you prefer a maintained
library (py_webauthn), swap it in behind the same function names. Security-critical code: get it reviewed."""
import base64
import binascii
import hashlib
import json
import secrets
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec


class WebAuthnError(Exception):
    pass


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64u(s: str) -> bytes:
    try:
        return base64.b64decode(s + "=" * (-len(s) % 4), altchars=b"-_", validate=True)
    except (binascii.Error, ValueError) as e:
        raise WebAuthnError("Bad base64url") from e


def _cbor(d: bytes, i: int, depth: int = 0):
    if depth > 8 or i >= len(d):
        raise WebAuthnError("Bad CBOR")
    ib = d[i]
    mt, ai = ib >> 5, ib & 31
    i += 1
    if ai < 24:
        n = ai
    elif ai in (24, 25, 26, 27):
        size = {24: 1, 25: 2, 26: 4, 27: 8}[ai]
        if i + size > len(d):
            raise WebAuthnError("Bad CBOR")
        n = int.from_bytes(d[i:i + size], "big")
        i += size
    else:
        raise WebAuthnError("Unsupported CBOR")
    if mt == 0:
        return n, i
    if mt == 1:
        return -1 - n, i
    if mt in (2, 3):
        if i + n > len(d):
            raise WebAuthnError("Bad CBOR")
        raw = bytes(d[i:i + n])
        try:
            return (raw if mt == 2 else raw.decode("utf-8")), i + n
        except UnicodeDecodeError as e:
            raise WebAuthnError("Bad CBOR UTF-8") from e
    if mt == 4:
        out = []
        for _ in range(n):
            v, i = _cbor(d, i, depth + 1)
            out.append(v)
        return out, i
    if mt == 5:
        out = {}
        for _ in range(n):
            k, i = _cbor(d, i, depth + 1)
            v, i = _cbor(d, i, depth + 1)
            try:
                out[k] = v
            except TypeError as e:
                raise WebAuthnError("Unsupported CBOR map key") from e
        return out, i
    if mt == 7 and n in (20, 21, 22):
        return {20: False, 21: True, 22: None}[n], i
    raise WebAuthnError("Unsupported CBOR")


def cbor_decode(data: bytes):
    v, i = _cbor(data, 0)
    if i != len(data):
        raise WebAuthnError("Trailing CBOR bytes")
    return v


def _client_data(raw: bytes, typ: str, challenge: bytes, origin: str) -> None:
    try:
        cd = json.loads(raw)
    except ValueError as e:
        raise WebAuthnError("Bad clientDataJSON") from e
    if not isinstance(cd, dict):
        raise WebAuthnError("Bad clientDataJSON")
    if cd.get("type") != typ:
        raise WebAuthnError("Wrong ceremony type")
    if not secrets.compare_digest(str(cd.get("challenge", "")), b64u(challenge)):
        raise WebAuthnError("Challenge mismatch")
    if cd.get("origin") != origin:
        raise WebAuthnError("Origin mismatch")
    if cd.get("crossOrigin") is True:
        raise WebAuthnError("Cross-origin ceremony refused")


def _auth_data(ad: bytes, rp_id: str, require_uv: bool) -> tuple[int, int]:
    if len(ad) < 37:
        raise WebAuthnError("authenticatorData too short")
    if ad[:32] != hashlib.sha256(rp_id.encode()).digest():
        raise WebAuthnError("rpId hash mismatch")
    flags = ad[32]
    if not flags & 0x01:
        raise WebAuthnError("User presence missing")
    if require_uv and not flags & 0x04:
        raise WebAuthnError("User verification missing")
    return flags, int.from_bytes(ad[33:37], "big")


def verify_registration(attestation_object: bytes, client_data_json: bytes, challenge: bytes, origin: str,
                        rp_id: str, require_uv: bool = True) -> dict:
    _client_data(client_data_json, "webauthn.create", challenge, origin)
    obj = cbor_decode(attestation_object)
    if not isinstance(obj, dict) or obj.get("fmt") != "none" or obj.get("attStmt") != {}:
        raise WebAuthnError("Only none attestation is supported")
    ad = obj.get("authData")
    if not isinstance(ad, bytes):
        raise WebAuthnError("authData missing")
    flags, count = _auth_data(ad, rp_id, require_uv)
    if not flags & 0x40 or len(ad) < 55:
        raise WebAuthnError("No attested credential data")
    cred_len = int.from_bytes(ad[53:55], "big")
    if cred_len == 0 or cred_len > 1023 or 55 + cred_len > len(ad):
        raise WebAuthnError("Bad credential id length")
    cred_id = ad[55:55 + cred_len]
    key, end = _cbor(ad, 55 + cred_len)
    if end != len(ad):
        raise WebAuthnError("Authenticator extensions or trailing data are not supported")
    if not isinstance(key, dict) or key.get(1) != 2 or key.get(3) != -7 or key.get(-1) != 1:
        raise WebAuthnError("Only ES256 (P-256) passkeys are supported")
    x, y = key.get(-2), key.get(-3)
    if not (isinstance(x, bytes) and isinstance(y, bytes) and len(x) == len(y) == 32):
        raise WebAuthnError("Bad public key")
    try:
        pub = ec.EllipticCurvePublicNumbers(int.from_bytes(x, "big"), int.from_bytes(y, "big"), ec.SECP256R1()).public_key()
    except ValueError as e:
        raise WebAuthnError("Public key is not on the curve") from e
    der = pub.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return {"credential_id": b64u(cred_id), "public_key": der, "sign_count": count}


def verify_assertion(client_data_json: bytes, auth_data: bytes, signature: bytes, public_key_der: bytes, stored_count: int,
                     challenge: bytes, origin: str, rp_id: str, require_uv: bool = True) -> int:
    _client_data(client_data_json, "webauthn.get", challenge, origin)
    _, count = _auth_data(auth_data, rp_id, require_uv)
    pub = serialization.load_der_public_key(public_key_der)
    try:
        pub.verify(signature, auth_data + hashlib.sha256(client_data_json).digest(), ec.ECDSA(hashes.SHA256()))
    except InvalidSignature as e:
        raise WebAuthnError("Signature invalid") from e
    if (count or stored_count) and count <= stored_count:
        raise WebAuthnError("Sign counter did not increase (possible cloned authenticator)")
    return count


class ChallengeStore:
    """Single-use, 2-minute challenges, memory only."""

    def __init__(self, ttl: int = 120):
        self.ttl, self._d = ttl, {}

    def issue(self, key: str, purpose: str, now: float | None = None) -> bytes:
        ch = secrets.token_bytes(32)
        self._d[(key, purpose)] = (ch, (time.time() if now is None else now) + self.ttl)
        return ch

    def consume(self, key: str, purpose: str, now: float | None = None) -> bytes:
        ch, exp = self._d.pop((key, purpose), (None, 0))
        if ch is None or (time.time() if now is None else now) > exp:
            raise WebAuthnError("Challenge expired or already used")
        return ch
