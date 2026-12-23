"""Proof that a passphrase backup restores into a COMPLETELY fresh key store, with the original keys destroyed,
and that nothing depends on Windows DPAPI (the backup carries the key, sealed by the passphrase only)."""
import shutil
import sqlite3
from contextlib import closing

import pytest

from app.core import crypto
from app.services import backup as B

PASS = "correct horse battery"


@pytest.fixture()
def keydir(tmp_path, monkeypatch):
    def use(name):
        d = tmp_path / name
        monkeypatch.setenv("MEDPLAIN_KEY_DIR", str(d))
        crypto._cache.clear()
        return d
    return use


def test_restore_into_fresh_keystore_after_original_keys_are_destroyed(tmp_path, keydir):
    keys_a = keydir("keys_a")
    db = tmp_path / "m.db"
    c = sqlite3.connect(db)
    c.execute("create table t(x)")
    c.execute("insert into t values ('synthetic')")
    c.commit()
    c.close()
    docs = tmp_path / "documents"
    docs.mkdir()
    (docs / "a.png").write_bytes(crypto.encrypt_bytes(b"synthetic image bytes", b"a.png"))
    original_key = crypto.get_master_key()
    blob = B.create_backup(db, docs, PASS)
    assert original_key not in blob and b"synthetic" not in blob

    shutil.rmtree(keys_a)
    crypto._cache.clear()              # the old machine and its key store are gone
    keys_b = keydir("keys_b")
    assert not keys_b.exists()
    new_db, new_docs = tmp_path / "r" / "m.db", tmp_path / "r" / "documents"
    new_db.parent.mkdir()
    res = B.restore_backup(blob, PASS, new_db, new_docs, keys_b)
    assert res["restored_documents"] == 1
    crypto._cache.clear()
    assert crypto.get_master_key() == original_key             # key came from the backup, not from DPAPI or the old folder
    assert crypto.decrypt_bytes((new_docs / "a.png").read_bytes(), b"a.png") == b"synthetic image bytes"
    with closing(sqlite3.connect(new_db)) as restored:
        assert restored.execute("select x from t").fetchone()[0] == "synthetic"


def test_wrong_passphrase_leaves_fresh_keystore_empty(tmp_path, keydir):
    keydir("keys_a")
    db = tmp_path / "m.db"
    with closing(sqlite3.connect(db)) as connection:
        connection.execute("create table t(x)")
        connection.commit()
    docs = tmp_path / "documents"
    docs.mkdir()
    blob = B.create_backup(db, docs, PASS)
    keys_b = keydir("keys_b")
    with pytest.raises(B.BackupError):
        B.restore_backup(blob, "not the passphrase!!", tmp_path / "x.db", tmp_path / "xd", keys_b)
    assert not (keys_b / "master.key").exists()


def test_profile_keys_travel_with_the_backup(tmp_path, keydir):
    from app.core import profile_crypto as PC
    keydir("keys_a")
    PC._stores.clear()
    sealed = PC.seal("profile-1", "synthetic ocr text")
    db = tmp_path / "m.db"
    with closing(sqlite3.connect(db)) as connection:
        connection.execute("create table t(x)")
        connection.commit()
    docs = tmp_path / "documents"
    docs.mkdir()
    blob = B.create_backup(db, docs, PASS)
    assert b"profile-1" not in blob
    shutil.rmtree(tmp_path / "keys_a")
    crypto._cache.clear()
    PC._stores.clear()
    keys_b = keydir("keys_b")
    B.restore_backup(blob, PASS, tmp_path / "r.db", tmp_path / "rd", keys_b)
    crypto._cache.clear()
    PC._stores.clear()
    assert PC.unseal("profile-1", sealed) == "synthetic ocr text"
