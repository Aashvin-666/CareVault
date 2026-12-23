import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.documents import owned_doc
from app.auth.deps import current_user, owned_profile
from app.core.audit import audit
from app.database.session import get_db
from app.models import (
    ExtractedField,
    LabObservation,
    LabReport,
    MedicineCatalog,
    Prescription,
    PrescriptionItem,
    User,
)
from app.services.datasets.eligibility import approved_clause
from app.services.laboratory.glossary import entry
from app.services.laboratory.parser import parse_lab_line
from app.services.laboratory.trend import build_trend
from app.services.laboratory.units import normalize_unit
from app.services.medicines.duplicates import review as dup_review
from app.services.prescriptions.matcher import match_candidates
from app.services.prescriptions.parser import parse_rx_line

router = APIRouter(prefix="/api/v1")
ACT = {"accept": "user_confirmed", "correct": "corrected_by_user", "reject": "rejected",
       "uncertain": "requires_review", "require_review": "requires_review"}

def _fields(db: Session, did: str):
    return db.scalars(select(ExtractedField).where(ExtractedField.document_id == did,
                      ExtractedField.verification_status != "rejected").order_by(ExtractedField.page)).all()

def _text(f: ExtractedField) -> str:
    return f.user_correction or f.raw_text

def _obs(o: LabObservation) -> dict:
    return {"id": o.id, "raw_name": o.raw_name, "analyte": o.analyte, "value": o.value, "comparator": o.comparator,
            "unit": o.unit_raw, "unit_norm": o.unit_norm, "reference_interval": o.ref_text or "not printed in report",
            "ref_low": o.ref_low, "ref_high": o.ref_high, "original_flag": o.flag_original,
            "problems": [p for p in o.problems.split(",") if p], "page": o.page, "bbox": json.loads(o.bbox),
            "source_field_id": o.source_field_id, "verification_status": o.verification_status}

