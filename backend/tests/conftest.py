import os
import tempfile

_t = tempfile.mkdtemp()
os.environ["MEDPLAIN_KEY_DIR"] = os.path.join(_t, "keys")
os.environ["MEDPLAIN_STORAGE_DIR"] = os.path.join(_t, "storage")
os.environ["MEDPLAIN_WORKER"] = "false"
os.environ["MEDPLAIN_DB_PATH"] = os.path.join(_t, "t.db")
import pytest
from fastapi.testclient import TestClient

from app.core import network
from app.main import app

network.test_hosts.add("testclient")
from app.auth import deps
from app.database.session import Base, engine


@pytest.fixture()
def client():
    Base.metadata.drop_all(engine); Base.metadata.create_all(engine)
    deps._attempts.clear()
    from app.database.session import SessionLocal
    from app.services.datasets.importer import ensure_fts
    with SessionLocal() as db:
        db.execute(__import__('sqlalchemy').text('DROP TABLE IF EXISTS medicine_fts'))
        db.execute(__import__('sqlalchemy').text('DROP TABLE IF EXISTS medicine_catalog_fts'))
        db.commit()
        ensure_fts(db)
    with TestClient(app) as c:
        yield c

PW = "correct-horse-1"

@pytest.fixture()
def authed(client):
    r = client.post("/api/v1/auth/setup", json={"username": "owner", "password": PW})
    assert r.status_code == 201
    client.headers["x-csrf-token"] = r.json()["csrf_token"]
    return client
