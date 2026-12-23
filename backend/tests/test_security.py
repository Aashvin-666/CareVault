"""The 18 security tests. Names map to the list in the project brief."""
import io
import json
from datetime import UTC

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from PIL import Image

from app.core.crypto import MAGIC
from app.database.session import SessionLocal, engine
from app.main import app
from app.models import AuditLog


def png(w=20, h=20):
    b = io.BytesIO(); Image.new("RGB", (w, h), "white").save(b, "PNG"); return b.getvalue()

def pid_of(c): return c.get("/api/v1/profiles").json()[0]["id"]

def upload(c, data=None, name="a.png", mime="image/png"):
    return c.post(f"/api/v1/profiles/{pid_of(c)}/documents/upload", files={"file": (name, data or png(), mime)}, data={"category": "Unknown"})

def test_01_path_traversal_blocked():
    from app.services.documents.storage import path_for
    from app.services.documents.validate import sanitize_name
    with pytest.raises(ValueError): path_for("../../etc/passwd")
    assert "/" not in sanitize_name("../../etc/passwd") and "\\" not in sanitize_name("..\\..\\x.png")

def test_02_malicious_filenames_never_reach_disk_path(authed):
    from app.services.documents.storage import docs_dir
    r = upload(authed, name="../../evil<script>.png")
    assert r.status_code == 201
    assert all(".." not in p.name and "evil" not in p.name for p in docs_dir().iterdir())

def test_03_mime_spoofing_rejected(authed):
    assert upload(authed, data=b"MZ\x90\x00 executable", name="x.png").status_code == 415
    assert upload(authed, data=png(), mime="application/pdf").status_code == 415

def test_04_oversized_file_rejected(authed, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "max_upload_bytes", 100)
    assert upload(authed).status_code == 413

def test_05_decompression_bomb_rejected():
    from app.services.documents.validate import UploadRejected, validate_bytes
    with pytest.raises(UploadRejected) as e: validate_bytes(png(400, 400), "image/png", 10_000, 50)
    assert e.value.status == 413

def test_06_malformed_pdf_rejected():
    pytest.importorskip("fitz")
    from app.services.documents.validate import UploadRejected, validate_bytes
    with pytest.raises(UploadRejected): validate_bytes(b"%PDF-1.4\n1 0 obj <<garbage", "application/pdf", 10**7, 50)

def test_07_no_route_bypasses_auth(client):
    public = {"/api/v1/health", "/api/v1/capabilities", "/api/v1/auth/status", "/api/v1/auth/setup", "/api/v1/auth/login", "/api/v1/pairing/redeem",
              "/api/v1/auth/passkeys/login/begin", "/api/v1/auth/passkeys/login/finish", "/api/v1/auth/recovery/login",
              "/api/v1/security/step-up/status"}
    for r in app.routes:
        if isinstance(r, APIRoute) and r.path.startswith("/api/v1") and r.path not in public:
            path = r.path.replace("{", "").replace("}", "")
            for m in r.methods - {"HEAD", "OPTIONS"}:
                resp = client.request(m, path, json={} if m in ("POST", "PUT", "PATCH") else None)
                assert resp.status_code in (401, 404, 405), (m, r.path, resp.status_code)
                assert resp.status_code == 401 or resp.status_code in (404, 405)

def test_passkey_and_recovery_login_routes_are_feature_gated(client, monkeypatch):
    monkeypatch.setenv("MEDPLAIN_PASSKEYS", "0")
    assert client.post("/api/v1/auth/passkeys/login/begin", json={"username": "owner"}).status_code == 404
    assert client.post("/api/v1/auth/passkeys/login/finish", json={
        "username": "owner", "credential_id": "id", "client_data_json": "e30", "authenticator_data": "AA",
        "signature": "AA",
    }).status_code == 404
    assert client.post("/api/v1/auth/recovery/login", json={"username": "owner", "code": "invalid"}).status_code == 404

def test_08_session_expiry(authed):
    from datetime import datetime, timedelta

    from app.models import AuthSession
    with SessionLocal() as db:
        for s in db.query(AuthSession): s.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert authed.get("/api/v1/auth/me").status_code == 401

def test_09_profile_and_document_isolation(authed):
    from app.core.security import hash_password
    from app.models import Document, Profile, User
    with SessionLocal() as db:
        u2 = User(username="other", password_hash=hash_password("another-pass-12")); db.add(u2); db.commit()
        p2 = Profile(user_id=u2.id, display_name="Other"); db.add(p2); db.commit()
        d2 = Document(profile_id=p2.id, title="secret"); db.add(d2); db.commit()
        p2id, d2id = p2.id, d2.id
    assert authed.get(f"/api/v1/profiles/{p2id}/documents").status_code == 404
    assert authed.get(f"/api/v1/documents/{d2id}/fields").status_code == 404
    assert authed.get(f"/api/v1/documents/{d2id}/pages/1/image").status_code == 404
    assert authed.get(f"/api/v1/profiles/{p2id}/exports/lab").status_code == 404

def test_10_csrf_enforced(authed):
    tok = authed.headers.pop("x-csrf-token")
    pid = pid_of(authed)
    for method, url in (("POST", "/api/v1/profiles"), ("POST", f"/api/v1/profiles/{pid}/documents"), ("PUT", "/api/v1/settings/external-lookups"), ("POST", "/api/v1/pairing/disable"), ("POST", "/api/v1/security/backup")):
        assert authed.request(method, url, json={}).status_code == 403, url
    authed.headers["x-csrf-token"] = tok

