import importlib.util
import tempfile
from pathlib import Path

from app.services.ocr.private_tmp import private_temp, sweep_stale

spec = importlib.util.spec_from_file_location("phi_scan", Path(__file__).resolve().parents[2] / "scripts" / "phi_scan.py")


def _scan():
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_private_temp_redirects_and_wipes(tmp_path):
    before = tempfile.tempdir
    with private_temp(tmp_path / "t") as folder:
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(b"SYNTHETIC-PHI-MARKER-1")
            name = Path(f.name)
        assert name.parent == folder
    assert not folder.exists() and tempfile.tempdir == before


def test_private_temp_wipes_even_on_error(tmp_path):
    try:
        with private_temp(tmp_path / "t") as folder:
            (folder / "x.bin").write_bytes(b"secret")
            raise RuntimeError
    except RuntimeError:
        pass
    assert not folder.exists()


def test_sweep_removes_crash_leftovers(tmp_path):
    (tmp_path / "ocr-abc").mkdir()
    (tmp_path / "ocr-abc" / "p.png").write_bytes(b"x")
    (tmp_path / "keep").mkdir()
    assert sweep_stale(tmp_path) == 1 and (tmp_path / "keep").exists() and not (tmp_path / "ocr-abc").exists()


def test_phi_scan_finds_utf8_and_utf16_markers_and_clean_dirs(tmp_path):
    ps = _scan()
    (tmp_path / "a.db").write_bytes(b"xx SYNTHETIC-PHI-MARKER-7731 yy")
    (tmp_path / "b.bin").write_bytes("SYNTHETIC-PHI-MARKER-7731".encode("utf-16-le"))
    (tmp_path / "c.txt").write_bytes(b"nothing here")
    hits = ps.scan([tmp_path], ["SYNTHETIC-PHI-MARKER-7731"])
    assert sorted(Path(h["file"]).name for h in hits) == ["a.db", "b.bin"]
    assert ps.scan([tmp_path / "missing"], ["x"]) == [] and ps.main(["ZZZ-NOT-PRESENT", "--paths", str(tmp_path)]) == 0
