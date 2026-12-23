"""Checkpoint 0 synthetic end-to-end flow: upload -> OCR -> review -> confirm -> schedule -> PDF export.
Uses ONLY the stamped synthetic document, a throw-away database and key store. Run from the repo root:
    .venv\\Scripts\\python scripts\\e2e_flow.py
Exit code 0 only if every step passes. Output is a JSON step list (no patient data)."""
import json
import os
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
tmp = Path(tempfile.mkdtemp(prefix="medplain-e2e-"))
os.environ.update(MEDPLAIN_KEY_DIR=str(tmp / "keys"), MEDPLAIN_STORAGE_DIR=str(tmp / "storage"),
                  MEDPLAIN_DB_PATH=str(tmp / "e2e.db"), MEDPLAIN_WORKER="false")
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

steps = []


def step(name, ok, detail=""):
    steps.append({"step": name, "ok": bool(ok), "detail": str(detail)[:300]})
    return ok


def main() -> int:
    from fastapi.testclient import TestClient

    import generate_test_docs
    from app.core import hostguard, network
    from app.core.config import DISCLAIMER
    from app.database.session import Base, SessionLocal, engine
    from app.main import app
    from app.services.ocr.pipeline import run_job

    network.test_hosts.add("testclient")
    hostguard.extra_allowed.add("testserver")
    Base.metadata.create_all(engine)
    docs = generate_test_docs.generate(tmp / "synthetic")
    rx_png = next(p for p in docs if "prescription" in p.name)
    with TestClient(app) as c:
        r = c.post("/api/v1/auth/setup", json={"username": "e2e_owner", "password": "e2e-password-123"})
        if not step("account setup", r.status_code == 201, r.status_code):
            print(json.dumps(steps, indent=2))
            return 1
        c.headers["x-csrf-token"] = r.json()["csrf_token"]
        pid = c.get("/api/v1/profiles").json()[0]["id"]
        up = c.post(f"/api/v1/profiles/{pid}/documents/upload",
                    files={"file": (rx_png.name, rx_png.read_bytes(), "image/png")}, data={"category": "Prescription"})
        if not step("upload (synthetic stamped prescription)", up.status_code == 201, up.status_code):
            print(json.dumps(steps, indent=2))
            return 1
        did, jid = up.json()["document_id"], up.json()["job_id"]
        with SessionLocal() as db:
            run_job(db, jid)
        job = c.get("/api/v1/jobs").json()[0]
        if not step("OCR job", job["status"] == "completed", f"{job['status']} {job.get('error_category')}"):
            print(json.dumps(steps, indent=2))
            return 1
        fields = c.get(f"/api/v1/documents/{did}/fields").json()
        step("fields extracted unreviewed and with boxes", fields and all(f["verification_status"] == "extracted_unreviewed" and f["bbox"] for f in fields), len(fields))
        c.post(f"/api/v1/documents/{did}/prescription/parse")
        items = c.get(f"/api/v1/documents/{did}/prescription").json()["items"]
        step("prescription items parsed as candidates", len(items) >= 3, len(items))
        fixed = [i for i in items if i["frequency_code"] and not i["ambiguities"] and not i["is_prn"]]
        blocked = c.post(f"/api/v1/prescription-items/{fixed[0]['id']}/schedule", json={"start_date": date.today().isoformat()}) if fixed else None
        step("unconfirmed item cannot be scheduled", blocked is not None and blocked.status_code == 409)
        ok_confirm = bool(fixed) and c.post(f"/api/v1/prescription-items/{fixed[0]['id']}/review", json={"action": "accept"}).status_code == 200
        step("human confirms one item", ok_confirm)
        sch = c.post(f"/api/v1/prescription-items/{fixed[0]['id']}/schedule", json={"start_date": date.today().isoformat()}) if ok_confirm else None
        step("confirmed item scheduled", sch is not None and sch.status_code == 201, sch.status_code if sch is not None else "")
        tt = c.get(f"/api/v1/profiles/{pid}/timetable").json()
        step("timetable has fixed doses only", bool(tt["rows"]) and all(not i.get("is_prn") for r in tt["rows"] for i in r["items"]))
        pdf = c.get(f"/api/v1/profiles/{pid}/exports/timetable?fmt=pdf")
        step("PDF export", pdf.status_code == 200 and pdf.content[:5] == b"%PDF-" and pdf.headers.get("cache-control") == "no-store")
        js = c.get(f"/api/v1/profiles/{pid}/exports/timetable?fmt=json")
        step("export carries the verbatim disclaimer", DISCLAIMER in js.text)
        audit = c.get("/api/v1/security/audit").json()
        step("audit chain verifies", audit["chain"]["ok"], audit["chain"])
    print(json.dumps(steps, indent=2))
    return 0 if all(s["ok"] for s in steps) else 1


if __name__ == "__main__":
    try:
        code = main()
    except Exception as exc:  # report, never hide
        step("unexpected error", False, repr(exc))
        print(json.dumps(steps, indent=2))
        code = 1
    finally:
        from app.database.session import engine
        engine.dispose()
        shutil.rmtree(tmp)
    sys.exit(code)
