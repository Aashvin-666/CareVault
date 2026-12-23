"""Checkpoint 2: plot a lab trend ONLY when analyte, unit and method are provably compatible.
Pure logic. Never invents a method, a unit conversion or a reference range."""
from app.services.laboratory.units import conversion_factor

CONFIRMED = {"user_confirmed", "corrected_by_user"}
NOT_STATED = "not stated"


def _method(p: dict) -> str:
    m = (p.get("method") or "").strip().lower()
    return m or NOT_STATED


def check_series(points: list[dict], user_attested_same_method: bool = False) -> dict:
    """points: id, analyte, unit_norm, method, value, date, verification_status, ref_low, ref_high."""
    reasons, excluded = [], []
    usable = []
    for p in points:
        if p.get("verification_status") not in CONFIRMED:
            excluded.append({"id": p.get("id"), "reason": "Not confirmed by you yet."})
        elif p.get("value") is None:
            excluded.append({"id": p.get("id"), "reason": "No numeric value."})
        elif not p.get("date"):
            excluded.append({"id": p.get("id"), "reason": "The report date is missing."})
        else:
            usable.append(p)
    base = {"plottable": False, "points": [], "excluded": excluded, "reasons": reasons, "separable_series": []}
    if len(usable) < 2:
        reasons.append("At least two confirmed, dated results are needed to draw a trend.")
        return base
    analytes = {p.get("analyte") for p in usable}
    if None in analytes or len(analytes) != 1:
        reasons.append("These results are not all for the same, recognised test.")
        return base
    units = {p.get("unit_norm") for p in usable}
    methods = {_method(p) for p in usable}
    unit0 = usable[0].get("unit_norm")
    factors = [conversion_factor(p.get("unit_norm"), unit0) if unit0 and p.get("unit_norm") else None for p in usable]
    unit_ok = all(f is not None for f in factors)
    if not unit_ok:
        reasons.append("The units differ and CareVault has no verified conversion between them: " + ", ".join(sorted(str(u) for u in units)) + ".")
    known = methods - {NOT_STATED}
    method_ok = True
    if len(known) > 1:
        method_ok = False
        reasons.append("The reports name different methods (" + ", ".join(sorted(known)) + "). Results from different methods may not be comparable.")
    elif known and NOT_STATED in methods:
        method_ok = False
        reasons.append("Some reports name the method and others do not, so comparability cannot be confirmed.")
    elif not known and not user_attested_same_method:
        method_ok = False
        reasons.append("None of these reports prints the test method. Confirm that they came from the same lab and method to plot them together.")
    # compatible subsets the user can still view on their own
    groups: dict[tuple, list] = {}
    for p in usable:
        groups.setdefault((p.get("unit_norm"), _method(p)), []).append(p)
    for (unit, method), pts in groups.items():
        if len(pts) >= 2 and (method != NOT_STATED or user_attested_same_method):
            base["separable_series"].append({"unit": unit, "method": method, "ids": [x.get("id") for x in pts]})
    if not (unit_ok and method_ok):
        return base
    out = []
    for p, f in sorted(zip(usable, factors), key=lambda t: t[0]["date"]):
        out.append({"id": p.get("id"), "date": p["date"], "value": p["value"] * f, "unit": unit0,
                    "ref_low": p.get("ref_low"), "ref_high": p.get("ref_high")})
    base.update(plottable=True, points=out, analyte=next(iter(analytes)), unit=unit0,
                method=(next(iter(known)) if known else NOT_STATED), method_attested_by_user=bool(not known),
                note="Reference intervals are as printed on each report and may differ between labs.")
    return base
