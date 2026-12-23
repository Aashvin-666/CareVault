"""Passkey and recovery-code tables. Imported by api/v1/passkeys.py; created by migration 0002 (and by create_all on first run)."""
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base
from app.models import now, uid


class PasskeyCredential(Base):
    __tablename__ = "passkey_credentials"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    credential_id: Mapped[str] = mapped_column(String(1400), unique=True)
    public_key: Mapped[bytes] = mapped_column(LargeBinary)
    sign_count: Mapped[int] = mapped_column(Integer, default=0)
    label: Mapped[str] = mapped_column(String(60), default="Passkey")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RecoveryCodeSet(Base):
    __tablename__ = "recovery_code_sets"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    records_json: Mapped[str] = mapped_column(Text)        # salted scrypt hashes only, never the codes
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
