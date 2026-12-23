"""Caregiver sharing: selected records -> passphrase-encrypted portable file (Argon2id + AES-256-GCM). Pure logic."""
import json
import os
from datetime import UTC, datetime

from argon2.low_level import Type, hash_secret_raw
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"MPSH1"
SHARE_WARNING = ("Anyone who has this file and its passphrase can read it. Once you share it you cannot revoke, expire or delete "
                 "it from another person's device. Share the passphrase through a different channel than the file.")


class ShareError(Exception):
    pass


def _key(passphrase: str, salt: bytes) -> bytes:
    return hash_secret_raw(passphrase.encode(), salt, time_cost=3, memory_cost=65536, parallelism=4, hash_len=32, type=Type.ID)


def select_records(available: dict[str, list[dict]], selection: dict[str, list[str]]) -> dict[str, list[dict]]:
    """available: category -> records with 'id'. selection: category -> ids. Nothing is included unless named."""
    out = {}
    for cat, ids in selection.items():
        by_id = {r["id"]: r for r in available.get(cat, [])}
        missing = [i for i in ids if i not in by_id]
        if missing or cat not in available:
            raise ShareError("Some selected records are not in your confirmed records.")
        if ids:
            out[cat] = [by_id[i] for i in ids]
    if not out:
        raise ShareError("Select at least one record. Nothing is shared by default.")
    return out


def seal(records: dict, passphrase: str, acknowledged: bool) -> bytes:
    if not acknowledged:
        raise ShareError("Confirm that you understand a shared file cannot be revoked.")
    if len(passphrase) < 12:
        raise ShareError("Passphrase must be at least 12 characters.")
    salt, nonce = os.urandom(16), os.urandom(12)
    body = json.dumps({"warning": SHARE_WARNING, "created": datetime.now(UTC).isoformat(), "records": records},
                      ensure_ascii=False).encode()
    return MAGIC + salt + nonce + AESGCM(_key(passphrase, salt)).encrypt(nonce, body, MAGIC)


def unseal(blob: bytes, passphrase: str) -> dict:
    if blob[:5] != MAGIC or len(blob) < 5 + 16 + 12 + 16:
        raise ShareError("This is not a CareVault share file.")
    salt, nonce, ct = blob[5:21], blob[21:33], blob[33:]
    try:
        return json.loads(AESGCM(_key(passphrase, salt)).decrypt(nonce, ct, MAGIC))
    except (InvalidTag, ValueError) as e:
        raise ShareError("Wrong passphrase or damaged file.") from e
