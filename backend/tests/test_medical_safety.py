"""The 12 zero-tolerance medical safety tests. API ones need the full environment."""
import re
from datetime import date

from app.core.config import DISCLAIMER
from app.database.session import SessionLocal
from app.models import ExtractedField, MedicineCatalog

BANNED = re.compile(r"you should (take|stop|start|increase|decrease)|stop taking|increase the dose|decrease the dose|switch to|substitute with|you (have|are suffering)|diagnos(is|ed with)|you are healthy|is safe to (take|combine)", re.IGNORECASE)

def mk(c, lines, cat="Prescription"):
    pid = c.get("/api/v1/profiles").json()[0]["id"]
    d = c.post(f"/api/v1/profiles/{pid}/documents", json={"title": "t", "category": cat}).json()
    with SessionLocal() as db:
        for t in lines:
            db.add(ExtractedField(document_id=d["id"], page=1, raw_text=t, bbox="[0,0,1,1]", engine="t", confidence=.9))
        db.commit()
    return pid, d["id"]

def items(c, did):
    c.post(f"/api/v1/documents/{did}/prescription/parse")
    return c.get(f"/api/v1/documents/{did}/prescription").json()["items"]

def test_01_unreviewed_ocr_blocked_from_schedule(authed):
    _, did = mk(authed, ["Tab. A 5 mg 1-0-1 x 5d"])
    it = items(authed, did)[0]
    assert authed.post(f"/api/v1/prescription-items/{it['id']}/schedule", json={"start_date": "2026-01-01"}).status_code == 409

def test_02_ambiguous_dosage_blocked_from_auto_accept(authed):
    _, did = mk(authed, ["Tab. A 5 mg 3-0-1 x 5d"])
    it = items(authed, did)[0]
    assert it["ambiguities"] and authed.post(f"/api/v1/prescription-items/{it['id']}/review", json={"action": "accept"}).status_code == 409

def test_03_prn_never_in_fixed_schedule(authed):
    pid, did = mk(authed, ["Tab. R 10 mg SOS"])
    it = items(authed, did)[0]
    authed.post(f"/api/v1/prescription-items/{it['id']}/review", json={"action": "accept"})
    authed.post(f"/api/v1/prescription-items/{it['id']}/schedule", json={"start_date": date.today().isoformat()})
    t = authed.get(f"/api/v1/profiles/{pid}/timetable").json()
    assert t["rows"] == [] and len(t["prn"]) == 1

def test_04_missing_reference_range_never_invented(authed):
    _, did = mk(authed, ["Haemoglobin 11.2 g/dL"], "Lab Report")
    authed.post(f"/api/v1/documents/{did}/lab/parse")
    o = authed.get(f"/api/v1/documents/{did}/lab").json()["observations"][0]
    assert o["ref_low"] is None and o["ref_high"] is None and o["reference_interval"] == "not printed in report" and o["original_flag"] is None

def test_05_missing_interaction_data_never_safe():
    from app.services.medicines.evidence import review_pairs
    r = review_pairs(["a", "b"], {"a": None, "b": None})[0]
    assert r["status"] == "no_data_found" and "does not mean the combination is safe" in r["message"] and "safe" not in r["status"]

def test_06_fuzzy_match_never_auto_confirms(authed):
    with SessionLocal() as db:
        db.add(MedicineCatalog(brand="Dolo 650", ingredients="Paracetamol", strength_raw="650 mg", norm_key="s1")); db.commit()
    _, did = mk(authed, ["Tab. Dolo 650 mg OD x 5d"])
    it = items(authed, did)[0]
    assert it["catalog_id"] is None and it["verification_status"] == "extracted_unreviewed"
    assert "Possible matches only" in authed.get(f"/api/v1/prescription-items/{it['id']}/candidates").json()["note"]

def test_07_no_dose_or_treatment_advice_generated(authed):
    pid, did = mk(authed, ["Tab. A 5 mg 1-0-1 x 5d", "Tab. B 5 mg OD"])
    its = items(authed, did)
    authed.post(f"/api/v1/prescription-items/{its[0]['id']}/review", json={"action": "accept"})
    authed.post(f"/api/v1/prescription-items/{its[0]['id']}/schedule", json={"start_date": date.today().isoformat()})
    blobs = [authed.get(u).text for u in (f"/api/v1/documents/{did}/prescription", f"/api/v1/profiles/{pid}/timetable", f"/api/v1/profiles/{pid}/prescriptions/duplicates", "/api/v1/capabilities")]
    blobs += [authed.get(f"/api/v1/profiles/{pid}/exports/{k}?fmt=json").text for k in ("visit_brief", "timetable", "lab", "emergency_card")]
    assert not any(BANNED.search(b) for b in blobs)

def test_08_source_and_jurisdiction_always_visible(authed):
    from sqlalchemy import text

    from app.services.datasets.importer import ensure_fts, search_medicines
    with SessionLocal() as db:
        ensure_fts(db)
        row = MedicineCatalog(brand="Zetol", ingredients="X", norm_key="s2", source_dataset="ds1", jurisdiction="IN"); db.add(row); db.flush()
        db.execute(text("INSERT INTO medicine_catalog_fts(rowid, brand, generic, ingredients, manufacturer) VALUES (:i,'Zetol','','X','')"), {"i": row.id}); db.commit()
        it = search_medicines(db, "Zetol")["items"][0]
    assert it["source"] and it["jurisdiction"] and it["verification_date"]

def test_09_batch_alert_never_brand_wide():
    from app.services.packaging.nsq import match_notices
    n = [{"product": "P", "manufacturer": "M", "batch": "B1"}]
    assert match_notices("P", "M", "B2", n)["matches"] == [] and match_notices("P", "M", "B1", n)["status"] == "listed"

def test_10_unverified_prices_never_official(authed):
    body = {"price_type": "NPPA_CEILING", "product": "D", "dosage_form": "tablet", "strength": "1 mg", "pack_size": "10", "manufacturer": "M", "amount": "5", "effective_date": "2026-01-01", "source": "NPPA"}
    p = authed.post("/api/v1/market/prices", json=body).json()
    assert p["label"] == "Unverified"

def test_11_synthetic_docs_stamped(tmp_path):
    import importlib.util
    import pathlib

    from PIL import Image
    spec = importlib.util.spec_from_file_location("g", pathlib.Path(__file__).resolve().parents[2] / "scripts" / "generate_test_docs.py")
    g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
    assert g.STAMP == "SYNTHETIC TEST DOCUMENT - NOT VALID FOR MEDICAL USE"
    for p in g.generate(tmp_path):
        im = Image.open(p).convert("RGB")
        top = sum(1 for x in range(0, 1240, 3) for y in range(30, 70, 3) if im.getpixel((x, y))[0] > 150 and im.getpixel((x, y))[1] < 80)
        bottom = sum(1 for x in range(0, 1240, 3) for y in range(1685, 1730, 3) if im.getpixel((x, y))[0] > 150 and im.getpixel((x, y))[1] < 80)
        assert top > 20 and bottom > 20

def test_12_exports_contain_verbatim_disclaimer(authed):
    pid = authed.get("/api/v1/profiles").json()[0]["id"]
    for k in ("lab", "timetable", "visit_brief", "history", "emergency_card"):
        for f in ("json", "csv"):
            assert DISCLAIMER in authed.get(f"/api/v1/profiles/{pid}/exports/{k}?fmt={f}").content.decode("utf-8-sig")
