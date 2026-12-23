import json
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.deps import current_user
from app.core.audit import audit
from app.database.session import get_db
from app.models import DatasetImport, DatasetRegistry, MedicineCatalog, User
from app.services.datasets.eligibility import approved_clause
from app.services.datasets.governance import (
    CATALOG_ELIGIBLE,
    LICENCE_STATES,
    ZONE_FOR_STATE,
    find_archive,
    quarantine_reason,
)
from app.services.datasets.importer import import_archive, purge_superseded, search_medicines

router = APIRouter(prefix="/api/v1")

@router.get("/datasets")
def list_datasets(u: User = Depends(current_user), db: Session = Depends(get_db)):
    archive = find_archive()
    regs = db.scalars(select(DatasetRegistry).where(DatasetRegistry.zone != "superseded")
                      .order_by(DatasetRegistry.dataset_id)).all()
    row_counts = dict(db.execute(select(MedicineCatalog.source_dataset, func.count())
                                 .group_by(MedicineCatalog.source_dataset)).all())
    latest_imports = {}
    for imported in db.scalars(select(DatasetImport).order_by(DatasetImport.created_at.desc())):
        latest_imports.setdefault(imported.dataset_id, imported)
    zone_counts = Counter(reg.zone for reg in regs)
    datasets = []
    for reg in regs:
        latest = latest_imports.get(reg.dataset_id)
        report = json.loads(latest.report or "{}") if latest else {}
        reason = ""
        if reg.zone == "quarantined":
            if report.get("licence_state") == reg.licence_state:
                reason = report.get("quarantine_reason", "")
            if not reason:
                reason = quarantine_reason(reg.kind, reg.licence_state)
        datasets.append({
            "dataset_id": reg.dataset_id,
            "kind": reg.kind,
            "licence_state": reg.licence_state,
            "zone": reg.zone,
            "source": reg.source,
            "sha256": reg.sha256,
            "file": reg.file,
            "source_rows": report.get("rows"),
            "catalogue_rows": row_counts.get(reg.dataset_id, 0),
            "imported_rows": latest.imported_count if latest else 0,
            "latest_import_status": latest.status if latest else "",
            "quarantine_reason": reason,
        })
    total = db.scalar(select(func.count(MedicineCatalog.id))) or 0
    live = db.scalar(select(func.count(MedicineCatalog.id)).where(approved_clause())) or 0
    return {"archive_found": bool(archive), "catalogue_rows": live, "hidden_rows": total - live,
            "zone_counts": dict(zone_counts), "datasets": datasets}

@router.post("/datasets/import")
def run_import(u: User = Depends(current_user), db: Session = Depends(get_db)):
    out = import_archive(db)
    audit(db, "dataset_import", u.id, out.get("status", ""))
    return out

class LicenceIn(BaseModel):
    licence_state: str
    confirm: bool = False

@router.patch("/datasets/{reg_id:path}/licence")
def set_licence(reg_id: str, body: LicenceIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.licence_state not in LICENCE_STATES:
        raise HTTPException(422, f"licence_state must be one of {LICENCE_STATES}")
    r = db.scalar(select(DatasetRegistry).where(DatasetRegistry.dataset_id == reg_id))
    if not r:
        raise HTTPException(404, "Dataset not found")
    if body.licence_state in ("VERIFIED_APPROVED", "VERIFIED_RESTRICTED", "RESEARCH_ONLY"):
        raise HTTPException(409, "Licence promotions require a matching reviewed licence audit record and re-import")
    rows = db.scalar(select(func.count(MedicineCatalog.id)).where(MedicineCatalog.source_dataset == reg_id)) or 0
    was_live = r.licence_state in CATALOG_ELIGIBLE and r.zone == "approved"
    if was_live and rows and not body.confirm:
        raise HTTPException(409, f"This hides {rows} catalogue rows from search and medicine matching. Resend with confirm=true.")
    r.licence_state = body.licence_state
    r.zone = ZONE_FOR_STATE[body.licence_state]
    db.commit()
    audit(db, "dataset_licence_set", u.id, body.licence_state)
    return {"dataset_id": r.dataset_id, "licence_state": r.licence_state, "zone": r.zone,
            "catalogue_rows_hidden": rows if was_live else 0}

@router.post("/datasets/purge-superseded")
def purge(u: User = Depends(current_user), db: Session = Depends(get_db)):
    out = purge_superseded(db)
    audit(db, "dataset_purge_superseded", u.id, str(out["rows_deleted"]))
    return out

@router.get("/datasets/{reg_id:path}/imports")
def imports(reg_id: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(DatasetImport).where(DatasetImport.dataset_id == reg_id).order_by(DatasetImport.created_at.desc())).all()
    return [{"status": i.status, "imported": i.imported_count, "rejected": i.rejected_count, "report": json.loads(i.report)} for i in rows]

@router.get("/medicines/search")
def medicines(q: str, limit: int = 20, offset: int = 0, u: User = Depends(current_user), db: Session = Depends(get_db)):
    return search_medicines(db, q, limit, offset)