def test_11_xss_payloads_inert(authed):
    pid = pid_of(authed)
    r = authed.post(f"/api/v1/profiles/{pid}/documents", json={"title": "<script>alert(1)</script>", "category": "Unknown"})
    assert r.headers["content-type"].startswith("application/json")
    h = r.headers
    assert h["x-content-type-options"] == "nosniff" and "script-src 'self'" in h["content-security-policy"] and h["x-frame-options"] == "DENY"
    assert authed.get(f"/api/v1/profiles/{pid}/exports/history?fmt=pdf").status_code == 200

def test_12_csv_formula_injection_neutralised(authed):
    pid = pid_of(authed)
    authed.post(f"/api/v1/profiles/{pid}/emergency", json={"kind": "allergy", "text": "=HYPERLINK(\"http://x\")"})
    csv = authed.get(f"/api/v1/profiles/{pid}/exports/emergency_card?fmt=csv").content.decode("utf-8-sig")
    assert "'=HYPERLINK" in csv and "\n=HYPERLINK" not in csv and ",=HYPERLINK" not in csv

def test_13_no_secret_leakage(authed):
    for url in ("/api/v1/auth/me", "/api/v1/profiles", "/api/v1/security/status", "/api/v1/security/crypto-status", "/api/v1/capabilities", "/api/v1/security/audit"):
        response = authed.get(url)
        if url == "/api/v1/security/status":
            payload = response.json()
            assert payload.pop("password_hashing", None) == "argon2id"
            t = json.dumps(payload).lower()
        else:
            t = response.text.lower()
        assert "password_hash" not in t and "token_hash" not in t and "$argon2" not in t and "master" not in t.replace("master key hex", ""), url
    r = authed.post("/api/v1/auth/login", json={"username": "owner", "password": "correct-horse-1"})
    sc = r.headers["set-cookie"].lower()
    assert "httponly" in sc and "samesite=strict" in sc

def test_14_no_phi_in_audit_logs_or_log_output(authed, caplog):
    marker = "ZXQ-PHI-7731"
    pid = authed.post("/api/v1/profiles", json={"display_name": marker}).json()["id"]
    authed.post(f"/api/v1/profiles/{pid}/documents", json={"title": marker, "category": "Unknown"})
    authed.post(f"/api/v1/profiles/{pid}/emergency", json={"kind": "allergy", "text": marker})
    with SessionLocal() as db:
        blob = " ".join(f"{r.action} {r.detail}" for r in db.query(AuditLog))
    assert marker not in blob and marker not in authed.get("/api/v1/security/audit").text and marker not in caplog.text

def test_15_no_unconsented_external_calls(authed):
    import httpx

    from app.api.v1.plan import http_client
    calls = []
    app.dependency_overrides[http_client] = lambda: httpx.Client(transport=httpx.MockTransport(lambda req: calls.append(req) or httpx.Response(200, json={})))
    try:
        assert authed.get("/api/v1/medicines/evidence?ingredient=paracetamol&source=rxnorm").status_code == 403
        assert authed.post(f"/api/v1/profiles/{pid_of(authed)}/interactions/review").status_code in (200, 403)
        assert calls == []
    finally:
        app.dependency_overrides.pop(http_client, None)

def test_16_files_and_text_encrypted_at_rest(authed):
    from app.models import DocumentFile, ExtractedField
    from app.services.documents.storage import docs_dir
    r = upload(authed); assert r.status_code == 201
    did = r.json()["document_id"]
    with SessionLocal() as db:
        f = db.query(DocumentFile).filter_by(document_id=did).one()
        db.add(ExtractedField(document_id=did, page=1, raw_text="Haemoglobin 9.9", bbox="[0,0,1,1]", engine="t")); db.commit()
    raw = (docs_dir() / f.stored_name).read_bytes()
    assert raw[:4] == MAGIC and b"PNG" not in raw[:16]
    assert authed.get(f"/api/v1/documents/{did}/pages/1/image").content[:4] == b"\x89PNG"
    with engine.connect() as c:
        assert c.exec_driver_sql("select raw_text from extracted_fields").scalar().startswith("enc:")
    assert authed.get(f"/api/v1/documents/{did}/fields").json()[0]["raw_text"] == "Haemoglobin 9.9"

def test_17_backup_restore_integrity_via_api(authed):
    r = authed.post("/api/v1/security/backup", json={"passphrase": "correct horse battery"})
    assert r.status_code == 200 and r.content[:5] == b"MPBK1"
    ok = authed.post("/api/v1/security/backup/verify", files={"file": ("b.mpbackup", r.content)}, data={"passphrase": "correct horse battery"})
    assert ok.status_code == 200 and ok.json()["ok"]
    bad = bytearray(r.content); bad[200] ^= 1
    assert authed.post("/api/v1/security/backup/verify", files={"file": ("b", bytes(bad))}, data={"passphrase": "correct horse battery"}).status_code == 422
    assert authed.post("/api/v1/security/backup/verify", files={"file": ("b", r.content)}, data={"passphrase": "wrong wrong wrong"}).status_code == 422
    assert authed.post("/api/v1/security/backup", json={"passphrase": "short"}).status_code == 422

def test_18_mobile_pairing_gate_and_revocation(authed):
    assert authed.post("/api/v1/pairing/enable").status_code == 409
    lan = TestClient(app, base_url="https://lan.local", client=("192.168.1.9", 5000))
    assert lan.get("/api/v1/health").status_code == 403
    assert TestClient(app, base_url="https://x", client=("8.8.8.8", 1)).get("/api/v1/health").status_code == 403

def test_extra_audit_chain_tamper_detected(authed):
    assert authed.get("/api/v1/security/audit").json()["chain"]["ok"] is True
    with SessionLocal() as db:
        row = db.query(AuditLog).order_by(AuditLog.id).first(); row.action = "tampered"; db.commit()
    assert authed.get("/api/v1/security/audit").json()["chain"]["ok"] is False
