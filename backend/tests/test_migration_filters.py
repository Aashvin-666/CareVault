import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

from migrations.filters import include_object

BACKEND = Path(__file__).parents[1]

def test_alembic_filter_excludes_fts_virtual_and_shadow_tables():
    assert not include_object(None, "medicine_catalog_fts", "table", True, None)
    assert not include_object(None, "medicine_catalog_fts_data", "table", True, None)
    assert include_object(None, "medicine_catalog", "table", True, None)

def test_alembic_upgrade_from_empty_database(tmp_path):
    env = {
        **os.environ,
        "MEDPLAIN_DB_PATH": str(tmp_path / "scratch.db"),
        "MEDPLAIN_STORAGE_DIR": str(tmp_path / "storage"),
        "MEDPLAIN_KEY_DIR": str(tmp_path / "keys"),
        "MEDPLAIN_WORKER": "false",
    }
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", "head"],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    with closing(sqlite3.connect(tmp_path / "scratch.db")) as db:
        assert db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        assert db.execute(
            "SELECT version_num FROM alembic_version"
        ).fetchone()[0] == "0001"
