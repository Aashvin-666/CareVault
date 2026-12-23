"""Checkpoint 2 routes. UNVERIFIED. Feature flag MEDPLAIN_CP2=1 (default OFF: every route returns 404).
Reuses helpers from plan.py and the existing export renderers."""
import json
import os
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.documents import owned_doc
from app.api.v1.plan import CONFIRMED, _scheds
from app.auth.deps import current_user, owned_profile
from app.core.audit import audit
from app.core.config import DISCLAIMER
from app.database.session import get_db
from app.models import (
    EmergencyEntry,
    ExtractedField,
    LabObservation,
    LabReport,
    MedicationSchedule,
    PrescriptionItem,
    User,
)
from app.services.interop.fhir import build_bundle, validate_bundle
from app.services.laboratory.comparability import check_series
from app.services.reports import exports as X
from app.services.reports import share_pack as SP
from app.services.reports.emergency_card import CardError, build_card
from app.services.reports.visit_brief import build_brief
from app.services.schedules.reminders import plan as reminder_plan

try:
    from app.api.v1.stepup import require_step_up
except ImportError:                                   # step-up wiring not applied
    def require_step_up(scope: str):
        return lambda: None

router = APIRouter(prefix="/api/v1")


def _on() -> None:
    if os.environ.get("MEDPLAIN_CP2", "0") != "1":
        raise HTTPException(404, "Not found")


def _render(res: Response, fmt: str, kind: str, built: dict):
    if fmt not in ("pdf", "json"):
        raise HTTPException(422, "fmt must be pdf or json")
    body, mt = (X.to_pdf(built["title"], built["sections"]), "application/pdf") if fmt == "pdf" else \
               (X.to_json(built["title"], built["payload"]), "application/json")
    return Response(body, media_type=mt, headers={"Content-Disposition": f'attachment; filename="medplain_{kind}.{fmt}"', "Cache-Control": "no-store"})


def _lab_points(db: Session, pid: str, analyte: str | None = None):
    q = (select(LabObservation, LabReport).join(LabReport, LabReport.id == LabObservation.report_id)
         .where(LabReport.profile_id == pid))
    if analyte:
        q = q.where(LabObservation.analyte == analyte)
    return db.execute(q).all()


@router.get("/profiles/{pid}/timeline/{analyte}")
def timeline(pid: str, analyte: str, same_method: bool = False, u: User = Depends(current_user), db: Session = Depends(get_db)):
    _on()
    owned_profile(db, u, pid)
    pts = [{"id": o.id, "analyte": o.analyte, "unit_norm": o.unit_norm, "method": getattr(o, "method", None), "value": o.value,
            "date": r.report_date, "verification_status": o.verification_status, "ref_low": o.ref_low, "ref_high": o.ref_high}
           for o, r in _lab_points(db, pid, analyte)]
    return check_series(pts, user_attested_same_method=same_method)


@router.get("/profiles/{pid}/exports/visit-brief")
def visit_brief(pid: str, fmt: str = "pdf", q: list[str] = Query(default=[]), u: User = Depends(current_user), db: Session = Depends(get_db),
                _su: None = Depends(require_step_up("export"))):
    _on()
    owned_profile(db, u, pid)
    meds = [{"name": s["name"], "strength": s["strength"], "is_prn": s["is_prn"], "start_date": s["start_date"].isoformat(),
             "schedule_text": ", ".join(f"{k} x{v}" for k, v in s["slot_doses"].items())} for s in _scheds(db, pid)]
    labs = []
    for o, r in _lab_points(db, pid):
        if o.verification_status in CONFIRMED:
            labs.append({"test": o.analyte or o.raw_name, "value": o.value, "comparator": o.comparator, "unit": o.unit_raw or "",
                         "ref_low": o.ref_low, "ref_high": o.ref_high, "ref_text": o.ref_text, "report_date": r.report_date,
                         "original_flag": o.flag_original})
    built = build_brief(meds, labs, q)
    audit(db, "export_visit_brief", u.id)
    return _render(Response(), fmt, "visit_brief", built)


class CardIn(BaseModel):
    entry_ids: list[str] = []
    medicines: list[str] = []
    acknowledge: bool = False
    fmt: str = "pdf"


@router.post("/profiles/{pid}/exports/emergency-card")
def emergency_card(pid: str, b: CardIn, u: User = Depends(current_user), db: Session = Depends(get_db),
                   _su: None = Depends(require_step_up("export"))):
    _on()
    owned_profile(db, u, pid)
    entries = [{"id": e.id, "kind": e.kind, "text": e.text} for e in db.scalars(select(EmergencyEntry).where(EmergencyEntry.profile_id == pid))]
    meds = sorted({f"{s['name']} {s['strength'] or ''}".strip() for s in _scheds(db, pid)})
    try:
        built = build_card(entries, b.entry_ids, b.medicines, b.acknowledge, meds)
    except CardError as e:
        raise HTTPException(409, str(e)) from e
    audit(db, "export_emergency_card", u.id)
    return _render(Response(), b.fmt, "emergency_card", built)


