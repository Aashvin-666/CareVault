import os
import time

import pytest
from cryptography.exceptions import InvalidTag

from app.core import recovery, stepup
from app.core.envelope import KeyErased, KeyMissing, KeyStore, blob_version, decrypt, encrypt
from app.services.sandbox import python_child, run_limited

KEK = bytes(range(32))


def test_profiles_get_independent_keys_and_cannot_read_each_other(tmp_path):
    ks = KeyStore(tmp_path / "keys.json", KEK)
    ks.create("p1")
    ks.create("p2")
    v1, k1 = ks.key("p1")
    _, k2 = ks.key("p2")
    assert k1 != k2
    blob = encrypt(k1, v1, b"synthetic lab", b"p1")
    assert decrypt(k1, blob, b"p1") == b"synthetic lab"
    with pytest.raises(InvalidTag):
        decrypt(k2, blob, b"p1")
    with pytest.raises(InvalidTag):
        decrypt(k1, blob, b"p2")            # wrong AAD


def test_key_store_survives_restart_and_rejects_wrong_kek(tmp_path):
    ks = KeyStore(tmp_path / "keys.json", KEK)
    ks.create("p1")
    _, k = ks.key("p1")
    assert KeyStore(tmp_path / "keys.json", KEK).key("p1")[1] == k
    with pytest.raises(InvalidTag):
        KeyStore(tmp_path / "keys.json", bytes(32)).key("p1")


def test_rotation_reencrypts_then_retires_old_key(tmp_path):
    ks = KeyStore(tmp_path / "k.json", KEK)
    ks.create("p1")
    v, k = ks.key("p1")
    old = encrypt(k, v, b"value", b"a")
    assert ks.rotate("p1") == 2
    new = ks.reencrypt("p1", old, b"a")
    assert blob_version(new) == 2 and decrypt(ks.key("p1")[1], new, b"a") == b"value"
    ks.retire_old("p1")
    with pytest.raises(KeyError):
        ks.key("p1", 1)
    assert ks.reencrypt("p1", new, b"a") == new


def test_master_key_rotation_keeps_data_readable(tmp_path):
    ks = KeyStore(tmp_path / "k.json", KEK)
    ks.create("p1")
    v, k = ks.key("p1")
    blob = encrypt(k, v, b"x")
    new_kek = os.urandom(32)
    ks.rewrap(new_kek)
    assert decrypt(KeyStore(tmp_path / "k.json", new_kek).key("p1")[1], blob) == b"x"
    with pytest.raises(InvalidTag):
        KeyStore(tmp_path / "k.json", KEK).key("p1")


def test_crypto_erase_makes_ciphertext_unrecoverable(tmp_path):
    ks = KeyStore(tmp_path / "k.json", KEK)
    ks.create("p1")
    ks.create("p2")
    v, k = ks.key("p1")
    blob = encrypt(k, v, b"secret")
    ks.erase("p1")
    with pytest.raises(KeyErased):
        ks.key("p1")
    raw = (tmp_path / "k.json").read_text()
    import base64
    assert base64.b64encode(k).decode() not in raw
    assert ks.key("p2")                                      # other profiles unaffected
    with pytest.raises(KeyMissing):
        ks.key("nobody")
    assert blob                                               # ciphertext remains but has no key


def test_stepup_expiry_and_single_use():
    st = {}
    with pytest.raises(stepup.StepUpRequired):
        stepup.require(st, "export", now=100)
    stepup.grant(st, "export", now=100)
    stepup.require(st, "export", now=200)
    stepup.require(st, "export", now=300)
    with pytest.raises(stepup.StepUpRequired):
        stepup.require(st, "export", now=401)
    stepup.grant(st, "crypto_erase", now=0)
    stepup.require(st, "crypto_erase", now=10)
    with pytest.raises(stepup.StepUpRequired):
        stepup.require(st, "crypto_erase", now=11)             # used up
    with pytest.raises(ValueError):
        stepup.grant(st, "anything_else")


def test_recovery_codes_single_use_and_normalised():
    codes, rec = recovery.generate()
    assert len(codes) == 10 and len(set(codes)) == 10 and all(len(c) == 14 for c in codes)
    assert "codes" not in str(rec) and codes[0] not in str(rec)
    assert recovery.consume(rec, codes[0].lower().replace("-", " ")) is True
    assert recovery.consume(rec, codes[0]) is False
    assert recovery.consume(rec, "AAAA-AAAA-AAAA") is False
    assert recovery.remaining(rec) == 9


@pytest.mark.skipif(os.name == "nt", reason="POSIX limits verified here; Windows Job Object path needs a Windows run")
class TestSandbox:
    def test_normal_work_returns_output(self):
        r = run_limited(python_child("import sys;sys.stdout.buffer.write(sys.stdin.buffer.read()[::-1])"), b"abc")
        assert r.ok and r.stdout == b"cba"

    def test_infinite_loop_is_killed_by_timeout(self):
        t = time.time()
        r = run_limited(python_child("while True: pass"), timeout=1, cpu_s=30)
        assert not r.ok and r.reason == "timeout" and time.time() - t < 6

    def test_memory_bomb_fails_under_cap(self):
        r = run_limited(python_child("x = bytearray(2*1024**3); print(len(x))"), mem_mb=300)
        assert not r.ok and r.reason == "child_failed"

    def test_output_flood_is_cut_off(self):
        r = run_limited(python_child("import sys\nwhile True: sys.stdout.buffer.write(b'x'*65536)"), max_out=100_000, timeout=10)
        assert not r.ok and r.reason == "output_too_large"

    def test_child_cannot_see_parent_secrets_or_write_files(self, tmp_path):
        os.environ["MEDPLAIN_SECRET_TEST"] = "hunter2"
        r = run_limited(python_child("import os;print(os.environ.get('MEDPLAIN_SECRET_TEST'))"))
        assert r.ok and r.stdout.strip() == b"None"
        w = run_limited(python_child(f"open({str(tmp_path / 'x.txt')!r},'w').write('a' * 10)"))
        assert not w.ok and not (tmp_path / "x.txt").exists() or (tmp_path / "x.txt").stat().st_size == 0

    def test_cpu_cap_stops_busy_child(self):
        r = run_limited(python_child("while True: pass"), timeout=20, cpu_s=1)
        assert not r.ok


@pytest.mark.skipif(os.name == "nt", reason="POSIX limits verified here; Windows Job Object path needs a Windows run")
def test_stderr_of_a_failing_child_is_never_lost():
    for _ in range(25):
        r = run_limited(python_child("import sys\nsys.stderr.write('MARKER')\nsys.exit(4)"))
        assert not r.ok and r.returncode == 4 and r.stderr == b"MARKER"
