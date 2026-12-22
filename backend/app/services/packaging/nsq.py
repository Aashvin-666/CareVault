import re


def n(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())

def match_notices(product: str | None, manufacturer: str | None, batch: str | None, notices: list[dict]) -> dict:
    """A notice applies ONLY when product, manufacturer and batch all match exactly (normalised).
    Same product with another batch is reported as 'batch_not_listed', never as an alert."""
    if not (n(product) and n(manufacturer) and n(batch)):
        return {"status": "insufficient_data", "matches": [],
                "message": "Product, manufacturer and batch are all needed to check notices."}
    exact = [x for x in notices if n(x["product"]) == n(product) and n(x["manufacturer"]) == n(manufacturer) and n(x["batch"]) == n(batch)]
    if exact:
        return {"status": "listed", "matches": exact, "message": "This exact product, manufacturer and batch appears in an imported notice. Contact your pharmacist or doctor."}
    same = [x for x in notices if n(x["product"]) == n(product) and n(x["manufacturer"]) == n(manufacturer)]
    return {"status": "batch_not_listed" if same else "not_listed", "matches": [],
            "message": ("Other batches of this product appear in imported notices; this batch is not listed. " if same else "") +
                       "Not being listed in the notices you imported does not mean the medicine is safe or genuine."}

def validate_row(r: dict) -> str | None:
    for k in ("product", "manufacturer", "batch"):
        if not (r.get(k) or "").strip():
            return f"missing_{k}"
    return None
