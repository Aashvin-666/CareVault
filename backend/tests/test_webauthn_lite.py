import hashlib
import json
import os
import struct

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from app.core.webauthn_lite import (
    ChallengeStore,
    WebAuthnError,
    b64u,
    cbor_decode,
    unb64u,
    verify_assertion,
    verify_registration,
)

RP, ORIGIN = "localhost", "http://localhost:8000"


def enc(v):
    def head(mt, n):
        if n < 24:
            return bytes([mt << 5 | n])
        if n < 256:
            return bytes([mt << 5 | 24, n])
        return bytes([mt << 5 | 25]) + n.to_bytes(2, "big")

    if isinstance(v, bool):
        return b"\xf5" if v else b"\xf4"
    if isinstance(v, int):
        return head(0, v) if v >= 0 else head(1, -1 - v)
    if isinstance(v, bytes):
        return head(2, len(v)) + v
    if isinstance(v, str):
        return head(3, len(v.encode())) + v.encode()
    if isinstance(v, list):
        return head(4, len(v)) + b"".join(enc(x) for x in v)
    return head(5, len(v)) + b"".join(enc(k) + enc(x) for k, x in v.items())


class Authenticator:
    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.cred = os.urandom(16)
        self.count = 0

    def register(self, challenge, origin=ORIGIN, rp=RP, flags=0x45, alg=-7):
        n = self.key.public_key().public_numbers()
        cose = {1: 2, 3: alg, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")}
        ad = hashlib.sha256(rp.encode()).digest() + bytes([flags]) + struct.pack(">I", 0) + bytes(16) + len(self.cred).to_bytes(2, "big") + self.cred + enc(cose)
        cd = json.dumps({"type": "webauthn.create", "challenge": b64u(challenge), "origin": origin}).encode()
        return enc({"fmt": "none", "attStmt": {}, "authData": ad}), cd

    def assert_(self, challenge, origin=ORIGIN, rp=RP, flags=0x05, bump=True, typ="webauthn.get"):
        if bump:
            self.count += 1
        ad = hashlib.sha256(rp.encode()).digest() + bytes([flags]) + struct.pack(">I", self.count)
        cd = json.dumps({"type": typ, "challenge": b64u(challenge), "origin": origin}).encode()
        sig = self.key.sign(ad + hashlib.sha256(cd).digest(), ec.ECDSA(hashes.SHA256()))
        return cd, ad, sig


def registered():
    a, ch = Authenticator(), os.urandom(32)
    att, cd = a.register(ch)
    return a, verify_registration(att, cd, ch, ORIGIN, RP)


def test_register_then_login_roundtrip_and_counter():
    a, reg = registered()
    assert reg["credential_id"] == b64u(a.cred)
    ch = os.urandom(32)
    cd, ad, sig = a.assert_(ch)
    assert verify_assertion(cd, ad, sig, reg["public_key"], 0, ch, ORIGIN, RP) == 1


@pytest.mark.parametrize("kw", [{"origin": "http://evil.example"}, {"rp": "evil.example"}, {"flags": 0x41}, {"alg": -257}])
def test_registration_rejections(kw):
    a, ch = Authenticator(), os.urandom(32)
    att, cd = a.register(ch, **kw)
    with pytest.raises(WebAuthnError):
        verify_registration(att, cd, ch, ORIGIN, RP)


def test_registration_wrong_challenge():
    a = Authenticator()
    att, cd = a.register(os.urandom(32))
    with pytest.raises(WebAuthnError):
        verify_registration(att, cd, os.urandom(32), ORIGIN, RP)


def test_registration_rejects_non_object_client_data():
    a, challenge = Authenticator(), os.urandom(32)
    att, _ = a.register(challenge)
    with pytest.raises(WebAuthnError, match="clientDataJSON"):
        verify_registration(att, b64u(b"[]"), challenge, ORIGIN, RP)


def test_registration_rejects_trailing_authenticator_data():
    a, challenge = Authenticator(), os.urandom(32)
    att, cd = a.register(challenge)
    decoded = cbor_decode(att)
    decoded["authData"] += b"\x00"
    with pytest.raises(WebAuthnError, match="trailing data"):
        verify_registration(enc(decoded), cd, challenge, ORIGIN, RP)


@pytest.mark.parametrize("change", [{"fmt": "packed"}, {"attStmt": {"sig": b"untrusted"}}])
def test_registration_rejects_attestation_formats_that_are_not_none(change):
    a, challenge = Authenticator(), os.urandom(32)
    att, cd = a.register(challenge)
    decoded = cbor_decode(att)
    decoded.update(change)
    with pytest.raises(WebAuthnError, match="none attestation"):
        verify_registration(enc(decoded), cd, challenge, ORIGIN, RP)


@pytest.mark.parametrize("kw", [{"origin": "http://evil.example"}, {"rp": "evil.example"}, {"flags": 0x01}, {"typ": "webauthn.create"}])
def test_assertion_rejections(kw):
    a, reg = registered()
    ch = os.urandom(32)
    cd, ad, sig = a.assert_(ch, **kw)
    with pytest.raises(WebAuthnError):
        verify_assertion(cd, ad, sig, reg["public_key"], 0, ch, ORIGIN, RP)


def test_assertion_wrong_challenge_bad_signature_and_other_key():
    a, reg = registered()
    ch = os.urandom(32)
    cd, ad, sig = a.assert_(ch)
    with pytest.raises(WebAuthnError):
        verify_assertion(cd, ad, sig, reg["public_key"], 0, os.urandom(32), ORIGIN, RP)
    with pytest.raises(WebAuthnError):
        verify_assertion(cd, ad, sig[:-1] + bytes([sig[-1] ^ 1]), reg["public_key"], 0, ch, ORIGIN, RP)
    _, other = registered()
    with pytest.raises(WebAuthnError):
        verify_assertion(cd, ad, sig, other["public_key"], 0, ch, ORIGIN, RP)


def test_counter_regression_detected():
    a, reg = registered()
    ch = os.urandom(32)
    cd, ad, sig = a.assert_(ch)
    assert verify_assertion(cd, ad, sig, reg["public_key"], 0, ch, ORIGIN, RP) == 1
    with pytest.raises(WebAuthnError):
        verify_assertion(cd, ad, sig, reg["public_key"], 1, ch, ORIGIN, RP)        # replayed


def test_authenticator_with_zero_counter_is_allowed():
    a, reg = registered()
    a.count = 0
    ch = os.urandom(32)
    cd, ad, sig = a.assert_(ch, bump=False)
    assert verify_assertion(cd, ad, sig, reg["public_key"], 0, ch, ORIGIN, RP) == 0


def test_challenges_single_use_and_expire():
    s = ChallengeStore(ttl=10)
    c = s.issue("u", "login", now=100)
    assert s.consume("u", "login", now=105) == c
    with pytest.raises(WebAuthnError):
        s.consume("u", "login", now=105)
    s.issue("u", "login", now=100)
    with pytest.raises(WebAuthnError):
        s.consume("u", "login", now=111)


def test_cbor_rejects_garbage_and_trailing_bytes():
    assert cbor_decode(enc({"a": [1, -5, b"x", True]})) == {"a": [1, -5, b"x", True]}
    for bad in (b"", b"\xff", enc(1) + b"\x00", b"\x58", b"\x61\xff", b"\xa1\x80\x00"):
        with pytest.raises(WebAuthnError):
            cbor_decode(bad)


def test_base64url_rejects_invalid_characters():
    with pytest.raises(WebAuthnError, match="base64url"):
        unb64u("not valid*")
