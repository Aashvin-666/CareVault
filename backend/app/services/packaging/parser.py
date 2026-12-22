import calendar
import re
from datetime import date

MON = {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}

def _norm_month_year(s: str) -> str | None:
    s = s.strip().replace(".", "")
    if m := re.fullmatch(r"(\d{1,2})[/\-](\d{4}|\d{2})", s):
        mo, y = int(m.group(1)), int(m.group(2))
    elif m := re.fullmatch(r"([A-Za-z]{3})[A-Za-z]*[\s/\-]*(\d{4}|\d{2})", s):
        mo, y = MON.get(m.group(1).lower(), 0), int(m.group(2))
    else:
        return None
    y = y + 2000 if y < 100 else y
    if not 1 <= mo <= 12:
        return None
    return date(y, mo, calendar.monthrange(y, mo)[1]).isoformat()

PAT = {
    "batch": re.compile(r"(?:\bB\.?\s*No\.?|Batch(?:\s*(?:No|Number))?\.?|\bLot)\s*[:.\-]?\s*([A-Z0-9][A-Z0-9\-/]{2,19})", re.IGNORECASE),
    "mfg": re.compile(r"(?:Mfg\.?|Mfd\.?|Manufactur\w*)\s*(?:Date|Dt\.?)?\s*[:.\-]?\s*(\d{1,2}[/\-]\d{2,4}|[A-Za-z]{3}[A-Za-z]*\.?[\s/\-]*\d{2,4})", re.IGNORECASE),
    "expiry": re.compile(r"Exp(?:iry|\.)?\s*(?:Date|Dt\.?)?\s*[:.\-]?\s*(\d{1,2}[/\-]\d{2,4}|[A-Za-z]{3}[A-Za-z]*\.?[\s/\-]*\d{2,4})", re.IGNORECASE),
    "mrp": re.compile(r"M\.?R\.?P\.?\s*(?:Rs\.?|INR|₹)?\s*[:.\-]?\s*(?:Rs\.?|₹)?\s*(\d+(?:\.\d{1,2})?)", re.IGNORECASE),
    "manufacturer": re.compile(r"(?:Manufactured|Mfd\.?|Marketed)\s*by\s*[:.\-]?\s*(.{3,80})", re.IGNORECASE),
    "strength": re.compile(r"(\d+(?:\.\d+)?)\s*(mg|mcg|g|ml|iu)\b", re.IGNORECASE),
}

def parse_packaging(text: str) -> dict:
    """Candidate fields only. Absent fields are 'unavailable', never guessed."""
    out = {k: {"raw": None, "value": None, "status": "unavailable"} for k in
           ["product", "strength", "batch", "mfg", "expiry", "mrp", "manufacturer"]}
    for key in ("batch", "mfg", "expiry", "mrp", "manufacturer", "strength"):
        m = PAT[key].search(text)
        if not m:
            continue
        raw = m.group(0).strip() if key != "strength" else m.group(0)
        val = m.group(1).strip() if key != "strength" else f"{m.group(1)} {m.group(2).lower()}"
        if key in ("mfg", "expiry"):
            val = _norm_month_year(m.group(1)) or None
        if key == "batch":
            val = m.group(1).upper()
        out[key] = {"raw": raw, "value": val, "status": "extracted_unreviewed" if val else "requires_review"}
    for ln in text.splitlines():
        ln = ln.strip()
        if len(ln) > 3 and ln[0].isalpha() and not re.search(r"batch|mfg|mfd|exp|mrp|manufactured|marketed|b\.?no", ln, re.IGNORECASE):
            out["product"] = {"raw": ln, "value": ln, "status": "extracted_unreviewed"}
            break
    return out

def parse_payload(payload: str) -> dict:
    d = {}
    for key, pat in (("batch", r"(?:batch|lot|b\.?no)\s*[=:]\s*([A-Za-z0-9\-/]+)"), ("expiry", r"(?:exp|expiry)\s*[=:]\s*([0-9A-Za-z/\-]+)")):
        if m := re.search(pat, payload, re.IGNORECASE):
            d[key] = m.group(1)
    if m := re.search(r"\(10\)([A-Za-z0-9\-/]+)", payload):
        d.setdefault("batch", m.group(1))
    return d

def diff_payload(payload: str, fields: dict) -> dict:
    """Preserves the raw payload and compares only what can be compared."""
    parsed = parse_payload(payload)
    out = {}
    for k in ("batch", "expiry"):
        printed = fields.get(k, {}).get("value")
        coded = parsed.get(k)
        if not printed or not coded:
            out[k] = "not_comparable"
        elif k == "batch":
            out[k] = "match" if re.sub(r"[\s\-/]", "", printed).upper() == re.sub(r"[\s\-/]", "", coded).upper() else "mismatch"
        else:
            out[k] = "match" if _norm_month_year(coded) == printed else "not_comparable"
    return {"raw_payload": payload, "parsed": parsed, "comparison": out,
            "note": "A QR or barcode is not proof of authenticity, and a missing code does not mean a medicine is counterfeit. "
                    "A mismatch means the printed text and the code differ; ask the pharmacist."}

def decode_codes(image_bytes: bytes) -> dict:
    try:
        import io

        from PIL import Image
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    except (OSError, SyntaxError, ValueError):
        return {"available": True, "codes": [], "error": "unreadable_image"}
    try:
        import zxingcpp
        return {"available": True, "engine": "zxing-cpp", "codes": [{"format": str(r.format), "text": r.text} for r in zxingcpp.read_barcodes(img)]}
    except ImportError:
        pass
    try:
        from pyzbar.pyzbar import decode
        return {"available": True, "engine": "pyzbar", "codes": [{"format": d.type, "text": d.data.decode("utf-8", "replace")} for d in decode(img)]}
    except ImportError:
        return {"available": False, "codes": [], "reason": "Install zxing-cpp or pyzbar to decode QR/barcodes. This is optional."}
