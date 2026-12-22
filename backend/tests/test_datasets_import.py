import csv
import io
import json
import zipfile

from sqlalchemy import event, func, select, text

from app.database.session import SessionLocal, engine
from app.models import DatasetRegistry, MedicineCatalog
from app.services.datasets.importer import import_archive, missing_archive_report, search_medicines

CAT = "brand_name,composition,strength,dosage_form,manufacturer\nDolo 650,Paracetamol,650mg,Tab,Micro Labs\nDolo 650,Paracetamol,650 mg,Tablet,Micro Labs\nCrocin,Paracetamol,500mg,Tab,GSK\n,X,1mg,Tab,Y\n"
NPPA = "name,price\nSomething,12.5\n"
LIC = (
    "dataset_id,licence_state,source,retrieval_date,evidence_url,reviewed_by,reviewed_at,provenance_verified\n"
    "medicine_catalogue.csv,VERIFIED_APPROVED,test,2026-01-01,https://example.test/licence,test,2026-01-01,\n"
    "nppa_extract.csv,VERIFIED_APPROVED,test,2026-01-01,https://example.test/licence,test,2026-01-01,false\n"
)

def make_zip(path, with_lic=True):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("medicine_catalogue.csv", CAT); z.writestr("nppa_extract.csv", NPPA)
        if with_lic: z.writestr("licences.csv", LIC)
        z.writestr("../evil.csv", "a\n1\n")

def test_missing_archive_report(tmp_path):
    assert missing_archive_report(tmp_path)["status"] == "archive_missing"
    assert (tmp_path / "reports" / "dataset_missing_archive.json").exists()

def test_import_idempotent_and_gated(tmp_path, client):
    z = tmp_path / "MedPlain_Datasets.zip"; make_zip(z)
    with SessionLocal() as db:
        r1 = import_archive(db, z, tmp_path / "data")
        by = {f["file"]: f for f in r1["files"]}
        assert by["medicine_catalogue.csv"]["imported"] == 2 and by["medicine_catalogue.csv"]["rejected"] == 2
        assert by["nppa_extract.csv"]["status"] == "held_not_imported"
        assert db.scalar(select(func.count(MedicineCatalog.id))) == 2
        r2 = import_archive(db, z, tmp_path / "data")
        assert all(f["status"] == "already_imported" for f in r2["files"])
        assert db.scalar(select(func.count(MedicineCatalog.id))) == 2
        assert not (tmp_path / "evil.csv").exists()

def test_unverified_licence_not_imported(tmp_path, authed):
    z = tmp_path / "a.zip"; make_zip(z, with_lic=False)
    with SessionLocal() as db:
        r = import_archive(db, z, tmp_path / "data")
        assert {f["status"] for f in r["files"]} == {"held_not_imported"}
        ds = db.scalar(select(DatasetRegistry).where(DatasetRegistry.kind == "catalogue"))
        dataset_id = ds.dataset_id
    response = authed.patch(
        f"/api/v1/datasets/{dataset_id}/licence",
        json={"licence_state": "VERIFIED_APPROVED"},
    )
    assert response.status_code == 409

def test_declared_licence_manifest_does_not_approve_catalogue(tmp_path, client):
    z = tmp_path / "declared.zip"
    with zipfile.ZipFile(z, "w") as archive:
        archive.writestr("medicine_catalogue.csv", CAT)
        archive.writestr("download_manifest.json", json.dumps({
            "files": [{
                "path": "medicine_catalogue.csv",
                "licence_as_recorded": "CC0-1.0",
                "verification_status": "DOWNLOADED_UNVERIFIED",
            }],
        }))

    with SessionLocal() as db:
        result = import_archive(db, z, tmp_path / "data")
        catalogue = next(item for item in result["files"] if item["file"] == "medicine_catalogue.csv")
        registry = db.scalar(select(DatasetRegistry).where(DatasetRegistry.kind == "catalogue"))
        assert catalogue["status"] == "held_not_imported"
        assert registry.licence_state == "LICENSE_UNVERIFIED"
        assert registry.zone == "quarantined"
        assert db.scalar(select(func.count(MedicineCatalog.id))) == 0

