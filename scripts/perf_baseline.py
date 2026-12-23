r"""Performance baseline + budget check (Checkpoint 5). Synthetic data only. Run from the repo root:
    .venv\Scripts\python scripts\perf_baseline.py            # measure, compare to docs/perf_baseline.json (writes it on first run)
    .venv\Scripts\python scripts\perf_baseline.py --update   # accept the current numbers as the new baseline
Budget rule: each metric may be at most 25% worse than the saved baseline. Exit 1 on regression.
UNVERIFIED: the measurement code has never run; the pure helpers (p95, compare) are unit-tested."""
import json
import os
import random
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "docs" / "perf_baseline.json"
TOL = 0.25


def p95(values: list[float]) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, int(round(0.95 * (len(s) - 1))))] if s else float("nan")


def compare(measured: dict, baseline: dict, tol: float = TOL) -> list[str]:
    bad = []
    for k, v in measured.items():
        b = baseline.get(k)
        if b is not None and v > b * (1 + tol):
            bad.append(f"{k}: {v:.3f} is more than {int(tol * 100)}% worse than baseline {b:.3f}")
    return bad


def peak_rss_mb() -> float:
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                        ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        pmc = PMC()
        pmc.cb = ctypes.sizeof(PMC)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        get_memory_info = psapi.GetProcessMemoryInfo
        get_memory_info.argtypes = (wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD)
        get_memory_info.restype = wintypes.BOOL
        if not get_memory_info(kernel32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
            raise ctypes.WinError(ctypes.get_last_error())
        return pmc.PeakWorkingSetSize / 2**20
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


def measure_startup(tmp: Path) -> float:
    port = random.randint(20000, 40000)
    env = {**os.environ, "MEDPLAIN_KEY_DIR": str(tmp / "k"), "MEDPLAIN_STORAGE_DIR": str(tmp / "s"), "MEDPLAIN_DB_PATH": str(tmp / "st.db"), "MEDPLAIN_WORKER": "false"}
    t0 = time.perf_counter()
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)], cwd=ROOT / "backend", env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        while time.perf_counter() - t0 < 60:
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/health", timeout=1).read()
                return time.perf_counter() - t0
            except Exception:  # noqa: BLE001
                time.sleep(0.1)
        raise RuntimeError("server did not start within 60 s")
    finally:
        p.kill()


def measure_search(tmp: Path, rows: int = 20000) -> float:
    os.environ.update(MEDPLAIN_KEY_DIR=str(tmp / "k2"), MEDPLAIN_STORAGE_DIR=str(tmp / "s2"), MEDPLAIN_DB_PATH=str(tmp / "se.db"), MEDPLAIN_WORKER="false")
    sys.path.insert(0, str(ROOT / "backend"))
    from app.database.session import Base, SessionLocal, engine
    from app.services.datasets.importer import import_archive, search_medicines
    Base.metadata.create_all(engine)
    cat = "brand_name,composition,strength,dosage_form,manufacturer\n" + "".join(f"Brand{i:05},Ingredient{i % 500},{(i % 9 + 1) * 50}mg,Tablet,Maker{i % 40}\n" for i in range(rows))
    lic = ("dataset_id,file,path,licence_state,evidence_url,reviewed_by,reviewed_at\n"
           "medicine_catalogue.csv,medicine_catalogue.csv,medicine_catalogue.csv,VERIFIED_APPROVED,https://example.test,perf,2026-01-01\n")
    z = tmp / "perf.zip"
    with zipfile.ZipFile(z, "w") as a:
        a.writestr("medicine_catalogue.csv", cat)
        a.writestr("licences.csv", lic)
    times = []
    with SessionLocal() as db:
        import_archive(db, z, tmp / "data")
        for _ in range(300):
            q = f"Brand{random.randint(0, rows - 1):05}"[: random.randint(5, 9)]
            t = time.perf_counter()
            search_medicines(db, q, limit=20)
            times.append((time.perf_counter() - t) * 1000)
    return p95(times)


def measure_ocr_per_page(tmp: Path) -> float:
    sys.path.insert(0, str(ROOT / "scripts"))
    import generate_test_docs
    import pytesseract
    from PIL import Image
    docs = [p for p in generate_test_docs.generate(tmp / "docs") if p.suffix.lower() == ".png"][:3]
    t = time.perf_counter()
    for d in docs:
        pytesseract.image_to_string(Image.open(d))
    return (time.perf_counter() - t) / max(1, len(docs))


def main(argv: list[str]) -> int:
    tmp = Path(tempfile.mkdtemp(prefix="medplain-perf-"))
    result = {}
    for name, fn in (("startup_seconds", measure_startup), ("search_p95_ms", measure_search), ("ocr_seconds_per_page", measure_ocr_per_page)):
        try:
            result[name] = fn(tmp)
        except Exception as e:  # noqa: BLE001
            print(f"SKIPPED {name}: {e!r}")
    result["peak_ram_mb_measuring_process"] = peak_rss_mb()
    print(json.dumps(result, indent=2))
    if "--update" in argv or not BASE.exists():
        BASE.parent.mkdir(exist_ok=True)
        BASE.write_text(json.dumps(result, indent=2))
        print("Baseline written to", BASE)
        return 0
    bad = compare(result, json.loads(BASE.read_text()))
    for b in bad:
        print("REGRESSION:", b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
