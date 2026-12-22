from datetime import datetime, timedelta, timezone
from decimal import Decimal
from app.services.packaging.parser import parse_packaging, diff_payload, decode_codes
from app.services.packaging.nsq import match_notices, validate_row
from app.services.bills.parser import parse_bill, check
from app.services.market.prices import label, validate, ADAPTERS
from app.services.pairing import rules as P

PACK = """Paracetamol Tablets IP 500 mg
B.No. AB1234  Mfg. Date: 03/2025  Exp. Date: 02/2027
M.R.P. Rs. 25.50 per strip
Manufactured by: Test Pharma Ltd, Kochi"""

def test_packaging_fields_and_unavailable():
    f = parse_packaging(PACK)
    assert f["batch"]["value"] == "AB1234" and f["expiry"]["value"] == "2027-02-28" and f["mfg"]["value"] == "2025-03-31"
    assert f["mrp"]["value"] == "25.50" and f["strength"]["value"] == "500 mg" and "Test Pharma" in f["manufacturer"]["value"]
    assert f["product"]["value"].startswith("Paracetamol") and f["batch"]["status"] == "extracted_unreviewed"
    empty = parse_packaging("hello world")
    assert empty["batch"]["status"] == "unavailable" and empty["expiry"]["value"] is None

def test_qr_diff_preserves_raw_and_never_authenticates():
    f = parse_packaging(PACK)
    d = diff_payload("(01)123(10)AB1234", f)
    assert d["raw_payload"] == "(01)123(10)AB1234" and d["comparison"]["batch"] == "match"
    assert diff_payload("batch=ZZ99", f)["comparison"]["batch"] == "mismatch"
    assert diff_payload("nothing useful", f)["comparison"]["batch"] == "not_comparable"
    assert "not proof of authenticity" in d["note"] and "missing code" in d["note"]

def test_decoder_reports_optional_missing_or_empty():
    r = decode_codes(b"not an image")
    assert r["codes"] == []

NOTICES = [{"product": "Paracetamol 500", "manufacturer": "Test Pharma", "batch": "AB-1234"},
           {"product": "Other", "manufacturer": "X", "batch": "Z1"}]
def test_nsq_exact_triple_only():
    assert match_notices("Paracetamol 500", "test pharma", "ab1234", NOTICES)["status"] == "listed"
    r = match_notices("Paracetamol 500", "Test Pharma", "ZZZ999", NOTICES)
    assert r["status"] == "batch_not_listed" and r["matches"] == [] and "does not mean the medicine is safe" in r["message"]
    assert match_notices("Paracetamol 500", "Other Maker", "AB1234", NOTICES)["status"] == "not_listed"
    assert match_notices("Paracetamol 500", None, "AB1234", NOTICES)["status"] == "insufficient_data"
    assert validate_row({"product": "a", "manufacturer": "b"}) == "missing_batch"

BILL = ["Sunrise Pharmacy", "Bill No: B-2201  Date: 2026-01-10", "Paracetamol 500 2 12.50 25.00", "Amoxicillin 250 1 80.00 90.00", "Total 115.00"]
def test_bill_arithmetic_flags_without_accusation():
    b = check(parse_bill(BILL))
    assert len(b["items"]) == 2 and b["bill_no"] == "B-2201" and b["bill_date"] == "2026-01-10"
    assert b["recalculated_total"] == Decimal("115.00") and any("line 2" in f for f in b["flags"])
    assert not any("overcharg" in f.lower() or "fraud" in f.lower() for f in b["flags"]) and "compare" in b["note"].lower()
    bad = check(parse_bill(["A 1 10.00 10.00", "Grand Total 50.00"]))
    assert any("sum_of_lines_differs" in f for f in bad["flags"])
    assert "grand_total_not_found" in check(parse_bill(["A 1 10.00 10.00"]))["flags"]

SNAP = {"price_type": "MRP", "product": "Dolo", "dosage_form": "tablet", "strength": "650 mg", "pack_size": "15", "manufacturer": "M",
        "source": "NPPA", "effective_date": "2026-01-01", "amount": "30"}
def test_price_labels_and_validation():
    assert label(SNAP) == "Unverified"
    assert label({**SNAP, "verification_state": "verified"}) == "Unverified"
    assert label({**SNAP, "verification_state": "verified", "source_ref": "NPPA order S.O.123"}) == "Official source, verified by you"
    assert label({**SNAP, "source": "Blog", "verification_state": "verified", "source_ref": "x"}) == "Unverified"
    assert validate(SNAP) is None and validate({**SNAP, "price_type": "WHATEVER"}) == "invalid_price_type"
    assert validate({k: v for k, v in SNAP.items() if k != "pack_size"}) == "missing_pack_size" and validate({**SNAP, "amount": "-1"}) == "invalid_amount"
    assert all(a["status"] == "unavailable" for a in ADAPTERS) and len(ADAPTERS) == 5

def test_pairing_rules():
    c = P.new_code(); assert len(c) == 8 and c.isdigit() and P.code_hash(c) != c
    now = datetime.now(timezone.utc)
    assert P.code_usable(False, now + timedelta(seconds=60)) and not P.code_usable(True, now + timedelta(seconds=60))
    assert not P.code_usable(False, now - timedelta(seconds=1))
    assert 119 <= (P.expiry(now) - now).total_seconds() <= 121

def test_network_gate():
    assert P.check_access("127.0.0.1", "http", False)[0] and P.check_access("::1", "http", False)[0]
    assert not P.check_access("192.168.1.20", "https", False)[0]
    assert not P.check_access("8.8.8.8", "https", True)[0]
    assert not P.check_access("192.168.1.20", "http", True)[0]
    ok = P.check_access("192.168.1.20", "https", True); assert ok[0] and ok[1] == "private_lan_https"
    assert P.check_access("10.0.0.5", "https", True)[0] and P.check_access("172.16.4.4", "https", True)[0]
    assert not P.check_access(None, "https", True)[0] and not P.check_access("garbage", "https", True)[0]
