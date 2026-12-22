import io

from PIL import Image

from app.core.config import settings
from app.database.session import SessionLocal
from app.models import ExtractionJob
from app.services.ocr import pipeline
from app.services.ocr.pipeline import Line, OcrUnavailable, recover_interrupted, run_job


def png() -> bytes:
    b = io.BytesIO(); Image.new("RGB", (200, 100), "white").save(b, "PNG"); return b.getvalue()

def up(c, data=None, name="a.png", mime="image/png"):
    pid = c.get("/api/v1/profiles").json()[0]["id"]
    return pid, c.post(f"/api/v1/profiles/{pid}/documents/upload",
                       files={"file": (name, data or png(), mime)}, data={"category": "Lab Report"})

def process(job_id):
    with SessionLocal() as db:
        run_job(db, job_id)

def test_upload_queues_job_and_hides_original_name(authed):
    _, r = up(authed, name="../../evil.png")
    assert r.status_code == 201
    j = authed.get("/api/v1/jobs").json()[0]
    assert j["status"] == "queued"

def test_spoof_and_oversize(authed, monkeypatch):
    assert up(authed, data=b"hello", name="x.png")[1].status_code == 415
    monkeypatch.setattr(settings, "max_upload_bytes", 10)
    assert up(authed)[1].status_code == 413

def test_pipeline_fields_never_autoconfirmed(authed, monkeypatch):
    monkeypatch.setattr(pipeline, "ocr_lines", lambda img: [Line("Haemoglobin 11.2 g/dL", (0.1, 0.1, 0.5, 0.05), 0.91)])
    _, r = up(authed)
    process(r.json()["job_id"])
    did = r.json()["document_id"]
    fields = authed.get(f"/api/v1/documents/{did}/fields").json()
    assert len(fields) == 1 and fields[0]["verification_status"] == "extracted_unreviewed"
    assert fields[0]["bbox"] and fields[0]["engine"] == "tesseract"
    assert authed.get(f"/api/v1/documents/{did}").json()["status"] == "needs_review"
    fid = fields[0]["id"]
    assert authed.post(f"/api/v1/fields/{fid}/review", json={"action": "correct"}).status_code == 422
    r2 = authed.post(f"/api/v1/fields/{fid}/review", json={"action": "correct", "corrected_value": "Hb 11.3"})
    assert r2.json()["verification_status"] == "corrected_by_user" and r2.json()["raw_text"].startswith("Haemo")
    assert authed.post(f"/api/v1/fields/{fid}/review", json={"action": "accept"}).json()["verification_status"] == "user_confirmed"
    assert authed.post(f"/api/v1/fields/{fid}/review", json={"action": "bogus"}).status_code == 422

def test_ocr_failure_preserves_original_and_retry(authed, monkeypatch):
    def boom(img): raise OcrUnavailable("no tesseract")
    monkeypatch.setattr(pipeline, "ocr_lines", boom)
    _, r = up(authed)
    process(r.json()["job_id"])
    j = authed.get("/api/v1/jobs").json()[0]
    assert j["status"] == "failed" and j["error_category"] == "ocr_unavailable"
    assert authed.get(f"/api/v1/documents/{r.json()['document_id']}/pages/1/image").status_code == 200
    assert authed.post(f"/api/v1/jobs/{j['job_id']}/retry").status_code == 202

def test_interrupted_job_recovery(authed):
    _, r = up(authed)
    with SessionLocal() as db:
        db.get(ExtractionJob, r.json()["job_id"]).status = "running"; db.commit()
        assert recover_interrupted(db) == 1
        assert db.get(ExtractionJob, r.json()["job_id"]).status == "queued"

def test_document_delete_removes_file(authed):
    pid, r = up(authed)
    from app.services.documents.storage import docs_dir
    before = len(list(docs_dir().iterdir()))
    assert authed.delete(f"/api/v1/profiles/{pid}/documents/{r.json()['document_id']}").status_code == 204
    assert len(list(docs_dir().iterdir())) == before - 1

def test_unknown_document_404(authed):
    assert authed.get("/api/v1/documents/nope/fields").status_code == 404
