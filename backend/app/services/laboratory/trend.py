from app.services.laboratory.units import conversion_factor

CONFIRMED = {"user_confirmed", "corrected_by_user"}

def build_trend(points: list[dict]) -> dict:
    """points: analyte, unit_norm, value, date, verification_status. Plots only confirmed,
    same-analyte, unit-comparable points. Returns reasons for anything excluded."""
    usable = [p for p in points if p["verification_status"] in CONFIRMED and p.get("value") is not None]
    excluded = [{"id": p.get("id"), "reason": "not_confirmed"} for p in points if p not in usable]
    if not usable:
        return {"comparable": False, "reason": "no_confirmed_points", "points": [], "excluded": excluded}
    analytes = {p["analyte"] for p in usable}
    if None in analytes or len(analytes) != 1:
        return {"comparable": False, "reason": "analyte_mismatch_or_unknown", "points": [], "excluded": excluded}
    usable.sort(key=lambda p: p.get("date") or "")
    base = usable[0]["unit_norm"]
    out = []
    for p in usable:
        f = conversion_factor(p["unit_norm"], base)
        if f is None:
            excluded.append({"id": p.get("id"), "reason": "unit_not_comparable"})
        elif not p.get("date"):
            excluded.append({"id": p.get("id"), "reason": "date_missing"})
        else:
            out.append({"date": p["date"], "value": p["value"] * f, "unit": base, "id": p.get("id"),
                        "ref_low": p.get("ref_low"), "ref_high": p.get("ref_high")})
    ok = len(out) >= 2
    return {"comparable": ok, "reason": None if ok else "fewer_than_two_comparable_points",
            "analyte": next(iter(analytes)), "unit": base, "points": out, "excluded": excluded,
            "note": "Reference intervals are as printed on each report and may differ between labs."}
