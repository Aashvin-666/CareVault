import sqlite3

import pytest

from app import rekey as R
from app.core import crypto, envelope
from app.core import profile_crypto as PC
from app.core.sealed_columns import SPECS


@pytest.fixture()
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDPLAIN_KEY_DIR", str(tmp_path / "keys"))
    crypto._cache.clear()
    PC._stores.clear()
    con = sqlite3.connect(":memory:")
    con.executescript("""
      create table profiles(id text primary key, display_name text);
      create table documents(id text primary key, profile_id text);
      create table extracted_fields(id text primary key, document_id text, raw_text text, user_correction text);
    """)
    for p, d in (("pA", "dA"), ("pB", "dB")):
        con.execute("insert into profiles values (?, ?)", (p, str(PC.seal(p, f"name of {p}"))))
        con.execute("insert into documents values (?, ?)", (d, p))
        con.execute("insert into extracted_fields values (?, ?, ?, ?)", (f"f{p}", d, str(PC.seal(p, f"ocr {p}")), None))
    con.commit()
    try:
        yield R.SqliteDb(con), con
    finally:
        con.close()


def version_of(v):
    import base64
    return envelope.blob_version(base64.b64decode(v[5:]))


def only_existing_tables(monkeypatch):
    keep = [s for s in SPECS if s["table"] in ("profiles", "extracted_fields")]
    monkeypatch.setattr("app.core.sealed_columns.SPECS", keep)


def test_rotation_reencrypts_only_that_profile_and_data_stays_readable(world, monkeypatch):
    db, con = world
    only_existing_tables(monkeypatch)
    before_b = con.execute("select raw_text from extracted_fields where id='fpB'").fetchone()[0]
    assert R.rotate_profile(db, "pA") == 2
    con.commit()
    a = con.execute("select raw_text from extracted_fields where id='fpA'").fetchone()[0]
    assert version_of(a) == 2 and PC.unseal("pA", a) == "ocr pA"
    assert con.execute("select raw_text from extracted_fields where id='fpB'").fetchone()[0] == before_b
    assert PC.unseal("pA", con.execute("select display_name from profiles where id='pA'").fetchone()[0]) == "name of pA"


def test_old_version_is_retired_only_after_finish(world, monkeypatch):
    db, con = world
    only_existing_tables(monkeypatch)
    old = con.execute("select raw_text from extracted_fields where id='fpA'").fetchone()[0]
    R.rotate_profile(db, "pA")
    con.commit()
    assert PC.unseal("pA", old) == "ocr pA"                  # old blobs still readable until retirement
    R.finish_rotation("pA")
    with pytest.raises(KeyError):
        PC.unseal("pA", old)                                  # old key is gone
    assert PC.unseal("pA", con.execute("select raw_text from extracted_fields where id='fpA'").fetchone()[0]) == "ocr pA"


def test_rotation_failure_leaves_old_data_readable(world, monkeypatch):
    db, con = world
    only_existing_tables(monkeypatch)
    con.execute("update extracted_fields set raw_text = 'encp:AAAA' where id = 'fpA'")
    with pytest.raises(ValueError, match="not an envelope blob"):
        R.rotate_profile(db, "pA")
    con.rollback()
    assert PC.unseal("pA", con.execute("select display_name from profiles where id='pA'").fetchone()[0]) == "name of pA"


def test_every_spec_has_an_ids_query_that_names_the_profile_parameter():
    for s in SPECS:
        assert ":p" in s["ids"] and s["ids"].upper().startswith("SELECT")