@router.post("/documents/{did}/lab/parse", status_code=201)
def parse_lab(did: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    d = owned_doc(db, u, did)
    rep = db.scalar(select(LabReport).where(LabReport.document_id == did))
    if rep:
        if db.scalar(select(LabObservation.id).where(LabObservation.report_id == rep.id,
                     LabObservation.verification_status != "extracted_unreviewed").limit(1)):
            raise HTTPException(409, "Some observations are already reviewed; delete the report to re-parse")
        db.delete(rep); db.commit()
    rep = LabReport(document_id=did, profile_id=d.profile_id)
    db.add(rep); db.commit()
    n = 0
    for f in _fields(db, did):
        o = parse_lab_line(_text(f))
        if not o:
            continue
        db.add(LabObservation(report_id=rep.id, source_field_id=f.id, raw_name=o.raw_name, analyte=o.analyte,
                              value=o.value, comparator=o.comparator, unit_raw=o.unit_raw,
                              unit_norm=normalize_unit(o.unit_raw), ref_text=o.ref_text, ref_low=o.ref_low,
                              ref_high=o.ref_high, flag_original=o.flag_original, problems=",".join(o.problems),
                              page=f.page, bbox=f.bbox))
        n += 1
    db.commit()
    return {"report_id": rep.id, "observations": n}

@router.get("/documents/{did}/lab")
def get_lab(did: str, lang: str = "en", u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_doc(db, u, did)
    rep = db.scalar(select(LabReport).where(LabReport.document_id == did))
    if not rep:
        raise HTTPException(404, "No lab report parsed yet")
    rows = db.scalars(select(LabObservation).where(LabObservation.report_id == rep.id)).all()
    return {"report_id": rep.id, "observations": [{**_obs(o), "glossary": entry(o.analyte, lang)} for o in rows]}

class ObsReview(BaseModel):
    action: str
    corrected_value: float | None = None
    corrected_unit: str | None = None

@router.post("/lab/observations/{oid}/review")
def review_obs(oid: str, b: ObsReview, u: User = Depends(current_user), db: Session = Depends(get_db)):
    o = db.get(LabObservation, oid)
    if not o:
        raise HTTPException(404, "Observation not found")
    rep = db.get(LabReport, o.report_id); owned_doc(db, u, rep.document_id)
    if b.action not in ACT:
        raise HTTPException(422, f"action must be one of {sorted(ACT)}")
    if b.action == "accept" and (o.analyte is None or not o.unit_norm):
        raise HTTPException(409, "Analyte or unit not recognised; correct or mark for review instead")
    if b.action == "correct":
        if b.corrected_value is None and not b.corrected_unit:
            raise HTTPException(422, "corrected_value or corrected_unit required")
        if b.corrected_value is not None:
            o.value = b.corrected_value
        if b.corrected_unit:
            o.unit_raw, o.unit_norm = b.corrected_unit, normalize_unit(b.corrected_unit)
    o.verification_status = ACT[b.action]
    db.commit()
    audit(db, f"lab_{b.action}", u.id)
    return _obs(o)

@router.get("/profiles/{pid}/lab/trend")
def trend(pid: str, analyte: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_profile(db, u, pid)
    rows = db.execute(select(LabObservation, LabReport).join(LabReport, LabReport.id == LabObservation.report_id)
                      .where(LabReport.profile_id == pid, LabObservation.analyte == analyte)).all()
    pts = [{"id": o.id, "analyte": o.analyte, "unit_norm": o.unit_norm, "value": o.value, "date": r.report_date,
            "verification_status": o.verification_status, "ref_low": o.ref_low, "ref_high": o.ref_high} for o, r in rows]
    return build_trend(pts)

class LabMeta(BaseModel):
    report_date: str | None = None
    specimen: str | None = None

@router.put("/documents/{did}/lab/meta")
def lab_meta(did: str, b: LabMeta, u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_doc(db, u, did)
    rep = db.scalar(select(LabReport).where(LabReport.document_id == did))
    if not rep:
        raise HTTPException(404, "No lab report")
    if b.report_date is not None and not (len(b.report_date) == 10 and b.report_date[4] == "-" and b.report_date[7] == "-"):
        raise HTTPException(422, "report_date must be YYYY-MM-DD")
    rep.report_date, rep.specimen = b.report_date, b.specimen
    db.commit()
    return {"report_date": rep.report_date, "specimen": rep.specimen}

def _item(i: PrescriptionItem) -> dict:
    return {"id": i.id, "raw_text": i.raw_text, "name": i.name, "form": i.form, "strength": i.strength,
            "frequency_code": i.frequency_code, "slots": [s for s in i.slots.split(",") if s], "is_prn": i.is_prn,
            "duration_days": i.duration_days, "food_cue": i.food_cue, "catalog_id": i.catalog_id,
            "ingredients": i.ingredients, "ambiguities": [a for a in i.ambiguities.split(",") if a],
            "page": i.page, "bbox": json.loads(i.bbox), "source_field_id": i.source_field_id,
            "verification_status": i.verification_status,
            "note": "Candidate interpretation of printed shorthand. Confirm against the original."}

@router.post("/documents/{did}/prescription/parse", status_code=201)
def parse_rx(did: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    d = owned_doc(db, u, did)
    rx = db.scalar(select(Prescription).where(Prescription.document_id == did))
    if rx:
        if db.scalar(select(PrescriptionItem.id).where(PrescriptionItem.prescription_id == rx.id,
                     PrescriptionItem.verification_status != "extracted_unreviewed").limit(1)):
            raise HTTPException(409, "Some items are already reviewed; delete the prescription to re-parse")
        db.delete(rx); db.commit()
    rx = Prescription(document_id=did, profile_id=d.profile_id); db.add(rx); db.commit()
    n = 0
    for f in _fields(db, did):
        it = parse_rx_line(_text(f))
        if not it:
            continue
        db.add(PrescriptionItem(prescription_id=rx.id, source_field_id=f.id, raw_text=it.raw_text, name=it.name,
                                form=it.form, strength=it.strength, frequency_code=it.frequency_code,
                                slots=",".join(it.slots or []), is_prn=it.is_prn, duration_days=it.duration_days,
                                food_cue=it.food_cue, ambiguities=",".join(it.ambiguities), page=f.page, bbox=f.bbox))
        n += 1
    db.commit()
    return {"prescription_id": rx.id, "items": n}

@router.get("/documents/{did}/prescription")
def get_rx(did: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_doc(db, u, did)
    rx = db.scalar(select(Prescription).where(Prescription.document_id == did))
    if not rx:
        raise HTTPException(404, "No prescription parsed yet")
    items = db.scalars(select(PrescriptionItem).where(PrescriptionItem.prescription_id == rx.id)).all()
    return {"prescription_id": rx.id, "items": [_item(i) for i in items]}

def _owned_item(db, u, iid):
    i = db.get(PrescriptionItem, iid)
    if not i:
        raise HTTPException(404, "Item not found")
    rx = db.get(Prescription, i.prescription_id); owned_doc(db, u, rx.document_id)
    return i

@router.get("/prescription-items/{iid}/candidates")
def candidates(iid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    i = _owned_item(db, u, iid)
    if not i.name:
        return {"candidates": []}
    first = i.name.split()[0]
    rows = db.scalars(select(MedicineCatalog).where(MedicineCatalog.brand.ilike(f"{first}%"), approved_clause()).limit(200)).all()
    cat = [{"id": r.id, "brand": r.brand, "strength": r.strength_raw, "ingredients": r.ingredients,
            "manufacturer": r.manufacturer, "source": r.source_dataset, "jurisdiction": r.jurisdiction} for r in rows]
    return {"candidates": match_candidates(i.name, i.strength, cat),
            "note": "Possible matches only. Choose one yourself or leave unmatched."}

class ItemReview(BaseModel):
    action: str
    name: str | None = None
    strength: str | None = None
    frequency_code: str | None = None
    duration_days: int | None = None
    food_cue: str | None = None
    catalog_id: int | None = None

@router.post("/prescription-items/{iid}/review")
def review_item(iid: str, b: ItemReview, u: User = Depends(current_user), db: Session = Depends(get_db)):
    i = _owned_item(db, u, iid)
    if b.action not in ACT:
        raise HTTPException(422, f"action must be one of {sorted(ACT)}")
    if b.catalog_id is not None:
        c = db.scalar(select(MedicineCatalog).where(MedicineCatalog.id == b.catalog_id, approved_clause()))
        if not c:
            raise HTTPException(404, "Catalogue entry not found")
        i.catalog_id, i.ingredients = c.id, c.ingredients or None
    if b.action == "accept" and i.ambiguities:
        raise HTTPException(409, "Ambiguous or missing details. Correct them from the original document first.")
    if b.action == "correct":
        for k in ("name", "strength", "frequency_code", "duration_days", "food_cue"):
            v = getattr(b, k)
            if v is not None:
                setattr(i, k, v)
        if b.frequency_code:
            i.is_prn = b.frequency_code.upper() in ("SOS", "PRN")
        if b.frequency_code or b.duration_days:
            i.ambiguities = ",".join(a for a in i.ambiguities.split(",") if a and not (
                a.startswith(("frequency", "dose_pattern", "multiple_frequency")) and b.frequency_code
                or a == "duration_missing" and (b.duration_days or i.is_prn)))
    i.verification_status = ACT[b.action]
    db.commit()
    audit(db, f"rx_{b.action}", u.id)
    return _item(i)

@router.get("/profiles/{pid}/prescriptions/duplicates")
def duplicates(pid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned_profile(db, u, pid)
    rows = db.scalars(select(PrescriptionItem).join(Prescription, Prescription.id == PrescriptionItem.prescription_id)
                      .where(Prescription.profile_id == pid,
                             PrescriptionItem.verification_status.in_(["user_confirmed", "corrected_by_user"]))).all()
    return dup_review([{"item_id": r.id, "prescription_id": r.prescription_id, "name": r.name,
                        "ingredients": r.ingredients} for r in rows])
