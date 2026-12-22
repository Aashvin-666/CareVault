import re

# canonical -> (category, synonyms)
ANALYTES: dict[str, tuple[str, list[str]]] = {
    "Hemoglobin": ("CBC", ["haemoglobin", "hemoglobin", "hb", "hgb"]),
    "WBC count": ("CBC", ["total wbc count", "wbc", "total leucocyte count", "total leukocyte count", "tlc", "wbc count"]),
    "RBC count": ("CBC", ["rbc", "rbc count", "total rbc count"]),
    "Platelet count": ("CBC", ["platelet count", "platelets", "plt"]),
    "Hematocrit": ("CBC", ["pcv", "hematocrit", "haematocrit", "packed cell volume", "hct"]),
    "MCV": ("CBC", ["mcv"]), "MCH": ("CBC", ["mch"]), "MCHC": ("CBC", ["mchc"]),
    "Fasting glucose": ("Glucose", ["fasting blood glucose", "fasting blood sugar", "fbs", "fasting glucose", "glucose fasting"]),
    "Random glucose": ("Glucose", ["random blood glucose", "random blood sugar", "rbs", "random glucose"]),
    "Postprandial glucose": ("Glucose", ["post prandial blood sugar", "ppbs", "postprandial glucose", "pp glucose"]),
    "HbA1c": ("Glucose", ["hba1c", "glycosylated hemoglobin", "glycated haemoglobin", "glycated hemoglobin"]),
    "Creatinine": ("KFT", ["serum creatinine", "creatinine"]),
    "Urea": ("KFT", ["blood urea", "urea", "serum urea"]),
    "Uric acid": ("KFT", ["uric acid", "serum uric acid"]),
    "ALT": ("LFT", ["sgpt", "alt", "alanine aminotransferase"]),
    "AST": ("LFT", ["sgot", "ast", "aspartate aminotransferase"]),
    "ALP": ("LFT", ["alkaline phosphatase", "alp"]),
    "Total bilirubin": ("LFT", ["total bilirubin", "bilirubin total", "serum bilirubin total"]),
    "Total cholesterol": ("Lipid", ["total cholesterol", "cholesterol total", "cholesterol"]),
    "HDL cholesterol": ("Lipid", ["hdl cholesterol", "hdl", "hdl-c"]),
    "LDL cholesterol": ("Lipid", ["ldl cholesterol", "ldl", "ldl-c"]),
    "Triglycerides": ("Lipid", ["triglycerides", "triglyceride", "tg"]),
    "TSH": ("Thyroid", ["tsh", "thyroid stimulating hormone"]),
    "T3": ("Thyroid", ["t3", "total t3", "triiodothyronine"]),
    "T4": ("Thyroid", ["t4", "total t4", "thyroxine"]),
    "Sodium": ("Electrolytes", ["sodium", "serum sodium", "na"]),
    "Potassium": ("Electrolytes", ["potassium", "serum potassium", "k"]),
    "Chloride": ("Electrolytes", ["chloride", "serum chloride", "cl"]),
}
_LOOKUP = {s: c for c, (_, syns) in ANALYTES.items() for s in syns}

def clean(name: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 .\-]", " ", name.lower())).strip()

def normalize_analyte(raw: str) -> str | None:
    """Exact synonym match only. Unknown names return None (never guessed)."""
    return _LOOKUP.get(clean(raw))

def category(analyte: str | None) -> str | None:
    return ANALYTES[analyte][0] if analyte in ANALYTES else None
