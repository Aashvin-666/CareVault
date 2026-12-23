import csv
import hashlib
import io
import json
import re
import zipfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from sqlalchemy import delete, insert, select, text
from sqlalchemy.orm import Session

from app.models import DatasetImport, DatasetRegistry, MedicineCatalog
from app.services.datasets import audit as A
from app.services.datasets.eligibility import APPROVED_IDS_SQL
from app.services.datasets.governance import (
    CATALOG_ELIGIBLE,
    DATA,
    LICENCE_STATES,
    ZONE_FOR_STATE,
    can_enter_catalogue,
    classify_kind,
    ensure_dirs,
    find_archive,
    quarantine_reason,
    sha256_file,
)


def ensure_fts(db: Session) -> None:
    """FTS5 index over the NON-SENSITIVE medicine catalogue only."""
    exists = db.scalar(text(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='medicine_catalog_fts'"
    ))
    db.execute(text(
        "CREATE VIRTUAL TABLE IF NOT EXISTS medicine_catalog_fts "
        "USING fts5(brand, generic, ingredients, manufacturer)"
    ))
    if not exists:
        _rebuild_fts(db)
    db.commit()

def _rebuild_fts(db: Session) -> None:
    db.execute(text("DELETE FROM medicine_catalog_fts"))
    db.execute(text(
        "INSERT INTO medicine_catalog_fts(rowid, brand, generic, ingredients, manufacturer) "
        "SELECT id, brand, generic, ingredients, manufacturer FROM medicine_catalog"
    ))

def rebuild_fts(db: Session) -> None:
    ensure_fts(db)
    _rebuild_fts(db)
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
           "generated_at": datetime.now(UTC).isoformat()}
    (base / "reports" / "dataset_missing_archive.json").write_text(json.dumps(rep, indent=2))
    return rep

def _read_csv(data: bytes) -> list[dict]:
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig", errors="replace"))))

def _audit_json_records(data: bytes) -> list[dict]:
    try:
        payload = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return []
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if not isinstance(payload, dict):
        return []
    for key in ("licence_audit", "license_audit", "records", "entries", "datasets"):
        value = payload.get(key)
        if isinstance(value, list):
            return [row for row in value if isinstance(row, dict)]
        if isinstance(value, dict):
            if "licence_state" in value or "license_state" in value:
                return [value]
            return [
                {"file": file, **row}
                for file, row in value.items()
                if isinstance(row, dict)
            ]
    if "licence_state" in payload or "license_state" in payload:
        return [payload]
    return []

def _licences(z: zipfile.ZipFile) -> dict[str, dict]:
    entries = {}
    ambiguous = set()
    for info in safe_members(z):
        filename = PurePosixPath(info.filename).name.lower()
        is_legacy_csv = filename in {"licences.csv", "licenses.csv"}
        is_audit_file = (
            ("licence" in filename or "license" in filename)
            and ("audit" in filename or "registry" in filename or "manifest" in filename)
        )
        if not (is_legacy_csv or is_audit_file):
            continue
        if filename.endswith(".csv"):
            records = _read_csv(z.read(info))
        elif filename.endswith(".json"):
            records = _audit_json_records(z.read(info))
        else:
            continue
        for record in records:
            aliases = (
                record.get("archive_path"),
                record.get("dataset_path"),
                record.get("path"),
                record.get("file"),
                record.get("filename"),
                record.get("dataset_id"),
            )
            for alias in aliases:
                key = alias.strip().lower() if isinstance(alias, str) else ""
                if not key:
                    continue
                if key in entries and entries[key] != record:
                    ambiguous.add(key)
                else:
                    entries[key] = record
    for key in ambiguous:
        entries.pop(key, None)
    return entries

def _is_true(value: str | bool | None) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes"}

