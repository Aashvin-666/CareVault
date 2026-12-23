import hashlib
from pathlib import Path

from app.core.config import ROOT

ZONES = ["raw", "approved", "research_only", "quarantined", "synthetic", "processed",
         "annotations", "ground_truth", "provenance", "imports", "reports"]
LICENCE_STATES = ["VERIFIED_APPROVED", "VERIFIED_RESTRICTED", "RESEARCH_ONLY",
                  "LICENSE_UNVERIFIED", "PROHIBITED", "PENDING_REVIEW"]
CATALOG_ELIGIBLE = {"VERIFIED_APPROVED", "VERIFIED_RESTRICTED"}
ZONE_FOR_STATE = {"VERIFIED_APPROVED": "approved", "VERIFIED_RESTRICTED": "approved",
                  "RESEARCH_ONLY": "research_only", "LICENSE_UNVERIFIED": "quarantined",
                  "PROHIBITED": "quarantined", "PENDING_REVIEW": "quarantined"}
DATA = ROOT / "data"

def ensure_dirs(base: Path = DATA) -> None:
    for z in ZONES:
        (base / z).mkdir(parents=True, exist_ok=True)

def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def find_archive(extra: list[Path] | None = None, name: str = "MedPlain_Datasets.zip") -> Path | None:
    import os
    cfg = os.environ.get("MEDPLAIN_DATASET_ZIP")
    cands = ([Path(cfg)] if cfg else []) + (extra or [])
    for c in cands:
        if c.is_file():
            return c
    for base in (ROOT, ROOT.parent, DATA / "imports"):
        if base.exists():
            hit = next(base.rglob(name), None) if base != ROOT.parent else (base / name if (base / name).is_file() else None)
            if hit:
                return hit
    return None

def can_enter_catalogue(state: str, kind: str) -> bool:
    """Only licence-approved, non-NPPA, non-synthetic data may enter the medicine catalogue."""
    return state in CATALOG_ELIGIBLE and kind == "catalogue"

def quarantine_reason(kind: str, state: str, audit_issue: str = "") -> str:
    if kind == "nppa":
        return "NPPA-attributed data lacks independently verified official-record provenance and price semantics; it is excluded from clinical and price queries."
    if state == "PENDING_REVIEW":
        return "Licence and provenance review is pending."
    if state == "PROHIBITED":
        return "The licence review prohibits use of this file."
    if audit_issue:
        return audit_issue
    if state == "LICENSE_UNVERIFIED":
        return "No matching licence audit with review evidence was found; the file remains quarantined."
    return "This dataset is not approved for its requested use."

def classify_kind(name: str) -> str:
    n = name.lower()
    if ("licen" in n and any(k in n for k in ("audit", "registry", "manifest"))) or n.endswith(("licences.csv", "licenses.csv")):
        return "licence_registry"
    if "nppa" in n:
        return "nppa"
    if "requisition" in n:
        return "lab_requisition"
    if any(k in n for k in ("lab_report", "lab-report", "laboratory_report", "laboratory-report")):
        return "lab_report_ocr"
    if "handwrit" in n:
        return "handwriting"
    if any(k in n for k in ("prescription", "annotation", "ocr")):
        return "prescription_ocr"
    if any(k in n for k in ("catalog", "medicine", "drug", "brand")):
        return "catalogue"
    if "licen" in n:
        return "licence_registry"
    return "unknown"
