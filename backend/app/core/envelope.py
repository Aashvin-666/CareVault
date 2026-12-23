"""Per-profile envelope encryption: random 256-bit DEK per profile, wrapped by the master key (KEK).
Supports rotation (new key version, old versions kept until data is re-encrypted) and crypto-erasure
(all wrapped versions for the profile are destroyed, leaving ciphertext unrecoverable).

NOT WIRED INTO THE APP YET. Hidden behind feature flag MEDPLAIN_ENVELOPE=1 (default off) until the Alembic
migration and re-encryption job exist. LIMIT: erasure only works if no copy of the key store survives
(old backups, shadow copies, disk snapshots)."""
import base64
import json
import os
import secrets
import struct
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

HDR = b"MPD1"


class KeyErased(Exception):
    pass


class KeyMissing(Exception):
    pass


def encrypt(dek: bytes, version: int, plaintext: bytes, aad: bytes = b"") -> bytes:
    nonce = secrets.token_bytes(12)
    return HDR + struct.pack(">I", version) + nonce + AESGCM(dek).encrypt(nonce, plaintext, aad)


def blob_version(blob: bytes) -> int:
    if blob[:4] != HDR:
        raise ValueError("not an envelope blob")
    return struct.unpack(">I", blob[4:8])[0]


def decrypt(dek: bytes, blob: bytes, aad: bytes = b"") -> bytes:
    return AESGCM(dek).decrypt(blob[8:20], blob[20:], aad)


class KeyStore:
    def __init__(self, path: Path, kek: bytes):
        if len(kek) != 32:
            raise ValueError("KEK must be 32 bytes")
        self.path, self.kek = Path(path), kek
        self.data = json.loads(self.path.read_text()) if self.path.exists() else {"v": 1, "profiles": {}}

    def _save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data))
        os.replace(tmp, self.path)

    @staticmethod
    def _aad(pid: str, ver: int) -> bytes:
        return f"{pid}|{ver}".encode()

    def _wrap(self, pid: str, ver: int, dek: bytes) -> str:
        n = secrets.token_bytes(12)
        return base64.b64encode(n + AESGCM(self.kek).encrypt(n, dek, self._aad(pid, ver))).decode()

    def create(self, pid: str) -> int:
        if pid in self.data["profiles"]:
            raise ValueError("profile already has a key")
        self.data["profiles"][pid] = {"current": 1, "versions": {"1": self._wrap(pid, 1, secrets.token_bytes(32))}}
        self._save()
        return 1

    def _entry(self, pid: str) -> dict:
        e = self.data["profiles"].get(pid)
        if e is None:
            raise KeyMissing(pid)
        if e.get("erased"):
            raise KeyErased(pid)
        return e

    def key(self, pid: str, version: int | None = None) -> tuple[int, bytes]:
        e = self._entry(pid)
        ver = version or e["current"]
        raw = base64.b64decode(e["versions"][str(ver)])
        return ver, AESGCM(self.kek).decrypt(raw[:12], raw[12:], self._aad(pid, ver))

    def rotate(self, pid: str) -> int:
        e = self._entry(pid)
        ver = e["current"] + 1
        e["versions"][str(ver)] = self._wrap(pid, ver, secrets.token_bytes(32))
        e["current"] = ver
        self._save()
        return ver

    def retire_old(self, pid: str) -> None:
        """Call only after every blob for this profile has been re-encrypted under the current version."""
        e = self._entry(pid)
        e["versions"] = {str(e["current"]): e["versions"][str(e["current"])]}
        self._save()

    def reencrypt(self, pid: str, blob: bytes, aad: bytes = b"") -> bytes:
        ver, dek = self.key(pid, blob_version(blob))
        plain = decrypt(dek, blob, aad)
        cur, cur_key = self.key(pid)
        return blob if cur == ver else encrypt(cur_key, cur, plain, aad)

    def erase(self, pid: str) -> None:
        self._entry(pid)
        self.data["profiles"][pid] = {"erased": True, "versions": {}}
        self._save()

    def rewrap(self, new_kek: bytes) -> "KeyStore":
        """Master key rotation: unwrap every DEK with the old KEK, wrap with the new one."""
        new = {"v": 1, "profiles": {}}
        for pid, e in self.data["profiles"].items():
            if e.get("erased"):
                new["profiles"][pid] = e
                continue
            fresh = {"current": e["current"], "versions": {}}
            for ver in e["versions"]:
                _, dek = self.key(pid, int(ver))
                n = secrets.token_bytes(12)
                fresh["versions"][ver] = base64.b64encode(n + AESGCM(new_kek).encrypt(n, dek, self._aad(pid, int(ver)))).decode()
            new["profiles"][pid] = fresh
        self.data, self.kek = new, new_kek
        self._save()
        return self
