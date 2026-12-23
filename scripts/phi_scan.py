"""Look for synthetic PHI markers in plaintext on disk. Usage:
    python scripts\\phi_scan.py MARKER [MARKER ...] --paths storage "%TEMP%"
Use ONLY synthetic markers (for example SYNTHETIC-PHI-MARKER-7731) in a throw-away profile. Exit 1 if any marker is found in plaintext."""
import os
import sys
from pathlib import Path


def scan(paths: list[Path], markers: list[str], max_bytes: int = 200_000_000) -> list[dict]:
    needles = {m: [m.encode("utf-8"), m.encode("utf-16-le")] for m in markers}
    hits = []
    for base in paths:
        files = [base] if base.is_file() else [p for p in base.rglob("*") if p.is_file()] if base.exists() else []
        for f in files:
            try:
                if f.stat().st_size > max_bytes:
                    continue
                data = f.read_bytes()
            except OSError:
                continue
            for m, forms in needles.items():
                if any(x in data for x in forms):
                    hits.append({"file": str(f), "marker": m})
    return hits


def main(argv: list[str]) -> int:
    if "--paths" not in argv or argv.index("--paths") == 0:
        print(__doc__)
        return 2
    i = argv.index("--paths")
    markers, paths = argv[:i], [Path(os.path.expandvars(p)) for p in argv[i + 1:]]
    hits = scan(paths, markers)
    for h in hits:
        print("PLAINTEXT:", h["marker"], "in", h["file"])
    print(f"{len(hits)} plaintext hit(s)")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
