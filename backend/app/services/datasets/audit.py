import hashlib
import re
from collections import Counter

ALIASES = {
    "brand": ["brand", "brand_name", "name", "medicine_name", "product_name"],
    "generic": ["generic", "generic_name"],
    "ingredients": ["ingredients", "active_ingredients", "composition", "salts", "salt_composition"],
    "strength": ["strength", "dose_strength"],
    "form": ["form", "dosage_form", "type"],
    "manufacturer": ["manufacturer", "company", "marketer", "mfr"],
    "route": ["route"],
    "release_type": ["release_type", "release"],
}
FORMS = {"tab": "tablet", "tabs": "tablet", "tablet": "tablet", "tablets": "tablet", "cap": "capsule",
         "caps": "capsule", "capsule": "capsule", "syp": "syrup", "syrup": "syrup", "susp": "suspension",
         "suspension": "suspension", "inj": "injection", "injection": "injection", "oint": "ointment",
         "ointment": "ointment", "cream": "cream", "drops": "drops", "gel": "gel", "powder": "powder"}

def pick(row: dict, field: str) -> str:
    low = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
    for a in ALIASES[field]:
        if low.get(a):
            return low[a]
    return ""

def norm_strength(s: str) -> str:
    s = s.lower().replace("µg", "mcg").replace("μg", "mcg")
    s = re.sub(r"(\d)\s*(mg|mcg|g|ml|iu|%)", r"\1 \2", s)
    return re.sub(r"\s+", " ", s).strip()

def norm_form(s: str) -> str:
    k = re.sub(r"[^a-z]", "", s.lower().split(".")[0] if s.lower().startswith(("tab.", "cap.")) else s.lower())
    return FORMS.get(k, s.strip().lower())

def norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower())

def norm_key(row: dict, dataset_id: str) -> str:
    parts = [pick(row, "brand"), pick(row, "ingredients") or pick(row, "generic"),
             norm_strength(pick(row, "strength")), norm_form(pick(row, "form")), pick(row, "manufacturer")]
    return hashlib.sha256((dataset_id + "|" + "|".join(norm_text(p) for p in parts)).encode()).hexdigest()

def audit_rows(rows: list[dict]) -> dict:
    """Audit only: never drops rows. Exact duplicates are reported for human review."""
    if not rows:
        return {"rows": 0, "columns": [], "missing": {}, "exact_duplicate_rows": 0}
    cols = list(rows[0].keys())
    missing = {c: sum(1 for r in rows if not (r.get(c) or "").strip()) for c in cols}
    counts = Counter(tuple((r.get(c) or "") for c in cols) for r in rows)
    dup = sum(n - 1 for n in counts.values() if n > 1)
    return {"rows": len(rows), "columns": cols, "missing": missing, "exact_duplicate_rows": dup,
            "duplicate_groups": sum(1 for n in counts.values() if n > 1),
            "note": "Duplicates are reported, not deleted. Repeated words or medicines may be legitimate."}

def catalogue_audit(rows: list[dict], dataset_id: str) -> dict:
    base = audit_rows(rows)
    keys = Counter(norm_key(r, dataset_id) for r in rows)
    forms = Counter(norm_form(pick(r, "form")) for r in rows if pick(r, "form"))
    unmapped = sorted({k for k, v in forms.items() if k not in set(FORMS.values())})[:50]
    base.update({"normalized_duplicate_keys": sum(n - 1 for n in keys.values() if n > 1),
                 "no_brand": sum(1 for r in rows if not pick(r, "brand")),
                 "no_strength": sum(1 for r in rows if not pick(r, "strength")),
                 "unmapped_forms_sample": unmapped})
    return base
