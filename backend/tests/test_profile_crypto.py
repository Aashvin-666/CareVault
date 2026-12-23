import base64
import json

import pytest
from cryptography.exceptions import InvalidTag

from app import rekey as R
from app.core import crypto, envelope
from app.core import profile_crypto as PC


@pytest.fixture()
def keys(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDPLAIN_KEY_DIR", str(tmp_path / "keys"))
    crypto._cache.clear()
    PC._stores.clear()
    return tmp_path / "keys"


def test_seal_unseal_roundtrip_and_per_profile_keys(keys):
    a, b = PC.seal("pA", "synthetic text"), PC.seal("pB", "synthetic text")
    assert a.startswith("encp:") and a != b and "synthetic" not in a
    assert PC.unseal("pA", a) == "synthetic text"
    with pytest.raises(InvalidTag):
        PC.unseal("pB", a)                      # profile B's key cannot open profile A's data
    assert PC.dek("pA")[1] != PC.dek("pB")[1]


def test_nonces_differ_and_tamper_is_detected(keys):
    x, y = PC.seal("p", "same"), PC.seal("p", "same")
    assert x != y
    raw = bytearray(base64.b64decode(x[5:]))
    raw[-1] ^= 1
    with pytest.raises(InvalidTag):
        PC.unseal("p", "encp:" + base64.b64encode(bytes(raw)).decode())


def test_erase_makes_text_unreadable_but_other_profile_works(keys):
    a, b = PC.seal("pA", "one"), PC.seal("pB", "two")
    PC.erase("pA")
    with pytest.raises(envelope.KeyErased):
        PC.unseal("pA", a)
    assert PC.unseal("pB", b) == "two"
    assert "pA" in json.loads((keys / "profile_keys.json").read_text())["profiles"]


def test_key_created_by_another_process_is_picked_up_not_overwritten(keys):
    PC.seal("pA", "warm the cache")
    other = envelope.KeyStore(keys / "profile_keys.json", crypto.get_master_key())      # a second process
    other.create("pZ")
    zkey = other.key("pZ")[1]
    assert PC.dek("pZ", create=True)[1] == zkey


def test_rotation_keeps_old_blobs_readable_until_retired(keys):
    old = PC.seal("p", "x")
    ks = PC._store()
    ks.rotate("p")
    assert PC.unseal("p", old) == "x"
    new = PC.seal("p", "y")
    assert envelope.blob_version(base64.b64decode(new[5:])) == 2


def test_rekey_helpers_convert_both_ways_and_handle_legacy_and_null(keys):
    master = "enc:" + base64.b64encode(crypto.encrypt_bytes(b"hello", b"field")).decode()
    for raw in (master, "legacy plaintext", None):
        sealed = R.to_profile(raw, "p")
        assert (sealed is None) == (raw is None)
        if raw:
            assert sealed.startswith("encp:") and R.plain_of(sealed, "p") == R.plain_of(raw, "p")
            assert R.to_profile(sealed, "p") == sealed            # idempotent
            back = R.to_master(sealed, "p")
            assert back.startswith("enc:") and R.plain_of(back, "p") == R.plain_of(raw, "p")
    assert R.plain_of("enc:not-base64!!", "p") == "enc:not-base64!!"        # plaintext that looks like a marker


def test_rekey_refuses_without_backup_flag(capsys):
    assert R.main(["seal"]) == 2 and "--i-have-a-backup" in capsys.readouterr().out


def test_erase_if_present_is_safe_without_a_keystore_or_key(keys):
    assert PC.erase_if_present("never-had-a-key") is False
    assert not (keys / "profile_keys.json").exists()          # it must not create a key store
    PC.seal("pA", "x")
    assert PC.erase_if_present("nobody") is False and PC.erase_if_present("pA") is True and PC.erase_if_present("pA") is False
