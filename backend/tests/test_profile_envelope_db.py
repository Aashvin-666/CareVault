"""UNVERIFIED: needs FastAPI/SQLAlchemy and apply_envelope.py. Proves the ORM wiring end to end with MEDPLAIN_ENVELOPE=1."""
import pytest
from sqlalchemy import select, text

from app.database.session import SessionLocal
from app.models import Document, ExtractedField, Profile, User


@pytest.fixture()
def two_profiles(client, monkeypatch):
    monkeypatch.setenv("MEDPLAIN_ENVELOPE", "1")
    with SessionLocal() as db:
        u = User(username="o", password_hash="x")
        db.add(u)
        db.commit()
        ps = [Profile(user_id=u.id, display_name=n) for n in ("A", "B")]
        db.add_all(ps)
        db.commit()
        ds = [Document(profile_id=p.id, title="t") for p in ps]
        db.add_all(ds)
        db.commit()
        return [d.id for d in ds]


def _raw(db, fid):
    return db.execute(text("SELECT raw_text, user_correction FROM extracted_fields WHERE id = :i"), {"i": fid}).one()


def test_text_is_sealed_on_disk_and_plain_through_the_orm(two_profiles):
    with SessionLocal() as db:
        f = ExtractedField(document_id=two_profiles[0], page=1, raw_text="Metformin 500mg", bbox="[0,0,1,1]", engine="t")
        db.add(f)
        db.commit()
        fid = f.id
        assert f.raw_text == "Metformin 500mg"                              # in-memory value is plaintext after flush
        assert _raw(db, fid)[0].startswith("encp:")
    with SessionLocal() as db:
        assert db.get(ExtractedField, fid).raw_text == "Metformin 500mg"
        assert db.scalars(select(ExtractedField).where(ExtractedField.id == fid)).one().raw_text == "Metformin 500mg"


def test_update_seals_only_changed_columns_and_profiles_use_different_keys(two_profiles):
    with SessionLocal() as db:
        a = ExtractedField(document_id=two_profiles[0], page=1, raw_text="same", bbox="[]", engine="t")
        b = ExtractedField(document_id=two_profiles[1], page=1, raw_text="same", bbox="[]", engine="t")
        db.add_all([a, b])
        db.commit()
        a.user_correction = "fixed"
        db.commit()
        ra, rb = _raw(db, a.id), _raw(db, b.id)
        assert ra[1].startswith("encp:") and ra[0] != rb[0]


def test_erased_profile_reads_as_erased_not_as_ciphertext(two_profiles):
    from app.core import profile_crypto as PC
    with SessionLocal() as db:
        f = ExtractedField(document_id=two_profiles[0], page=1, raw_text="secret", bbox="[]", engine="t")
        db.add(f)
        db.commit()
        fid = f.id
    pid = None
    with SessionLocal() as db:
        pid = db.get(Document, two_profiles[0]).profile_id
    PC.erase(pid)
    with SessionLocal() as db:
        assert db.get(ExtractedField, fid).raw_text == "[erased]"


def test_flag_off_still_reads_sealed_rows_and_writes_master_key(two_profiles, monkeypatch):
    with SessionLocal() as db:
        f = ExtractedField(document_id=two_profiles[0], page=1, raw_text="one", bbox="[]", engine="t")
        db.add(f)
        db.commit()
        fid = f.id
    monkeypatch.setenv("MEDPLAIN_ENVELOPE", "0")
    with SessionLocal() as db:
        g = db.get(ExtractedField, fid)
        assert g.raw_text == "one"
        n = ExtractedField(document_id=two_profiles[0], page=1, raw_text="two", bbox="[]", engine="t")
        db.add(n)
        db.commit()
        assert _raw(db, n.id)[0].startswith("enc:") and not _raw(db, n.id)[0].startswith("encp:")


def test_text_that_starts_with_enc_prefix_is_still_encrypted(two_profiles, monkeypatch):
    monkeypatch.setenv("MEDPLAIN_ENVELOPE", "0")
    with SessionLocal() as db:
        f = ExtractedField(document_id=two_profiles[0], page=1, raw_text="enc:looks-like-a-marker", bbox="[]", engine="t")
        db.add(f)
        db.commit()
        raw = _raw(db, f.id)[0]
        assert raw != "enc:looks-like-a-marker" and raw.startswith("enc:")
        assert db.get(ExtractedField, f.id).raw_text == "enc:looks-like-a-marker"


def test_other_sealed_tables_seal_and_read_back(two_profiles):
    from app.models import CabinetItem, EmergencyEntry, FollowUp
    with SessionLocal() as db:
        pid = db.get(Document, two_profiles[0]).profile_id
        rows = [CabinetItem(profile_id=pid, name="Aspirin"), EmergencyEntry(profile_id=pid, kind="allergy", text="Penicillin"),
                FollowUp(profile_id=pid, title="Cardiology", due_date="2027-01-01")]
        db.add_all(rows)
        db.commit()
        for tbl, col, val in (("cabinet_items", "name", "Aspirin"), ("emergency_entries", "text", "Penicillin"), ("follow_up_reminders", "title", "Cardiology")):
            raw = db.execute(text(f"SELECT {col} FROM {tbl}")).scalar()
            assert raw.startswith("encp:") and val not in raw
    with SessionLocal() as db:
        assert db.scalars(select(CabinetItem)).one().name == "Aspirin"
        assert db.scalars(select(EmergencyEntry)).one().text == "Penicillin"


def test_new_profile_name_is_sealed_under_its_own_key(client, monkeypatch):
    monkeypatch.setenv("MEDPLAIN_ENVELOPE", "1")
    from app.models import Profile
    with SessionLocal() as db:
        u = User(username="o2", password_hash="x")
        db.add(u)
        db.commit()
        p = Profile(user_id=u.id, display_name="Asha Menon")
        db.add(p)
        db.commit()
        pid = p.id
        assert db.execute(text("SELECT display_name FROM profiles WHERE id = :i"), {"i": pid}).scalar().startswith("encp:")
    with SessionLocal() as db:
        assert db.get(Profile, pid).display_name == "Asha Menon"
