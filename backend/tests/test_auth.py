from datetime import UTC

from conftest import PW


def test_setup_once_and_login(client):
    assert client.get("/api/v1/auth/status").json()["setup_complete"] is False
    assert client.post("/api/v1/auth/setup", json={"username": "owner", "password": PW}).status_code == 201
    assert client.post("/api/v1/auth/setup", json={"username": "x" * 5, "password": PW}).status_code == 409

def test_unauthenticated_blocked(client):
    assert client.get("/api/v1/profiles").status_code == 401

def test_wrong_password_and_lockout(client):
    client.post("/api/v1/auth/setup", json={"username": "owner", "password": PW})
    codes = [client.post("/api/v1/auth/login", json={"username": "owner", "password": "wrong-pass-123"}).status_code for _ in range(6)]
    assert codes[:5] == [401] * 5 and codes[5] == 429

def test_csrf_required(authed):
    token = authed.headers.pop("x-csrf-token")
    assert authed.post("/api/v1/profiles", json={"display_name": "Amma"}).status_code == 403
    authed.headers["x-csrf-token"] = token
    assert authed.post("/api/v1/profiles", json={"display_name": "Amma"}).status_code == 201

def test_logout_revokes(authed):
    assert authed.post("/api/v1/auth/logout").status_code == 200
    assert authed.get("/api/v1/auth/me").status_code == 401

def test_session_expiry(authed):
    from datetime import datetime, timedelta

    from app.database.session import SessionLocal
    from app.models import AuthSession
    with SessionLocal() as db:
        for s in db.query(AuthSession):
            s.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert authed.get("/api/v1/auth/me").status_code == 401
