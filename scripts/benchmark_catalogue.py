"""Synthetic 253,973-row catalogue benchmark (SQLite + FTS5). Uses generated names only, no real data."""
import atexit
import random
import sqlite3
import statistics
import sys
import tempfile
import time
from pathlib import Path

N = int(sys.argv[1]) if len(sys.argv) > 1 else 253_973
random.seed(7)
A = ["Para", "Amox", "Metfor", "Ator", "Pant", "Ceti", "Dolo", "Azith", "Cipro", "Losar", "Amlo", "Telmi", "Rosu", "Levo", "Mont"]
B = ["cetamol", "icillin", "min", "vastatin", "oprazole", "rizine", "mycin", "floxacin", "tan", "dipine", "lukast", "thyroxine", "stat"]
F = ["tablet", "capsule", "syrup", "injection", "ointment"]
M = ["Alpha Labs", "Beta Pharma", "Gamma Remedies", "Delta Healthcare", "Kerala Test Pharma"]
rows = [(f"{random.choice(A)}{random.choice(B)} {random.randint(1, 999)}{random.choice(['','X','D','Plus'])}",
         f"{random.choice(A)}{random.choice(B)}", f"{random.choice([5, 10, 25, 50, 100, 250, 500, 650])} mg",
         random.choice(F), random.choice(M)) for _ in range(N)]
tempdir = tempfile.TemporaryDirectory(prefix="medplain-catalogue-benchmark-")
db = Path(tempdir.name) / "bench.db"
c = sqlite3.connect(db)
atexit.register(c.close)
c.execute("pragma journal_mode=WAL")
c.execute("create table medicine_catalog(id integer primary key, brand text, ingredients text, strength text, form text, manufacturer text)")
c.execute("create virtual table medicine_catalog_fts using fts5(brand, generic, ingredients, manufacturer)")
c.execute("create index ix_brand on medicine_catalog(lower(brand))")
t = time.perf_counter()
c.executemany("insert into medicine_catalog(brand, ingredients, strength, form, manufacturer) values (?,?,?,?,?)", rows)
c.execute("insert into medicine_catalog_fts(rowid, brand, generic, ingredients, manufacturer) select id, brand, '', ingredients, manufacturer from medicine_catalog")
c.commit()
load = time.perf_counter() - t

def timeit(sql, args, n=200):
    ts = []
    for _ in range(n):
        t0 = time.perf_counter(); c.execute(sql, args).fetchall(); ts.append((time.perf_counter() - t0) * 1000)
    ts.sort()
    return round(statistics.median(ts), 2), round(ts[int(n * 0.95)], 2)

probe = rows[N // 2][0]
res = {
    "rows": N, "load_seconds": round(load, 1), "db_mb": round(db.stat().st_size / 1e6, 1),
    "exact_brand_ms(p50,p95)": timeit("select id from medicine_catalog where lower(brand)=lower(?) limit 20", (probe,)),
    "fts_prefix_page1_ms(p50,p95)": timeit("select rowid from medicine_catalog_fts where medicine_catalog_fts match ? order by rank limit 20", ('"para"*',)),
    "fts_prefix_page_deep_ms(p50,p95)": timeit("select rowid from medicine_catalog_fts where medicine_catalog_fts match ? order by rank limit 20 offset 2000", ('"para"*',), 50),
    "fts_count_ms(p50,p95)": timeit("select count(*) from medicine_catalog_fts where medicine_catalog_fts match ?", ('"amox"*',), 50),
}
for k, v in res.items():
    print(f"{k}: {v}")
c.close()
tempdir.cleanup()
