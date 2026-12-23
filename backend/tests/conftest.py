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
from sqlalchemy import event

from app.auth import deps
from app.core import hostguard
from app.database.session import Base, engine
from app.models import DatasetRegistry, MedicineCatalog

hostguard.extra_allowed.update({"testserver", "lan.local", "x"})


@event.listens_for(MedicineCatalog, "before_insert")
def _approve_fixture_rows(mapper, connection, target):
    """Tests insert catalogue rows directly; give them an approved registry entry unless source_dataset starts with 'orphan:'."""
    ds = target.source_dataset or "fixture-catalogue.csv"
    target.source_dataset = ds
    if ds.startswith("orphan:"):
        return
    t = DatasetRegistry.__table__
    if not connection.execute(t.select().where(t.c.dataset_id == ds)).first():
        connection.execute(t.insert().values(dataset_id=ds, kind="catalogue", zone="approved", licence_state="VERIFIED_APPROVED"))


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
    try:
        with TestClient(app) as c:
            yield c
    finally:
        engine.dispose()

PW = "correct-horse-1"

@pytest.fixture()
def authed(client):
    r = client.post("/api/v1/auth/setup", json={"username": "owner", "password": PW})
    assert r.status_code == 201
    client.headers["x-csrf-token"] = r.json()["csrf_token"]
    return client
