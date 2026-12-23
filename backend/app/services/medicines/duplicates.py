import re

_SALTS = {"hydrochloride", "hcl", "sodium", "potassium", "calcium", "maleate", "besylate", "succinate", "tartrate",
          "sulfate", "sulphate", "phosphate", "mesylate", "fumarate", "acetate", "citrate", "dihydrate", "trihydrate",
          "magnesium", "bromide", "er", "sr", "xr", "cr", "ip", "bp", "usp"}
_ALIAS = {"acetaminophen": "paracetamol", "salbutamol": "albuterol", "adrenaline": "epinephrine"}

def base_ingredient(s: str) -> str:
    toks = [t for t in re.sub(r"[^a-z0-9 ]", " ", s.lower()).split() if t not in _SALTS and not re.fullmatch(r"\d+(mg|mcg|g|ml|iu)?", t)]
    b = " ".join(toks)
    return _ALIAS.get(b, b)

def split_ingredients(s: str | None) -> list[str]:
    if not s:
        return []
    parts = re.split(r"\+|,|;|/|\band\b", s, flags=re.IGNORECASE)
    return [b for b in (base_ingredient(p) for p in parts) if b]

def review(items: list[dict]) -> dict:
    """items: item_id, prescription_id, name, ingredients(str|None). Review prompts only; no advice."""
    by: dict[str, list[dict]] = {}
    unknown = []
    for it in items:
        ings = split_ingredients(it.get("ingredients"))
        if not ings:
            unknown.append({"item_id": it["item_id"], "name": it["name"]}); continue
        for ing in set(ings):
            by.setdefault(ing, []).append(it)
    overlaps = [{"ingredient": ing, "items": [{"item_id": i["item_id"], "name": i["name"], "prescription_id": i["prescription_id"]} for i in its],
                 "across_prescriptions": len({i["prescription_id"] for i in its}) > 1}
                for ing, its in sorted(by.items()) if len({i["item_id"] for i in its}) > 1]
    return {"overlaps": overlaps, "ingredient_data_unavailable": unknown,
            "message": ("Medicines listed here share an active ingredient. Please ask your doctor or pharmacist to review them together. "
                        "CareVault does not advise stopping, changing or substituting any medicine. "
                        "Absence of an overlap does not mean there is no interaction or duplication.")}
