"""UNVERIFIED (needs SQLAlchemy). Guards against drift between sealed_columns.SPECS and the real models."""
import app.models as M
from app.core.fields import EncryptedText
from app.core.sealed_columns import SPECS


def test_every_sealed_column_is_declared_as_encrypted_text_and_exists():
    for s in SPECS:
        cls = getattr(M, s["model"])
        assert cls.__tablename__ == s["table"]
        for a in s["attrs"]:
            assert isinstance(getattr(cls, a).property.columns[0].type, EncryptedText), (s["model"], a)


def test_columns_used_in_sql_predicates_are_not_sealed():
    sealed = {(s["model"], a) for s in SPECS for a in s["attrs"]}
    for forbidden in (("Document", "title"), ("Document", "tags"), ("LabObservation", "analyte"), ("LabObservation", "value"),
                      ("LabObservation", "unit_norm"), ("MedicationSchedule", "start_date")):
        assert forbidden not in sealed


def test_every_spec_can_resolve_a_profile_sql():
    for s in SPECS:
        assert s["by_id"].lstrip().upper().startswith("SELECT") and ":i" in s["by_id"]
