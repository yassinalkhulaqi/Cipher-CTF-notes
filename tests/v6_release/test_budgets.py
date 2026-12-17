"""Tests for performance budgets, measurements and regression comparison."""

from __future__ import annotations

import pytest

from redscribe.v6.release.budgets import (
    DEFAULT_BUDGETS,
    BudgetBaseline,
    BudgetComparison,
    BudgetError,
    BudgetSuite,
    Measurement,
    PerformanceBudget,
    RegressionReport,
    compare_to_baseline,
    default_budget_suite,
    evaluate,
    format_evaluation,
    summarize,
)
from redscribe.v6.release.types import BudgetOutcome, RegressionVerdict


def make_budget(
    name: str = "vault_read",
    *,
    operation: str = "vault.read",
    max_ticks: int = 40,
    max_allocations: int = 8,
    warn_ratio: float = 0.8,
) -> PerformanceBudget:
    return PerformanceBudget(
        name=name,
        operation=operation,
        max_ticks=max_ticks,
        max_allocations=max_allocations,
        warn_ratio=warn_ratio,
    )


def make_measurement(
    ticks: int = 10,
    allocations: int = 2,
    *,
    budget: str = "vault_read",
    sequence: int = 1,
    label: str = "",
) -> Measurement:
    return Measurement(
        budget=budget,
        ticks=ticks,
        allocations=allocations,
        sequence=sequence,
        label=label,
    )


class TestPerformanceBudget:
    def test_construction(self) -> None:
        budget = make_budget()
        assert budget.name == "vault_read"
        assert budget.key == "vault_read"
        assert budget.tick_ratio(20) == 0.5
        assert budget.allocation_ratio(4) == 0.5
        assert budget.warn_ratio == 0.8

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"name": "Bad Name"}, "budget name"),
            ({"operation": " "}, "operation"),
            ({"max_ticks": 0}, "max ticks"),
            ({"max_allocations": -1}, "max allocations"),
            ({"warn_ratio": 1.5}, "warn ratio"),
            ({"warn_ratio": float("nan")}, "finite"),
        ],
    )
    def test_invalid(self, kwargs: dict[str, object], match: str) -> None:
        values: dict[str, object] = {
            "name": "ok",
            "operation": "op",
            "max_ticks": 1,
            "max_allocations": 1,
        }
        values.update(kwargs)
        with pytest.raises(ValueError, match=match):
            PerformanceBudget(**values)  # type: ignore[arg-type]

    def test_zero_allocation_budget(self) -> None:
        budget = make_budget(max_allocations=0)
        assert budget.allocation_ratio(0) == 0.0
        assert budget.allocation_ratio(1) == 1.0
        evaluation = evaluate(budget, make_measurement(ticks=1, allocations=1))
        assert evaluation.outcome is BudgetOutcome.FAIL
        assert evaluation.failures() == ("allocations",)

    def test_with_limits(self) -> None:
        tightened = make_budget().with_limits(max_ticks=5, max_allocations=1)
        assert tightened.max_ticks == 5
        assert tightened.max_allocations == 1
        assert tightened.operation == "vault.read"

    def test_round_trip(self) -> None:
        budget = make_budget()
        assert PerformanceBudget.from_dict(budget.as_dict()) == budget
        assert (
            PerformanceBudget.from_dict(
                {"name": "x", "operation": "op", "max_ticks": "3", "max_allocations": 1}
            ).max_ticks
            == 3
        )


class TestMeasurement:
    def test_construction(self) -> None:
        measurement = make_measurement(label="cold")
        assert measurement.sequence == 1
        assert measurement.label == "cold"

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"budget": "Bad Name"}, "budget"),
            ({"ticks": -1}, "ticks"),
            ({"allocations": -2}, "allocations"),
            ({"sequence": 0}, "sequence"),
        ],
    )
    def test_invalid(self, kwargs: dict[str, object], match: str) -> None:
        values: dict[str, object] = {"budget": "b", "ticks": 1, "allocations": 1}
        values.update(kwargs)
        with pytest.raises(ValueError, match=match):
            Measurement(**values)  # type: ignore[arg-type]

    def test_round_trip(self) -> None:
        measurement = make_measurement(12, 3, sequence=4)
        assert Measurement.from_dict(measurement.as_dict()) == measurement
        assert Measurement.from_dict({"budget": "b", "ticks": "5", "allocations": "1"}).ticks == 5


