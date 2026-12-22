import threading
import time

from app.database.session import SessionLocal
from app.models import ExtractionJob
from app.services.ocr.pipeline import recover_interrupted, run_job

_stop = threading.Event()

def _loop():
    while not _stop.is_set():
        with SessionLocal() as db:
            job = db.query(ExtractionJob).filter_by(status="queued").order_by(ExtractionJob.created_at).first()
            if job:
                run_job(db, job.id)
                continue
        time.sleep(1)

def start():
    with SessionLocal() as db:
        recover_interrupted(db)
    _stop.clear()
    threading.Thread(target=_loop, name="medplain-worker", daemon=True).start()

def stop():
    _stop.set()
