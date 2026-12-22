import zipfile

from sqlalchemy import func, select

from app.database.session import SessionLocal
from app.models import DatasetRegistry, MedicineCatalog
from app.services.datasets.importer import import_archive, missing_archive_report, search_medicines

CAT = "brand_name,composition,strength,dosage_form,manufacturer\nDolo 650,Paracetamol,650mg,Tab,Micro Labs\nDolo 650,Paracetamol,650 mg,Tablet,Micro Labs\nCrocin,Paracetamol,500mg,Tab,GSK\n,X,1mg,Tab,Y\n"
NPPA = "name,price\nSomething,12.5\n"
LIC = "dataset_id,licence_state,source,retrieval_date\nmedicine_catalogue.csv,VERIFIED_APPROVED,test,2026-01-01\nnppa_extract.csv,VERIFIED_APPROVED,test,2026-01-01\n"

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

def test_unverified_licence_not_imported(tmp_path, client):
    z = tmp_path / "a.zip"; make_zip(z, with_lic=False)
    with SessionLocal() as db:
        r = import_archive(db, z, tmp_path / "data")
        assert {f["status"] for f in r["files"]} == {"held_not_imported"}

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
        ds = db.scalar(select(DatasetRegistry).where(DatasetRegistry.kind == "nppa")).dataset_id
    assert authed.patch(f"/api/v1/datasets/{ds}/licence", json={"licence_state": "VERIFIED_APPROVED"}).status_code == 409
    assert authed.patch(f"/api/v1/datasets/{ds}/licence", json={"licence_state": "BOGUS"}).status_code == 422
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
