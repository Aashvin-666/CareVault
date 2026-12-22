from app.services.laboratory.analytes import normalize_analyte
from app.services.laboratory.glossary import entry
from app.services.laboratory.parser import parse_lab_line
from app.services.laboratory.trend import build_trend
from app.services.laboratory.units import conversion_factor, normalize_unit


def test_parse_full_line_keeps_native_range_and_flag():
    o = parse_lab_line("Haemoglobin              11.2     g/dL      13.0 - 17.0      L")
    assert (o.analyte, o.value, o.unit_raw, o.ref_low, o.ref_high, o.flag_original) == ("Hemoglobin", 11.2, "g/dL", 13.0, 17.0, "L")

def test_missing_ref_is_never_invented():
    o = parse_lab_line("Haemoglobin 11.2 g/dL")
    assert o.ref_text is None and o.ref_low is None and o.ref_high is None
    assert "reference_interval_not_in_report" in o.problems

def test_indian_units_and_comparator():
    o = parse_lab_line("Platelet Count 2.1 lakh/cu.mm 1.5 - 4.5")
    assert o.analyte == "Platelet count" and normalize_unit(o.unit_raw) == "lakh/cumm"
    o2 = parse_lab_line("Total WBC Count 7800 /cu.mm 4000 - 11000")
    assert o2.value == 7800 and normalize_unit(o2.unit_raw) == "/cumm"
    o3 = parse_lab_line("HbA1c < 5.0 % 4.0 - 5.6")
    assert o3.comparator == "<" and o3.analyte == "HbA1c"

def test_one_sided_range_and_unknown_analyte():
    o = parse_lab_line("LDL Cholesterol 160 mg/dL < 100")
    assert o.ref_high == 100.0 and o.ref_low is None
    u = parse_lab_line("Mystery Marker 5 mg/dL")
    assert u.analyte is None and "analyte_not_recognised" in u.problems
    assert normalize_analyte("SGPT") == "ALT" and normalize_analyte("xyz") is None

def test_non_lab_lines_ignored():
    assert parse_lab_line("Patient: TEST PATIENT A Age/Sex: 54/M") is None
    assert parse_lab_line("Test Result Unit Reference Interval") is None

def pt(v, unit="g/dl", st="user_confirmed", d="2026-01-01", a="Hemoglobin"):
    return {"id": d, "analyte": a, "unit_norm": unit, "value": v, "date": d, "verification_status": st}

def test_trend_only_confirmed_and_comparable():
    ok = build_trend([pt(11, d="2026-01-01"), pt(12, d="2026-02-01")])
    assert ok["comparable"] and len(ok["points"]) == 2
    assert not build_trend([pt(11, st="extracted_unreviewed"), pt(12, st="extracted_unreviewed")])["comparable"]
    assert not build_trend([pt(11), pt(12, a="WBC count")])["comparable"]
    bad_unit = build_trend([pt(11), pt(5, unit="mmol/l", d="2026-02-01")])
    assert not bad_unit["comparable"] and bad_unit["excluded"][0]["reason"] == "unit_not_comparable"

def test_unit_conversion_exact_only():
    assert conversion_factor("lakh/cumm", "/cumm") == 100000.0 and conversion_factor("mg/dl", "mmol/l") is None
    t = build_trend([pt(1.5, "lakh/cumm", d="2026-01-01", a="Platelet count"), pt(200000, "/cumm", d="2026-02-01", a="Platelet count")])
    assert t["comparable"] and t["unit"] == "lakh/cumm" and t["points"][1]["value"] == 2.0 and t["points"][0]["value"] == 1.5

def test_glossary_non_diagnostic_and_flagged_unreviewed():
    e = entry("Hemoglobin", "ml")
    assert e["reviewed"] is False and e["english_term"] == "Hemoglobin" and entry("Unknown", "en") is None
