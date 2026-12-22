import re
from dataclasses import dataclass, field

from app.services.laboratory.analytes import normalize_analyte

NUM = r"\d+(?:\.\d+)?"
LINE = re.compile(
    rf"^(?P<name>[A-Za-z][A-Za-z0-9 ()/%.,\-]*?)\s+(?P<cmp>[<>]=?|≤|≥)?\s*(?P<val>{NUM})"
    rf"(?:\s*(?P<unit>[A-Za-z%µμ/][A-Za-z0-9%µμ/.^*]*(?:\s?/\s?[A-Za-z0-9.]+)?))?"
    rf"(?:\s+(?P<ref>(?:{NUM}\s*[-–]\s*{NUM})|(?:[<>]=?\s*{NUM})))?"
    rf"(?:\s+(?P<flag>HH|LL|H|L|High|Low|Critical|Abnormal))?\s*$"
)
RANGE = re.compile(rf"^({NUM})\s*[-–]\s*({NUM})$")
SINGLE = re.compile(rf"^([<>]=?)\s*({NUM})$")

@dataclass
class Obs:
    raw_name: str
    analyte: str | None
    value: float
    comparator: str | None
    unit_raw: str | None
    ref_text: str | None
    ref_low: float | None
    ref_high: float | None
    flag_original: str | None
    problems: list[str] = field(default_factory=list)

def parse_ref(ref: str | None):
    """Only parses an interval printed in the report. Missing means missing."""
    if not ref:
        return None, None
    if m := RANGE.match(ref.strip()):
        return float(m.group(1)), float(m.group(2))
    if m := SINGLE.match(ref.strip()):
        v = float(m.group(2))
        return (None, v) if m.group(1).startswith("<") else (v, None)
    return None, None

def parse_lab_line(text: str) -> Obs | None:
    m = LINE.match(" ".join(text.split()))
    if not m:
        return None
    lo, hi = parse_ref(m.group("ref"))
    name = m.group("name").strip(" .:-")
    obs = Obs(name, normalize_analyte(name), float(m.group("val")), m.group("cmp"),
              m.group("unit"), m.group("ref"), lo, hi, m.group("flag"))
    if obs.analyte is None:
        obs.problems.append("analyte_not_recognised")
    if not m.group("unit"):
        obs.problems.append("unit_missing")
    if not m.group("ref"):
        obs.problems.append("reference_interval_not_in_report")
    return obs
