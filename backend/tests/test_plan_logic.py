from datetime import date

import httpx
import pytest

from app.core.config import DISCLAIMER
from app.services.medicines import evidence as ev
from app.services.reports import exports as X
from app.services.schedules import engine as E


def S(**k):
    base = {"id": "s1", "name": "Met", "strength": "500 mg", "food_cue": None, "is_prn": False,
            "start_date": date(2026, 1, 1), "end_date": date(2026, 1, 3), "slot_doses": {"morning": 1, "night": 1}}
    return {**base, **k}

def test_timetable_respects_dates_and_slots():
    t = E.timetable([S()], date(2026, 1, 1), 5)
    assert len(t["rows"]) == 6 and {r["slot"] for r in t["rows"]} == {"morning", "night"}
    assert max(r["date"] for r in t["rows"]) == "2026-01-03"

def test_prn_never_in_fixed_timetable():
    t = E.timetable([S(id="p", name="Rescue", is_prn=True, slot_doses={}, end_date=None)], date(2026, 1, 1), 3)
    assert t["rows"] == [] and t["prn"][0]["name"] == "Rescue" and "Not part of the fixed" in t["prn"][0]["note"]

def test_log_status_reflected():
    t = E.timetable([S()], date(2026, 1, 1), 1, {("s1", "2026-01-01", "morning"): "taken"})
    assert t["rows"][0]["items"][0]["status"] == "taken" and t["rows"][1]["items"][0]["status"] == "pending"

def test_refill_and_expiry():
    assert E.refill(None, 0, 2)["status"] == "unavailable"
    assert E.refill(10, 2, 2)["estimated_days_left"] == 4.0 and E.refill(10, 2, 2)["status"] == "low"
    assert E.refill(60, 0, 2)["status"] == "ok" and E.refill(10, 0, 0)["status"] == "unavailable"
    assert E.expiry_status("2026-01-01", date(2026, 2, 1))["status"] == "expired"
    assert E.expiry_status("2026-02-10", date(2026, 2, 1))["status"] == "expiring_soon"
    assert E.expiry_status(None, date(2026, 2, 1))["status"] == "unknown"

def client_for(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))

def test_no_consent_no_network():
    called = []
    def h(req): called.append(req); return httpx.Response(200, json={})
    with pytest.raises(ev.ConsentRequired):
        ev.lookup("openfda", "paracetamol", False, client_for(h))
    assert called == []

def test_lookup_sends_only_ingredient_and_labels_jurisdiction():
    seen = []
    def h(req):
        seen.append(str(req.url))
        return httpx.Response(200, json={"results": [{"drug_interactions": ["Avoid use with warfarin."]}]})
    r = ev.lookup("openfda", "Ibuprofen", True, client_for(h))
    assert r["jurisdiction"] == "US" and r["retrieved"] and r["status"] == "found"
    assert len(seen) == 1 and "ibuprofen" in seen[0].lower() and "patient" not in seen[0].lower()

def test_bad_names_and_errors():
    for bad in ("x", "a;drop table", "Dr. Rao 9876543210 pcm", "../etc"):
        with pytest.raises(ev.BadQuery):
            ev.lookup("rxnorm", bad, True, client_for(lambda r: httpx.Response(200, json={})))
    assert ev.lookup("rxnorm", "zzzz", True, client_for(lambda r: httpx.Response(404)))["status"] == "no_data_found"
    assert ev.lookup("rxnorm", "zzzz", True, client_for(lambda r: httpx.Response(500)))["status"] == "unavailable"

def test_interaction_review_never_says_safe():
    pairs = ev.review_pairs(["aspirin", "warfarin"], {"aspirin": "Concomitant warfarin increases bleeding risk.", "warfarin": None})
    assert pairs[0]["status"] == "label_mentions_other_ingredient" and pairs[0]["evidence"][0]["from_label_of"] == "aspirin"
    none = ev.review_pairs(["a1", "b1"], {"a1": None, "b1": None})[0]
    assert none["status"] == "no_data_found" and "does not mean the combination is safe" in none["message"]
    assert "safe" not in none["status"]

def test_csv_formula_injection_and_disclaimer():
    b = X.to_csv(["a"], [{"a": "=HYPERLINK(\"x\")"}, {"a": "@cmd"}, {"a": "ok"}], "T").decode("utf-8-sig")
    assert "'=HYPERLINK" in b and "'@cmd" in b and DISCLAIMER in b

def test_json_and_pdf_contain_disclaimer():
    assert DISCLAIMER in X.to_json("T", {"x": 1}).decode()
    pdf = X.to_pdf("T", [{"heading": "H", "table": {"columns": ["a"], "rows": [{"a": "<b>&"}]}}])
    assert pdf[:5] == b"%PDF-" and len(pdf) > 1500
    assert b"%%EOF" in pdf
