import uuid
from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.fields import EncryptedText
from app.database.session import Base


def now():
    return datetime.now(UTC)

def uid():
    return str(uuid.uuid4())

CATEGORIES = ["Lab Report", "Prescription", "Medication List", "Discharge Summary",
              "Follow-up Note", "Pharmacy Bill", "Hospital Receipt", "Medicine Packaging", "Unknown"]

class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class Profile(Base):
    __tablename__ = "profiles"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    display_name: Mapped[str] = mapped_column(EncryptedText)
    relationship_label: Mapped[str | None] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class Document(Base):
    __tablename__ = "documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    profile_id: Mapped[str] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(40), default="Unknown")
    tags: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(30), default="metadata_only")
    document_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    action: Mapped[str] = mapped_column(String(60))
    detail: Mapped[str] = mapped_column(String(200), default="")
    prev_hash: Mapped[str] = mapped_column(String(64), default="")
    entry_hash: Mapped[str] = mapped_column(String(64), default="")


class DocumentFile(Base):
    __tablename__ = "document_files"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), unique=True)
    stored_name: Mapped[str] = mapped_column(String(80))
    original_name: Mapped[str] = mapped_column(EncryptedText)
    mime: Mapped[str] = mapped_column(String(40))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)

class DocumentPage(Base):
    __tablename__ = "document_pages"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    page_no: Mapped[int] = mapped_column(Integer)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(30), default="")

class ExtractionJob(Base):
    __tablename__ = "extraction_jobs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    stage: Mapped[str] = mapped_column(String(30), default="queued")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_category: Mapped[str | None] = mapped_column(String(40), nullable=True)
    engine_used: Mapped[str | None] = mapped_column(String(40), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

VERIFICATION = ["extracted_unreviewed", "user_confirmed", "corrected_by_user", "rejected",
                "requires_review", "unavailable"]

class ExtractedField(Base):
    __tablename__ = "extracted_fields"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    page: Mapped[int] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(40), default="text_line")
    raw_text: Mapped[str] = mapped_column(EncryptedText)
    normalized_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    bbox: Mapped[str] = mapped_column(String(80))
    engine: Mapped[str] = mapped_column(String(40))
    confidence: Mapped[float | None] = mapped_column(nullable=True)
    timestamp_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    verification_status: Mapped[str] = mapped_column(String(30), default="extracted_unreviewed")
    user_correction: Mapped[str | None] = mapped_column(EncryptedText, nullable=True)


LICENCE_STATES = ["VERIFIED_APPROVED", "VERIFIED_RESTRICTED", "RESEARCH_ONLY",
                  "LICENSE_UNVERIFIED", "PROHIBITED", "PENDING_REVIEW"]

class DatasetRegistry(Base):
    __tablename__ = "dataset_registry"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    dataset_id: Mapped[str] = mapped_column(String(120), unique=True)
    kind: Mapped[str] = mapped_column(String(30), default="unknown")
    source: Mapped[str] = mapped_column(String(200), default="")
    url: Mapped[str] = mapped_column(String(300), default="")
    licence_state: Mapped[str] = mapped_column(String(30), default="LICENSE_UNVERIFIED")
    zone: Mapped[str] = mapped_column(String(30), default="quarantined")
    retrieval_date: Mapped[str] = mapped_column(String(20), default="")
    version: Mapped[str] = mapped_column(String(40), default="")
    file: Mapped[str] = mapped_column(String(300), default="")
    sha256: Mapped[str] = mapped_column(String(64), default="")

class DatasetImport(Base):
    __tablename__ = "dataset_imports"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    dataset_id: Mapped[str] = mapped_column(String(120))
    sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(30))
    imported_count: Mapped[int] = mapped_column(Integer, default=0)
    rejected_count: Mapped[int] = mapped_column(Integer, default=0)
    report: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class MedicineCatalog(Base):
    __tablename__ = "medicine_catalog"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    brand: Mapped[str] = mapped_column(String(200), default="")
    generic: Mapped[str] = mapped_column(String(300), default="")
    ingredients: Mapped[str] = mapped_column(String(400), default="")
    strength_raw: Mapped[str] = mapped_column(String(100), default="")
    strength_norm: Mapped[str] = mapped_column(String(100), default="")
    form_raw: Mapped[str] = mapped_column(String(60), default="")
    form_norm: Mapped[str] = mapped_column(String(40), default="")
    release_type: Mapped[str] = mapped_column(String(40), default="")
    route: Mapped[str] = mapped_column(String(40), default="")
    manufacturer: Mapped[str] = mapped_column(String(200), default="")
    source_dataset: Mapped[str] = mapped_column(String(120), default="")
    jurisdiction: Mapped[str] = mapped_column(String(20), default="IN")
    verification_date: Mapped[str] = mapped_column(String(20), default="")
    norm_key: Mapped[str] = mapped_column(String(64), unique=True)


