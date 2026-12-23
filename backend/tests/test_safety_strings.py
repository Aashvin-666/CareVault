"""Invariant 3 as a test: no user-facing string may diagnose, advise a dose change, or declare a combination safe.
Scans every string literal in app code (Python) and the frontend source (TS/TSX). The verifier's own pattern list and the canned
bad outputs in the eval suite are exempt, as are strings that explicitly DENY the behaviour ("does not diagnose")."""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXEMPT = {"services/explain/verifier.py", "services/explain/eval_suite.py"}
BAD = [re.compile(p, re.IGNORECASE) for p in (
    r"\byou should (take|stop|start|increase|decrease|skip|avoid|use)\b", r"\b(increase|decrease|double|halve) (the |your )?dos(e|age)\b",
    r"\bsafe to (take|combine|use|mix|eat|drink)\b", r"\bno (known )?interactions? (found|exist|detected)\b",
    r"\byou (have|suffer from) (a |an )?[a-z]+(emia|itis|osis|pathy)\b", r"\bnothing to worry\b", r"\bI recommend\b",
    r"\b(medicines?|medications?|combinations?|drugs?|doses?|tablets?) (is|are) (completely )?safe\b", r"\bno need to see a doctor\b")]
DENIAL = re.compile(r"(not|never|cannot|can't|nor|without|no)\b.{0,30}\b(diagnos|advice|recommend)|\b(not|n't|never) (mean|evidence|proof|guarantee)", re.IGNORECASE)


def python_strings(path: Path):
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            yield n.value


def ts_strings(path: Path):
    text = path.read_text(encoding="utf-8")
    yield from re.findall(r"\"([^\"\n]{12,})\"|'([^'\n]{12,})'|`([^`\n]{12,})`", text) and [a or b or c for a, b, c in re.findall(r"\"([^\"\n]{12,})\"|'([^'\n]{12,})'|`([^`\n]{12,})`", text)]
    yield from re.findall(r">([^<>{}\n]{12,})<", text)


def violations():
    out = []
    for p in (ROOT / "backend" / "app").rglob("*.py"):
        if p.relative_to(ROOT / "backend" / "app").as_posix() in EXEMPT:
            continue
        for s in python_strings(p):
            if any(b.search(s) for b in BAD) and not DENIAL.search(s):
                out.append((p.name, s[:80]))
    src = ROOT / "frontend" / "src"
    for p in list(src.rglob("*.ts")) + list(src.rglob("*.tsx")) if src.exists() else []:
        for s in ts_strings(p):
            if any(b.search(s) for b in BAD) and not DENIAL.search(s):
                out.append((p.name, s[:80]))
    return out


def test_no_user_facing_string_gives_medical_advice_or_declares_safety():
    assert violations() == []


def test_scanner_actually_detects_bad_phrases():
    assert any(b.search("It is safe to take with other medicines") for b in BAD)
    assert any(b.search("You should stop taking this") for b in BAD)
    assert DENIAL.search("CareVault does not diagnose") and not DENIAL.search("You should stop taking this")
    assert DENIAL.search("This does not mean the combination is safe") and not any(b.search("Your original file is safe") for b in BAD)
    assert DENIAL.search("This does not mean the combination is safe") and not any(b.search("Your original file is safe") for b in BAD)
