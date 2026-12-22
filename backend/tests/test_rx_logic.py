from app.services.medicines.duplicates import review, split_ingredients
from app.services.prescriptions.matcher import match_candidates
from app.services.prescriptions.parser import parse_rx_line


def test_basic_candidate_parse():
    i = parse_rx_line("1. Tab. Paracetamol 500 mg   1-0-1   x 5d   PC")
    assert (i.form, i.name, i.strength, i.frequency_code, i.duration_days, i.food_cue) == ("tablet", "Paracetamol", "500 mg", "1-0-1", 5, "after food")
    assert i.slots == ["morning", "night"] and i.status == "candidate_requires_confirmation" and not i.ambiguities

def test_shorthand_codes():
    assert parse_rx_line("Tab. Pantoprazole 40 mg OD x 14d AC").frequency_code == "OD"
    assert parse_rx_line("Syp. Cough Syrup 5 ml TDS x 3d").frequency_text == "three times daily"

def test_prn_never_fixed_schedule():
    i = parse_rx_line("5. Tab. Sample Drug 10 mg    SOS")
    assert i.is_prn and i.slots is None and "duration_missing" not in i.ambiguities

def test_missing_frequency_not_inferred():
    i = parse_rx_line("Tab. Metformin 500 mg x 30d")
    assert i.frequency_code is None and "frequency_missing" in i.ambiguities

def test_ambiguous_pattern_flagged():
    i = parse_rx_line("Tab. Foo 10 mg 1/2-0-1 x 5d")
    assert i.frequency_code is None and i.ambiguities
    j = parse_rx_line("Tab. Foo 10 mg 3-0-1 x 5d")
    assert "dose_pattern_ambiguous" in j.ambiguities and j.frequency_code is None

def test_conflicting_codes_flagged():
    assert "multiple_frequency_codes" in parse_rx_line("Tab. Foo 10 mg OD BD x 5d").ambiguities

def test_non_rx_line_ignored():
    assert parse_rx_line("Review after 2 weeks") is None and parse_rx_line("Patient: TEST PATIENT B") is None

CAT = [{"id": 1, "brand": "Dolo 650", "strength": "650 mg"}, {"id": 2, "brand": "Crocin", "strength": "500 mg"}]
def test_matcher_candidates_only():
    r = match_candidates("Dolo", "650 mg", CAT)
    assert r and r[0]["id"] == 1 and r[0]["match_type"] == "candidate" and r[0]["strength_matches"]
    assert match_candidates("Zzzzzz", None, CAT) == [] and match_candidates(None, None, CAT) == []

def test_duplicate_ingredient_review():
    items = [{"item_id": "a", "prescription_id": "p1", "name": "Dolo", "ingredients": "Paracetamol"},
             {"item_id": "b", "prescription_id": "p2", "name": "Combiflam", "ingredients": "Ibuprofen + Acetaminophen"},
             {"item_id": "c", "prescription_id": "p2", "name": "Mystery", "ingredients": None}]
    r = review(items)
    assert len(r["overlaps"]) == 1 and r["overlaps"][0]["ingredient"] == "paracetamol" and r["overlaps"][0]["across_prescriptions"]
    assert r["ingredient_data_unavailable"][0]["item_id"] == "c"
    assert "does not advise stopping" in r["message"]
    assert split_ingredients("Amlodipine Besylate 5mg + Atenolol") == ["amlodipine", "atenolol"]