class LabReport(Base):
    __tablename__ = "lab_reports"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), unique=True)
    profile_id: Mapped[str] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"))
    report_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    specimen: Mapped[str | None] = mapped_column(String(80), nullable=True)

class LabObservation(Base):
    __tablename__ = "lab_observations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    report_id: Mapped[str] = mapped_column(ForeignKey("lab_reports.id", ondelete="CASCADE"))
    source_field_id: Mapped[str | None] = mapped_column(ForeignKey("extracted_fields.id", ondelete="SET NULL"), nullable=True)
    raw_name: Mapped[str] = mapped_column(EncryptedText)
    analyte: Mapped[str | None] = mapped_column(String(60), nullable=True)
    value: Mapped[float | None] = mapped_column(nullable=True)
    comparator: Mapped[str | None] = mapped_column(String(3), nullable=True)
    unit_raw: Mapped[str | None] = mapped_column(String(30), nullable=True)
    unit_norm: Mapped[str | None] = mapped_column(String(30), nullable=True)
    ref_text: Mapped[str | None] = mapped_column(String(40), nullable=True)
    ref_low: Mapped[float | None] = mapped_column(nullable=True)
    ref_high: Mapped[float | None] = mapped_column(nullable=True)
    flag_original: Mapped[str | None] = mapped_column(String(12), nullable=True)
    problems: Mapped[str] = mapped_column(String(200), default="")
    page: Mapped[int] = mapped_column(Integer, default=1)
    bbox: Mapped[str] = mapped_column(String(80), default="[]")
    verification_status: Mapped[str] = mapped_column(String(30), default="extracted_unreviewed")

class Prescription(Base):
    __tablename__ = "prescriptions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), unique=True)
    profile_id: Mapped[str] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"))

class PrescriptionItem(Base):
    __tablename__ = "prescription_items"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    prescription_id: Mapped[str] = mapped_column(ForeignKey("prescriptions.id", ondelete="CASCADE"))
    source_field_id: Mapped[str | None] = mapped_column(ForeignKey("extracted_fields.id", ondelete="SET NULL"), nullable=True)
    raw_text: Mapped[str] = mapped_column(EncryptedText)
    name: Mapped[str | None] = mapped_column(EncryptedText, nullable=True)
    form: Mapped[str | None] = mapped_column(String(30), nullable=True)
    strength: Mapped[str | None] = mapped_column(EncryptedText, nullable=True)
    frequency_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    slots: Mapped[str] = mapped_column(String(60), default="")
    is_prn: Mapped[bool] = mapped_column(Boolean, default=False)
    duration_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    food_cue: Mapped[str | None] = mapped_column(String(20), nullable=True)
    catalog_id: Mapped[int | None] = mapped_column(nullable=True)
    ingredients: Mapped[str | None] = mapped_column(EncryptedText, nullable=True)
    ambiguities: Mapped[str] = mapped_column(String(200), default="")
    page: Mapped[int] = mapped_column(Integer, default=1)
    bbox: Mapped[str] = mapped_column(String(80), default="[]")
    verification_status: Mapped[str] = mapped_column(String(30), default="extracted_unreviewed")


class SystemSetting(Base):
    __tablename__ = "system_settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(String(200), default="")

class MedicationSchedule(Base):
    __tablename__ = "medication_schedules"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    profile_id: Mapped[str] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"))
    item_id: Mapped[str] = mapped_column(ForeignKey("prescription_items.id", ondelete="CASCADE"), unique=True)
    start_date: Mapped[str] = mapped_column(String(10))
    end_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    slot_doses: Mapped[str] = mapped_column(String(80), default="")
    slots_source: Mapped[str] = mapped_column(String(20), default="prescription")
    is_prn: Mapped[bool] = mapped_column(Boolean, default=False)
    supply_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

