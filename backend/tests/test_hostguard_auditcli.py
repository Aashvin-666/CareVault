import sqlite3

from app.audit_cli import _entry_hash, main, verify_db
from app.core.hostguard import host_allowed, request_allowed, same_origin, split_host


def make_db(path, n=4):
    c = sqlite3.connect(path)
    c.execute("create table audit_logs(id integer primary key autoincrement, ts text, user_id text, action text, detail text, prev_hash text, entry_hash text)")
    prev = ""
    for i in range(n):
        h = _entry_hash(prev, "u1" if i else None, f"act{i}", "")
        c.execute("insert into audit_logs(ts,user_id,action,detail,prev_hash,entry_hash) values('t',?,?,?,?,?)", ("u1" if i else None, f"act{i}", "", prev, h))
        prev = h
    c.commit()
    c.close()
    return prev


def test_untouched_chain_verifies(tmp_path):
    db = str(tmp_path / "a.db")
    head = make_db(db)
    assert verify_db(db) == {"ok": True, "entries": 4, "head": head}


def test_edit_and_middle_deletion_detected(tmp_path):
    db = str(tmp_path / "a.db")
    make_db(db)
    c = sqlite3.connect(db)
    c.execute("update audit_logs set action='tampered' where id=2")
    c.commit()
    c.close()
    r = verify_db(db)
    assert not r["ok"] and r["first_bad_id"] == 2
    db2 = str(tmp_path / "b.db")
    make_db(db2)
    c = sqlite3.connect(db2)
    c.execute("delete from audit_logs where id=2")
    c.commit()
    c.close()
    assert not verify_db(db2)["ok"]


def test_tail_truncation_needs_an_external_anchor(tmp_path):
    db = str(tmp_path / "a.db")
    make_db(db)
    anchor = tmp_path / "head.txt"
    assert main(["anchor", db, str(anchor)]) == 0
    c = sqlite3.connect(db)
    c.execute("delete from audit_logs where id=4")
    c.commit()
    c.close()
    assert verify_db(db)["ok"] is True                       # limitation: invisible without the anchor
    r = verify_db(db, str(anchor))
    assert not r["ok"] and "removed" in r["reason"]


def test_whole_chain_rewrite_is_not_detectable_and_cli_says_so():
    from app import audit_cli
    assert "cannot stop someone" in audit_cli.__doc__ and "rewriting the whole chain" in audit_cli.__doc__


def test_cli_exit_codes(tmp_path, capsys):
    assert main(["verify", str(tmp_path / "missing.db")]) == 2
    db = str(tmp_path / "a.db")
    make_db(db)
    assert main(["verify", db]) == 0
    c = sqlite3.connect(db)
    c.execute("update audit_logs set detail='x' where id=3")
    c.commit()
    c.close()
    assert main(["verify", db]) == 1


def test_split_host_and_local_names():
    assert split_host("127.0.0.1:8000") == "127.0.0.1" and split_host("[::1]:8000") == "::1" and split_host("LocalHost") == "localhost"
    assert host_allowed("localhost:5173", False) and host_allowed("127.0.0.1:8000", False) and host_allowed("[::1]:8000", False)


def test_dns_rebinding_hostnames_rejected_even_from_loopback():
    for h in ("evil.example.com", "evil.example.com:8000", "127.0.0.1.evil.com", "", None, "attacker.test"):
        assert not host_allowed(h, False) and not host_allowed(h, True)


def test_private_ip_hosts_only_when_lan_mode_on():
    assert not host_allowed("192.168.1.20:8443", False)
    assert host_allowed("192.168.1.20:8443", True) and host_allowed("10.0.0.5", True)
    assert not host_allowed("8.8.8.8", True)


def test_origin_and_fetch_site_rules():
    assert same_origin("http://127.0.0.1:8000", "127.0.0.1:8000") and not same_origin("http://evil.com", "127.0.0.1:8000")
    assert not same_origin("null", "127.0.0.1:8000") and not same_origin(None, "127.0.0.1:8000")
    assert request_allowed("127.0.0.1:8000", None, None, "POST", False)[0]              # curl / scripts: CSRF token still needed
    assert request_allowed("127.0.0.1:8000", "http://127.0.0.1:8000", "same-origin", "POST", False)[0]
    assert not request_allowed("127.0.0.1:8000", "http://evil.com", None, "POST", False)[0]
    assert not request_allowed("127.0.0.1:8000", None, "cross-site", "DELETE", False)[0]
    assert request_allowed("127.0.0.1:8000", "http://evil.com", "cross-site", "GET", False)[0]
