# DRAFT plain-language glossary. Not diagnostic. Malayalam terms and all text are unreviewed drafts:
# a clinician / native-speaker review and a citable source must be added before release.
SOURCE = "CareVault draft glossary (unreviewed; add citable source before release)"
G = {
    "Hemoglobin": ("A protein in red blood cells that carries oxygen.", "ഹീമോഗ്ലോബിൻ"),
    "WBC count": ("The number of white blood cells, which are part of the body's defence system.", "വെളുത്ത രക്താണുക്കളുടെ എണ്ണം"),
    "Platelet count": ("The number of platelets, small cells that help blood to clot.", "പ്ലേറ്റ്‌ലെറ്റ് എണ്ണം"),
    "HbA1c": ("A blood test that reflects average blood sugar over about three months.", "എച്ച്ബിഎ1സി"),
    "Fasting glucose": ("Blood sugar measured after not eating for several hours.", "ഭക്ഷണത്തിന് മുമ്പുള്ള രക്തത്തിലെ പഞ്ചസാര"),
    "Creatinine": ("A waste product that kidneys filter; reported in kidney function tests.", "ക്രിയാറ്റിനിൻ"),
    "Total cholesterol": ("The total amount of cholesterol, a type of fat, in the blood.", "ആകെ കൊളസ്ട്രോൾ"),
    "TSH": ("A hormone from the pituitary gland that signals the thyroid.", "ടിഎസ്എച്ച് (തൈറോയ്ഡ് ഹോർമോൺ)"),
}

def entry(analyte: str | None, lang: str) -> dict | None:
    if analyte not in G:
        return None
    en, ml = G[analyte]
    return {"analyte": analyte, "term": ml if lang == "ml" else analyte, "english_term": analyte,
            "description": en, "description_language": "en", "source": SOURCE, "reviewed": False}
