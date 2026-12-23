import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.documents import owned_doc
from app.api.v1.stepup import require_step_up
from app.auth.deps import COOKIE, check_rate, current_user, owned_profile
from app.core import network
from app.core.audit import audit
from app.core.security import new_token, token_hash
from app.database.session import get_db
from app.models import (
    AuthSession,
    BillItem,
    CabinetItem,
    DocumentFile,
    ExtractedField,
    LabObservation,
    LabReport,
    MedicationSchedule,
    NsqNotice,
    PackagingRecord,
    PairedDevice,
    PairingCode,
    PharmacyBill,
    PrescriptionItem,
    PriceSnapshot,
    SystemSetting,
    User,
)
from app.services.bills.parser import check, parse_bill
from app.services.documents.storage import read_plain
from app.services.market import prices as MP
from app.services.packaging import nsq as NSQ
from app.services.packaging.parser import decode_codes, diff_payload, parse_packaging
from app.services.pairing import rules as PR
from app.services.reports.exports import to_json

router = APIRouter(prefix="/api/v1")
CONFIRMED = ("user_confirmed", "corrected_by_user")
ACT = {"accept": "user_confirmed", "correct": "corrected_by_user", "reject": "rejected", "uncertain": "requires_review"}

def _text(db, did):
    rows = db.scalars(select(ExtractedField).where(ExtractedField.document_id == did, ExtractedField.verification_status != "rejected")
                      .order_by(ExtractedField.page)).all()
    return [(f.user_correction or f.raw_text) for f in rows]