class TestEvaluation:
    @pytest.mark.parametrize(
        ("ticks", "allocations", "outcome"),
        [
            (10, 2, BudgetOutcome.PASS),
            (32, 2, BudgetOutcome.WARN),
            (40, 8, BudgetOutcome.WARN),
            (41, 2, BudgetOutcome.FAIL),
            (10, 9, BudgetOutcome.FAIL),
        ],
    )
    def test_outcomes(self, ticks: int, allocations: int, outcome: BudgetOutcome) -> None:
        evaluation = evaluate(make_budget(), make_measurement(ticks, allocations))
        assert evaluation.outcome is outcome
        assert evaluation.passed is (outcome is not BudgetOutcome.FAIL)
        assert evaluation.breached is (outcome is BudgetOutcome.FAIL)

    def test_ratios_and_failures(self) -> None:
        evaluation = evaluate(make_budget(), make_measurement(50, 10))
        assert evaluation.tick_ratio == 1.25
        assert evaluation.allocation_ratio == 1.25
        assert evaluation.worst_ratio == 1.25
        assert evaluation.failures() == ("ticks", "allocations")
        payload = evaluation.as_dict()
        assert payload["outcome"] == "fail"
        assert payload["failures"] == ["ticks", "allocations"]

    def test_mismatched_measurement(self) -> None:
        with pytest.raises(BudgetError, match="cannot be evaluated"):
            evaluate(make_budget(), make_measurement(budget="search_query"))

    def test_format_evaluation(self) -> None:
        evaluation = evaluate(make_budget(), make_measurement(10, 2))
        assert format_evaluation(evaluation) == "vault_read: pass (ticks 10/40, allocations 2/8)"


class TestBaselineComparison:
    def test_baseline_from_measurements(self) -> None:
        baseline = BudgetBaseline.from_measurements(
            [
                make_measurement(10, 2, sequence=1),
                make_measurement(12, 3, sequence=2),
                make_measurement(5, 1, budget="search_query", sequence=3),
            ],
            label="nightly",
        )
        assert baseline.get("vault_read") == (12, 3)
        assert baseline.get("search_query") == (5, 1)
        assert baseline.get("missing") is None
        assert baseline.names() == ("search_query", "vault_read")
        assert baseline.label == "nightly"

    def test_baseline_round_trip(self) -> None:
        baseline = BudgetBaseline(entries={"a": (1, 2), "b": (3, 0)})
        payload = baseline.as_dict()
        assert payload["entries"] == {"a": [1, 2], "b": [3, 0]}
        assert BudgetBaseline.from_dict(payload) == baseline

    @pytest.mark.parametrize(
        "raw",
        [
            {"entries": []},
            {"entries": {"a": [1]}},
            {"entries": {"Bad Name": [1, 2]}},
        ],
    )
    def test_baseline_invalid(self, raw: dict[str, object]) -> None:
        with pytest.raises(ValueError):
            BudgetBaseline.from_dict(raw)

    def test_comparison_verdicts(self) -> None:
        stable = BudgetComparison(
            name="a",
            baseline_ticks=10,
            current_ticks=10,
            baseline_allocations=2,
            current_allocations=2,
        )
        regressed = BudgetComparison(
            name="a",
            baseline_ticks=10,
            current_ticks=13,
            baseline_allocations=2,
            current_allocations=2,
        )
        improved = BudgetComparison(
            name="a",
            baseline_ticks=10,
            current_ticks=8,
            baseline_allocations=2,
            current_allocations=1,
        )
        assert stable.verdict is RegressionVerdict.STABLE
        assert regressed.verdict is RegressionVerdict.REGRESSED
        assert regressed.regressed
        assert regressed.tick_delta == 3
        assert regressed.allocation_delta == 0
        assert improved.verdict is RegressionVerdict.IMPROVED
        assert improved.tick_ratio == pytest.approx(0.8)

    def test_comparison_zero_baseline(self) -> None:
        comparison = BudgetComparison(
            name="a",
            baseline_ticks=0,
            current_ticks=5,
            baseline_allocations=0,
            current_allocations=0,
        )
        assert comparison.tick_ratio == 1.0
        assert comparison.allocation_ratio == 1.0
        assert comparison.verdict is RegressionVerdict.STABLE

    @pytest.mark.parametrize("threshold", [-0.1, 1.5])
    def test_comparison_threshold(self, threshold: float) -> None:
        with pytest.raises(ValueError):
            BudgetComparison(
                name="a",
                baseline_ticks=1,
                current_ticks=1,
                baseline_allocations=1,
                current_allocations=1,
                threshold=threshold,
            )

    def test_compare_to_baseline(self) -> None:
        baseline = BudgetBaseline(entries={"vault_read": (10, 2), "search_query": (5, 1)})
        evaluations = (
            evaluate(make_budget(), make_measurement(11, 2)),
            evaluate(
                make_budget("search_query", operation="search.query", max_ticks=20),
                make_measurement(3, 1, budget="search_query"),
            ),
        )
        report = compare_to_baseline(baseline, evaluations)
        assert report.ok
        assert report.summary() == {
            "total": 2,
            "improved": 1,
            "stable": 1,
            "regressed": 0,
        }
        assert report.by_name("search_query") is not None
        assert report.by_name("missing") is None
        assert [entry.name for entry in report.improvements()] == ["search_query"]
        assert report.as_dict()["ok"] is True

    def test_compare_detects_regression(self) -> None:
        baseline = BudgetBaseline(entries={"vault_read": (10, 2)})
        report = compare_to_baseline(
            baseline,
            (evaluate(make_budget(), make_measurement(40, 8)),),
        )
        assert not report.ok
        assert len(report.regressions()) == 1

    def test_compare_requires_baseline_entry(self) -> None:
        with pytest.raises(BudgetError, match="no entry"):
            compare_to_baseline(
                BudgetBaseline(entries={}),
                (evaluate(make_budget(), make_measurement(1, 0)),),
            )

    def test_compare_rejects_duplicates(self) -> None:
        evaluation = evaluate(make_budget(), make_measurement(1, 0))
        with pytest.raises(BudgetError, match="Duplicate"):
            compare_to_baseline(
                BudgetBaseline(entries={"vault_read": (1, 0)}),
                (evaluation, evaluation),
            )

    def test_report_rejects_duplicate_budgets(self) -> None:
        comparison = BudgetComparison(
            name="a",
            baseline_ticks=1,
            current_ticks=1,
            baseline_allocations=0,
            current_allocations=0,
        )
        with pytest.raises(ValueError, match="duplicate"):
            RegressionReport(comparisons=(comparison, comparison))


