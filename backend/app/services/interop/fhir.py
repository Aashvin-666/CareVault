"""FHIR R4 bundle builder and a STRUCTURAL validator for the subset CareVault emits (Bundle, Patient, MedicationStatement, Observation).
The validator is written from my knowledge of the R4 specification; no official schema or validator is available offline, so treat it as a
guard against obvious invalidity, not as certification. CareVault makes NO claim of ABDM, NHCX or any national-profile compliance.
Confirmed data only; nothing is invented (no codes, no ranges, no patient name)."""
import uuid
from datetime import UTC, datetime

DISCLAIMER_SYSTEM = "https://medplain.local/fhir/disclaimer"
BUNDLE_TYPES = {"document", "message", "transaction", "transaction-response", "batch", "batch-response", "history", "searchset", "collection"}
MED_STATUS = {"active", "completed", "entered-in-error", "intended", "stopped", "on-hold", "unknown", "not-taken"}
OBS_STATUS = {"registered", "preliminary", "final", "amended", "corrected", "cancelled", "entered-in-error", "unknown"}
COMPARATORS = {"<", "<=", ">=", ">"}
ALLOWED = {
    "Bundle": {"resourceType", "id", "meta", "type", "timestamp", "total", "entry"},
    "Patient": {"resourceType", "id"},
    "MedicationStatement": {"resourceType", "id", "status", "medicationCodeableConcept", "subject", "dosage", "effectivePeriod"},
    "Observation": {"resourceType", "id", "status", "code", "subject", "effectiveDateTime", "valueQuantity", "referenceRange"},
}


def _urn(x: str) -> str:
    return f"urn:uuid:{x}"


def build_bundle(profile_id: str, meds: list[dict], labs: list[dict], disclaimer: str, now: datetime | None = None) -> dict:
    """meds: id, name, strength, frequency_code, is_prn, start_date, end_date. labs: id, test, value, comparator, unit, ref_low, ref_high, ref_text, report_date."""
    now = now or datetime.now(UTC)
    pid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"medplain:{profile_id}"))      # pseudonymous: no name, no raw profile id
    patient_ref = {"reference": _urn(pid)}
    entries = [{"fullUrl": _urn(pid), "resource": {"resourceType": "Patient", "id": pid}}]
    for m in meds:
        text = f"{m.get('name') or ''} {m.get('strength') or ''}".strip()
        res = {"resourceType": "MedicationStatement", "id": m["id"], "status": "active", "subject": patient_ref,
               "medicationCodeableConcept": {"text": text or "unspecified"},
               "dosage": [{"text": m.get("frequency_code") or "as written on the prescription", "asNeededBoolean": bool(m.get("is_prn"))}]}
        if m.get("start_date"):
            res["effectivePeriod"] = {"start": m["start_date"], **({"end": m["end_date"]} if m.get("end_date") else {})}
        entries.append({"fullUrl": _urn(m["id"]), "resource": res})
    for o in labs:
        res = {"resourceType": "Observation", "id": o["id"], "status": "final", "subject": patient_ref, "code": {"text": o["test"]}}
        if o.get("report_date"):
            res["effectiveDateTime"] = o["report_date"]
        if o.get("value") is not None:
            q = {"value": o["value"], "unit": o.get("unit") or ""}
            if o.get("comparator") in COMPARATORS:
                q["comparator"] = o["comparator"]                  # "<5" must never become "5"
            res["valueQuantity"] = q
        if o.get("ref_low") is not None or o.get("ref_high") is not None or o.get("ref_text"):
            rr = {}
            if o.get("ref_low") is not None:
                rr["low"] = {"value": o["ref_low"]}
            if o.get("ref_high") is not None:
                rr["high"] = {"value": o["ref_high"]}
            if o.get("ref_text"):
                rr["text"] = o["ref_text"]
            res["referenceRange"] = [rr]
        entries.append({"fullUrl": _urn(o["id"]), "resource": res})
    return {"resourceType": "Bundle", "id": str(uuid.uuid4()), "type": "collection", "timestamp": now.isoformat(timespec="seconds"),
            "meta": {"tag": [{"system": DISCLAIMER_SYSTEM, "code": "not-medical-advice", "display": disclaimer},
                             {"system": DISCLAIMER_SYSTEM, "code": "not-abdm-certified",
                              "display": "Exported by CareVault. Not validated against national profiles. No ABDM compliance is claimed."}]},
            "total": len(entries), "entry": entries}


def validate_bundle(b: dict) -> list[str]:
    errs = []

    def keys(res, kind, where):
        extra = set(res) - ALLOWED[kind]
        if extra:
            errs.append(f"{where}: unknown element(s) {sorted(extra)}")

    if not isinstance(b, dict) or b.get("resourceType") != "Bundle":
        return ["not a Bundle"]
    keys(b, "Bundle", "Bundle")
    if b.get("type") not in BUNDLE_TYPES:
        errs.append("Bundle.type missing or not a valid code")
    entries = b.get("entry", [])
    if b.get("total") is not None and b["total"] != len(entries):
        errs.append("Bundle.total does not match the number of entries")
    known = set()
    for i, e in enumerate(entries):
        if set(e) - {"fullUrl", "resource"} or "resource" not in e:
            errs.append(f"entry[{i}]: needs 'resource' and may only have fullUrl/resource")
            continue
        if "fullUrl" in e:
            known.add(e["fullUrl"])
    for i, e in enumerate(entries):
        r = e.get("resource", {})
        kind, where = r.get("resourceType"), f"entry[{i}]"
        if kind not in ALLOWED or kind == "Bundle":
            errs.append(f"{where}: unsupported resourceType {kind!r}"); continue
        keys(r, kind, where)
        if kind in ("MedicationStatement", "Observation"):
            ref = (r.get("subject") or {}).get("reference")
            if kind == "MedicationStatement" and not ref:
                errs.append(f"{where}: MedicationStatement.subject is required")
            if ref and ref not in known:
                errs.append(f"{where}: subject reference {ref} is not in the bundle")
        if kind == "MedicationStatement":
            if r.get("status") not in MED_STATUS:
                errs.append(f"{where}: status missing or invalid")
            if "medicationCodeableConcept" not in r:
                errs.append(f"{where}: medication[x] is required")
            for d in r.get("dosage", []):
                if set(d) - {"text", "asNeededBoolean"}:
                    errs.append(f"{where}: unexpected dosage element")
        if kind == "Observation":
            if r.get("status") not in OBS_STATUS:
                errs.append(f"{where}: status missing or invalid")
            if not isinstance(r.get("code"), dict) or not r["code"].get("text"):
                errs.append(f"{where}: code is required")
            q = r.get("valueQuantity")
            if q is not None:
                if not isinstance(q.get("value"), (int, float)) or isinstance(q.get("value"), bool):
                    errs.append(f"{where}: valueQuantity.value must be a number")
                if q.get("comparator") not in (None, *COMPARATORS):
                    errs.append(f"{where}: valueQuantity.comparator invalid")
                if set(q) - {"value", "unit", "comparator"}:
                    errs.append(f"{where}: unexpected valueQuantity element")
            for rr in r.get("referenceRange", []):
                if set(rr) - {"low", "high", "text"} or not rr:
                    errs.append(f"{where}: bad referenceRange")
    return errs
