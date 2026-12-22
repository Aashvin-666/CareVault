import json
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.auth.deps import current_user
from app.core.audit import audit
from app.database.session import get_db
from app.models import DatasetImport, DatasetRegistry, MedicineCatalog, User
from app.services.datasets.governance import LICENCE_STATES, ZONE_FOR_STATE, find_archive
from app.services.datasets.importer import import_archive, search_medicines

router = APIRouter(prefix="/api/v1")

@router.get("/datasets")
def list_datasets(u: User = Depends(current_user), db: Session = Depends(get_db)):
    archive = find_archive()
    regs = db.scalars(select(DatasetRegistry).order_by(DatasetRegistry.dataset_id)).all()
    return {"archive_found": bool(archive), "catalogue_rows": db.scalar(select(func.count(MedicineCatalog.id))),
            "datasets": [{"dataset_id": r.dataset_id, "kind": r.kind, "licence_state": r.licence_state, "zone": r.zone,
                          "source": r.source, "sha256": r.sha256, "file": r.file} for r in regs]}

@router.post("/datasets/import")
def run_import(u: User = Depends(current_user), db: Session = Depends(get_db)):
    out = import_archive(db)
    audit(db, "dataset_import", u.id, out.get("status", ""))
    return out

class LicenceIn(BaseModel):
    licence_state: str

@router.patch("/datasets/{reg_id:path}/licence")
def set_licence(reg_id: str, body: LicenceIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.licence_state not in LICENCE_STATES:
        raise HTTPException(422, f"licence_state must be one of {LICENCE_STATES}")
    r = db.scalar(select(DatasetRegistry).where(DatasetRegistry.dataset_id == reg_id))
    if not r:
        raise HTTPException(404, "Dataset not found")
    if r.kind == "nppa" and body.licence_state in ("VERIFIED_APPROVED", "VERIFIED_RESTRICTED"):
        raise HTTPException(409, "NPPA-attributed data stays quarantined until provenance and price semantics are verified")
    r.licence_state = body.licence_state
    r.zone = ZONE_FOR_STATE[body.licence_state]
    db.commit()
    audit(db, "dataset_licence_set", u.id, body.licence_state)
    return {"dataset_id": r.dataset_id, "licence_state": r.licence_state, "zone": r.zone}

@router.get("/datasets/{reg_id:path}/imports")
def imports(reg_id: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(DatasetImport).where(DatasetImport.dataset_id == reg_id).order_by(DatasetImport.created_at.desc())).all()
    return [{"status": i.status, "imported": i.imported_count, "rejected": i.rejected_count, "report": json.loads(i.report)} for i in rows]

@router.get("/medicines/search")
def medicines(q: str, limit: int = 20, offset: int = 0, u: User = Depends(current_user), db: Session = Depends(get_db)):
    return search_medicines(db, q, limit, offset)
