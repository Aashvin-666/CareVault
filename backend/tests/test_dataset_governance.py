import zipfile

from sqlalchemy import func, select, text

from app.database.session import SessionLocal
from app.models import DatasetRegistry, MedicineCatalog
from app.services.datasets.governance import classify_kind
from app.services.datasets.importer import import_archive, purge_superseded, search_medicines

CAT = "brand_name,composition,strength,dosage_form,manufacturer\nZetol 10,Zetolol,10mg,Tab,Test Labs\nZetol 20,Zetolol,20mg,Tab,Test Labs\n"
CAT2 = CAT + "Zetol 30,Zetolol,30mg,Tab,Test Labs\n"


LICENCES = (
    "dataset_id,file,path,licence_state,source,retrieval_date,evidence_url,reviewed_by,reviewed_at\n"
    "medicine_catalogue.csv,medicine_catalogue.csv,medicine_catalogue.csv,VERIFIED_APPROVED,test,2026-01-01,"
    "https://example.test/l,tester,2026-01-01\n"
)


def fts_add(db, rowid, brand):
    db.execute(text("INSERT INTO medicine_catalog_fts(rowid, brand, generic, ingredients, manufacturer) VALUES (:i, :b, '', '', '')"),
               {"i": rowid, "b": brand})
    db.commit()


def make(path, cat=CAT):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("medicine_catalogue.csv", cat)
        z.writestr("licences.csv", LICENCES)


def total(db, q="Zetol"):
    return search_medicines(db, q)["total"]


def test_demotion_hides_rows_and_needs_confirmation(tmp_path, authed):
    z = tmp_path / "a.zip"
    make(z)
    with SessionLocal() as db:
        import_archive(db, z, tmp_path / "data")
        assert total(db) == 2
    url = "/api/v1/datasets/medicine_catalogue.csv/licence"
    assert authed.patch(url, json={"licence_state": "PROHIBITED"}).status_code == 409
    r = authed.patch(url, json={"licence_state": "PROHIBITED", "confirm": True})
    assert r.status_code == 200 and r.json()["catalogue_rows_hidden"] == 2
    with SessionLocal() as db:
        assert total(db) == 0
    assert authed.get("/api/v1/datasets").json()["hidden_rows"] == 2


def test_promotion_via_api_is_refused(tmp_path, authed):
    z = tmp_path / "a.zip"
    make(z)
    with SessionLocal() as db:
        import_archive(db, z, tmp_path / "data")
    r = authed.patch("/api/v1/datasets/medicine_catalogue.csv/licence", json={"licence_state": "VERIFIED_APPROVED", "confirm": True})
    assert r.status_code == 409


def test_new_archive_version_updates_instead_of_duplicating(tmp_path, client):
    v1, v2 = tmp_path / "v1.zip", tmp_path / "v2.zip"
    make(v1)
    make(v2, CAT2)
    with SessionLocal() as db:
        import_archive(db, v1, tmp_path / "data")
        import_archive(db, v2, tmp_path / "data")
        assert db.scalar(select(func.count(MedicineCatalog.id))) == 3
        assert total(db) == 3


def test_legacy_versioned_ids_are_hidden_then_purged(tmp_path, client):
    z = tmp_path / "a.zip"
    make(z)
    with SessionLocal() as db:
        db.add(DatasetRegistry(dataset_id="ab12cd34:medicine_catalogue.csv", kind="catalogue", zone="approved",
                               licence_state="VERIFIED_APPROVED", file="medicine_catalogue.csv"))
        old = MedicineCatalog(brand="Zetol Old", norm_key="legacy-1", source_dataset="ab12cd34:medicine_catalogue.csv")
        db.add(old)
        db.commit()
        fts_add(db, old.id, "Zetol Old")
        assert total(db, "Zetol") == 1
        import_archive(db, z, tmp_path / "data")
        legacy = db.scalar(select(DatasetRegistry).where(DatasetRegistry.dataset_id == "ab12cd34:medicine_catalogue.csv"))
        assert legacy.zone == "superseded" and total(db) == 2
        assert purge_superseded(db)["rows_deleted"] == 1
        assert db.scalar(select(func.count(MedicineCatalog.id))) == 2


def test_rows_without_an_approved_registry_entry_are_never_served(client):
    with SessionLocal() as db:
        row = MedicineCatalog(brand="Orphanol", norm_key="o1", source_dataset="orphan:nowhere.csv")
        db.add(row)
        db.commit()
        fts_add(db, row.id, "Orphanol")
        assert total(db, "Orphanol") == 0


def test_licence_audit_files_are_not_classified_as_catalogues():
    assert classify_kind("medicine_licence_audit.json") == "licence_registry"
    assert classify_kind("catalog/licences.csv") == "licence_registry"
    assert classify_kind("medicine_catalogue.csv") == "catalogue"
