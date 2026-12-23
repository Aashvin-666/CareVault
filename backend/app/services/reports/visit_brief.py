"""Checkpoint 2: one-page visit brief from USER-CONFIRMED data only. Pure logic.
Out-of-range uses ONLY the range printed on the report. No interpretation, no advice."""
import re
from datetime import date, timedelta

_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
MAX_QUESTIONS, MAX_Q_LEN = 15, 240


def range_status(value, comparator, low, high) -> str:
    if value is None or (low is None and high is None):
        return "no printed range"
    if comparator in ("<", "<=", ">", ">="):
        return "cannot compare (printed as a limit)"
    if low is not None and value < low:
        return "below the printed range"
    if high is not None and value > high:
        return "above the printed range"
    return "within the printed range"


def clean_questions(qs: list[str]) -> list[str]:
    out = []
    for q in qs or []:
        q = _CTRL.sub("", str(q)).strip()[:MAX_Q_LEN]
        if q and q not in out:
            out.append(q)
    return out[:MAX_QUESTIONS]


def build_brief(meds: list[dict], labs: list[dict], questions: list[str], today: date | None = None, days: int = 30) -> dict:
    """meds: name, strength, schedule_text, is_prn, start_date(iso). labs: test, value, comparator, unit, ref_low, ref_high,
    ref_text, report_date, original_flag. Everything passed in must already be user-confirmed."""
    today = today or date.today()
    since = (today - timedelta(days=days)).isoformat()
    active = [m for m in meds if not m.get("is_prn")]
    prn = [m for m in meds if m.get("is_prn")]
    changes = [{"medicine": f"{m['name']} {m.get('strength') or ''}".strip(), "change": "started", "date": m["start_date"]}
               for m in meds if m.get("start_date") and m["start_date"] >= since]
    out_rows = []
    for lab in labs:
        st = range_status(lab.get("value"), lab.get("comparator"), lab.get("ref_low"), lab.get("ref_high"))
        if st.startswith(("below", "above")):
            out_rows.append({"test": lab["test"], "result": f"{lab.get('comparator') or ''}{lab['value']} {lab.get('unit') or ''}".strip(),
                             "printed_range": lab.get("ref_text") or "not printed in report", "position": st,
                             "printed_flag": lab.get("original_flag") or "", "report_date": lab.get("report_date") or "unavailable"})
    qs = clean_questions(questions)
    med_cols = ["medicine", "how_it_is_taken", "since"]
    sections = [
        {"heading": "Medicines you have confirmed", "table": {"columns": med_cols, "rows": [
            {"medicine": f"{m['name']} {m.get('strength') or ''}".strip(), "how_it_is_taken": m.get("schedule_text") or "as printed",
             "since": m.get("start_date") or "unavailable"} for m in active]}},
        {"heading": "Only if needed (not on a fixed schedule)", "paragraphs": [f"{m['name']} {m.get('strength') or ''}".strip() for m in prn] or ["None."]},
        {"heading": f"Started in the last {days} days", "table": {"columns": ["medicine", "change", "date"], "rows": changes}},
        {"heading": "Lab results outside the range printed on the report", "table": {"columns": ["test", "result", "printed_range", "position", "printed_flag", "report_date"], "rows": out_rows}},
        {"heading": "Your questions", "paragraphs": qs or ["No questions saved."]},
        {"heading": "Provenance", "paragraphs": ["Built only from entries you confirmed in CareVault. Ranges are those printed on your own reports. This brief does not interpret results or suggest changes."]},
    ]
    return {"title": "Doctor / Pharmacist Visit Brief", "sections": sections,
            "payload": {"medicines": active, "only_if_needed": prn, "started_recently": changes, "outside_printed_range": out_rows, "questions": qs}}