def _licence_state(record: dict, kind: str) -> tuple[str, str]:
    if not record:
        return "LICENSE_UNVERIFIED", "No matching licence audit record was found."
    requested = (record.get("licence_state") or record.get("license_state") or "").strip().upper()
    if requested not in LICENCE_STATES:
        return "LICENSE_UNVERIFIED", "The matching licence record has no recognized licence_state."
    if requested in CATALOG_ELIGIBLE or requested == "RESEARCH_ONLY":
        evidence = record.get("evidence_url") or record.get("evidence") or record.get("evidence_reference")
        reviewer = record.get("reviewed_by") or record.get("reviewer")
        reviewed_at = record.get("reviewed_at")
        if not evidence or not reviewer or not reviewed_at:
            return "LICENSE_UNVERIFIED", "The licence record lacks evidence, reviewer, or review date."
    if (
        kind == "nppa"
        and requested in CATALOG_ELIGIBLE
        and (
            not _is_true(record.get("provenance_verified"))
            or not _is_true(record.get("price_semantics_verified"))
        )
    ):
        return "LICENSE_UNVERIFIED", "NPPA provenance and price semantics are not both verified."
    return requested, ""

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
            ds_id = info.filename  # stable across archive versions; content changes are tracked by sha256
            lrow = lic.get(info.filename.lower()) or lic.get(name.lower()) or {}
            state, audit_issue = _licence_state(lrow, kind)
            reg = db.scalar(select(DatasetRegistry).where(DatasetRegistry.dataset_id == ds_id))
            if not reg:
                reg = DatasetRegistry(dataset_id=ds_id, kind=kind, source=lrow.get("source", ""), url=lrow.get("url", ""),
                                      retrieval_date=lrow.get("retrieval_date", ""), version=lrow.get("version", ""),
                                      file=info.filename, sha256=sha, licence_state=state)
                db.add(reg)
            elif reg.licence_state == "PROHIBITED":
                audit_issue = "A reviewer prohibited this file. Set it to PENDING_REVIEW before re-importing."
            elif state in CATALOG_ELIGIBLE or state == "RESEARCH_ONLY":
                reg.licence_state = state
            elif reg.licence_state in CATALOG_ELIGIBLE or reg.licence_state == "RESEARCH_ONLY":
                reg.licence_state = "LICENSE_UNVERIFIED"
            elif state in ("PENDING_REVIEW", "PROHIBITED"):
                reg.licence_state = state
            reg.sha256 = sha
            _supersede_legacy(db, ds_id, info.filename)
            reg.zone = (
                "quarantined"
                if kind == "nppa"
                else "synthetic"
                if kind in ("lab_requisition", "prescription_ocr") and reg.licence_state in CATALOG_ELIGIBLE
                else ZONE_FOR_STATE.get(reg.licence_state, "quarantined")
            )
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
                    rep["quarantine_reason"] = quarantine_reason(kind, reg.licence_state, audit_issue)
            else:
                status = "registered_file_only"
                if reg.zone == "quarantined":
                    rep["quarantine_reason"] = quarantine_reason(kind, reg.licence_state, audit_issue)
            rep["licence_state"] = reg.licence_state
            db.add(DatasetImport(dataset_id=ds_id, sha256=sha, status=status, imported_count=imported,
                                 rejected_count=rejected, report=json.dumps(rep)))
            db.commit()
            results.append({"file": info.filename, "kind": kind, "licence_state": reg.licence_state,
                            "zone": reg.zone, "status": status, "imported": imported, "rejected": rejected,
                            "quarantine_reason": rep.get("quarantine_reason", "")})
    rebuild_fts(db)
    out = {"status": "done", "archive_sha256": archive_sha, "files": results}
    (base / "reports" / f"dataset_import_{archive_sha[:12]}.json").write_text(json.dumps(out, indent=2))
    return out

def _load_catalogue(db: Session, rows: list[dict], ds_id: str, reg: DatasetRegistry) -> tuple[int, int]:
    imported = rejected = 0
    for start in range(0, len(rows), 5000):
        batch = []
        keys = set()
        for row in rows[start:start + 5000]:
            brand = A.pick(row, "brand")
            if not brand:
                rejected += 1
                continue
            key = A.norm_key(row, ds_id)
            if key in keys:
                rejected += 1
                continue
            keys.add(key)
            batch.append({
                "brand": brand,
                "generic": A.pick(row, "generic"),
                "ingredients": A.pick(row, "ingredients"),
                "strength_raw": A.pick(row, "strength"),
                "strength_norm": A.norm_strength(A.pick(row, "strength")),
                "form_raw": A.pick(row, "form"),
                "form_norm": A.norm_form(A.pick(row, "form")),
                "release_type": A.pick(row, "release_type"),
                "route": A.pick(row, "route"),
                "manufacturer": A.pick(row, "manufacturer"),
                "source_dataset": ds_id,
                "verification_date": reg.retrieval_date,
                "norm_key": key,
            })
        if not batch:
            continue
        existing = set(db.scalars(
            select(MedicineCatalog.norm_key).where(MedicineCatalog.norm_key.in_(keys))
        ))
        new_rows = [item for item in batch if item["norm_key"] not in existing]
        rejected += len(batch) - len(new_rows)
        if new_rows:
            db.execute(insert(MedicineCatalog), new_rows)
            imported += len(new_rows)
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
        "SELECT medicine_catalog_fts.rowid FROM medicine_catalog_fts "
        "JOIN medicine_catalog c ON c.id = medicine_catalog_fts.rowid "
        "WHERE medicine_catalog_fts MATCH :m "
        f"AND c.source_dataset IN ({APPROVED_IDS_SQL}) "
        "ORDER BY (lower(c.brand) = :exact) DESC, bm25(medicine_catalog_fts), medicine_catalog_fts.rowid "
        "LIMIT :l OFFSET :o"),
        {"m": match, "exact": q.strip().lower(), "l": limit, "o": offset})]
    total = db.execute(text(
        "SELECT count(*) FROM medicine_catalog_fts "
        "JOIN medicine_catalog c ON c.id = medicine_catalog_fts.rowid "
        "WHERE medicine_catalog_fts MATCH :m "
        f"AND c.source_dataset IN ({APPROVED_IDS_SQL})"
    ), {"m": match}).scalar()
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


def _supersede_legacy(db: Session, ds_id: str, filename: str) -> None:
    """Old '<8hex>:<file>' registry entries are hidden (zone 'superseded'), never deleted."""
    pattern = re.compile(r"[0-9a-f]{8}:" + re.escape(filename))
    for r in db.scalars(select(DatasetRegistry).where(DatasetRegistry.dataset_id != ds_id)):
        if pattern.fullmatch(r.dataset_id):
            r.zone = "superseded"


def purge_superseded(db: Session) -> dict:
    ids = list(db.scalars(select(DatasetRegistry.dataset_id).where(DatasetRegistry.zone == "superseded")))
    deleted = 0
    for i in ids:
        deleted += db.execute(delete(MedicineCatalog).where(MedicineCatalog.source_dataset == i)).rowcount
    db.commit()
    rebuild_fts(db)
    return {"datasets": len(ids), "rows_deleted": deleted}
