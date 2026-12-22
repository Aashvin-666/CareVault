import re
from datetime import date

import httpx


class ConsentRequired(Exception):
    pass

class BadQuery(Exception):
    pass

NAME_OK = re.compile(r"^[A-Za-z][A-Za-z0-9 \-]{1,59}$")
SOURCES = {
    "rxnorm": ("RxNorm (US NLM)", "US", "https://rxnav.nlm.nih.gov/REST/rxcui.json"),
    "openfda": ("openFDA drug label (US FDA)", "US", "https://api.fda.gov/drug/label.json"),
    "dailymed": ("DailyMed (US NLM)", "US", "https://dailymed.nlm.nih.gov/dailymed/services/v2/spls.json"),
}

def lookup(source: str, ingredient: str, consent: bool, client: httpx.Client) -> dict:
    """Sends ONLY a medicine ingredient name. No patient data. Requires explicit consent."""
    if not consent:
        raise ConsentRequired("External lookups are disabled. Enable them in Privacy & Security.")
    if source not in SOURCES:
        raise BadQuery("unknown source")
    name = ingredient.strip()
    if not NAME_OK.match(name):
        raise BadQuery("invalid medicine name")
    label, juris, url = SOURCES[source]
    params = {"rxnorm": {"name": name, "search": 2},
              "openfda": {"search": f'openfda.generic_name:"{name}"', "limit": 1},
              "dailymed": {"drug_name": name, "name_type": "generic", "pagesize": 5}}[source]
    out = {"source": label, "jurisdiction": juris, "retrieved": date.today().isoformat(), "query": name}
    try:
        r = client.get(url, params=params, timeout=10)
    except httpx.HTTPError:
        return {**out, "status": "unavailable", "reason": "network_error"}
    if r.status_code == 404:
        return {**out, "status": "no_data_found"}
    if r.status_code != 200:
        return {**out, "status": "unavailable", "reason": f"http_{r.status_code}"}
    j = r.json()
    if source == "rxnorm":
        ids = (j.get("idGroup") or {}).get("rxnormId") or []
        return {**out, "status": "found" if ids else "no_data_found", "rxcui": ids[:5]}
    if source == "openfda":
        res = j.get("results") or []
        if not res:
            return {**out, "status": "no_data_found"}
        return {**out, "status": "found", "drug_interactions_text": " ".join(res[0].get("drug_interactions", []))[:20000]}
    data = j.get("data") or []
    return {**out, "status": "found" if data else "no_data_found",
            "labels": [{"setid": d.get("setid"), "title": d.get("title")} for d in data[:5]]}

def find_mentions(label_text: str, other_names: list[str], width: int = 160) -> list[dict]:
    out = []
    low = label_text.lower()
    for n in other_names:
        i = low.find(n.lower())
        if i >= 0:
            out.append({"mentions": n, "snippet": label_text[max(0, i - width): i + len(n) + width].strip()})
    return out

def review_pairs(ingredients: list[str], texts: dict[str, str | None]) -> list[dict]:
    """Conservative: reports only where a label's interaction text names the other ingredient.
    Everything else is 'no_data_found', never 'safe'."""
    res = []
    for i, a in enumerate(ingredients):
        for b in ingredients[i + 1:]:
            hits = []
            for x, y in ((a, b), (b, a)):
                if texts.get(x):
                    hits += [{**m, "from_label_of": x} for m in find_mentions(texts[x], [y])]
            res.append({"pair": [a, b], "status": "label_mentions_other_ingredient" if hits else "no_data_found",
                        "evidence": hits,
                        "message": ("Label text mentions the other ingredient. Please ask your doctor or pharmacist to review."
                                    if hits else "No interaction information was found in the sources checked. This does not mean the combination is safe.")})
    return res
