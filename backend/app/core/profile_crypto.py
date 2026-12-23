"""Per-profile envelope encryption for OCR text columns. Key store file: <key dir>/profile_keys.json (DEKs wrapped by the master key).
Writes use a profile key only when MEDPLAIN_ENVELOPE=1; reads of "encp:" blobs ALWAYS work, so turning the flag off never strands data.
UNVERIFIED against a real database. Stop the server before running app.rekey (the key file is shared between processes)."""
import base64
import json
import os
import threading

from app.core import envelope
from app.core.crypto import get_master_key, key_dir
from app.core.sealed import Sealed

PREFIX = "encp:"
KEYFILE = "profile_keys.json"
ERASED_TEXT = "[erased]"
_lock = threading.RLock()
_stores: dict = {}


def enabled() -> bool:
    return os.environ.get("MEDPLAIN_ENVELOPE", "0") == "1"


def _store() -> envelope.KeyStore:
    path, kek = key_dir() / KEYFILE, get_master_key()
    with _lock:
        ks = _stores.get((str(path), kek))
        if ks is None:
            path.parent.mkdir(parents=True, exist_ok=True)
            ks = _stores[(str(path), kek)] = envelope.KeyStore(path, kek)
        return ks


def _reload(ks: envelope.KeyStore) -> None:
    ks.data = json.loads(ks.path.read_text()) if ks.path.exists() else {"v": 1, "profiles": {}}


def dek(pid: str, create: bool = False, version: int | None = None) -> tuple[int, bytes]:
    ks = _store()
    try:
        return ks.key(pid, version)
    except envelope.KeyMissing:
        pass
    with _lock:
        _reload(ks)                                   # another process may have created it
        try:
            return ks.key(pid, version)
        except envelope.KeyMissing:
            if not create:
                raise
            ks.create(pid)
        return ks.key(pid, version)


def _aad(pid: str) -> bytes:
    return b"field|" + pid.encode()


def seal(pid: str, plaintext: str) -> Sealed:
    ver, key = dek(pid, create=True)
    return Sealed(PREFIX + base64.b64encode(envelope.encrypt(key, ver, plaintext.encode(), _aad(pid))).decode())


def unseal(pid: str, text: str) -> str:
    blob = base64.b64decode(text[len(PREFIX):])
    _, key = dek(pid, version=envelope.blob_version(blob))
    return envelope.decrypt(key, blob, _aad(pid)).decode()


def erase(pid: str) -> None:
    ks = _store()
    with _lock:
        _reload(ks)
        ks.erase(pid)


def erase_if_present(pid: str) -> bool:
    """Destroy a deleted profile's key. Never creates a key store; harmless if the profile never had a key."""
    if not (key_dir() / KEYFILE).exists():
        return False
    try:
        erase(pid)
        return True
    except (envelope.KeyMissing, envelope.KeyErased):
        return False
