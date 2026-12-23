"""Encrypted backup: Argon2id(passphrase) -> AES-256-GCM over a zip of DB + encrypted docs + master key + manifest."""
import hashlib
import io
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
import zlib
from datetime import UTC, datetime
from pathlib import Path

from argon2.low_level import Type, hash_secret_raw
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.crypto import get_master_key, install_master_key
from app.core.crypto import key_dir as _key_dir

MAGIC = b"MPBK1"

class BackupError(Exception):
    pass

def _derive(passphrase: str, salt: bytes) -> bytes:
    return hash_secret_raw(passphrase.encode(), salt, time_cost=3, memory_cost=65536, parallelism=4, hash_len=32, type=Type.ID)

def create_backup(db_path: Path, docs_dir: Path, passphrase: str, master_key: bytes | None = None) -> bytes:
    if len(passphrase) < 10:
        raise BackupError("Passphrase must be at least 10 characters")
    key = master_key or get_master_key()
    files: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory() as td:
        snap = Path(td) / "snap.db"
        src = sqlite3.connect(db_path); dst = sqlite3.connect(snap)
        src.backup(dst); dst.close(); src.close()
        files["medplain.db"] = snap.read_bytes()
    files["key.bin"] = key
    _pk = _key_dir() / "profile_keys.json"
    if _pk.exists():
        files["profile_keys.json"] = _pk.read_bytes()
    if docs_dir.exists():
        for p in sorted(docs_dir.iterdir()):
            if p.is_file():
                files[f"docs/{p.name}"] = p.read_bytes()
    manifest = {"version": 1, "created_utc": datetime.now(UTC).isoformat(),
                "sha256": {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest))
        for k, v in files.items():
            z.writestr(k, v)
    salt, nonce = os.urandom(16), os.urandom(12)
    return MAGIC + salt + nonce + AESGCM(_derive(passphrase, salt)).encrypt(nonce, buf.getvalue(), MAGIC)

def open_backup(blob: bytes, passphrase: str) -> dict[str, bytes]:
    if blob[:5] != MAGIC or len(blob) < 40:
        raise BackupError("Not a CareVault backup")
    salt, nonce, ct = blob[5:21], blob[21:33], blob[33:]
    try:
        raw = AESGCM(_derive(passphrase, salt)).decrypt(nonce, ct, MAGIC)
    except (InvalidTag, ValueError):
        raise BackupError("Wrong passphrase or the backup was altered")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            names = [n for n in z.namelist() if n != "manifest.json"]
            if any(n.startswith("/") or ".." in Path(n).parts for n in names):
                raise BackupError("Unsafe path in backup")
            manifest = json.loads(z.read("manifest.json"))
            files = {n: z.read(n) for n in names}
    except BackupError:
        raise
    except (OSError, EOFError, KeyError, NotImplementedError, RuntimeError, UnicodeDecodeError,
            ValueError, zipfile.BadZipFile, zlib.error):
        raise BackupError("Backup contents are damaged")
    for n, h in manifest["sha256"].items():
        if n not in files or hashlib.sha256(files[n]).hexdigest() != h:
            raise BackupError(f"Integrity check failed for {n}")
    if set(files) != set(manifest["sha256"]):
        raise BackupError("Backup contains unlisted files")
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "x.db"; f.write_bytes(files["medplain.db"])
        c = sqlite3.connect(f)
        try:
            ok = c.execute("PRAGMA quick_check").fetchone()[0]
        finally:
            c.close()
    if ok != "ok":
        raise BackupError("Database inside backup failed integrity check")
    return files

def restore_backup(blob: bytes, passphrase: str, db_path: Path, docs_dir: Path, key_dir: Path | None = None) -> dict:
    """Run with the server STOPPED. Existing data is moved aside, never deleted."""
    files = open_backup(blob, passphrase)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    aside = db_path.parent / f"pre_restore_{stamp}"
    aside.mkdir(parents=True, exist_ok=True)
    for ext in ("", "-wal", "-shm"):
        p = Path(str(db_path) + ext)
        if p.exists():
            shutil.move(str(p), aside / p.name)
    if docs_dir.exists():
        shutil.move(str(docs_dir), aside / "documents")
    docs_dir.mkdir(parents=True, exist_ok=True)
    db_path.write_bytes(files["medplain.db"])
    n = 0
    for name, data in files.items():
        if name.startswith("docs/"):
            (docs_dir / Path(name).name).write_bytes(data); n += 1
    protection = install_master_key(files["key.bin"], key_dir)
    if "profile_keys.json" in files:
        _target = (key_dir or _key_dir()) / "profile_keys.json"
        _target.parent.mkdir(parents=True, exist_ok=True)
        _target.write_bytes(files["profile_keys.json"])
    return {"restored_documents": n, "previous_data_moved_to": str(aside), "key_protection": protection}
