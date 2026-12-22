import re

_SYN = {"cumm": "/cumm", "/cu.mm": "/cumm", "/cumm": "/cumm", "/mm3": "/cumm", "/mm^3": "/cumm", "cells/cumm": "/cumm",
        "lakh/cu.mm": "lakh/cumm", "lakhs/cumm": "lakh/cumm", "lakh/cumm": "lakh/cumm", "10^5/cumm": "lakh/cumm",
        "gm/dl": "g/dl", "g/dl": "g/dl", "g/l": "g/l", "mg/dl": "mg/dl", "mmol/l": "mmol/l", "meq/l": "mmol/l",
        "u/l": "u/l", "iu/l": "u/l", "%": "%", "miu/l": "miu/l", "uiu/ml": "miu/l", "µiu/ml": "miu/l", "μiu/ml": "miu/l",
        "ng/dl": "ng/dl", "ng/ml": "ng/ml", "fl": "fl", "pg": "pg", "million/cumm": "million/cumm", "mill/cumm": "million/cumm"}
# exact, unit-only conversion factors (value_in_a * f = value_in_b); no analyte-specific conversions
_CONV = {("lakh/cumm", "/cumm"): 100000.0, ("g/dl", "g/l"): 10.0}

def normalize_unit(u: str | None) -> str | None:
    if not u:
        return None
    k = re.sub(r"\s+", "", u.lower())
    return _SYN.get(k)

def conversion_factor(a: str | None, b: str | None) -> float | None:
    if not a or not b:
        return None
    if a == b:
        return 1.0
    if (a, b) in _CONV:
        return _CONV[(a, b)]
    if (b, a) in _CONV:
        return 1.0 / _CONV[(b, a)]
    return None
