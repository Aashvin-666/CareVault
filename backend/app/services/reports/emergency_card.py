"""Checkpoint 2: opt-in emergency card. The user must pick EVERY field and acknowledge the visibility warning. Pure logic."""
import re

WARNING = ("Anyone who holds, sees or photographs this card can read everything on it, with no password and no login. "
           "Include only what you are comfortable showing a stranger. Printed or shared copies cannot be taken back.")
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


class CardError(Exception):
    pass


def build_card(entries: list[dict], entry_ids: list[str], medicines: list[str], acknowledged: bool, available_medicines: list[str]) -> dict:
    """entries: id, kind('allergy'|'contact'), text. Nothing is included unless named in entry_ids / medicines."""
    if not acknowledged:
        raise CardError("Confirm that you understand who can see this card.")
    by_id = {e["id"]: e for e in entries}
    unknown = [i for i in entry_ids if i not in by_id]
    bad_meds = [m for m in medicines if m not in available_medicines]
    if unknown or bad_meds:
        raise CardError("Some selected items are not in your confirmed records.")
    if not entry_ids and not medicines:
        raise CardError("Select at least one item to include. Nothing is included by default.")
    rows = [{"type": by_id[i]["kind"], "detail": _CTRL.sub("", by_id[i]["text"]).strip()} for i in entry_ids]
    rows += [{"type": "medicine", "detail": m} for m in medicines]
    return {"title": "Emergency Profile Card (items you selected)",
            "sections": [{"heading": "Read this first", "paragraphs": [WARNING]},
                         {"heading": "Card", "table": {"columns": ["type", "detail"], "rows": rows}}],
            "payload": {"warning": WARNING, "entries": rows}}
