"""Verify the tamper-evident audit log without starting the app (no SQLAlchemy needed).

    python -m app.audit_cli verify [db_path] [--head-file head.txt]
    python -m app.audit_cli anchor [db_path] head.txt

LIMITS (by design): the hash chain detects edits to or deletion of earlier entries. It cannot stop someone
who controls the machine from rewriting the whole chain, and it cannot see entries deleted from the END
unless you keep a copy of the latest hash somewhere else ('anchor'). Keep head.txt off this computer."""
import hashlib
import sqlite3
import sys
from pathlib import Path


def _entry_hash(prev: str, user_id, action: str, detail: str) -> str:
    return hashlib.sha256(f"{prev}|{user_id}|{action}|{detail}".encode()).hexdigest()


def verify_db(path: str, head_file: str | None = None) -> dict:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        rows = con.execute("SELECT id, user_id, action, detail, prev_hash, entry_hash FROM audit_logs ORDER BY id").fetchall()
    finally:
        con.close()
    prev = ""
    for id_, user_id, action, detail, prev_hash, entry_hash in rows:
        if prev_hash != prev or entry_hash != _entry_hash(prev, user_id, action, detail or ""):
            return {"ok": False, "entries": len(rows), "first_bad_id": id_, "reason": "chain broken or entry edited"}
        prev = entry_hash
    if head_file and Path(head_file).exists():
        saved = Path(head_file).read_text().strip()
        if saved and saved != prev and not any(r[5] == saved for r in rows):
            return {"ok": False, "entries": len(rows), "reason": "saved head hash is missing: entries were removed or replaced"}
    return {"ok": True, "entries": len(rows), "head": prev}


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("verify", "anchor"):
        print(__doc__)
        return 2
    args = [a for a in argv[1:] if not a.startswith("--")]
    head = argv[argv.index("--head-file") + 1] if "--head-file" in argv else None
    if argv[0] == "anchor":
        db, out = (args + [None, None])[:2] if len(args) == 2 else (None, None)
        if not db or not out:
            print("usage: anchor <db_path> <head.txt>")
            return 2
        res = verify_db(db)
        if not res["ok"]:
            print("Refusing to anchor a broken chain:", res)
            return 1
        Path(out).write_text(res.get("head", ""))
        print("Anchored head of", res["entries"], "entries")
        return 0
    db = args[0] if args else str(Path(__file__).resolve().parents[2] / "storage" / "medplain.db")
    if not Path(db).exists():
        print("Database not found:", db)
        return 2
    res = verify_db(db, head)
    print(res)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
