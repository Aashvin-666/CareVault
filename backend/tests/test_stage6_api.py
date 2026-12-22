from datetime import UTC

from fastapi.testclient import TestClient

from app.core import network
from app.database.session import SessionLocal
from app.main import app
from app.models import ExtractedField


def doc_with(c, lines, cat):
    pid = c.get("/api/v1/profiles").json()[0]["id"]
    d = c.post(f"/api/v1/profiles/{pid}/documents", json={"title": "t", "category": cat}).json()
    with SessionLocal() as db:
        for t in lines:
            db.add(ExtractedField(document_id=d["id"], page=1, raw_text=t, bbox="[0,0,1,1]", engine="t", confidence=.9))
        db.commit()
    return pid, d["id"]

def test_packaging_flow_and_nsq_exact_only(authed):
    _, did = doc_with(authed, ["Paracetamol Tablets IP 500 mg", "B.No. AB1234 Exp. Date: 02/2027", "Manufactured by: Test Pharma Ltd"], "Medicine Packaging")
    rid = authed.post(f"/api/v1/documents/{did}/packaging/parse").json()["id"]
    rec = authed.get(f"/api/v1/documents/{did}/packaging").json()
    assert rec["fields"]["batch"]["status"] == "extracted_unreviewed" and rec["fields"]["mrp"]["status"] == "unavailable"
    assert authed.post(f"/api/v1/packaging/{rid}/add-to-cabinet").status_code == 409
    authed.post("/api/v1/nsq/import", json={"rows": [{"product": "Paracetamol Tablets IP 500 mg", "manufacturer": "Test Pharma Ltd", "batch": "OTHER9"}, {"product": "x"}]})
    r = authed.post(f"/api/v1/packaging/{rid}/nsq-check").json()
    assert r["status"] == "batch_not_listed" and r["matches"] == [] and r["based_on_unreviewed_fields"] is True
    for k in ("product", "expiry"):
        authed.post(f"/api/v1/packaging/{rid}/fields/{k}/review", json={"action": "accept"})
    assert authed.post(f"/api/v1/packaging/{rid}/add-to-cabinet").status_code == 201

def test_bill_flow_and_summary(authed):
    pid, did = doc_with(authed, ["Bill No: B1 Date: 2026-01-10", "Para 2 12.50 25.00", "Amox 1 80.00 90.00", "Total 115.00"], "Pharmacy Bill")
    authed.post(f"/api/v1/documents/{did}/bill/parse")
    b = authed.get(f"/api/v1/documents/{did}/bill").json()
    assert any("line 2" in f for f in b["flags"]) and authed.get(f"/api/v1/profiles/{pid}/bills/summary").json()["bills_counted"] == 0
    fixed = authed.put(f"/api/v1/bill-items/{b['items'][1]['id']}", json={"amount": "80.00"}).json()
    assert fixed["flags"] and fixed["verification_status"] == "corrected_by_user"
    assert authed.get(f"/api/v1/profiles/{pid}/bills/summary").json()["bills_counted"] == 1

def test_market_honest_unavailable_and_labels(authed):
    assert authed.get("/api/v1/market/prices?product=dolo").json()["status"] == "unavailable"
    body = {"price_type": "NPPA_CEILING", "product": "Dolo", "dosage_form": "tablet", "strength": "650 mg", "pack_size": "15", "manufacturer": "M",
            "amount": "30", "effective_date": "2026-01-01", "source": "NPPA"}
    p = authed.post("/api/v1/market/prices", json=body).json()
    assert p["label"] == "Unverified" and p["jurisdiction"] == "IN"
    assert authed.post("/api/v1/market/prices", json={**body, "price_type": "X"}).status_code == 422
    assert authed.post(f"/api/v1/market/prices/{p['id']}/verify", json={"source_ref": "NPPA order S.O. 1"}).json()["label"].startswith("Official")

def test_pairing_not_ready_without_tls_and_blocked_when_disabled(authed):
    assert authed.get("/api/v1/pairing/status").json()["state"] == "not_ready"
    assert authed.post("/api/v1/pairing/enable").status_code == 409
    lan = TestClient(app, base_url="https://lan.local", client=("192.168.1.9", 5555))
    assert lan.get("/api/v1/health").status_code == 403

def test_full_pairing_flow_expiry_revocation_killswitch(authed, monkeypatch):
    monkeypatch.setattr(network, "tls_ready", lambda: True)
    assert authed.post("/api/v1/pairing/enable").json()["enabled"] is True
    code = authed.post("/api/v1/pairing/code").json()["code"]
    phone = TestClient(app, base_url="https://lan.local", client=("192.168.1.9", 5555))
    assert phone.post("/api/v1/pairing/redeem", json={"code": "00000000", "device_name": "p"}).status_code == 401
    http_phone = TestClient(app, base_url="http://lan.local", client=("192.168.1.9", 5555))
    assert http_phone.post("/api/v1/pairing/redeem", json={"code": code, "device_name": "p"}).status_code == 403
    pub = TestClient(app, base_url="https://x", client=("8.8.8.8", 5555))
    assert pub.get("/api/v1/health").status_code == 403
    r = phone.post("/api/v1/pairing/redeem", json={"code": code, "device_name": "Pixel"})
    assert r.status_code == 200
    assert phone.post("/api/v1/pairing/redeem", json={"code": code, "device_name": "again"}).status_code == 401
    assert phone.get("/api/v1/auth/me").status_code == 200
    dev = authed.get("/api/v1/pairing/status").json()["devices"][0]
    assert authed.delete(f"/api/v1/pairing/devices/{dev['id']}").status_code == 204
    assert phone.get("/api/v1/auth/me").status_code == 401
    code2 = authed.post("/api/v1/pairing/code").json()["code"]
    phone2 = TestClient(app, base_url="https://lan.local", client=("192.168.1.10", 5))
    phone2.post("/api/v1/pairing/redeem", json={"code": code2, "device_name": "Tab"})
    assert authed.post("/api/v1/pairing/disable").json()["enabled"] is False
    assert phone2.get("/api/v1/auth/me").status_code == 403

def test_pairing_code_expiry(authed, monkeypatch):
    from datetime import datetime, timedelta

    from app.models import PairingCode
    monkeypatch.setattr(network, "tls_ready", lambda: True)
    authed.post("/api/v1/pairing/enable")
    code = authed.post("/api/v1/pairing/code").json()["code"]
    with SessionLocal() as db:
        for c in db.query(PairingCode): c.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    phone = TestClient(app, base_url="https://lan.local", client=("192.168.1.9", 5))
    assert phone.post("/api/v1/pairing/redeem", json={"code": code, "device_name": "p"}).status_code == 401

def test_redeem_rate_limited(authed, monkeypatch):
    monkeypatch.setattr(network, "tls_ready", lambda: True)
    authed.post("/api/v1/pairing/enable")
    phone = TestClient(app, base_url="https://lan.local", client=("192.168.1.9", 5))
    codes = [phone.post("/api/v1/pairing/redeem", json={"code": f"1000000{i}", "device_name": "p"}).status_code for i in range(7)]
    assert codes[-1] == 429

def test_fhir_only_confirmed(authed):
    pid = authed.get("/api/v1/profiles").json()[0]["id"]
    r = authed.get(f"/api/v1/profiles/{pid}/fhir-export")
    assert r.status_code == 200 and r.json()["resourceType"] == "Bundle" and r.json()["entry"] == []
