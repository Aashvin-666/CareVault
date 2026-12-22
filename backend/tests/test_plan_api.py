from datetime import date

from app.core.config import DISCLAIMER
from app.database.session import SessionLocal
from app.models import ExtractedField


def rx(c, lines):
    pid = c.get("/api/v1/profiles").json()[0]["id"]
    d = c.post(f"/api/v1/profiles/{pid}/documents", json={"title": "rx", "category": "Prescription"}).json()
    with SessionLocal() as db:
        for t in lines:
            db.add(ExtractedField(document_id=d["id"], page=1, raw_text=t, bbox="[0,0,1,1]", engine="t", confidence=.9)); db.commit()
    c.post(f"/api/v1/documents/{d['id']}/prescription/parse")
    return pid, d["id"], c.get(f"/api/v1/documents/{d['id']}/prescription").json()["items"]

def confirm(c, i):
    return c.post(f"/api/v1/prescription-items/{i['id']}/review", json={"action": "accept"})

def test_unconfirmed_cannot_be_scheduled(authed):
    _, _, items = rx(authed, ["Tab. Metformin 500 mg 1-0-1 x 30d"])
    r = authed.post(f"/api/v1/prescription-items/{items[0]['id']}/schedule", json={"start_date": "2026-01-01"})
    assert r.status_code == 409

def test_schedule_from_pattern_and_prn_separate(authed):
    pid, _, items = rx(authed, ["Tab. Metformin 500 mg 1-0-1 x 3d", "Tab. Rescue 10 mg SOS"])
    for i in items: assert confirm(authed, i).status_code == 200
    for i in items:
        assert authed.post(f"/api/v1/prescription-items/{i['id']}/schedule", json={"start_date": "2026-01-01"}).status_code == 201
    t = authed.get(f"/api/v1/profiles/{pid}/timetable?start=2026-01-01&days=7").json()
    assert len(t["rows"]) == 6 and t["prn"][0]["name"] == "Rescue"

def test_od_needs_user_slots_never_guessed(authed):
    _, _, items = rx(authed, ["Tab. Pantoprazole 40 mg OD x 14d"])
    confirm(authed, items[0])
    r = authed.post(f"/api/v1/prescription-items/{items[0]['id']}/schedule", json={"start_date": "2026-01-01"})
    assert r.status_code == 409
    ok = authed.post(f"/api/v1/prescription-items/{items[0]['id']}/schedule", json={"start_date": "2026-01-01", "slots": ["morning"]})
    assert ok.status_code == 201 and ok.json()["slots_source"] == "user_supplied"

def test_dose_log_refill_and_consent_gate(authed):
    pid, _, items = rx(authed, ["Tab. A 5 mg 1-0-1 x 10d"])
    confirm(authed, items[0])
    s = authed.post(f"/api/v1/prescription-items/{items[0]['id']}/schedule", json={"start_date": "2026-01-01", "supply_total": 4}).json()
    assert authed.post(f"/api/v1/schedules/{s['id']}/log", json={"day": "2026-01-01", "slot": "noon", "status": "taken"}).status_code == 422
    assert authed.post(f"/api/v1/schedules/{s['id']}/log", json={"day": "2026-01-01", "slot": "morning", "status": "taken"}).status_code == 200
    r = authed.get(f"/api/v1/profiles/{pid}/refill-radar").json()[0]
    assert r["remaining"] == 3 and r["status"] == "low"
    assert authed.get("/api/v1/medicines/evidence?ingredient=paracetamol&source=openfda").status_code == 403
    assert authed.put("/api/v1/settings/external-lookups", json={"enabled": True}).json()["enabled"] is True
    assert authed.get("/api/v1/medicines/evidence?ingredient=%3Bdrop&source=openfda").status_code == 422

def test_exports_have_disclaimer_and_only_confirmed(authed):
    pid, _, items = rx(authed, ["Tab. A 5 mg 1-0-1 x 30d", "Tab. B 5 mg 1-0-1 x 30d"])
    confirm(authed, items[0])
    authed.post(f"/api/v1/prescription-items/{items[0]['id']}/schedule", json={"start_date": date.today().isoformat()})
    authed.post(f"/api/v1/profiles/{pid}/emergency", json={"kind": "allergy", "text": "=cmd|' /C calc'!A0"})
    for kind in ("lab", "timetable", "visit_brief", "history", "emergency_card"):
        for fmt in ("csv", "json", "pdf"):
            r = authed.get(f"/api/v1/profiles/{pid}/exports/{kind}?fmt={fmt}")
            assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
            if fmt != "pdf": assert DISCLAIMER in r.content.decode("utf-8-sig")
    csv = authed.get(f"/api/v1/profiles/{pid}/exports/emergency_card?fmt=csv").content.decode("utf-8-sig")
    assert "'=cmd" in csv and "B 5" not in csv
    assert authed.get(f"/api/v1/profiles/{pid}/exports/nope").status_code == 404
