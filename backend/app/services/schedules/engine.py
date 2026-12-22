from datetime import date, timedelta

SLOT_ORDER = ["morning", "noon", "night", "bedtime"]

def parse_slot_doses(s: str) -> dict[str, int]:
    out = {}
    for part in filter(None, s.split(",")):
        k, v = part.split(":")
        out[k] = int(v)
    return out

def timetable(schedules: list[dict], start: date, days: int, logs: dict | None = None) -> dict:
    """Fixed recurring doses only. PRN/SOS schedules are returned separately and never get time slots."""
    logs = logs or {}
    rows = []
    for i in range(max(1, min(days, 31))):
        d = start + timedelta(days=i)
        for slot in SLOT_ORDER:
            its = []
            for s in schedules:
                if s["is_prn"] or slot not in s["slot_doses"]:
                    continue
                if d < s["start_date"] or (s["end_date"] and d > s["end_date"]):
                    continue
                its.append({"schedule_id": s["id"], "name": s["name"], "strength": s["strength"],
                            "doses": s["slot_doses"][slot], "food_cue": s["food_cue"],
                            "status": logs.get((s["id"], d.isoformat(), slot), "pending")})
            if its:
                rows.append({"date": d.isoformat(), "slot": slot, "items": its})
    prn = [{"schedule_id": s["id"], "name": s["name"], "strength": s["strength"],
            "note": "Only if needed, as written on the prescription. Not part of the fixed timetable."}
           for s in schedules if s["is_prn"]]
    return {"rows": rows, "prn": prn}

def refill(supply_total: int | None, taken_doses: int, doses_per_day: int, low_days: int = 5) -> dict:
    if supply_total is None:
        return {"status": "unavailable", "reason": "supply_not_entered"}
    remaining = max(0, supply_total - taken_doses)
    if doses_per_day <= 0:
        return {"status": "unavailable", "reason": "no_fixed_daily_doses", "remaining": remaining}
    days_left = remaining / doses_per_day
    return {"status": "low" if days_left <= low_days else "ok", "remaining": remaining,
            "estimated_days_left": round(days_left, 1),
            "note": "Estimate from doses you logged as taken. Unlogged doses are not counted."}

def expiry_status(expiry: str | None, today: date, warn_days: int = 30) -> dict:
    if not expiry:
        return {"status": "unknown"}
    try:
        e = date.fromisoformat(expiry)
    except ValueError:
        return {"status": "unknown"}
    left = (e - today).days
    return {"status": "expired" if left < 0 else "expiring_soon" if left <= warn_days else "ok", "days_left": left}

def adherence(expected_past: int, logged: list[str]) -> dict:
    taken, skipped = logged.count("taken"), logged.count("skipped")
    return {"taken": taken, "skipped": skipped, "unlogged": max(0, expected_past - taken - skipped),
            "note": "Counts only. Not a health score."}
