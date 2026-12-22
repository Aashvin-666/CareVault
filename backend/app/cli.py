"""Offline commands: python -m app.cli backup|verify|restore <file>. Passphrase from MEDPLAIN_BACKUP_PASSPHRASE."""
import os
import sys
from pathlib import Path

from app.core.config import settings
from app.services import backup as B


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] not in ("backup", "verify", "restore"):
        print("usage: python -m app.cli backup|verify|restore <file>"); return 2
    pw = os.environ.get("MEDPLAIN_BACKUP_PASSPHRASE", "")
    f = Path(argv[1])
    try:
        if argv[0] == "backup":
            f.write_bytes(B.create_backup(settings.db_path, settings.storage_dir / "documents", pw))
            print(f"Encrypted backup written: {f}")
        else:
            blob = f.read_bytes()
            if argv[0] == "verify":
                files = B.open_backup(blob, pw)
                print(f"OK: {len(files)} files, integrity verified")
            else:
                print(B.restore_backup(blob, pw, settings.db_path, settings.storage_dir / "documents"))
    except B.BackupError as e:
        print(f"FAILED: {e}"); return 1
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