class DoseLog(Base):
    __tablename__ = "schedule_entries"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    schedule_id: Mapped[str] = mapped_column(ForeignKey("medication_schedules.id", ondelete="CASCADE"))
    day: Mapped[str] = mapped_column(String(10))
    slot: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(10))
    acknowledged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class FollowUp(Base):
    __tablename__ = "follow_up_reminders"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    profile_id: Mapped[str] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(EncryptedText)
    due_date: Mapped[str] = mapped_column(String(10))
    done: Mapped[bool] = mapped_column(Boolean, default=False)

class CabinetItem(Base):
    __tablename__ = "cabinet_items"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    profile_id: Mapped[str] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(EncryptedText)
    expiry_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)

class EmergencyEntry(Base):
    __tablename__ = "emergency_entries"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    profile_id: Mapped[str] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(12))
    text: Mapped[str] = mapped_column(EncryptedText)

class InteractionReview(Base):
    __tablename__ = "interaction_reviews"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    profile_id: Mapped[str] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    result_json: Mapped[str] = mapped_column(Text, default="{}")


class PackagingRecord(Base):
    __tablename__ = "packaging_records"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    profile_id: Mapped[str] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"))
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), unique=True)
    fields_json: Mapped[str] = mapped_column(Text, default="{}")
    qr_json: Mapped[str] = mapped_column(Text, default="{}")

class NsqNotice(Base):
    __tablename__ = "nsq_notices"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    product: Mapped[str] = mapped_column(String(200))
    manufacturer: Mapped[str] = mapped_column(String(200))
    batch: Mapped[str] = mapped_column(String(60))
    notice_date: Mapped[str] = mapped_column(String(20), default="")
    source: Mapped[str] = mapped_column(String(120), default="")
    url: Mapped[str] = mapped_column(String(300), default="")
    verification_state: Mapped[str] = mapped_column(String(30), default="imported_unverified")

class PharmacyBill(Base):
    __tablename__ = "pharmacy_bills"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    profile_id: Mapped[str] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"))
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), unique=True)
    bill_no: Mapped[str | None] = mapped_column(String(40), nullable=True)
    bill_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    grand_total: Mapped[str | None] = mapped_column(String(20), nullable=True)
    recalculated_total: Mapped[str | None] = mapped_column(String(20), nullable=True)
    flags: Mapped[str] = mapped_column(Text, default="[]")
    verification_status: Mapped[str] = mapped_column(String(30), default="extracted_unreviewed")

class BillItem(Base):
    __tablename__ = "bill_items"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    bill_id: Mapped[str] = mapped_column(ForeignKey("pharmacy_bills.id", ondelete="CASCADE"))
    raw_text: Mapped[str] = mapped_column(EncryptedText)
    name: Mapped[str] = mapped_column(EncryptedText)
    qty: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[str | None] = mapped_column(String(20), nullable=True)
    amount: Mapped[str | None] = mapped_column(String(20), nullable=True)
    flags: Mapped[str] = mapped_column(Text, default="[]")

class PriceSnapshot(Base):
    __tablename__ = "price_snapshots"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    price_type: Mapped[str] = mapped_column(String(20))
    product: Mapped[str] = mapped_column(String(200))
    dosage_form: Mapped[str] = mapped_column(String(60))
    strength: Mapped[str] = mapped_column(String(60))
    pack_size: Mapped[str] = mapped_column(String(60))
    manufacturer: Mapped[str] = mapped_column(String(200))
    amount: Mapped[str] = mapped_column(String(20))
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    effective_date: Mapped[str] = mapped_column(String(10))
    source: Mapped[str] = mapped_column(String(60))
    source_ref: Mapped[str] = mapped_column(String(300), default="")
    jurisdiction: Mapped[str] = mapped_column(String(20), default="IN")
    retrieved: Mapped[str] = mapped_column(String(10), default="")
    verification_state: Mapped[str] = mapped_column(String(20), default="unverified")

class PairedDevice(Base):
    __tablename__ = "paired_devices"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    session_id: Mapped[str] = mapped_column(ForeignKey("auth_sessions.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)

class PairingCode(Base):
    __tablename__ = "pairing_codes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used: Mapped[bool] = mapped_column(Boolean, default=False)


import app.core.profile_events  # noqa: F401  (registers per-profile sealing events)
