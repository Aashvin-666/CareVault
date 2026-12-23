import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("perf", Path(__file__).resolve().parents[2] / "scripts" / "perf_baseline.py")
perf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(perf)


def test_p95_and_edge_cases():
    assert perf.p95(list(range(1, 101))) == 95 or perf.p95(list(range(1, 101))) == 96
    assert perf.p95([5]) == 5
    assert perf.p95([]) != perf.p95([])        # NaN


def test_budget_comparison_flags_only_real_regressions():
    base = {"a": 100.0, "b": 10.0}
    assert perf.compare({"a": 120.0, "b": 12.0}, base) == []
    bad = perf.compare({"a": 130.0, "b": 9.0}, base)
    assert len(bad) == 1 and bad[0].startswith("a:")
    assert perf.compare({"new_metric": 5}, base) == []


def test_peak_rss_is_positive():
    assert perf.peak_rss_mb() > 1