def test_approved_state_without_review_evidence_is_held(tmp_path, client):
    z = tmp_path / "incomplete-audit.zip"
    with zipfile.ZipFile(z, "w") as archive:
        archive.writestr("medicine_catalogue.csv", CAT)
        archive.writestr(
            "licence_audit.csv",
            "file,licence_state\nmedicine_catalogue.csv,VERIFIED_APPROVED\n",
        )

    with SessionLocal() as db:
        result = import_archive(db, z, tmp_path / "data")
        catalogue = next(item for item in result["files"] if item["file"] == "medicine_catalogue.csv")
        registry = db.scalar(select(DatasetRegistry).where(DatasetRegistry.kind == "catalogue"))
        assert catalogue["status"] == "held_not_imported"
        assert registry.licence_state == "LICENSE_UNVERIFIED"
        assert db.scalar(select(func.count(MedicineCatalog.id))) == 0

def test_unverified_synthetic_dataset_is_quarantined(tmp_path, client):
    z = tmp_path / "synthetic.zip"
    with zipfile.ZipFile(z, "w") as archive:
        archive.writestr("datasets/prescription_ocr/sample.png", b"synthetic")

    with SessionLocal() as db:
        import_archive(db, z, tmp_path / "data")
        registry = db.scalar(select(DatasetRegistry).where(DatasetRegistry.kind == "prescription_ocr"))
        assert registry.licence_state == "LICENSE_UNVERIFIED"
        assert registry.zone == "quarantined"

def test_reviewed_synthetic_dataset_enters_synthetic_zone_only(tmp_path, client):
    z = tmp_path / "approved-synthetic.zip"
    audit = {
        "licence_audit": [{
            "path": "datasets/prescription_ocr/sample.png",
            "licence_state": "VERIFIED_APPROVED",
            "evidence_url": "https://example.test/licence",
            "reviewed_by": "test",
            "reviewed_at": "2026-01-01",
        }],
    }
    with zipfile.ZipFile(z, "w") as archive:
        archive.writestr("datasets/prescription_ocr/sample.png", b"synthetic")
        archive.writestr("licence_audit.json", json.dumps(audit))

    with SessionLocal() as db:
        result = import_archive(db, z, tmp_path / "data")
        registry = db.scalar(select(DatasetRegistry).where(DatasetRegistry.kind == "prescription_ocr"))
        assert registry.zone == "synthetic"
        assert result["files"][0]["status"] == "registered_file_only"
        assert db.scalar(select(func.count(MedicineCatalog.id))) == 0

def test_large_catalogue_uses_5000_row_batches_and_paginated_fts(tmp_path, client):
    row_count = 10_001
    content = io.StringIO()
    writer = csv.writer(content)
    writer.writerow(["brand_name", "composition", "strength", "dosage_form", "manufacturer"])
    for index in range(row_count):
        writer.writerow([f"TestMed {index:05}", "Test ingredient", "10mg", "Tablet", "Test Labs"])
    audit = {
        "datasets": [{
            "path": "medicine_catalogue.csv",
            "licence_state": "VERIFIED_APPROVED",
            "evidence_url": "https://example.test/licence",
            "reviewed_by": "test",
            "reviewed_at": "2026-01-01",
        }],
    }
    z = tmp_path / "large.zip"
    with zipfile.ZipFile(z, "w") as archive:
        archive.writestr("medicine_catalogue.csv", content.getvalue())
        archive.writestr("licence_audit.json", json.dumps(audit))

    batch_sizes = []

    def capture_batches(_conn, _cursor, statement, parameters, executemany, _context):
        if statement.lstrip().upper().startswith("INSERT INTO MEDICINE_CATALOG ") and executemany:
            first = parameters[0] if parameters else None
            batch_sizes.append(
                len(parameters) if isinstance(first, (dict, list, tuple)) else 1
            )

    event.listen(engine, "before_cursor_execute", capture_batches)
    try:
        with SessionLocal() as db:
            result = import_archive(db, z, tmp_path / "data")
            catalogue = next(item for item in result["files"] if item["file"] == "medicine_catalogue.csv")
            assert catalogue["imported"] == row_count
            assert batch_sizes == [5000, 5000, 1]
            assert db.scalar(text("SELECT count(*) FROM medicine_catalog_fts")) == row_count

            first = search_medicines(db, "TestMed", limit=25)
            second = search_medicines(db, "TestMed", limit=25, offset=25)
            assert first["total"] == row_count
            assert len(first["items"]) == len(second["items"]) == 25
            assert {item["id"] for item in first["items"]}.isdisjoint(
                item["id"] for item in second["items"]
            )

            db.execute(text(
                "DELETE FROM medicine_catalog_fts WHERE rowid = "
                "(SELECT id FROM medicine_catalog ORDER BY id LIMIT 1)"
            ))
            db.commit()
            again = import_archive(db, z, tmp_path / "data")
            assert all(item["status"] == "already_imported" for item in again["files"])
            assert db.scalar(select(func.count(MedicineCatalog.id))) == row_count
            assert db.scalar(text("SELECT count(*) FROM medicine_catalog_fts")) == row_count
    finally:
        event.remove(engine, "before_cursor_execute", capture_batches)

