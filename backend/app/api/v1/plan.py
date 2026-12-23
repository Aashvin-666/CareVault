import json
from datetime import date, timedelta

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.documents import owned_doc  # noqa: F401
from app.api.v1.stepup import require_step_up
from app.auth.deps import current_user, owned_profile
from app.core.audit import audit
from app.database.session import get_db
from app.models import (
    CabinetItem,
    Document,
    DoseLog,
    EmergencyEntry,
    FollowUp,
    InteractionReview,
    LabObservation,
    LabReport,
    MedicationSchedule,
    Prescription,
    PrescriptionItem,
    SystemSetting,
    User,
)
from app.services.laboratory.glossary import entry as gloss
from app.services.medicines import evidence as ev
from app.services.medicines.duplicates import review as dup_review
from app.services.medicines.duplicates import split_ingredients
from app.services.reports import exports as X
from app.services.schedules import engine as E

router = APIRouter(prefix="/api/v1")
CONFIRMED = ("user_confirmed", "corrected_by_user")
SLOTS = E.SLOT_ORDER

def _iso(s: str, field: str = "date") -> date:
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise HTTPException(422, f"{field} must be YYYY-MM-DD")

def consent(db: Session) -> bool:
    s = db.get(SystemSetting, "external_lookups")
    return bool(s and s.value == "true")

class Toggle(BaseModel):
    enabled: bool

@router.get("/settings/external-lookups")
def get_consent(u: User = Depends(current_user), db: Session = Depends(get_db)):
    return {"enabled": consent(db), "sends": "medicine ingredient names only, never patient data or documents"}

@router.put("/settings/external-lookups")
def set_consent(b: Toggle, u: User = Depends(current_user), db: Session = Depends(get_db)):
    s = db.get(SystemSetting, "external_lookups") or SystemSetting(key="external_lookups")
    s.value = "true" if b.enabled else "false"
    db.add(s); db.commit()
    audit(db, "external_lookups_" + s.value, u.id)
    return get_consent(u, db)

def http_client():
    client = httpx.Client(headers={"User-Agent": "CareVault-local/0.5"})
    try:
        yield client
    finally:
        client.close()

@router.get("/medicines/evidence")
def evidence(ingredient: str, source: str = "rxnorm", u: User = Depends(current_user), db: Session = Depends(get_db),
             client: httpx.Client = Depends(http_client)):
    try:
        out = ev.lookup(source, ingredient, consent(db), client)
    except ev.ConsentRequired as e:
        raise HTTPException(403, str(e))
    except ev.BadQuery as e:
        raise HTTPException(422, str(e))
    audit(db, "external_lookup", u.id, f"{source}")
    out.pop("drug_interactions_text", None)
    return out

class ScheduleIn(BaseModel):
    start_date: str
    slots: list[str] | None = None
    supply_total: int | None = Field(default=None, ge=0, le=100000)

