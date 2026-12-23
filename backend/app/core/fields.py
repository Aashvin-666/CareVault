import base64

from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from app.core.crypto import MAGIC, decrypt_bytes, encrypt_bytes
from app.core.sealed import Sealed


class EncryptedText(TypeDecorator):
    """Field-level AES-GCM for sensitive text.
    Writes: plain str is ALWAYS encrypted with the master key ("enc:"), so text that happens to start with "enc:" is no longer
    stored in the clear; a Sealed value (per-profile envelope, "encp:") is stored as is.
    Reads: "encp:" blobs are returned raw and decrypted by the ORM load/refresh events (core/profile_events.py);
    "enc:" blobs are decrypted, and a failure to decrypt a genuine MPE1 blob RAISES instead of leaking ciphertext;
    anything else is legacy plaintext."""
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, Sealed):
            return str(value)
        return "enc:" + base64.b64encode(encrypt_bytes(value.encode(), b"field")).decode()

    def process_result_value(self, value, dialect):
        if value is None or value.startswith("encp:") or not value.startswith("enc:"):
            return value
        try:
            raw = base64.b64decode(value[4:], validate=True)
        except ValueError:
            return value                       # legacy plaintext that merely starts with "enc:"
        if raw[:4] != MAGIC:
            return value
        return decrypt_bytes(raw, b"field").decode()
