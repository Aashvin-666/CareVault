from datetime import date

import pytest

from app.services.laboratory.comparability import check_series
from app.services.reports.emergency_card import WARNING, CardError, build_card
from app.services.reports.visit_brief import build_brief, clean_questions, range_status
from app.services.schedules import reminders as R

OK = "user_confirmed"


def pt(i, v, d, unit="g/dL", method=None, status=OK):
    return {"id": i, "analyte": "hemoglobin", "unit_norm": unit, "method": method, "value": v, "date": d,
            "verification_status": status, "ref_low": 12, "ref_high": 16}


def test_same_unit_and_attested_method_plots():
    r = check_series([pt(1, 12, "2026-01-01"), pt(2, 13, "2026-03-01")], user_attested_same_method=True)
    assert r["plottable"] and r["method_attested_by_user"] and [p["value"] for p in r["points"]] == [12, 13]


def test_unstated_method_is_not_plotted_without_user_confirmation():
    r = check_series([pt(1, 12, "2026-01-01"), pt(2, 13, "2026-03-01")])
    assert not r["plottable"] and "method" in r["reasons"][0]


def test_different_methods_explained_and_each_group_separable():
    pts = [pt(1, 12, "2026-01-01", method="HPLC"), pt(2, 13, "2026-02-01", method="HPLC"), pt(3, 9, "2026-03-01", method="immunoassay")]
    r = check_series(pts)
    assert not r["plottable"] and "different methods" in r["reasons"][0]
    assert r["separable_series"] == [{"unit": "g/dL", "method": "hplc", "ids": [1, 2]}]


def test_mixed_known_and_unknown_method_blocks_plotting():
    r = check_series([pt(1, 12, "2026-01-01", method="HPLC"), pt(2, 13, "2026-02-01")], user_attested_same_method=True)
    assert not r["plottable"]


def test_unconvertible_units_never_plotted_together():
    r = check_series([pt(1, 12, "2026-01-01", method="x"), pt(2, 120, "2026-02-01", unit="furlongs", method="x")])
    assert not r["plottable"] and "no verified conversion" in r["reasons"][0]


def test_unconfirmed_and_undated_points_excluded_with_reason():
    r = check_series([pt(1, 12, "2026-01-01", method="x"), pt(2, 13, None, method="x"), pt(3, 14, "2026-02-01", method="x", status="extracted_unreviewed")])
    assert not r["plottable"] and len(r["excluded"]) == 2


def test_range_status_uses_only_printed_range():
    assert range_status(10, None, 12, 16) == "below the printed range"
    assert range_status(17, None, 12, 16) == "above the printed range"
    assert range_status(14, None, 12, 16) == "within the printed range"
    assert range_status(14, None, None, None) == "no printed range"
    assert range_status(5, "<", None, 5).startswith("cannot compare")


def test_visit_brief_contents_and_no_advice():
    meds = [{"name": "Metformin", "strength": "500mg", "is_prn": False, "start_date": "2026-12-10", "schedule_text": "morning x1"},
            {"name": "Paracetamol", "strength": "650mg", "is_prn": True, "start_date": "2026-01-01"}]
    labs = [{"test": "hemoglobin", "value": 10.0, "comparator": None, "unit": "g/dL", "ref_low": 12, "ref_high": 16,
             "ref_text": "12-16", "report_date": "2026-12-01", "original_flag": "L"},
            {"test": "ferritin", "value": 50, "comparator": None, "unit": "ng/mL", "ref_low": 20, "ref_high": 200, "ref_text": "20-200"}]
    b = build_brief(meds, labs, ["  Is\x07 this ok?  ", "Is this ok?", ""], today=date(2026, 12, 23))
    p = b["payload"]
    assert [m["name"] for m in p["medicines"]] == ["Metformin"] and [m["name"] for m in p["only_if_needed"]] == ["Paracetamol"]
    assert [c["medicine"] for c in p["started_recently"]] == ["Metformin 500mg"]
    assert len(p["outside_printed_range"]) == 1 and p["outside_printed_range"][0]["printed_range"] == "12-16"
    assert p["questions"] == ["Is this ok?"]
    text = str(b).lower()
    assert not any(w in text for w in ("abnormal", "diagnos", "increase your dose", "safe to"))


def test_question_limits():
    assert len(clean_questions([f"q{i}" for i in range(40)])) == 15 and len(clean_questions(["x" * 1000])[0]) == 240


def test_prn_never_gets_reminders_and_fixed_doses_do():
    sch = [{"id": "a", "name": "Metformin", "strength": "500mg", "is_prn": False, "start_date": date(2026, 12, 20), "end_date": None, "slot_doses": {"morning": 1, "night": 1}},
           {"id": "b", "name": "Paracetamol", "strength": "650mg", "is_prn": True, "start_date": date(2026, 12, 1), "end_date": None, "slot_doses": {"morning": 1}}]
    r = R.plan(sch, date(2026, 12, 23), 3)
    assert len(r["reminders"]) == 6 and all(x["medicine"].startswith("Metformin") for x in r["reminders"])
    assert r["no_reminders_for"] == ["Paracetamol"]


def test_schedule_end_date_respected_and_days_capped():
    sch = [{"id": "a", "name": "X", "strength": "", "is_prn": False, "start_date": date(2026, 12, 1), "end_date": date(2026, 12, 24), "slot_doses": {"morning": 1}}]
    assert len(R.plan(sch, date(2026, 12, 23), 10)["reminders"]) == 2
    assert len(R.plan(sch, date(2026, 12, 23), 9999)["reminders"]) == 2


def test_snooze_rules_and_status_validation():
    assert R.snooze(10, 0)["remaining"] == 2
    with pytest.raises(R.ReminderError):
        R.snooze(7, 0)
    with pytest.raises(R.ReminderError):
        R.snooze(10, 3)
    R.validate_log_status("snoozed", False)
    with pytest.raises(R.ReminderError):
        R.validate_log_status("snoozed", True)
    with pytest.raises(R.ReminderError):
        R.validate_log_status("done", False)


ENT = [{"id": "e1", "kind": "allergy", "text": "Penicillin"}, {"id": "e2", "kind": "contact", "text": "Asha 99999"}]


def test_emergency_card_is_strictly_opt_in():
    with pytest.raises(CardError):
        build_card(ENT, ["e1"], [], False, [])                 # no acknowledgement
    with pytest.raises(CardError):
        build_card(ENT, [], [], True, [])                      # nothing selected: nothing included by default
    with pytest.raises(CardError):
        build_card(ENT, ["zzz"], [], True, [])                 # not in records
    with pytest.raises(CardError):
        build_card(ENT, [], ["Made-up 5mg"], True, ["Metformin 500mg"])
    c = build_card(ENT, ["e1"], ["Metformin 500mg"], True, ["Metformin 500mg"])
    assert [r["detail"] for r in c["payload"]["entries"]] == ["Penicillin", "Metformin 500mg"]
    assert "Asha" not in str(c) and c["sections"][0]["paragraphs"] == [WARNING] and "no password" in WARNING
