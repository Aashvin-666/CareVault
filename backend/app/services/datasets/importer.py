import csv
import hashlib
import io
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import DatasetImport, DatasetRegistry, MedicineCatalog
from app.services.datasets import audit as A
from app.services.datasets.governance import (
    DATA,
    ZONE_FOR_STATE,
    can_enter_catalogue,
    classify_kind,
    ensure_dirs,
    find_archive,
    sha256_file,
)


def ensure_fts(db: Session) -> None:
    """FTS5 index over the NON-SENSITIVE medicine catalogue only."""
    db.execute(text("CREATE VIRTUAL TABLE IF NOT EXISTS medicine_fts USING fts5(brand, generic, ingredients, manufacturer)"))
    db.commit()

def safe_members(z: zipfile.ZipFile):
    for info in z.infolist():
        p = PurePosixPath(info.filename)
        if info.is_dir() or p.is_absolute() or ".." in p.parts:
            continue
        yield info

def missing_archive_report(base: Path = DATA) -> dict:
    ensure_dirs(base)
    rep = {"status": "archive_missing", "searched": ["MEDPLAIN_DATASET_ZIP", "workspace", "data/imports"],
           "message": "MedPlain_Datasets.zip not found. Framework is ready; place the file in data/imports/ and re-run.",
           "generated_at": datetime.now(timezone.utc).isoformat()}
    (base / "reports" / "dataset_missing_archive.json").write_text(json.dumps(rep, indent=2))
    return rep

def _read_csv(data: bytes) -> list[dict]:
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig", errors="replace"))))

def _licences(z: zipfile.ZipFile) -> dict[str, dict]:
    out = {}
    for info in safe_members(z):
        if "licen" in info.filename.lower() and info.filename.lower().endswith(".csv"):
            for r in _read_csv(z.read(info)):
                key = (r.get("dataset_id") or r.get("file") or "").strip().lower()
                if key:
                    out[key] = r
    return out

def import_archive(db: Session, zip_path: Path | None = None, base: Path = DATA) -> dict:
    ensure_dirs(base); ensure_fts(db)
    zip_path = zip_path or find_archive()
    if not zip_path:
        return missing_archive_report(base)
    archive_sha = sha256_file(zip_path)
    results = []
    with zipfile.ZipFile(zip_path) as z:
        lic = _licences(z)
        for info in safe_members(z):
            name = PurePosixPath(info.filename).name
            raw = z.read(info)
            sha = hashlib.sha256(raw).hexdigest()
            raw_path = base / "raw" / f"{archive_sha[:12]}_{sha}_{name}"
            if not raw_path.exists():
                raw_path.write_bytes(raw)  # raw is write-once, never mutated
            kind = classify_kind(info.filename)
            if kind == "licence_registry":
                continue
            ds_id = f"{archive_sha[:8]}:{info.filename}"
            lrow = lic.get(info.filename.lower()) or lic.get(name.lower()) or {}
            state = (lrow.get("licence_state") or "LICENSE_UNVERIFIED").strip().upper()
            if kind == "nppa":
                state = "LICENSE_UNVERIFIED" if state in ("VERIFIED_APPROVED", "VERIFIED_RESTRICTED") and not lrow.get("provenance_verified") else state
            reg = db.scalar(select(DatasetRegistry).where(DatasetRegistry.dataset_id == ds_id))
            if not reg:
                reg = DatasetRegistry(dataset_id=ds_id, kind=kind, source=lrow.get("source", ""), url=lrow.get("url", ""),
                                      retrieval_date=lrow.get("retrieval_date", ""), version=lrow.get("version", ""),
                                      file=info.filename, sha256=sha, licence_state=state)
                db.add(reg)
            reg.zone = "quarantined" if kind == "nppa" else ("synthetic" if kind in ("lab_requisition", "prescription_ocr") and state not in ("PROHIBITED",) else ZONE_FOR_STATE.get(reg.licence_state, "quarantined"))
            db.commit()
            if db.scalar(select(DatasetImport).where(DatasetImport.dataset_id == ds_id, DatasetImport.sha256 == sha)):
                results.append({"file": info.filename, "status": "already_imported"}); continue
            rep, imported, rejected = {}, 0, 0
            if name.lower().endswith(".csv"):
                rows = _read_csv(raw)
                rep = A.catalogue_audit(rows, ds_id) if kind == "catalogue" else A.audit_rows(rows)
                if can_enter_catalogue(reg.licence_state, kind):
                    imported, rejected = _load_catalogue(db, rows, ds_id, reg)
                    status = "imported"
                else:
                    status = "held_not_imported"
                    rep["reason"] = f"kind={kind}, licence_state={reg.licence_state}: not eligible for the medicine catalogue"
            else:
                status = "registered_file_only"
            db.add(DatasetImport(dataset_id=ds_id, sha256=sha, status=status, imported_count=imported,
                                 rejected_count=rejected, report=json.dumps(rep)))
            db.commit()
            results.append({"file": info.filename, "kind": kind, "licence_state": reg.licence_state,
                            "status": status, "imported": imported, "rejected": rejected})
    out = {"status": "done", "archive_sha256": archive_sha, "files": results}
    (base / "reports" / f"dataset_import_{archive_sha[:12]}.json").write_text(json.dumps(out, indent=2))
    return out

