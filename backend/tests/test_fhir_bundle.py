import copy
import json
from datetime import UTC, datetime

from app.services.interop.fhir import build_bundle, validate_bundle

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
DISC = "CareVault does not diagnose or treat. Always check with your clinician."
MEDS = [{"id": "m1", "name": "Metformin", "strength": "500mg", "frequency_code": "1-0-1", "is_prn": False, "start_date": "2026-12-01", "end_date": None},
        {"id": "m2", "name": "Paracetamol", "strength": "650mg", "frequency_code": "SOS", "is_prn": True, "start_date": "2026-12-01", "end_date": "2026-12-10"}]
LABS = [{"id": "o1", "test": "hemoglobin", "value": 10.2, "comparator": None, "unit": "g/dL", "ref_low": 12.0, "ref_high": 16.0, "ref_text": "12-16", "report_date": "2026-12-01"},
        {"id": "o2", "test": "crp", "value": 5.0, "comparator": "<", "unit": "mg/L", "ref_low": None, "ref_high": None, "ref_text": None, "report_date": None}]


def bundle():
    return build_bundle("profile-1", MEDS, LABS, DISC, NOW)


def test_generated_bundle_passes_structural_validation_and_is_json_serialisable():
    b = bundle()
    assert validate_bundle(b) == [] and b["total"] == 5
    json.dumps(b)


def test_disclaimer_is_verbatim_and_no_abdm_claim_is_made():
    tags = {t["code"]: t["display"] for t in bundle()["meta"]["tag"]}
    assert tags["not-medical-advice"] == DISC and "No ABDM compliance is claimed" in tags["not-abdm-certified"]


def test_comparator_is_preserved_so_less_than_five_never_becomes_five():
    obs = {e["resource"]["id"]: e["resource"] for e in bundle()["entry"] if e["resource"]["resourceType"] == "Observation"}
    assert obs["o2"]["valueQuantity"] == {"value": 5.0, "unit": "mg/L", "comparator": "<"}
    assert "comparator" not in obs["o1"]["valueQuantity"] and obs["o1"]["referenceRange"][0]["text"] == "12-16"


def test_prn_flag_and_no_invented_fields():
    meds = {e["resource"]["id"]: e["resource"] for e in bundle()["entry"] if e["resource"]["resourceType"] == "MedicationStatement"}
    assert meds["m2"]["dosage"][0]["asNeededBoolean"] is True and meds["m1"]["dosage"][0]["asNeededBoolean"] is False
    assert meds["m2"]["effectivePeriod"] == {"start": "2026-12-01", "end": "2026-12-10"}
    assert "referenceRange" not in next(e["resource"] for e in bundle()["entry"] if e["resource"].get("id") == "o2")


def test_patient_is_pseudonymous_no_name_and_not_the_raw_profile_id():
    pat = bundle()["entry"][0]["resource"]
    assert pat["resourceType"] == "Patient" and set(pat) == {"resourceType", "id"} and "profile-1" not in json.dumps(bundle())


def test_the_previous_export_shape_is_rejected_by_the_validator():
    old = {"title": "FHIR R4 export (experimental)", "disclaimer": DISC, "resourceType": "Bundle", "type": "collection", "note": "x",
           "entry": [{"resource": {"resourceType": "MedicationStatement", "id": "s", "status": "active",
                                   "medicationCodeableConcept": {"text": "x"}}},
                     {"resource": {"resourceType": "Observation", "id": "o", "status": "final", "code": {"text": "c"}, "valueQuantity": {"value": 5, "unit": ""}}}]}
    errs = validate_bundle(old)
    assert any("unknown element" in e for e in errs) and any("subject is required" in e for e in errs)


def test_validator_catches_common_mistakes():
    for mutate, needle in (
        (lambda b: b.update(type="bogus"), "Bundle.type"),
        (lambda b: b.update(total=99), "total"),
        (lambda b: b["entry"][1]["resource"].update(status="done"), "status"),
        (lambda b: b["entry"][3]["resource"]["valueQuantity"].update(value="10"), "must be a number"),
        (lambda b: b["entry"][3]["resource"]["valueQuantity"].update(comparator="~"), "comparator"),
        (lambda b: b["entry"][1]["resource"].update(subject={"reference": "urn:uuid:other"}), "not in the bundle"),
        (lambda b: b["entry"][1]["resource"].pop("medicationCodeableConcept"), "medication[x]"),
        (lambda b: b["entry"][3]["resource"].update(surprise=1), "unknown element"),
    ):
        b = copy.deepcopy(bundle()); mutate(b)
        assert any(needle in e for e in validate_bundle(b)), needle


def test_empty_profile_still_produces_a_valid_bundle():
    b = build_bundle("p", [], [], DISC, NOW)
    assert validate_bundle(b) == [] and b["total"] == 1