def test_search_exact_first_paginated_with_source(tmp_path, authed):
    z = tmp_path / "a.zip"; make_zip(z)
    with SessionLocal() as db:
        import_archive(db, z, tmp_path / "data")
        res = search_medicines(db, "Dolo 650", limit=1)
        assert res["items"][0]["match_type"] == "exact" and res["items"][0]["jurisdiction"] == "IN" and res["items"][0]["source"]
        assert search_medicines(db, "cro")["items"][0]["match_type"] == "candidate"
        assert search_medicines(db, '"; DROP TABLE x --')["total"] == 0
    assert authed.get("/api/v1/medicines/search?q=dolo").status_code == 200

def test_nppa_cannot_be_approved(tmp_path, authed):
    z = tmp_path / "a.zip"; make_zip(z)
    with SessionLocal() as db:
        import_archive(db, z, tmp_path / "data")
        registry = db.scalar(select(DatasetRegistry).where(DatasetRegistry.kind == "nppa"))
        ds = registry.dataset_id
        assert registry.licence_state == "LICENSE_UNVERIFIED"
        assert registry.zone == "quarantined"
    assert authed.patch(f"/api/v1/datasets/{ds}/licence", json={"licence_state": "VERIFIED_APPROVED"}).status_code == 409
    assert authed.patch(f"/api/v1/datasets/{ds}/licence", json={"licence_state": "BOGUS"}).status_code == 422
    dataset = next(
        item for item in authed.get("/api/v1/datasets").json()["datasets"]
        if item["dataset_id"] == ds
    )
    assert "provenance" in dataset["quarantine_reason"]
def test_lab_report_ocr_is_quarantined_and_raw_names_do_not_collide(tmp_path, client):
    paths = [
        "MedPlain_Project/datasets/huggingface/laboratory_reports/gritworks_lab_report_ocr_sample/images/README.md",
        "MedPlain_Project/datasets/huggingface/laboratory_reports/gritworks_lab_report_ocr_sample/ground_truth/README.md",
    ]
    payloads = [b"synthetic report image metadata", b"synthetic expected labels"]
    z = tmp_path / "lab-report.zip"
    with zipfile.ZipFile(z, "w") as archive:
        for path, data in zip(paths, payloads):
            archive.writestr(path, data)

    with SessionLocal() as db:
        result = import_archive(db, z, tmp_path / "data")
        by_file = {item["file"]: item for item in result["files"]}
        assert set(by_file) == set(paths)
        assert all(item["kind"] == "lab_report_ocr" for item in by_file.values())
        regs = db.scalars(select(DatasetRegistry).where(DatasetRegistry.file.in_(paths))).all()
        assert len(regs) == 2
        assert all(reg.licence_state == "LICENSE_UNVERIFIED" and reg.zone == "quarantined" for reg in regs)

    raw_files = list((tmp_path / "data" / "raw").glob("*"))
    assert len(raw_files) == 2
    assert {path.read_bytes() for path in raw_files} == set(payloads)
