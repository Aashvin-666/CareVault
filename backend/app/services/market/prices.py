PRICE_TYPES = {"NPPA_CEILING": "NPPA ceiling price", "MRP": "Printed MRP", "RETAIL": "Retail / observed price",
               "PMBJP": "Janaushadhi programme price", "KMSCL": "KMSCL/Karunya programme price",
               "NEETHI": "Consumerfed/Neethi programme price"}
OFFICIAL_SOURCES = {"NPPA", "PMBJP", "KMSCL", "CONSUMERFED", "CDSCO"}
ADAPTERS = [
    {"id": s, "status": "unavailable",
     "message": "No automated importer is configured. Use manual import with the source document and date."}
    for s in ("NPPA", "PMBJP", "KMSCL", "CONSUMERFED_NEETHI", "CDSCO")]

def label(snap: dict) -> str:
    """'Official' requires: an official source, a source URL or document reference, and explicit verification."""
    if (snap.get("verification_state") == "verified" and (snap.get("source") or "").upper() in OFFICIAL_SOURCES
            and (snap.get("source_ref") or "").strip()):
        return "Official source, verified by you"
    return "Unverified"

def validate(s: dict) -> str | None:
    if s.get("price_type") not in PRICE_TYPES:
        return "invalid_price_type"
    for k in ("product", "dosage_form", "strength", "pack_size", "manufacturer", "source", "effective_date"):
        if not (s.get(k) or "").strip():
            return f"missing_{k}"
    try:
        if float(s["amount"]) <= 0:
            return "invalid_amount"
    except (KeyError, ValueError, TypeError):
        return "invalid_amount"
    return None
