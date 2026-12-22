import os
import sqlite3
from contextlib import closing

import pytest

from app.core import crypto
from app.services import backup as B


@pytest.fixture(autouse=True)
def keydir(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDPLAIN_KEY_DIR", str(tmp_path / "keys"))
    crypto._cache.clear()

def test_aes_gcm_roundtrip_and_random_nonce():
    a, b = crypto.encrypt_bytes(b"patient data", b"x"), crypto.encrypt_bytes(b"patient data", b"x")
    assert a != b and a[:4] == crypto.MAGIC and b"patient" not in a
    assert crypto.decrypt_bytes(a, b"x") == b"patient data"

def test_tamper_wrong_aad_and_wrong_key_fail():
    blob = bytearray(crypto.encrypt_bytes(b"secret", b"name1"))
    with pytest.raises(crypto.CryptoError): crypto.decrypt_bytes(bytes(blob), b"name2")
    blob[-1] ^= 1
    with pytest.raises(crypto.CryptoError): crypto.decrypt_bytes(bytes(blob), b"name1")
    with pytest.raises(crypto.CryptoError): crypto.decrypt_bytes(crypto.encrypt_bytes(b"s", b"a"), b"a", key=os.urandom(32))

def test_key_created_once_and_protection_reported():
    k1 = crypto.get_master_key(); crypto._cache.clear()
    assert crypto.get_master_key() == k1 and len(k1) == 32
    assert crypto.key_protection() in ("dpapi", "none_file_permissions_only")

def mkstate(tmp_path):
    db = tmp_path / "m.db"; c = sqlite3.connect(db); c.execute("create table t(x)"); c.execute("insert into t values ('hello')"); c.commit(); c.close()
    docs = tmp_path / "documents"; docs.mkdir()
    (docs / "a.png").write_bytes(crypto.encrypt_bytes(b"img", b"a.png"))
    return db, docs

def test_backup_restore_roundtrip(tmp_path):
    db, docs = mkstate(tmp_path)
    key = crypto.get_master_key()
    blob = B.create_backup(db, docs, "correct horse battery")
    assert b"hello" not in blob and key not in blob
    new_db, new_docs = tmp_path / "r" / "m.db", tmp_path / "r" / "documents"; new_db.parent.mkdir()
    res = B.restore_backup(blob, "correct horse battery", new_db, new_docs, tmp_path / "newkeys")
    with closing(sqlite3.connect(new_db)) as restored:
        assert res["restored_documents"] == 1
        assert restored.execute("select x from t").fetchone()[0] == "hello"
        assert restored.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    assert crypto.decrypt_bytes((new_docs / "a.png").read_bytes(), b"a.png", key=key) == b"img"

def test_backup_wrong_passphrase_tamper_and_garbage(tmp_path):
    db, docs = mkstate(tmp_path)
    blob = B.create_backup(db, docs, "correct horse battery")
    with pytest.raises(B.BackupError): B.open_backup(blob, "wrong passphrase!!")
    t = bytearray(blob); t[100] ^= 1
    with pytest.raises(B.BackupError): B.open_backup(bytes(t), "correct horse battery")
    with pytest.raises(B.BackupError): B.open_backup(b"junk" * 20, "x")
    with pytest.raises(B.BackupError): B.create_backup(db, docs, "short")

def test_restore_moves_existing_data_aside(tmp_path):
    db, docs = mkstate(tmp_path)
    blob = B.create_backup(db, docs, "correct horse battery")
    c = sqlite3.connect(db); c.execute("update t set x='changed'"); c.commit(); c.close()
    res = B.restore_backup(blob, "correct horse battery", db, docs, tmp_path / "k2")
    with closing(sqlite3.connect(db)) as restored:
        assert restored.execute("select x from t").fetchone()[0] == "hello"
    assert os.path.exists(os.path.join(res["previous_data_moved_to"], "m.db"))
