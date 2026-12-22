import difflib


def match_candidates(name: str | None, strength: str | None, catalogue: list[dict], cutoff: float = 0.78) -> list[dict]:
    """Returns ranked CANDIDATES only. Callers must never auto-select one."""
    if not name:
        return []
    n = name.strip().lower()
    out = []
    for c in catalogue:
        brand = c["brand"].lower()
        ratio = 1.0 if brand == n else difflib.SequenceMatcher(None, n, brand).ratio()
        if n in brand or brand in n:
            ratio = max(ratio, 0.85)
        if ratio < cutoff:
            continue
        s_match = bool(strength) and (c.get("strength") or "").lower().replace(" ", "") == strength.lower().replace(" ", "")
        out.append({**c, "score": round(ratio, 3), "strength_matches": s_match,
                    "match_type": "exact_name" if ratio == 1.0 else "candidate"})
    return sorted(out, key=lambda c: (-c["score"], not c["strength_matches"]))[:10]
