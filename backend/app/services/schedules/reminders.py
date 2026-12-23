"""Checkpoint 2: reminder PLAN and snooze rules. Pure logic.
PRN / SOS medicines NEVER get a recurring reminder. Clock times are chosen by the user on their device; CareVault does not guess them."""
from datetime import date, timedelta

SNOOZE_MINUTES = (5, 10, 15, 30)
MAX_SNOOZES = 3
LOG_STATUSES = ("taken", "skipped", "snoozed", "pending")


class ReminderError(Exception):
    pass


def plan(schedules: list[dict], start: date, days: int = 7) -> dict:
    """schedules: id, name, strength, is_prn, start_date(date), end_date(date|None), slot_doses{slot:int}."""
    days = max(1, min(days, 31))
    rows, skipped_prn = [], []
    for s in schedules:
        if s.get("is_prn"):
            skipped_prn.append(s["name"])
            continue
        for i in range(days):
            d = start + timedelta(days=i)
            if d < s["start_date"] or (s.get("end_date") and d > s["end_date"]):
                continue
            for slot, doses in s["slot_doses"].items():
                rows.append({"date": d.isoformat(), "slot": slot, "schedule_id": s["id"],
                             "medicine": f"{s['name']} {s.get('strength') or ''}".strip(), "doses": doses})
    rows.sort(key=lambda r: (r["date"], r["slot"], r["medicine"]))
    return {"reminders": rows, "no_reminders_for": sorted(set(skipped_prn)),
            "note": "Medicines marked 'only if needed' never get recurring reminders. Choose reminder times in your device settings."}


def snooze(minutes: int, snoozes_so_far: int) -> dict:
    if minutes not in SNOOZE_MINUTES:
        raise ReminderError(f"Snooze must be one of {SNOOZE_MINUTES} minutes")
    if snoozes_so_far >= MAX_SNOOZES:
        raise ReminderError("Snooze limit reached. Please mark this dose taken or skipped.")
    return {"snooze_minutes": minutes, "snoozes_used": snoozes_so_far + 1, "remaining": MAX_SNOOZES - snoozes_so_far - 1}


def validate_log_status(status: str, is_prn: bool) -> None:
    if status not in LOG_STATUSES:
        raise ReminderError(f"status must be one of {LOG_STATUSES}")
    if is_prn and status == "snoozed":
        raise ReminderError("Only-if-needed medicines have no reminders to snooze")
