def test_profile_crud(authed):
    p = authed.post("/api/v1/profiles", json={"display_name": "Achan", "relationship_label": "father"}).json()
    assert p["display_name"] == "Achan"
    assert authed.put(f"/api/v1/profiles/{p['id']}", json={"display_name": "Achan K"}).json()["display_name"] == "Achan K"
    assert authed.delete(f"/api/v1/profiles/{p['id']}").status_code == 204

def test_document_metadata_and_filters(authed):
    pid = authed.get("/api/v1/profiles").json()[0]["id"]
    r = authed.post(f"/api/v1/profiles/{pid}/documents", json={"title": "CBC Jan", "category": "Lab Report", "tags": ["cbc"]})
    assert r.status_code == 201 and r.json()["status"] == "metadata_only"
    assert authed.post(f"/api/v1/profiles/{pid}/documents", json={"title": "x", "category": "Bogus"}).status_code == 422
    assert len(authed.get(f"/api/v1/profiles/{pid}/documents?category=Lab Report").json()) == 1
    assert authed.get(f"/api/v1/profiles/{pid}/documents?q=zzz").json() == []

def test_profile_isolation(authed, client):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.database.session import SessionLocal
    from app.models import User, Profile
    from app.core.security import hash_password
    with SessionLocal() as db:
        u2 = User(username="other", password_hash=hash_password("another-pass-12")); db.add(u2); db.commit()
        p2 = Profile(user_id=u2.id, display_name="Other"); db.add(p2); db.commit(); pid2 = p2.id
    assert authed.get(f"/api/v1/profiles/{pid2}/documents").status_code == 404
    assert authed.put(f"/api/v1/profiles/{pid2}", json={"display_name": "hack"}).status_code == 404

def test_security_status_and_audit_chain(authed):
    assert authed.get("/api/v1/security/status").json()["integrity_check"] == "ok"
    from app.database.session import SessionLocal
    from app.models import AuditLog
    with SessionLocal() as db:
        rows = db.query(AuditLog).order_by(AuditLog.id).all()
        assert rows and rows[0].prev_hash == ""
        assert all(b.prev_hash == a.entry_hash for a, b in zip(rows, rows[1:]))
