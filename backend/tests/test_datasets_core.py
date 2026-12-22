from app.services.datasets import audit as A
from app.services.datasets.governance import (
    ZONE_FOR_STATE,
    ZONES,
    can_enter_catalogue,
    classify_kind,
    ensure_dirs,
)


def test_duplicates_reported_not_dropped():
    rows = [{"w": "tab", "x": "1"}, {"w": "tab", "x": "1"}, {"w": "cap", "x": ""}]
    r = A.audit_rows(rows)
    assert r["rows"] == 3 and r["exact_duplicate_rows"] == 1 and r["missing"]["x"] == 1

def test_normalisation():
    assert A.norm_strength("500mg") == "500 mg" and A.norm_strength("100 µg") == "100 mcg"
    assert A.norm_form("Tabs") == "tablet" and A.norm_form("Syp") == "syrup"

def test_norm_key_stable_and_dataset_scoped():
    r = {"Brand": "Dolo", "Strength": "650mg", "Form": "Tab", "Manufacturer": "X"}
    assert A.norm_key(r, "d1") == A.norm_key(dict(r, Strength="650 mg"), "d1") != A.norm_key(r, "d2")

def test_governance_gates():
    assert can_enter_catalogue("VERIFIED_APPROVED", "catalogue")
    for s in ("RESEARCH_ONLY", "LICENSE_UNVERIFIED", "PROHIBITED", "PENDING_REVIEW"):
        assert not can_enter_catalogue(s, "catalogue")
    assert not can_enter_catalogue("VERIFIED_APPROVED", "nppa")
    assert not can_enter_catalogue("VERIFIED_APPROVED", "prescription_ocr")
    assert ZONE_FOR_STATE["LICENSE_UNVERIFIED"] == "quarantined"

def test_classify_and_dirs(tmp_path):
    assert classify_kind("nppa_extract.csv") == "nppa" and classify_kind("lab_requisitions.csv") == "lab_requisition"
    assert classify_kind("medicine_catalogue.csv") == "catalogue"
    ensure_dirs(tmp_path)
    assert all((tmp_path / z).is_dir() for z in ZONES)

def test_lab_report_ocr_classification():
    path = "MedPlain_Project/datasets/huggingface/laboratory_reports/gritworks_lab_report_ocr_sample/images/lab_report_clean.png"
    assert classify_kind(path) == "lab_report_ocr"
    assert classify_kind("datasets/lab_requisitions/sample.pdf") == "lab_requisition"