# ---------- packaging ----------
@router.post("/documents/{did}/packaging/parse", status_code=201)
def pack_parse(did: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    d = owned_doc(db, u, did)
    fields = parse_packaging("\n".join(_text(db, did)))
    qr = {"available": False, "codes": []}
    f = db.query(DocumentFile).filter_by(document_id=did).first()
    if f and f.mime.startswith("image/"):
        qr = decode_codes(read_plain(f.stored_name))
        qr["diffs"] = [diff_payload(c["text"], fields) for c in qr.get("codes", [])]
    rec = db.scalar(select(PackagingRecord).where(PackagingRecord.document_id == did))
    if rec:
        db.delete(rec); db.commit()
    rec = PackagingRecord(profile_id=d.profile_id, document_id=did, fields_json=json.dumps(fields), qr_json=json.dumps(qr))
    db.add(rec); db.commit()
    return {"id": rec.id}

def _rec(db, u, rid):
    r = db.get(PackagingRecord, rid)
    if not r:
        raise HTTPException(404, "Not found")
    owned_profile(db, u, r.profile_id)
    return r

@router.get("/documents/{did}/packaging")
def pack_get(did: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_doc(db, u, did)
    r = db.scalar(select(PackagingRecord).where(PackagingRecord.document_id == did))
    if not r:
        raise HTTPException(404, "Not parsed yet")
    return {"id": r.id, "fields": json.loads(r.fields_json), "qr": json.loads(r.qr_json)}

class FieldReview(BaseModel):
    action: str
    corrected_value: str | None = None

@router.post("/packaging/{rid}/fields/{key}/review")
def pack_review(rid: str, key: str, b: FieldReview, u: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _rec(db, u, rid); f = json.loads(r.fields_json)
    if key not in f or b.action not in ACT:
        raise HTTPException(422, "Unknown field or action")
    if b.action == "correct":
        if not (b.corrected_value or "").strip():
            raise HTTPException(422, "corrected_value required")
        f[key]["value"] = b.corrected_value.strip()
    if b.action == "accept" and f[key]["value"] is None:
        raise HTTPException(409, "Nothing to accept")
    f[key]["status"] = ACT[b.action]
    r.fields_json = json.dumps(f); db.commit()
    return f[key]

@router.post("/packaging/{rid}/nsq-check")
def pack_nsq(rid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _rec(db, u, rid); f = json.loads(r.fields_json)
    notices = [{"product": n.product, "manufacturer": n.manufacturer, "batch": n.batch, "notice_date": n.notice_date, "source": n.source, "url": n.url}
               for n in db.scalars(select(NsqNotice))]
    res = NSQ.match_notices(f["product"]["value"], f["manufacturer"]["value"], f["batch"]["value"], notices)
    res["based_on_unreviewed_fields"] = any(f[k]["status"] not in CONFIRMED for k in ("product", "manufacturer", "batch"))
    res["notices_imported"] = len(notices)
    return res

@router.post("/packaging/{rid}/add-to-cabinet", status_code=201)
def pack_cabinet(rid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _rec(db, u, rid); f = json.loads(r.fields_json)
    if f["expiry"]["status"] not in CONFIRMED or not f["product"]["value"]:
        raise HTTPException(409, "Confirm the product and expiry date first")
    c = CabinetItem(profile_id=r.profile_id, name=f["product"]["value"][:160], expiry_date=f["expiry"]["value"]); db.add(c); db.commit()
    return {"id": c.id}

class NsqImport(BaseModel):
    rows: list[dict] = Field(max_length=5000)

@router.post("/nsq/import")
def nsq_import(b: NsqImport, u: User = Depends(current_user), db: Session = Depends(get_db)):
    ok = rej = 0; reasons = []
    for r in b.rows:
        why = NSQ.validate_row(r)
        if why:
            rej += 1; reasons.append(why); continue
        db.add(NsqNotice(product=r["product"].strip(), manufacturer=r["manufacturer"].strip(), batch=r["batch"].strip(),
                         notice_date=r.get("notice_date", ""), source=r.get("source", ""), url=r.get("url", ""))); ok += 1
    db.commit(); audit(db, "nsq_import", u.id)
    return {"imported": ok, "rejected": rej, "reasons": sorted(set(reasons))}

# ---------- bills ----------
def _bill_out(db, b):
    items = db.scalars(select(BillItem).where(BillItem.bill_id == b.id)).all()
    return {"id": b.id, "bill_no": b.bill_no, "bill_date": b.bill_date, "printed_total": b.grand_total, "recalculated_total": b.recalculated_total,
            "flags": json.loads(b.flags), "verification_status": b.verification_status,
            "items": [{"id": i.id, "name": i.name, "qty": i.qty, "unit_price": i.unit_price, "amount": i.amount, "flags": json.loads(i.flags)} for i in items],
            "note": "Differences may come from discounts, tax or rounding. Compare with the printed bill."}

def _s(x): return None if x is None else str(x)

@router.post("/documents/{did}/bill/parse", status_code=201)
def bill_parse(did: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    d = owned_doc(db, u, did)
    old = db.scalar(select(PharmacyBill).where(PharmacyBill.document_id == did))
    if old:
        if old.verification_status != "extracted_unreviewed":
            raise HTTPException(409, "Already reviewed")
        db.delete(old); db.commit()
    p = check(parse_bill(_text(db, did)))
    b = PharmacyBill(profile_id=d.profile_id, document_id=did, bill_no=p["bill_no"], bill_date=p["bill_date"], grand_total=_s(p["grand_total"]),
                     recalculated_total=_s(p["recalculated_total"]), flags=json.dumps(p["flags"])); db.add(b); db.commit()
    for it in p["items"]:
        db.add(BillItem(bill_id=b.id, raw_text=it["raw_text"], name=it["name"], qty=it["qty"], unit_price=_s(it["unit_price"]), amount=_s(it["amount"]), flags=json.dumps(it["flags"])))
    db.commit()
    return {"id": b.id, "items": len(p["items"])}

@router.get("/documents/{did}/bill")
def bill_get(did: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_doc(db, u, did)
    b = db.scalar(select(PharmacyBill).where(PharmacyBill.document_id == did))
    if not b:
        raise HTTPException(404, "Not parsed yet")
    return _bill_out(db, b)

class ItemFix(BaseModel):
    qty: int | None = Field(default=None, ge=0, le=10000)
    unit_price: Decimal | None = Field(default=None, ge=0)
    amount: Decimal | None = Field(default=None, ge=0)

@router.put("/bill-items/{iid}")
def bill_fix(iid: str, b: ItemFix, u: User = Depends(current_user), db: Session = Depends(get_db)):
    it = db.get(BillItem, iid)
    if not it:
        raise HTTPException(404, "Not found")
    bill = db.get(PharmacyBill, it.bill_id); owned_profile(db, u, bill.profile_id)
    if b.qty is not None: it.qty = b.qty
    if b.unit_price is not None: it.unit_price = str(b.unit_price)
    if b.amount is not None: it.amount = str(b.amount)
    items = db.scalars(select(BillItem).where(BillItem.bill_id == bill.id)).all()
    data = {"items": [{"raw_text": i.raw_text, "name": i.name, "qty": i.qty, "unit_price": Decimal(i.unit_price) if i.unit_price else None,
                       "amount": Decimal(i.amount) if i.amount else None} for i in items],
            "grand_total": Decimal(bill.grand_total) if bill.grand_total else None}
    res = check(data)
    for i, r in zip(items, res["items"]):
        i.flags = json.dumps(r["flags"])
    bill.recalculated_total, bill.flags = str(res["recalculated_total"]), json.dumps(res["flags"])
    bill.verification_status = "corrected_by_user"
    db.commit()
    return _bill_out(db, bill)

@router.post("/bills/{bid}/review")
def bill_review(bid: str, b: FieldReview, u: User = Depends(current_user), db: Session = Depends(get_db)):
    bill = db.get(PharmacyBill, bid)
    if not bill:
        raise HTTPException(404, "Not found")
    owned_profile(db, u, bill.profile_id)
    if b.action not in ("accept", "reject", "uncertain"):
        raise HTTPException(422, "action must be accept, reject or uncertain")
    bill.verification_status = ACT[b.action]; db.commit()
    return _bill_out(db, bill)

@router.get("/profiles/{pid}/bills/summary")
def bill_summary(pid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_profile(db, u, pid)
    by: dict[str, Decimal] = {}
    n = 0
    for b in db.scalars(select(PharmacyBill).where(PharmacyBill.profile_id == pid, PharmacyBill.verification_status.in_(CONFIRMED))):
        if b.grand_total and b.bill_date:
            by[b.bill_date[:7]] = by.get(b.bill_date[:7], Decimal(0)) + Decimal(b.grand_total); n += 1
    return {"months": {k: str(v) for k, v in sorted(by.items())}, "bills_counted": n, "currency": "INR",
            "note": "Counts only bills you confirmed that have a printed total and date."}

# ---------- market ----------
@router.get("/market/adapters")
def market_adapters(u: User = Depends(current_user)):
    return {"adapters": MP.ADAPTERS, "price_types": MP.PRICE_TYPES}

class PriceIn(BaseModel):
    price_type: str; product: str; dosage_form: str; strength: str; pack_size: str; manufacturer: str
    amount: str; effective_date: str; source: str; source_ref: str = ""

def _snap(s): return {**{c: getattr(s, c) for c in ("id", "price_type", "product", "dosage_form", "strength", "pack_size", "manufacturer", "amount", "currency",
                       "effective_date", "source", "source_ref", "jurisdiction", "retrieved", "verification_state")},
                       "price_type_label": MP.PRICE_TYPES[s.price_type], "label": MP.label({"verification_state": s.verification_state, "source": s.source, "source_ref": s.source_ref})}

@router.post("/market/prices", status_code=201)
def price_add(b: PriceIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    why = MP.validate(b.model_dump())
    if why:
        raise HTTPException(422, why)
    s = PriceSnapshot(**b.model_dump(), retrieved=date.today().isoformat()); db.add(s); db.commit()
    audit(db, "price_manual_import", u.id)
    return _snap(s)

class Verify(BaseModel):
    source_ref: str = Field(min_length=3, max_length=300)

@router.post("/market/prices/{pid}/verify")
def price_verify(pid: str, b: Verify, u: User = Depends(current_user), db: Session = Depends(get_db)):
    s = db.get(PriceSnapshot, pid)
    if not s:
        raise HTTPException(404, "Not found")
    s.source_ref, s.verification_state = b.source_ref, "verified"; db.commit()
    return _snap(s)

@router.get("/market/prices")
def price_list(product: str = "", u: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(PriceSnapshot)
    if product.strip():
        q = q.where(PriceSnapshot.product.ilike(f"%{product.strip()}%"))
    rows = [_snap(s) for s in db.scalars(q.limit(200))]
    if not rows:
        return {"status": "unavailable", "prices": [], "message": "No price on record. CareVault does not estimate prices. Add one manually from a source document."}
    return {"status": "ok", "prices": rows, "message": "Price types are kept separate. Do not compare across types or pack sizes."}

# ---------- FHIR ----------
@router.get("/profiles/{pid}/fhir-export")
def fhir(pid: str, u: User = Depends(current_user), db: Session = Depends(get_db),
         _su: None = Depends(require_step_up("export"))):
    owned_profile(db, u, pid)
    entries = []
    for s, i in db.execute(select(MedicationSchedule, PrescriptionItem).join(PrescriptionItem, PrescriptionItem.id == MedicationSchedule.item_id)
                           .where(MedicationSchedule.profile_id == pid)):
        entries.append({"resource": {"resourceType": "MedicationStatement", "id": s.id, "status": "active",
                        "medicationCodeableConcept": {"text": f"{i.name or ''} {i.strength or ''}".strip()},
                        "dosage": [{"text": f"{i.frequency_code or 'as written'}", "asNeededBoolean": bool(s.is_prn)}]}})
    for o in db.scalars(select(LabObservation).join(LabReport, LabReport.id == LabObservation.report_id)
                        .where(LabReport.profile_id == pid, LabObservation.verification_status.in_(CONFIRMED))):
        res = {"resourceType": "Observation", "id": o.id, "status": "final", "code": {"text": o.analyte or o.raw_name}}
        if o.value is not None:
            res["valueQuantity"] = {"value": o.value, "unit": o.unit_raw or ""}
        if o.ref_low is not None or o.ref_high is not None:
            res["referenceRange"] = [{**({"low": {"value": o.ref_low}} if o.ref_low is not None else {}), **({"high": {"value": o.ref_high}} if o.ref_high is not None else {}), "text": o.ref_text}]
        entries.append({"resource": res})
    return Response(to_json("FHIR R4 export (experimental)", {"resourceType": "Bundle", "type": "collection", "entry": entries,
                    "note": "Not validated against national profiles. Contains only confirmed items."}), media_type="application/fhir+json",
                    headers={"Content-Disposition": 'attachment; filename="medplain_fhir.json"', "Cache-Control": "no-store"})

# ---------- mobile pairing (Mode B) ----------
def _lan_db(db, v: bool):
    s = db.get(SystemSetting, "lan_mode") or SystemSetting(key="lan_mode")
    s.value = "true" if v else "false"; db.add(s); db.commit(); network.set_lan(v)

def _devices(db, uid):
    return [{"id": d.id, "name": d.name, "created_at": d.created_at.isoformat(), "revoked": d.revoked}
            for d in db.scalars(select(PairedDevice).where(PairedDevice.user_id == uid).order_by(PairedDevice.created_at.desc()))]

@router.get("/pairing/status")
def pair_status(u: User = Depends(current_user), db: Session = Depends(get_db)):
    ready = network.tls_ready()
    return {"enabled": network.lan_enabled(), "tls_ready": ready, "state": ("enabled" if network.lan_enabled() else "disabled") if ready else "not_ready",
            "message": None if ready else "Not Ready: trusted local HTTPS is not configured. Run scripts\\local_https_setup.ps1.",
            "devices": _devices(db, u.id)}

@router.post("/pairing/enable")
def pair_enable(u: User = Depends(current_user), db: Session = Depends(get_db)):
    if not network.tls_ready():
        raise HTTPException(409, "Not Ready: trusted local HTTPS is not configured. Network access stays off; it will not fall back to HTTP.")
    _lan_db(db, True); audit(db, "lan_enabled", u.id)
    return pair_status(u, db)

@router.post("/pairing/disable")
def pair_disable(u: User = Depends(current_user), db: Session = Depends(get_db)):
    """Kill switch: turns network access off and revokes every paired device immediately."""
    _lan_db(db, False)
    for d in db.scalars(select(PairedDevice).where(PairedDevice.revoked.is_(False))):
        d.revoked = True
        s = db.get(AuthSession, d.session_id)
        if s: s.revoked = True
    db.commit(); audit(db, "lan_kill_switch", u.id)
    return pair_status(u, db)

@router.post("/pairing/code")
def pair_code(u: User = Depends(current_user), db: Session = Depends(get_db)):
    if not network.lan_enabled():
        raise HTTPException(409, "Enable network pairing first")
    code = PR.new_code()
    db.add(PairingCode(user_id=u.id, code_hash=PR.code_hash(code), expires_at=PR.expiry())); db.commit()
    ip = network.lan_ip()
    return {"code": code, "expires_in_seconds": PR.CODE_TTL, "pair_url": f"https://{ip}:8443/pair?code={code}" if ip else None}

class Redeem(BaseModel):
    code: str = Field(min_length=8, max_length=8, pattern=r"^\d{8}$")
    device_name: str = Field(min_length=1, max_length=80)

DEVICE_SESSION_HOURS = 12

@router.post("/pairing/redeem")
def pair_redeem(b: Redeem, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "unknown"
    check_rate(f"pair:{ip}", PR.MAX_ATTEMPTS, 300)
    if not network.lan_enabled():
        raise HTTPException(403, "Network pairing is disabled")
    row = db.scalar(select(PairingCode).where(PairingCode.code_hash == PR.code_hash(b.code)))
    if not row or not PR.code_usable(row.used, row.expires_at):
        audit(db, "pair_failed", None)
        raise HTTPException(401, "Invalid or expired code")
    row.used = True
    tok, csrf = new_token(), new_token()
    s = AuthSession(user_id=row.user_id, token_hash=token_hash(tok), csrf_token=csrf,
                    expires_at=datetime.now(UTC) + timedelta(hours=DEVICE_SESSION_HOURS))
    db.add(s); db.commit()
    db.add(PairedDevice(user_id=row.user_id, session_id=s.id, name=b.device_name.strip())); db.commit()
    response.set_cookie(COOKIE, tok, httponly=True, samesite="strict", secure=True, max_age=DEVICE_SESSION_HOURS * 3600)
    audit(db, "device_paired", row.user_id)
    return {"csrf_token": csrf, "username": db.get(User, row.user_id).username}

@router.delete("/pairing/devices/{did}", status_code=204)
def pair_revoke(did: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    d = db.get(PairedDevice, did)
    if not d or d.user_id != u.id:
        raise HTTPException(404, "Not found")
    d.revoked = True
    s = db.get(AuthSession, d.session_id)
    if s: s.revoked = True
    db.commit(); audit(db, "device_revoked", u.id)