class TestBudgetSuite:
    def test_default_suite(self) -> None:
        suite = default_budget_suite()
        assert len(suite) == len(DEFAULT_BUDGETS)
        assert "vault_read" in suite
        assert suite.names() == tuple(sorted(suite.names()))
        assert suite.validate() == ()

    def test_register_and_remove(self) -> None:
        suite = BudgetSuite()
        budget = make_budget()
        assert suite.register(budget) == budget
        with pytest.raises(BudgetError, match="Duplicate"):
            suite.register(budget)
        assert suite.register(make_budget(max_ticks=1), replace=True).max_ticks == 1
        assert suite.unregister("vault_read")
        assert not suite.unregister("vault_read")

    def test_require(self) -> None:
        suite = default_budget_suite()
        assert suite.require("vault_read").operation == "vault.read"
        with pytest.raises(KeyError):
            suite.require("nope")

    def test_evaluate_and_evaluate_all(self) -> None:
        suite = default_budget_suite()
        evaluation = suite.evaluate("vault_read", make_measurement(10, 2))
        assert evaluation.passed
        everything = suite.evaluate_all(
            [
                make_measurement(10, 2),
                make_measurement(1, 0, budget="search_query"),
            ]
        )
        assert len(everything) == 2
        assert summarize(everything) == {"pass": 2, "warn": 0, "fail": 0}

    def test_validate_reports_duplicate_operation(self) -> None:
        suite = BudgetSuite(
            [
                make_budget("one", operation="same.op"),
                make_budget("two", operation="same.op"),
            ]
        )
        issues = suite.validate()
        assert [issue.code for issue in issues] == ["release.budget.duplicate_operation"]

    def test_validate_empty(self) -> None:
        assert BudgetSuite().validate()[0].code == "release.budget.empty_suite"

    def test_as_dict(self) -> None:
        payload = default_budget_suite().as_dict()
        assert len(payload["budgets"]) == len(DEFAULT_BUDGETS)

    def test_baseline_from_suite(self) -> None:
        suite = default_budget_suite()
        baseline = suite.baseline_from([make_measurement(4, 1)], label="suite")
        assert baseline.get("vault_read") == (4, 1)
        assert baseline.label == "suite"
