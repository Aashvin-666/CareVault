import base64

from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from app.core.crypto import decrypt_bytes, encrypt_bytes


class EncryptedText(TypeDecorator):
    """Field-level AES-GCM for sensitive text. Reads legacy plaintext transparently."""
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None or value.startswith("enc:"):
            return value
        return "enc:" + base64.b64encode(encrypt_bytes(value.encode(), b"field")).decode()

    def process_result_value(self, value, dialect):
        if value is None or not value.startswith("enc:"):
            return value
        return decrypt_bytes(base64.b64decode(value[4:]), b"field").decode()