@router.post("/prescription-items/{iid}/schedule", status_code=201)
def create_schedule(iid: str, b: ScheduleIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    it = db.get(PrescriptionItem, iid)
    if not it:
        raise HTTPException(404, "Item not found")
    rx = db.get(Prescription, it.prescription_id); owned_profile(db, u, rx.profile_id)
    if it.verification_status not in CONFIRMED:
        raise HTTPException(409, "Only confirmed medicines can be scheduled")
    if it.ambiguities:
        raise HTTPException(409, "Unresolved ambiguities: correct them before scheduling")
    if db.scalar(select(MedicationSchedule.id).where(MedicationSchedule.item_id == iid)):
        raise HTTPException(409, "Already scheduled")
    start = _iso(b.start_date, "start_date")
    slot_doses, source = {}, "prescription"
    if not it.is_prn:
        if not it.frequency_code:
            raise HTTPException(409, "No frequency on record; CareVault will not guess")
        parts = it.frequency_code.split("-")
        if len(parts) == 3 and all(p in "012" and len(p) == 1 for p in parts):
            slot_doses = {s: int(p) for s, p in zip(SLOTS, parts) if p != "0"}
        else:
            if not b.slots or any(s not in SLOTS for s in b.slots):
                raise HTTPException(409, f"Prescription gives '{it.frequency_code}' without clock slots. Choose the slots from your original document: {SLOTS}")
            slot_doses, source = {s: 1 for s in b.slots}, "user_supplied"
    end = (start + timedelta(days=it.duration_days - 1)).isoformat() if it.duration_days else None
    s = MedicationSchedule(profile_id=rx.profile_id, item_id=iid, start_date=start.isoformat(), end_date=end,
                           slot_doses=",".join(f"{k}:{v}" for k, v in slot_doses.items()), slots_source=source,
                           is_prn=it.is_prn, supply_total=b.supply_total)
    db.add(s); db.commit()
    audit(db, "schedule_created", u.id)
    return {"id": s.id, "end_date": end, "end_date_note": None if end else "No duration was printed; this schedule has no end date.",
            "slots_source": source, "is_prn": s.is_prn}

def _scheds(db, pid):
    rows = db.execute(select(MedicationSchedule, PrescriptionItem).join(PrescriptionItem, PrescriptionItem.id == MedicationSchedule.item_id)
                      .where(MedicationSchedule.profile_id == pid, MedicationSchedule.active.is_(True))).all()
    return [{"id": s.id, "name": i.name, "strength": i.strength, "food_cue": i.food_cue, "is_prn": s.is_prn,
             "start_date": date.fromisoformat(s.start_date), "end_date": date.fromisoformat(s.end_date) if s.end_date else None,
             "slot_doses": E.parse_slot_doses(s.slot_doses), "supply_total": s.supply_total,
             "slots_source": s.slots_source, "item_id": i.id, "ingredients": i.ingredients} for s, i in rows]

@router.get("/profiles/{pid}/timetable")
def get_timetable(pid: str, start: str | None = None, days: int = 7, u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_profile(db, u, pid)
    st = _iso(start, "start") if start else date.today()
    ids = [s["id"] for s in _scheds(db, pid)]
    logs = {(l.schedule_id, l.day, l.slot): l.status for l in db.scalars(select(DoseLog).where(DoseLog.schedule_id.in_(ids)))} if ids else {}
    return E.timetable(_scheds(db, pid), st, days, logs)

class LogIn(BaseModel):
    day: str
    slot: str
    status: str

@router.post("/schedules/{sid}/log")
def log_dose(sid: str, b: LogIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    s = db.get(MedicationSchedule, sid)
    if not s:
        raise HTTPException(404, "Schedule not found")
    owned_profile(db, u, s.profile_id)
    _iso(b.day, "day")
    if b.status not in ("taken", "skipped", "snoozed", "pending") or (s.is_prn and b.status == "snoozed") \
            or b.slot not in E.parse_slot_doses(s.slot_doses):
        raise HTTPException(422, "Invalid slot or status for this schedule")
    row = db.scalar(select(DoseLog).where(DoseLog.schedule_id == sid, DoseLog.day == b.day, DoseLog.slot == b.slot))
    if b.status == "pending":
        if row:
            db.delete(row)
    elif row:
        row.status = b.status
    else:
        db.add(DoseLog(schedule_id=sid, day=b.day, slot=b.slot, status=b.status))
    db.commit()
    return {"ok": True}

@router.get("/profiles/{pid}/refill-radar")
def refill_radar(pid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_profile(db, u, pid)
    out = []
    for s in _scheds(db, pid):
        if s["is_prn"]:
            continue
        taken = sum(s["slot_doses"].get(l.slot, 0) for l in db.scalars(select(DoseLog).where(DoseLog.schedule_id == s["id"], DoseLog.status == "taken")))
        out.append({"schedule_id": s["id"], "name": s["name"], **E.refill(s["supply_total"], taken, sum(s["slot_doses"].values()))})
    return out

class CabIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    expiry_date: str | None = None
    quantity: int | None = Field(default=None, ge=0, le=100000)

@router.post("/profiles/{pid}/cabinet", status_code=201)
def add_cab(pid: str, b: CabIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_profile(db, u, pid)
    if b.expiry_date:
        _iso(b.expiry_date, "expiry_date")
    c = CabinetItem(profile_id=pid, **b.model_dump()); db.add(c); db.commit()
    return {"id": c.id}

@router.get("/profiles/{pid}/cabinet")
def list_cab(pid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_profile(db, u, pid)
    rows = db.scalars(select(CabinetItem).where(CabinetItem.profile_id == pid)).all()
    return [{"id": c.id, "name": c.name, "expiry_date": c.expiry_date, "quantity": c.quantity,
             **E.expiry_status(c.expiry_date, date.today())} for c in rows]

@router.delete("/profiles/{pid}/cabinet/{cid}", status_code=204)
def del_cab(pid: str, cid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_profile(db, u, pid)
    c = db.get(CabinetItem, cid)
    if not c or c.profile_id != pid:
        raise HTTPException(404, "Not found")
    db.delete(c); db.commit()

class FollowIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    due_date: str

@router.post("/profiles/{pid}/followups", status_code=201)
def add_follow(pid: str, b: FollowIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_profile(db, u, pid); _iso(b.due_date, "due_date")
    f = FollowUp(profile_id=pid, title=b.title, due_date=b.due_date); db.add(f); db.commit()
    return {"id": f.id}

@router.get("/profiles/{pid}/followups")
def list_follow(pid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_profile(db, u, pid)
    return [{"id": f.id, "title": f.title, "due_date": f.due_date, "done": f.done, "overdue": (not f.done) and f.due_date < date.today().isoformat()}
            for f in db.scalars(select(FollowUp).where(FollowUp.profile_id == pid).order_by(FollowUp.due_date))]

@router.post("/followups/{fid}/done")
def done_follow(fid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    f = db.get(FollowUp, fid)
    if not f:
        raise HTTPException(404, "Not found")
    owned_profile(db, u, f.profile_id); f.done = True; db.commit()
    return {"ok": True}

class EmIn(BaseModel):
    kind: str
    text: str = Field(min_length=1, max_length=200)

@router.post("/profiles/{pid}/emergency", status_code=201)
def add_em(pid: str, b: EmIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_profile(db, u, pid)
    if b.kind not in ("allergy", "contact"):
        raise HTTPException(422, "kind must be allergy or contact")
    e = EmergencyEntry(profile_id=pid, kind=b.kind, text=b.text); db.add(e); db.commit()
    return {"id": e.id}

@router.get("/profiles/{pid}/emergency")
def list_em(pid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_profile(db, u, pid)
    return [{"id": e.id, "kind": e.kind, "text": e.text} for e in db.scalars(select(EmergencyEntry).where(EmergencyEntry.profile_id == pid))]

@router.post("/profiles/{pid}/interactions/review")
def interactions(pid: str, u: User = Depends(current_user), db: Session = Depends(get_db), client: httpx.Client = Depends(http_client)):
    owned_profile(db, u, pid)
    ings = sorted({i for s in _scheds(db, pid) for i in split_ingredients(s["ingredients"])})
    if len(ings) < 2:
        return {"pairs": [], "message": "Fewer than two confirmed medicines with known ingredients. Nothing to compare."}
    on = consent(db)
    if not on:
        raise HTTPException(403, "External lookups are disabled. Enable them in Privacy & Security to check label text.")
    texts = {}
    for i in ings:
        try:
            texts[i] = ev.lookup("openfda", i, on, client).get("drug_interactions_text")
        except ev.BadQuery:
            texts[i] = None
    pairs = ev.review_pairs(ings, texts)
    res = {"pairs": pairs, "source": "openFDA drug label (US FDA)", "jurisdiction": "US", "retrieved": date.today().isoformat(),
           "message": "Absence of a finding is not evidence of safety. US labels may differ from Indian products."}
    db.add(InteractionReview(profile_id=pid, result_json=json.dumps(res))); db.commit()
    audit(db, "interaction_review", u.id)
    return res

def _lab_rows(db, pid):
    rows = db.execute(select(LabObservation, LabReport, Document).join(LabReport, LabReport.id == LabObservation.report_id)
                      .join(Document, Document.id == LabReport.document_id)
                      .where(LabReport.profile_id == pid, LabObservation.verification_status.in_(CONFIRMED))).all()
    return [{"test": o.analyte or o.raw_name, "result": f"{o.comparator or ''}{o.value}", "unit": o.unit_raw or "", "report_range": o.ref_text or "not printed in report",
             "original_flag": o.flag_original or "", "meaning": (gloss(o.analyte, "en") or {}).get("description", ""), "document": d.title,
             "page": o.page, "status": o.verification_status, "report_date": r.report_date or "unavailable"} for o, r, d in rows]

def _tt_rows(db, pid):
    tt = E.timetable(_scheds(db, pid), date.today(), 7)
    rows = [{"date": r["date"], "time": r["slot"], "medicine": f"{i['name']} {i['strength'] or ''}".strip(), "doses": i["doses"],
             "food": i["food_cue"] or "", "status": "confirmed by user"} for r in tt["rows"] for i in r["items"]]
    return rows, tt["prn"]

def _questions(db, pid):
    q = []
    for o, r in db.execute(select(LabObservation, LabReport).join(LabReport, LabReport.id == LabObservation.report_id)
                           .where(LabReport.profile_id == pid, LabObservation.verification_status.in_(CONFIRMED))):
        if o.flag_original:
            q.append(f"My report marks {o.analyte or o.raw_name} as '{o.flag_original}'. What does this mean for me, and do I need any follow-up?")
    for i in db.scalars(select(PrescriptionItem).join(Prescription, Prescription.id == PrescriptionItem.prescription_id)
                        .where(Prescription.profile_id == pid, PrescriptionItem.verification_status == "requires_review")):
        q.append(f"Please confirm the instructions for {i.name or i.raw_text}; I could not read them clearly.")
    items = [{"item_id": s["item_id"], "prescription_id": s["id"], "name": s["name"], "ingredients": s["ingredients"]} for s in _scheds(db, pid)]
    for o in dup_review(items)["overlaps"]:
        q.append(f"These medicines share the ingredient {o['ingredient']}: {', '.join(x['name'] for x in o['items'])}. Should they be reviewed together?")
    return q

@router.get("/profiles/{pid}/exports/{kind}")
def export(pid: str, kind: str, fmt: str = "pdf", u: User = Depends(current_user), db: Session = Depends(get_db),
           _su: None = Depends(require_step_up("export"))):
    owned_profile(db, u, pid)
    if fmt not in ("pdf", "csv", "json"):
        raise HTTPException(422, "fmt must be pdf, csv or json")
    prov = "Source: your confirmed entries in CareVault. Check against the original documents."
    if kind == "lab":
        cols = ["test", "result", "unit", "report_range", "original_flag", "meaning", "document", "page", "status", "report_date"]
        rows = _lab_rows(db, pid); title = "Simplified Lab Report (confirmed values only)"
        secs = [{"heading": "Results as printed in your reports", "table": {"columns": cols, "rows": rows}}, {"heading": "Provenance", "paragraphs": [prov]}]
        payload = {"observations": rows}
    elif kind == "timetable":
        cols = ["date", "time", "medicine", "doses", "food", "status"]
        rows, prn = _tt_rows(db, pid); title = "Confirmed Medication Timetable (next 7 days)"
        secs = [{"heading": "Fixed doses", "table": {"columns": cols, "rows": rows}},
                {"heading": "Only if needed (separate from timetable)", "paragraphs": [f"{p['name']} {p['strength'] or ''}: {p['note']}" for p in prn] or ["None."]},
                {"heading": "Provenance", "paragraphs": [prov]}]
        payload = {"timetable": rows, "only_if_needed": prn}
    elif kind == "visit_brief":
        qs = _questions(db, pid); title = "Doctor / Pharmacist Visit Brief"
        rows = [{"question": q} for q in qs]; cols = ["question"]
        lab = _lab_rows(db, pid); tt, prn = _tt_rows(db, pid)
        secs = [{"heading": "Questions to ask your doctor or pharmacist", "table": {"columns": cols, "rows": rows}},
                {"heading": "Confirmed lab values", "table": {"columns": ["test", "result", "unit", "report_range", "original_flag", "status"], "rows": lab}},
                {"heading": "Confirmed medicines", "table": {"columns": ["date", "time", "medicine", "doses"], "rows": tt}},
                {"heading": "Provenance", "paragraphs": [prov, "Questions are prompts compiled from flags printed on your reports. They are not medical advice."]}]
        payload = {"questions": qs, "lab": lab, "medicines": tt}
    elif kind == "history":
        docs = db.scalars(select(Document).where(Document.profile_id == pid).order_by(Document.created_at)).all()
        rows = [{"title": d.title, "category": d.category, "status": d.status, "added": d.created_at.date().isoformat()} for d in docs]
        cols = ["title", "category", "status", "added"]; title = "Document History"
        secs = [{"heading": "Documents", "table": {"columns": cols, "rows": rows}}]; payload = {"documents": rows}
    elif kind == "emergency_card":
        em = db.scalars(select(EmergencyEntry).where(EmergencyEntry.profile_id == pid)).all()
        meds, prn = _tt_rows(db, pid)
        names = sorted({m["medicine"] for m in meds} | {p["name"] for p in prn})
        rows = [{"type": "allergy", "detail": e.text} for e in em if e.kind == "allergy"] + \
               [{"type": "contact", "detail": e.text} for e in em if e.kind == "contact"] + [{"type": "medicine", "detail": n} for n in names]
        cols = ["type", "detail"]; title = "Emergency Profile Card (user-entered and confirmed items only)"
        secs = [{"heading": "Card", "table": {"columns": cols, "rows": rows}}, {"heading": "Provenance", "paragraphs": [prov]}]
        payload = {"entries": rows}
    else:
        raise HTTPException(404, "Unknown export")
    if fmt == "pdf":
        body, mt = X.to_pdf(title, secs), "application/pdf"
    elif fmt == "csv":
        body, mt = X.to_csv(cols, rows, title), "text/csv"
    else:
        body, mt = X.to_json(title, payload), "application/json"
    audit(db, f"export_{kind}", u.id)
    return Response(body, media_type=mt, headers={"Content-Disposition": f'attachment; filename="medplain_{kind}.{fmt}"', "Cache-Control": "no-store"})
