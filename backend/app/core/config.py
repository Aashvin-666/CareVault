import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

def _load_env() -> None:
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())

_load_env()

class Settings:
    host = os.environ.get("MEDPLAIN_HOST", "127.0.0.1")
    storage_dir = ROOT / os.environ.get("MEDPLAIN_STORAGE_DIR", "storage")
    db_path = ROOT / os.environ.get("MEDPLAIN_DB_PATH", "storage/medplain.db")
    session_hours = int(os.environ.get("MEDPLAIN_SESSION_HOURS", "8"))
    cookie_secure = os.environ.get("MEDPLAIN_COOKIE_SECURE", "false") == "true"
    max_login_attempts = 5
    lockout_seconds = 300
    max_upload_bytes = int(os.environ.get("MEDPLAIN_MAX_UPLOAD_MB", "25")) * 1024 * 1024
    max_pixels = 50_000_000
    max_pages = 50
    worker_enabled = os.environ.get("MEDPLAIN_WORKER", "true") == "true"
    lan_mode = os.environ.get("MEDPLAIN_LAN_MODE", "false") == "true"

settings = Settings()
DISCLAIMER = (
    "CareVault is an informational document-understanding and organization tool. It does not "
    "diagnose diseases, prescribe treatment, modify medication instructions or replace a "
    "qualified doctor, pharmacist or healthcare professional. All extracted medical "
    "information must be checked against the original document."
)
