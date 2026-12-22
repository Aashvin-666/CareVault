"""AES-256-GCM helpers and master-key handling.
Windows: the master key file is wrapped with DPAPI (bound to your Windows account).
Other systems / failures: key is stored with owner-only permissions and status reports 'none'."""
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import settings

MAGIC = b"MPE1"
KEY_MAGIC = b"MPK1"
_cache: dict[str, bytes] = {}

class CryptoError(Exception):
    pass

def key_dir() -> Path:
    return Path(os.environ["MEDPLAIN_KEY_DIR"]) if os.environ.get("MEDPLAIN_KEY_DIR") else settings.storage_dir / "keys"

def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes as wt

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    buf = ctypes.create_string_buffer(data, len(data))
    inb = BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = BLOB()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(inb), None, None, None, None, 0, ctypes.byref(out)):
        raise CryptoError("DPAPI call failed")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)

def install_master_key(raw: bytes, directory: Path | None = None) -> str:
    d = directory or key_dir()
    d.mkdir(parents=True, exist_ok=True)
    mode, payload = "P", raw
    if sys.platform == "win32":
        try:
            mode, payload = "D", _dpapi(raw, True)
        except (CryptoError, OSError, AttributeError):
            mode, payload = "P", raw
    f = d / "master.key"
    f.write_bytes(KEY_MAGIC + mode.encode() + payload)
    try:
        os.chmod(f, 0o600)
    except OSError:
        pass
    _cache.pop(str(d), None)
    return "dpapi" if mode == "D" else "none"

def get_master_key() -> bytes:
    d = key_dir()
    if str(d) in _cache:
        return _cache[str(d)]
    f = d / "master.key"
    if not f.exists():
        install_master_key(os.urandom(32), d)
    blob = f.read_bytes()
    if blob[:4] != KEY_MAGIC:
        raise CryptoError("Unrecognised key file")
    mode, payload = blob[4:5], blob[5:]
    key = _dpapi(payload, False) if mode == b"D" else payload
    if len(key) != 32:
        raise CryptoError("Bad key length")
    _cache[str(d)] = key
    return key

def key_protection() -> str:
    f = key_dir() / "master.key"
    if not f.exists():
        return "no_key_yet"
    return "dpapi" if f.read_bytes()[4:5] == b"D" else "none_file_permissions_only"

def encrypt_bytes(data: bytes, aad: bytes = b"", key: bytes | None = None) -> bytes:
    nonce = os.urandom(12)
    return MAGIC + nonce + AESGCM(key or get_master_key()).encrypt(nonce, data, aad)

def decrypt_bytes(blob: bytes, aad: bytes = b"", key: bytes | None = None) -> bytes:
    if blob[:4] != MAGIC:
        raise CryptoError("Not an encrypted blob")
    try:
        return AESGCM(key or get_master_key()).decrypt(blob[4:16], blob[16:], aad)
    except Exception as e:
        raise CryptoError("Decryption failed (wrong key or tampered data)") from e