@router.get("/profiles/{pid}/reminders/plan")
def reminders(pid: str, days: int = 7, u: User = Depends(current_user), db: Session = Depends(get_db)):
    _on()
    owned_profile(db, u, pid)
    return reminder_plan(_scheds(db, pid), date.today(), days)


@router.get("/fields/{fid}/source")
def field_source(fid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    _on()
    f = db.get(ExtractedField, fid)
    if not f:
        raise HTTPException(404, "Field not found")
    owned_doc(db, u, f.document_id)
    return {"id": f.id, "document_id": f.document_id, "page": f.page, "bbox": json.loads(f.bbox), "engine": f.engine,
            "confidence": f.confidence, "ocr_text": f.raw_text, "your_correction": f.user_correction,
            "status": f.verification_status,
            "history": {"available": False, "note": "Per-edit correction history is not recorded yet. Only the OCR text and your latest correction exist."}}


class ShareIn(BaseModel):
    selection: dict[str, list[str]]
    passphrase: str
    acknowledge: bool = False


@router.post("/profiles/{pid}/exports/share-pack")
def share_pack(pid: str, b: ShareIn, u: User = Depends(current_user), db: Session = Depends(get_db),
               _su: None = Depends(require_step_up("export"))):
    """Caregiver sharing: only the records you name, sealed with a passphrase. A shared file cannot be revoked."""
    _on()
    owned_profile(db, u, pid)
    labs = [{"id": o.id, "test": o.analyte or o.raw_name, "result": f"{o.comparator or ''}{o.value}", "unit": o.unit_raw or "",
             "report_range": o.ref_text or "not printed in report", "printed_flag": o.flag_original or "", "report_date": r.report_date or "unavailable"}
            for o, r in _lab_points(db, pid) if o.verification_status in CONFIRMED]
    meds = [{"id": s["id"], "name": s["name"], "strength": s["strength"], "only_if_needed": s["is_prn"],
             "doses": s["slot_doses"]} for s in _scheds(db, pid)]
    emergency = [{"id": e.id, "kind": e.kind, "text": e.text} for e in db.scalars(select(EmergencyEntry).where(EmergencyEntry.profile_id == pid))]
    try:
        blob = SP.seal(SP.select_records({"labs": labs, "medicines": meds, "emergency": emergency}, b.selection), b.passphrase, b.acknowledge)
    except SP.ShareError as e:
        raise HTTPException(409, str(e)) from e
    audit(db, "export_share_pack", u.id)
    return Response(blob, media_type="application/octet-stream",
                    headers={"Content-Disposition": 'attachment; filename="medplain_share.mpshare"', "Cache-Control": "no-store", "X-Warning": SP.SHARE_WARNING[:120]})


@router.get("/profiles/{pid}/exports/fhir")
def fhir_v2(pid: str, u: User = Depends(current_user), db: Session = Depends(get_db),
            _su: None = Depends(require_step_up("export"))):
    """FHIR R4 collection bundle, confirmed data only, structurally validated before it is returned. No ABDM claim."""
    _on(); owned_profile(db, u, pid)
    meds = [{"id": sc.id, "name": it.name, "strength": it.strength, "frequency_code": it.frequency_code, "is_prn": sc.is_prn,
             "start_date": sc.start_date, "end_date": sc.end_date}
            for sc, it in db.execute(select(MedicationSchedule, PrescriptionItem).join(PrescriptionItem, PrescriptionItem.id == MedicationSchedule.item_id)
                                     .where(MedicationSchedule.profile_id == pid, PrescriptionItem.verification_status.in_(CONFIRMED)))]
    labs = [{"id": o.id, "test": o.analyte or o.raw_name, "value": o.value, "comparator": o.comparator, "unit": o.unit_raw or "",
             "ref_low": o.ref_low, "ref_high": o.ref_high, "ref_text": o.ref_text, "report_date": r.report_date}
            for o, r in _lab_points(db, pid) if o.verification_status in CONFIRMED]
    bundle = build_bundle(pid, meds, labs, DISCLAIMER)
    problems = validate_bundle(bundle)
    if problems:
        raise HTTPException(500, "The export failed its own validation and was not released: " + "; ".join(problems[:3]))
    audit(db, "export_fhir_v2", u.id)
    return Response(json.dumps(bundle, ensure_ascii=False).encode("utf-8"), media_type="application/fhir+json",
                    headers={"Content-Disposition": 'attachment; filename="medplain_fhir_r4.json"', "Cache-Control": "no-store"})
