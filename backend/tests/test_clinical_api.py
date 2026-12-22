from app.database.session import SessionLocal
from app.models import ExtractedField

def mkdoc(c, lines, status="extracted_unreviewed"):
    pid = c.get("/api/v1/profiles").json()[0]["id"]
    d = c.post(f"/api/v1/profiles/{pid}/documents", json={"title": "t", "category": "Lab Report"}).json()
    with SessionLocal() as db:
        for t in lines:
            db.add(ExtractedField(document_id=d["id"], page=1, raw_text=t, bbox="[0.1,0.1,0.5,0.05]", engine="test",
                                  confidence=0.9, verification_status=status))
        db.commit()
    return pid, d["id"]

def test_lab_flow_unreviewed_then_confirmed(authed):
    pid, did = mkdoc(authed, ["Haemoglobin 11.2 g/dL 13.0 - 17.0 L", "Mystery 5 mg/dL", "Patient: X"])
    assert authed.post(f"/api/v1/documents/{did}/lab/parse").json()["observations"] == 2
    obs = authed.get(f"/api/v1/documents/{did}/lab?lang=ml").json()["observations"]
    hb = next(o for o in obs if o["analyte"] == "Hemoglobin")
    assert hb["verification_status"] == "extracted_unreviewed" and hb["original_flag"] == "L" and hb["glossary"]["reviewed"] is False
    my = next(o for o in obs if o["analyte"] is None)
    assert authed.post(f"/api/v1/lab/observations/{my['id']}/review", json={"action": "accept"}).status_code == 409
    assert authed.put(f"/api/v1/documents/{did}/lab/meta", json={"report_date": "2026-01-15"}).status_code == 200
    assert authed.get(f"/api/v1/profiles/{pid}/lab/trend?analyte=Hemoglobin").json()["comparable"] is False
    assert authed.post(f"/api/v1/lab/observations/{hb['id']}/review", json={"action": "accept"}).json()["verification_status"] == "user_confirmed"
    assert authed.post(f"/api/v1/documents/{did}/lab/parse").status_code == 409

def test_missing_reference_reported_as_missing(authed):
    _, did = mkdoc(authed, ["Haemoglobin 11.2 g/dL"])
    authed.post(f"/api/v1/documents/{did}/lab/parse")
    o = authed.get(f"/api/v1/documents/{did}/lab").json()["observations"][0]
    assert o["reference_interval"] == "not printed in report" and o["ref_low"] is None

def test_rx_ambiguous_blocked_until_corrected_and_prn_separate(authed):
    pid, did = mkdoc(authed, ["Tab. Metformin 500 mg x 30d", "Tab. Sample Drug 10 mg SOS"])
    assert authed.post(f"/api/v1/documents/{did}/prescription/parse").json()["items"] == 2
    items = authed.get(f"/api/v1/documents/{did}/prescription").json()["items"]
    met = next(i for i in items if i["name"] == "Metformin"); prn = next(i for i in items if i["is_prn"])
    assert met["frequency_code"] is None and "frequency_missing" in met["ambiguities"]
    assert authed.post(f"/api/v1/prescription-items/{met['id']}/review", json={"action": "accept"}).status_code == 409
    fixed = authed.post(f"/api/v1/prescription-items/{met['id']}/review", json={"action": "correct", "frequency_code": "1-0-1"}).json()
    assert fixed["ambiguities"] == [] and fixed["verification_status"] == "corrected_by_user"
    assert prn["slots"] == [] and prn["is_prn"]

def test_duplicates_only_confirmed_and_candidates_never_autoselected(authed):
    from app.models import MedicineCatalog
    with SessionLocal() as db:
        db.add(MedicineCatalog(brand="Dolo 650", ingredients="Paracetamol", strength_raw="650 mg", norm_key="k1"))
        db.add(MedicineCatalog(brand="Crocin", ingredients="Paracetamol", strength_raw="500 mg", norm_key="k2")); db.commit()
    pid, did = mkdoc(authed, ["Tab. Dolo 650 mg OD x 5d", "Tab. Crocin 500 mg OD x 5d"])
    authed.post(f"/api/v1/documents/{did}/prescription/parse")
    items = authed.get(f"/api/v1/documents/{did}/prescription").json()["items"]
    assert all(i["catalog_id"] is None for i in items)
    assert authed.get(f"/api/v1/profiles/{pid}/prescriptions/duplicates").json()["overlaps"] == []
    for i in items:
        cands = authed.get(f"/api/v1/prescription-items/{i['id']}/candidates").json()["candidates"]
        assert cands and cands[0]["match_type"] in ("candidate", "exact_name")
        authed.post(f"/api/v1/prescription-items/{i['id']}/review", json={"action": "accept", "catalog_id": cands[0]["id"]})
    r = authed.get(f"/api/v1/profiles/{pid}/prescriptions/duplicates").json()
    assert r["overlaps"][0]["ingredient"] == "paracetamol" and "does not advise stopping" in r["message"]
