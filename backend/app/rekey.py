r"""Convert OCR text between the master key and per-profile keys. STOP THE SERVER FIRST and make a backup.
    python -m app.rekey seal   --i-have-a-backup [--dry-run]     master/plaintext -> per-profile keys
    python -m app.rekey unseal --i-have-a-backup [--dry-run]     per-profile keys -> master key (rollback)
Runs in ONE transaction. Every converted value is decrypted again and compared before commit; any mismatch aborts everything."""
import base64
import sys

from app.core import profile_crypto as PC
from app.core.crypto import MAGIC, decrypt_bytes, encrypt_bytes


def plain_of(raw: str | None, pid: str) -> str | None:
    if raw is None:
        return None
    if raw.startswith(PC.PREFIX):
        return PC.unseal(pid, raw)
    if raw.startswith("enc:"):
        try:
            blob = base64.b64decode(raw[4:], validate=True)
        except ValueError:
            return raw
        if blob[:4] == MAGIC:
            return decrypt_bytes(blob, b"field").decode()
    return raw


def to_profile(raw: str | None, pid: str) -> str | None:
    if raw is None or raw.startswith(PC.PREFIX):
        return raw
    out = str(PC.seal(pid, plain_of(raw, pid)))
    if plain_of(out, pid) != plain_of(raw, pid):
        raise RuntimeError("verification failed")
    return out


def to_master(raw: str | None, pid: str) -> str | None:
    if raw is None or not raw.startswith(PC.PREFIX):
        return raw
    plain = PC.unseal(pid, raw)
    out = "enc:" + base64.b64encode(encrypt_bytes(plain.encode(), b"field")).decode()
    if plain_of(out, pid) != plain:
        raise RuntimeError("verification failed")
    return out


class SqliteDb:
    """Adapter so the same logic runs on a plain sqlite3 connection (tests) and on SQLAlchemy (app)."""
    def __init__(self, con):
        self.con = con

    def all(self, sql, params=None):
        return self.con.execute(sql, params or {}).fetchall()

    def run(self, sql, params=None):
        self.con.execute(sql, params or {})


class SaDb:
    def __init__(self, conn):
        from sqlalchemy import text
        self.conn, self._t = conn, text

    def all(self, sql, params=None):
        return self.conn.execute(self._t(sql), params or {}).all()

    def run(self, sql, params=None):
        self.conn.execute(self._t(sql), params or {})


def rotate_profile(db, pid: str) -> int:
    """Add a new key version for the profile and re-encrypt every sealed value under it. Caller commits, THEN calls finish_rotation."""
    from app.core import envelope
    from app.core.sealed_columns import SPECS
    ks = PC._store()
    ks.rotate(pid)
    n = 0
    for spec in SPECS:
        for (rid,) in db.all(spec["ids"], {"p": pid}):
            row = db.all(f"SELECT {', '.join(spec['attrs'])} FROM {spec['table']} WHERE id = :i", {"i": rid})[0]
            new = []
            for v in row:
                if isinstance(v, str) and v.startswith(PC.PREFIX):
                    blob = base64.b64decode(v[len(PC.PREFIX):])
                    out = ks.reencrypt(pid, blob, PC._aad(pid))
                    if envelope.decrypt(ks.key(pid, envelope.blob_version(out))[1], out, PC._aad(pid)) != \
                            envelope.decrypt(ks.key(pid, envelope.blob_version(blob))[1], blob, PC._aad(pid)):
                        raise RuntimeError("verification failed")
                    v = PC.PREFIX + base64.b64encode(out).decode()
                new.append(v)
            if new != list(row):
                n += 1
                sets = ", ".join(f"{a} = :v{k}" for k, a in enumerate(spec["attrs"]))
                db.run(f"UPDATE {spec['table']} SET {sets} WHERE id = :id", {**{f"v{k}": v for k, v in enumerate(new)}, "id": rid})
    return n


def finish_rotation(pid: str) -> None:
    PC._store().retire_old(pid)


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("seal", "unseal"):
        print(__doc__)
        return 2
    if "--i-have-a-backup" not in argv:
        print("Refusing to run without --i-have-a-backup (create one in the app first).")
        return 2
    from sqlalchemy import text

    from app.core.sealed_columns import SPECS
    from app.database.session import engine
    fn = to_profile if argv[0] == "seal" else to_master
    changed = total = 0
    with engine.begin() as conn:
        for spec in SPECS:
            cols = ", ".join(spec["attrs"])
            for row in conn.execute(text(f"SELECT id, {cols} FROM {spec['table']}")).all():
                total += 1
                pid = conn.execute(text(spec["by_id"]), {"i": row[0]}).scalar()
                if pid is None:
                    raise RuntimeError(f"{spec['table']} row {row[0]} has no profile")
                new = [fn(v, pid) for v in row[1:]]
                if new != list(row[1:]):
                    changed += 1
                    if "--dry-run" not in argv:
                        sets = ", ".join(f"{a} = :v{n}" for n, a in enumerate(spec["attrs"]))
                        conn.execute(text(f"UPDATE {spec['table']} SET {sets} WHERE id = :id"),
                                     {**{f"v{n}": v for n, v in enumerate(new)}, "id": row[0]})
        if "--dry-run" in argv:
            conn.rollback()
    print(f"{'Would change' if '--dry-run' in argv else 'Changed'} {changed} of {total} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
