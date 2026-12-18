"""Tests for the benchmark harness itself using fake benchmarks."""

from __future__ import annotations

import importlib.util
import io
import json
import math
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location("bench", ROOT / "scripts" / "bench.py")
assert _SPEC is not None
assert _SPEC.loader is not None
bench = importlib.util.module_from_spec(_SPEC)
sys.modules["bench"] = bench
_SPEC.loader.exec_module(bench)


class ReadingTimer:
    """Timer that replays a fixed list of readings."""

    def __init__(self, readings: list[float]) -> None:
        self._readings = list(readings)

    def __call__(self) -> float:
        if not self._readings:
            raise AssertionError("fake timer exhausted")
        return self._readings.pop(0)


class StepTimer:
    """Timer that advances by a fixed step on every reading."""

    def __init__(self, step: float = 0.001) -> None:
        self.step = step
        self.now = 0.0

    def __call__(self) -> float:
        self.now += self.step
        return self.now


def make_benchmark(
    name: str = "fake.one",
    group: str = "fake",
    iterations: int = 1,
) -> tuple[Any, dict[str, int]]:
    counters = {"setup": 0, "run": 0}

    def setup() -> int:
        counters["setup"] += 1
        return counters["setup"]

    def run(context: int) -> int:
        counters["run"] += 1
        return context

    benchmark = bench.Benchmark(
        name=name,
        group=group,
        setup=setup,
        run=run,
        iterations=iterations,
    )
    return benchmark, counters


def timing(name: str = "fake.one", median_ms: float = 1.0) -> Any:
    return bench.TimingResult(
        name=name,
        group="fake",
        iterations=1,
        samples_ms=(median_ms,),
        median_ms=median_ms,
        min_ms=median_ms,
        max_ms=median_ms,
        mean_ms=median_ms,
        stdev_ms=0.0,
        ops_per_second=1000.0 / median_ms,
    )


