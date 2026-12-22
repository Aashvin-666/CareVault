import re
from dataclasses import dataclass, field

FREQ = {"od": ("once daily", False), "qd": ("once daily", False), "bd": ("twice daily", False), "bid": ("twice daily", False),
        "tds": ("three times daily", False), "tid": ("three times daily", False), "qid": ("four times daily", False),
        "hs": ("at bedtime", False), "sos": ("only if needed", True), "prn": ("only if needed", True)}
SLOTS = ["morning", "noon", "night"]
FORMS = {"tab": "tablet", "tablet": "tablet", "cap": "capsule", "capsule": "capsule", "syp": "syrup", "syrup": "syrup",
         "inj": "injection", "oint": "ointment", "susp": "suspension", "drops": "drops", "gel": "gel", "cream": "cream"}
STRENGTH = re.compile(r"(\d+(?:\.\d+)?)\s*(mg|mcg|µg|g|ml|iu|%)\b", re.IGNORECASE)
PATTERN = re.compile(r"(?<![\d./])([0-9½¼¾.]+)\s*-\s*([0-9½¼¾.]+)\s*-\s*([0-9½¼¾.]+)(?:\s*-\s*([0-9½¼¾.]+))?(?![\d./])")
DURATION = re.compile(r"(?:x|for)\s*(\d+)\s*(d|day|days|w|wk|wks|week|weeks|m|month|months)\b", re.IGNORECASE)
PREFIX = re.compile(r"^\s*(?:\d+[.)]\s*)?(tab|tablet|cap|capsule|syp|syrup|inj|oint|susp|drops|gel|cream)\.?\s+", re.IGNORECASE)

@dataclass
class RxItem:
    raw_text: str
    form: str | None = None
    name: str | None = None
    strength: str | None = None
    frequency_code: str | None = None
    frequency_text: str | None = None
    slots: list[str] | None = None
    is_prn: bool = False
    duration_days: int | None = None
    food_cue: str | None = None
    ambiguities: list[str] = field(default_factory=list)
    status: str = "candidate_requires_confirmation"

def parse_rx_line(text: str) -> RxItem | None:
    t = " ".join(text.split())
    pm = PREFIX.match(t)
    sm = STRENGTH.search(t)
    if not pm and not sm:
        return None
    item = RxItem(raw_text=text)
    body = t
    if pm:
        item.form = FORMS[pm.group(1).lower()]
        body = t[pm.end():]
    sm = STRENGTH.search(body)
    if sm:
        item.strength = f"{sm.group(1)} {sm.group(2).lower().replace('µg', 'mcg')}"
        name = body[:sm.start()]
    else:
        m = re.search(r"\b(od|qd|bd|bid|tds|tid|qid|hs|sos|prn)\b|\d\s*-\s*\d", body, re.IGNORECASE)
        name = body[:m.start()] if m else body
        item.ambiguities.append("strength_missing")
    item.name = name.strip(" .,-") or None
    if not item.name:
        item.ambiguities.append("name_missing")
    pat = PATTERN.search(body)
    if pat:
        parts = [g for g in pat.groups() if g is not None]
        if any(not re.fullmatch(r"[0-2]", p) for p in parts) or len(parts) > 3:
            item.ambiguities.append("dose_pattern_ambiguous")
        else:
            item.frequency_code = "-".join(parts)
            item.slots = [SLOTS[i] for i, p in enumerate(parts) if p != "0"]
            item.frequency_text = f"{sum(int(p) for p in parts)} dose(s) per day by pattern (morning-noon-night)"
    else:
        codes = [c.lower() for c in re.findall(r"\b(od|qd|bd|bid|tds|tid|qid|hs|sos|prn)\b", body, re.IGNORECASE)]
        if len(set(codes)) > 1:
            item.ambiguities.append("multiple_frequency_codes")
        elif codes:
            item.frequency_code = codes[0].upper()
            item.frequency_text, item.is_prn = FREQ[codes[0]]
    if item.frequency_code is None and not item.ambiguities.count("dose_pattern_ambiguous"):
        item.ambiguities.append("frequency_missing")
    if item.frequency_code and item.frequency_code.lower() in ("sos", "prn"):
        item.is_prn = True
    if d := DURATION.search(body):
        n, u = int(d.group(1)), d.group(2).lower()
        item.duration_days = n * (7 if u.startswith("w") else 30 if u.startswith("m") else 1)
    elif not item.is_prn:
        item.ambiguities.append("duration_missing")
    if re.search(r"\b(ac|before food|before meals?)\b", body, re.IGNORECASE):
        item.food_cue = "before food"
    elif re.search(r"\b(pc|after food|after meals?)\b", body, re.IGNORECASE):
        item.food_cue = "after food"
    return item