def _load_catalogue(db: Session, rows: list[dict], ds_id: str, reg: DatasetRegistry) -> tuple[int, int]:
    imported = rejected = 0
    seen = {k for (k,) in db.execute(select(MedicineCatalog.norm_key).where(MedicineCatalog.source_dataset == ds_id))}
    for r in rows:
        brand = A.pick(r, "brand")
        if not brand:
            rejected += 1; continue
        key = A.norm_key(r, ds_id)
        if key in seen:
            rejected += 1; continue
        seen.add(key)
        row = MedicineCatalog(brand=brand, generic=A.pick(r, "generic"), ingredients=A.pick(r, "ingredients"),
                              strength_raw=A.pick(r, "strength"), strength_norm=A.norm_strength(A.pick(r, "strength")),
                              form_raw=A.pick(r, "form"), form_norm=A.norm_form(A.pick(r, "form")),
                              release_type=A.pick(r, "release_type"), route=A.pick(r, "route"),
                              manufacturer=A.pick(r, "manufacturer"), source_dataset=ds_id,
                              verification_date=reg.retrieval_date, norm_key=key)
        db.add(row); db.flush()
        db.execute(text("INSERT INTO medicine_fts(rowid, brand, generic, ingredients, manufacturer) VALUES (:i,:b,:g,:n,:m)"),
                   {"i": row.id, "b": row.brand, "g": row.generic, "n": row.ingredients, "m": row.manufacturer})
        imported += 1
        if imported % 5000 == 0:
            db.commit()
    db.commit()
    return imported, rejected

def search_medicines(db: Session, q: str, limit: int = 20, offset: int = 0) -> dict:
    """Exact brand match first, then FTS5 prefix matches. FTS hits are candidates, never auto-merged."""
    limit = max(1, min(limit, 50)); offset = max(0, offset)
    toks = ["".join(ch for ch in t if ch.isalnum()) for t in q.split()]
    toks = [t for t in toks if t]
    if not toks:
        return {"items": [], "total": 0, "limit": limit, "offset": offset}
    ensure_fts(db)
    match = " ".join(f'"{t}"*' for t in toks)
    ids = [r[0] for r in db.execute(text(
        "SELECT medicine_fts.rowid FROM medicine_fts JOIN medicine_catalog c ON c.id = medicine_fts.rowid "
        "WHERE medicine_fts MATCH :m ORDER BY (lower(c.brand) = :exact) DESC, bm25(medicine_fts) LIMIT :l OFFSET :o"),
        {"m": match, "exact": q.strip().lower(), "l": limit, "o": offset})]
    total = db.execute(text("SELECT count(*) FROM medicine_fts WHERE medicine_fts MATCH :m"), {"m": match}).scalar()
    rows = {r.id: r for r in db.scalars(select(MedicineCatalog).where(MedicineCatalog.id.in_(ids)))} if ids else {}
    items = []
    for i in ids:
        r = rows[i]
        items.append({"id": r.id, "brand": r.brand, "generic": r.generic, "ingredients": r.ingredients,
                      "strength": r.strength_raw, "form": r.form_raw, "manufacturer": r.manufacturer,
                      "source": r.source_dataset, "jurisdiction": r.jurisdiction,
                      "verification_date": r.verification_date or "unavailable",
                      "match_type": "exact" if r.brand.lower() == q.strip().lower() else "candidate"})
    return {"items": items, "total": total, "limit": limit, "offset": offset}