def write_budgets(tmp_path: Path, budgets: dict[str, float]) -> Path:
    path = tmp_path / "budgets.json"
    payload = {
        "schema": 1,
        "budgets": {name: {"max_median_ms": value} for name, value in budgets.items()},
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


class TestBenchmarkModel:
    def test_accepts_valid_definition(self) -> None:
        benchmark, _ = make_benchmark()
        assert benchmark.name == "fake.one"
        assert benchmark.iterations == 1

    def test_rejects_blank_name(self) -> None:
        with pytest.raises(ValueError, match="name"):
            bench.Benchmark(name=" ", group="g", setup=lambda: None, run=lambda _: None)

    def test_rejects_blank_group(self) -> None:
        with pytest.raises(ValueError, match="group"):
            bench.Benchmark(name="n", group=" ", setup=lambda: None, run=lambda _: None)

    def test_rejects_non_callable_setup(self) -> None:
        with pytest.raises(ValueError, match="callable"):
            bench.Benchmark(name="n", group="g", setup=object(), run=lambda _: None)

    @pytest.mark.parametrize("iterations", [0, -1, True, 1.5])
    def test_rejects_invalid_iterations(self, iterations: object) -> None:
        with pytest.raises(ValueError, match="iterations"):
            bench.Benchmark(
                name="n",
                group="g",
                setup=lambda: None,
                run=lambda _: None,
                iterations=iterations,  # type: ignore[arg-type]
            )


class TestRegistry:
    def test_orders_benchmarks_by_name(self) -> None:
        registry = bench.BenchmarkRegistry((make_benchmark("zeta")[0], make_benchmark("alpha")[0]))
        assert registry.names() == ("alpha", "zeta")
        assert [item.name for item in registry.benchmarks()] == ["alpha", "zeta"]

    def test_rejects_duplicate_names(self) -> None:
        first, _ = make_benchmark("same")
        second, _ = make_benchmark("same")
        with pytest.raises(ValueError, match="Duplicate"):
            bench.BenchmarkRegistry((first, second))

    def test_rejects_non_benchmark(self) -> None:
        with pytest.raises(ValueError, match="Benchmark"):
            bench.BenchmarkRegistry((object(),))  # type: ignore[arg-type]

    def test_get_returns_none_for_unknown(self) -> None:
        registry = bench.BenchmarkRegistry((make_benchmark("known")[0],))
        assert registry.get("known") is not None
        assert registry.get("missing") is None

    def test_select_matches_glob_substring_and_case(self) -> None:
        registry = bench.BenchmarkRegistry(
            (
                make_benchmark("graph.path")[0],
                make_benchmark("search.term")[0],
                make_benchmark("search.phrase")[0],
            )
        )
        assert [item.name for item in registry.select(["graph.*"])] == ["graph.path"]
        assert [item.name for item in registry.select(["phrase"])] == ["search.phrase"]
        assert [item.name for item in registry.select(["SEARCH"])] == [
            "search.phrase",
            "search.term",
        ]
        assert len(registry.select([])) == 3

    def test_select_rejects_blank_pattern(self) -> None:
        registry = bench.BenchmarkRegistry((make_benchmark("a.b")[0],))
        with pytest.raises(ValueError, match="pattern"):
            registry.select(["  "])


class TestMeasure:
    def test_statistics_from_readings(self) -> None:
        benchmark, _ = make_benchmark(iterations=2)
        timer = ReadingTimer([0.0, 0.002, 0.0, 0.004, 0.0, 0.006])
        result = bench.measure(benchmark, samples=3, warmup=0, timer=timer)
        assert result.samples_ms == pytest.approx((1.0, 2.0, 3.0))
        assert result.median_ms == pytest.approx(2.0)
        assert result.min_ms == pytest.approx(1.0)
        assert result.max_ms == pytest.approx(3.0)
        assert result.mean_ms == pytest.approx(2.0)
        assert result.stdev_ms == pytest.approx(1.0)
        assert result.ops_per_second == pytest.approx(500.0)

    def test_setup_runs_per_warmup_and_sample(self) -> None:
        benchmark, counters = make_benchmark(iterations=3)
        bench.measure(benchmark, samples=4, warmup=2, timer=StepTimer())
        assert counters["setup"] == 6
        assert counters["run"] == 18

    def test_non_positive_elapsed_is_clamped(self) -> None:
        benchmark, _ = make_benchmark()
        result = bench.measure(benchmark, samples=1, warmup=0, timer=ReadingTimer([5.0, 5.0]))
        assert result.median_ms > 0.0
        assert math.isfinite(result.ops_per_second)

    @pytest.mark.parametrize(("samples", "warmup"), [(0, 0), (1, -1)])
    def test_rejects_invalid_counts(self, samples: int, warmup: int) -> None:
        benchmark, _ = make_benchmark()
        with pytest.raises(ValueError):
            bench.measure(benchmark, samples=samples, warmup=warmup, timer=StepTimer())


class TestBudgets:
    def test_reads_valid_file(self, tmp_path: Path) -> None:
        path = write_budgets(tmp_path, {"a.b": 12.5})
        assert bench.load_budgets(path) == {"a.b": 12.5}

    @pytest.mark.parametrize(
        "payload",
        [
            [],
            {"schema": 2, "budgets": {"a": {"max_median_ms": 1}}},
            {"schema": 1},
            {"schema": 1, "budgets": {}},
            {"schema": 1, "budgets": {"a": 1}},
            {"schema": 1, "budgets": {"a": {"max_median_ms": True}}},
            {"schema": 1, "budgets": {"a": {"max_median_ms": -1}}},
            {"schema": 1, "budgets": {"a": {"max_median_ms": "1"}}},
            {"schema": 1, "budgets": {" ": {"max_median_ms": 1}}},
        ],
    )
    def test_rejects_malformed_files(self, tmp_path: Path, payload: object) -> None:
        path = tmp_path / "bad.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        with pytest.raises(bench.BudgetError):
            bench.load_budgets(path)

    def test_real_budgets_cover_every_registered_benchmark(self) -> None:
        budgets = bench.load_budgets(bench.DEFAULT_BUDGETS)
        assert set(budgets) == set(bench.BENCHMARKS.names())


class TestReport:
    def test_entry_status(self) -> None:
        assert bench.ReportEntry(timing("a"), None).status == "unbudgeted"
        assert bench.ReportEntry(timing("a"), 2.0).status == "pass"
        assert bench.ReportEntry(timing("a", median_ms=3.0), 2.0).status == "fail"

    def test_entries_keep_name_order(self) -> None:
        entries = bench.build_entries((timing("zeta"), timing("alpha")), {"alpha": 1.0})
        assert [entry.result.name for entry in entries] == ["alpha", "zeta"]
        assert entries[0].budget_ms == 1.0
        assert entries[1].budget_ms is None

    def test_payload_is_sorted_and_summarized(self) -> None:
        entries = (
            bench.ReportEntry(timing("zeta", median_ms=2.0), 5.0),
            bench.ReportEntry(timing("alpha", median_ms=9.0), 5.0),
            bench.ReportEntry(timing("mid", median_ms=1.0)),
        )
        payload = bench.report_payload(entries, samples=3, warmup=1, check=True)
        assert payload["schema"] == bench.REPORT_SCHEMA
        assert payload["check"] is True
        assert payload["samples"] == 3
        assert payload["warmup"] == 1
        rows = payload["benchmarks"]
        assert [row["name"] for row in rows] == ["alpha", "mid", "zeta"]
        assert payload["summary"] == {
            "total": 3,
            "passed": 1,
            "failed": 1,
            "unbudgeted": 1,
            "ok": False,
        }
        assert set(rows[0]) == {
            "name",
            "group",
            "iterations",
            "samples",
            "median_ms",
            "min_ms",
            "max_ms",
            "mean_ms",
            "stdev_ms",
            "ops_per_second",
            "budget_ms",
            "status",
        }

    def test_table_columns(self) -> None:
        entries = (bench.ReportEntry(timing("a.b"), 5.0),)
        plain = bench.format_table(entries, show_budget=False)
        assert plain[0].startswith("benchmark")
        assert plain[0].count("ms") == 3
        assert "budget" not in plain[0]
        checked = bench.format_table(entries, show_budget=True)
        assert checked[0].endswith("budget ms  status")
        assert checked[2].rstrip().endswith("pass")


class TestMain:
    def registry(self) -> Any:
        return bench.BenchmarkRegistry(
            (make_benchmark("fake.slow")[0], make_benchmark("fake.fast")[0])
        )

    def run_main(self, argv: list[str], **kwargs: Any) -> tuple[int, str, str]:
        out = io.StringIO()
        err = io.StringIO()
        code = bench.main(
            argv,
            registry=kwargs.pop("registry", self.registry()),
            timer=kwargs.pop("timer", StepTimer()),
            out=out,
            err=err,
        )
        return code, out.getvalue(), err.getvalue()

    def test_list_outputs_sorted_names(self) -> None:
        code, output, _ = self.run_main(["--list"])
        assert code == 0
        lines = output.splitlines()
        assert lines[0].startswith("fake.fast")
        assert lines[1].startswith("fake.slow")

    def test_only_filters_and_json_shape(self, tmp_path: Path) -> None:
        code, output, _ = self.run_main(
            [
                "--only",
                "fake.fast",
                "--json",
                "--samples",
                "1",
                "--warmup",
                "0",
                "--budgets",
                str(tmp_path / "missing.json"),
            ]
        )
        assert code == 0
        payload = json.loads(output)
        assert [row["name"] for row in payload["benchmarks"]] == ["fake.fast"]
        assert payload["summary"]["total"] == 1
        assert payload["summary"]["ok"] is True

    def test_check_passes_with_generous_budget(self, tmp_path: Path) -> None:
        budgets = write_budgets(tmp_path, {"fake.fast": 10.0, "fake.slow": 10.0})
        code, output, _ = self.run_main(
            ["--check", "--samples", "1", "--warmup", "0", "--budgets", str(budgets)]
        )
        assert code == 0
        assert "pass" in output
        assert "fail" not in output

    def test_check_fails_with_tight_budget(self, tmp_path: Path) -> None:
        budgets = write_budgets(tmp_path, {"fake.fast": 0.1, "fake.slow": 10.0})
        code, output, _ = self.run_main(
            ["--check", "--samples", "1", "--warmup", "0", "--budgets", str(budgets)]
        )
        assert code == 1
        assert "fail" in output

    def test_check_rejects_unknown_budget_names(self, tmp_path: Path) -> None:
        budgets = write_budgets(tmp_path, {"ghost.bench": 1.0})
        code, _, error = self.run_main(
            [
                "--check",
                "--only",
                "fake.fast",
                "--samples",
                "1",
                "--warmup",
                "0",
                "--budgets",
                str(budgets),
            ]
        )
        assert code == 2
        assert "ghost.bench" in error

    def test_check_requires_readable_budgets(self, tmp_path: Path) -> None:
        code, _, error = self.run_main(["--check", "--budgets", str(tmp_path / "missing.json")])
        assert code == 2
        assert "budgets" in error

    @pytest.mark.parametrize(
        "argv",
        [
            ["--samples", "0"],
            ["--warmup", "-1"],
            ["--only", "nothing.matches"],
            ["--only", " "],
        ],
    )
    def test_usage_errors_exit_two(self, argv: list[str]) -> None:
        code, _, _ = self.run_main(argv)
        assert code == 2

    def test_json_output_is_deterministic(self, tmp_path: Path) -> None:
        argv = [
            "--json",
            "--samples",
            "2",
            "--warmup",
            "0",
            "--budgets",
            str(tmp_path / "missing.json"),
        ]
        first = self.run_main(argv)[1]
        second = self.run_main(argv)[1]
        assert first == second


class TestLazy:
    def test_lazy_caches_factory(self) -> None:
        calls: list[int] = []

        def factory() -> object:
            calls.append(1)
            return object()

        load = bench._lazy(factory)
        first = load()
        assert load() is first
        assert len(calls) == 1
