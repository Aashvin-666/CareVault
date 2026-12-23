"""UNVERIFIED API test; needs apply_wiring.py applied."""
import pytest


@pytest.fixture()
def stepup_on(monkeypatch):
    monkeypatch.setenv("MEDPLAIN_STEPUP", "1")


def _pid(authed):
    return authed.get("/api/v1/profiles").json()[0]["id"]


def test_flag_off_leaves_exports_ungated(authed):
    assert authed.get(f"/api/v1/profiles/{_pid(authed)}/exports/timetable?fmt=json").status_code == 200


def test_export_requires_fresh_password(authed, stepup_on):
    url = f"/api/v1/profiles/{_pid(authed)}/exports/timetable?fmt=json"
    r = authed.get(url)
    assert r.status_code == 401 and r.json()["detail"]["code"] == "step_up_required"
    assert authed.post("/api/v1/security/step-up", json={"password": "wrong-password-1", "scope": "export"}).status_code == 401
    assert authed.get(url).status_code == 401
    ok = authed.post("/api/v1/security/step-up", json={"password": "correct-horse-1", "scope": "export"})
    assert ok.status_code == 200 and ok.json()["valid_seconds"] == 300
    assert authed.get(url).status_code == 200


def test_unknown_scope_rejected(authed, stepup_on):
    assert authed.post("/api/v1/security/step-up", json={"password": "x", "scope": "everything"}).status_code == 422


def test_backup_and_fhir_exports_need_step_up_too(authed, stepup_on):
    pid = _pid(authed)
    assert authed.post("/api/v1/security/backup", json={"passphrase": "correct horse battery"}).status_code == 401
    assert authed.get(f"/api/v1/profiles/{pid}/fhir-export").status_code == 401
    assert authed.post("/api/v1/security/step-up", json={"password": "correct-horse-1", "scope": "export"}).status_code == 200
    assert authed.post("/api/v1/security/backup", json={"passphrase": "correct horse battery"}).status_code == 200
    assert authed.get(f"/api/v1/profiles/{pid}/fhir-export").status_code == 200
    # backup/verify only reads a file the user already holds: not gated
    assert authed.post("/api/v1/security/encrypt-existing").status_code == 401


def test_backup_unaffected_when_flag_off(authed):
    assert authed.post("/api/v1/security/backup", json={"passphrase": "correct horse battery"}).status_code == 200
