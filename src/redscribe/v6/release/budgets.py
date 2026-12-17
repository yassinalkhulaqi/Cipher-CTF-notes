"""Performance budgets, measurements and regression comparison.

A budget names an operation and the maximum deterministic ticks and
allocations it may consume. Measurements are recorded with a monotonic
sequence so evaluation and comparison never depend on the wall clock. Baseline
comparison answers the release question: did this train make anything slower?
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.release.types import (
    MAX_MESSAGE_LENGTH,
    BudgetOutcome,
    RegressionVerdict,
    as_float,
    as_int,
    ratio,
    require_int,
    require_key,
    require_text,
)


class BudgetError(RuntimeError):
    """Raised for invalid budget operations."""


def _require_number(value: object, label: str, *, minimum: float = 0.0) -> float:
    """Return a finite float within bounds, rejecting booleans."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"{label} must be numeric")
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        raise ValueError(f"{label} must be finite")
    if number < minimum:
        raise ValueError(f"{label} must be at least {minimum}")
    return number


@dataclass(frozen=True, slots=True)
class PerformanceBudget:
    """The allowed cost of one named operation."""

    name: str
    operation: str
    max_ticks: int
    max_allocations: int
    description: str = ""
    warn_ratio: float = 0.8

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", require_key(self.name, "budget name"))
        object.__setattr__(
            self,
            "operation",
            require_text(self.operation, "operation", MAX_MESSAGE_LENGTH),
        )
        object.__setattr__(
            self,
            "max_ticks",
            require_int(self.max_ticks, "max ticks", minimum=1, maximum=1_000_000_000),
        )
        object.__setattr__(
            self,
            "max_allocations",
            require_int(
                self.max_allocations,
                "max allocations",
                minimum=0,
                maximum=1_000_000_000,
            ),
        )
        if self.description:
            object.__setattr__(
                self,
                "description",
                require_text(self.description, "budget description", MAX_MESSAGE_LENGTH),
            )
        warn = _require_number(self.warn_ratio, "warn ratio")
        if warn > 1.0:
            raise ValueError("warn ratio must be between 0 and 1")
        object.__setattr__(self, "warn_ratio", warn)

    @property
    def key(self) -> str:
        """Return the stable identity of the budget."""
        return self.name

    def tick_ratio(self, ticks: int) -> float:
        """Return consumed ticks as a fraction of the tick budget."""
        return ratio(ticks, self.max_ticks)

    def allocation_ratio(self, allocations: int) -> float:
        """Return consumed allocations as a fraction of the allocation budget."""
        return ratio(allocations, self.max_allocations)

    def with_limits(self, *, max_ticks: int, max_allocations: int) -> PerformanceBudget:
        """Return a copy with new limits."""
        return PerformanceBudget(
            name=self.name,
            operation=self.operation,
            max_ticks=max_ticks,
            max_allocations=max_allocations,
            description=self.description,
            warn_ratio=self.warn_ratio,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "operation": self.operation,
            "max_ticks": self.max_ticks,
            "max_allocations": self.max_allocations,
            "description": self.description,
            "warn_ratio": self.warn_ratio,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> PerformanceBudget:
        """Build a budget from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Budget payload must be a mapping")
        return cls(
            name=str(raw.get("name", "")),
            operation=str(raw.get("operation", "")),
            max_ticks=as_int(raw.get("max_ticks"), 1),
            max_allocations=as_int(raw.get("max_allocations"), 0),
            description=str(raw.get("description", "")),
            warn_ratio=as_float(raw.get("warn_ratio"), 0.8),
        )


@dataclass(frozen=True, slots=True)
class Measurement:
    """One recorded cost sample for a budget."""

    budget: str
    ticks: int
    allocations: int
    sequence: int = 1
    label: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "budget", require_key(self.budget, "measurement budget"))
        object.__setattr__(
            self,
            "ticks",
            require_int(self.ticks, "ticks", minimum=0, maximum=1_000_000_000),
        )
        object.__setattr__(
            self,
            "allocations",
            require_int(self.allocations, "allocations", minimum=0, maximum=1_000_000_000),
        )
        object.__setattr__(
            self,
            "sequence",
            require_int(self.sequence, "measurement sequence", minimum=1),
        )
        if self.label:
            object.__setattr__(
                self,
                "label",
                require_text(self.label, "measurement label", MAX_MESSAGE_LENGTH),
            )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "budget": self.budget,
            "ticks": self.ticks,
            "allocations": self.allocations,
            "sequence": self.sequence,
            "label": self.label,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> Measurement:
        """Build a measurement from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Measurement payload must be a mapping")
        return cls(
            budget=str(raw.get("budget", "")),
            ticks=as_int(raw.get("ticks"), 0),
            allocations=as_int(raw.get("allocations"), 0),
            sequence=as_int(raw.get("sequence"), 1),
            label=str(raw.get("label", "")),
        )


@dataclass(frozen=True, slots=True)
class BudgetEvaluation:
    """A measurement judged against its budget."""

    budget: PerformanceBudget
    measurement: Measurement
    outcome: BudgetOutcome
    tick_ratio: float
    allocation_ratio: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "outcome", BudgetOutcome.parse(self.outcome))
        if self.measurement.budget != self.budget.name:
            raise ValueError("Measurement does not belong to this budget")

    @property
    def passed(self) -> bool:
        """Return whether the budget was kept (pass or warn)."""
        return self.outcome is not BudgetOutcome.FAIL

    @property
    def breached(self) -> bool:
        """Return whether the budget was exceeded."""
        return self.outcome is BudgetOutcome.FAIL

    @property
    def worst_ratio(self) -> float:
        """Return the larger of the tick and allocation ratios."""
        return max(self.tick_ratio, self.allocation_ratio)

    def failures(self) -> tuple[str, ...]:
        """Return the names of the limits that were exceeded."""
        exceeded: list[str] = []
        if self.measurement.ticks > self.budget.max_ticks:
            exceeded.append("ticks")
        if self.measurement.allocations > self.budget.max_allocations:
            exceeded.append("allocations")
        return tuple(exceeded)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "budget": self.budget.as_dict(),
            "measurement": self.measurement.as_dict(),
            "outcome": self.outcome.value,
            "passed": self.passed,
            "tick_ratio": self.tick_ratio,
            "allocation_ratio": self.allocation_ratio,
            "failures": list(self.failures()),
        }


def evaluate(budget: PerformanceBudget, measurement: Measurement) -> BudgetEvaluation:
    """Judge a measurement against a budget."""
    if measurement.budget != budget.name:
        raise BudgetError(
            f"Measurement for {measurement.budget} cannot be evaluated against {budget.name}"
        )
    tick_ratio = budget.tick_ratio(measurement.ticks)
    allocation_ratio = budget.allocation_ratio(measurement.allocations)
    worst = max(tick_ratio, allocation_ratio)
    if measurement.ticks > budget.max_ticks or measurement.allocations > budget.max_allocations:
        outcome = BudgetOutcome.FAIL
    elif worst >= budget.warn_ratio:
        outcome = BudgetOutcome.WARN
    else:
        outcome = BudgetOutcome.PASS
    return BudgetEvaluation(
        budget=budget,
        measurement=measurement,
        outcome=outcome,
        tick_ratio=tick_ratio,
        allocation_ratio=allocation_ratio,
    )


@dataclass(frozen=True, slots=True)
class BudgetBaseline:
    """Recorded reference costs used to detect regressions."""

    entries: Mapping[str, tuple[int, int]]
    label: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.entries, Mapping):
            raise ValueError("Baseline entries must be a mapping")
        normalized: dict[str, tuple[int, int]] = {}
        for name, value in self.entries.items():
            key = require_key(name, "baseline budget")
            if not isinstance(value, tuple) or len(value) != 2:
                raise ValueError(f"Baseline entry {key} must be a (ticks, allocations) pair")
            normalized[key] = (
                require_int(value[0], f"{key} ticks", minimum=0),
                require_int(value[1], f"{key} allocations", minimum=0),
            )
        object.__setattr__(self, "entries", normalized)
        if self.label:
            object.__setattr__(
                self,
                "label",
                require_text(self.label, "baseline label", MAX_MESSAGE_LENGTH),
            )

    @classmethod
    def from_measurements(
        cls,
        measurements: Iterable[Measurement],
        *,
        label: str = "",
    ) -> BudgetBaseline:
        """Build a baseline from the last measurement of each budget."""
        latest: dict[str, tuple[int, int]] = {}
        for measurement in sorted(measurements, key=lambda item: item.sequence):
            latest[measurement.budget] = (measurement.ticks, measurement.allocations)
        return cls(entries=latest, label=label)

    def get(self, name: str) -> tuple[int, int] | None:
        """Return the baseline cost of a budget, if recorded."""
        return self.entries.get(name)

    def names(self) -> tuple[str, ...]:
        """Return recorded budget names in stable order."""
        return tuple(sorted(self.entries))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "entries": {name: list(value) for name, value in sorted(self.entries.items())},
            "label": self.label,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> BudgetBaseline:
        """Build a baseline from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Baseline payload must be a mapping")
        entries = raw.get("entries", {})
        if not isinstance(entries, Mapping):
            raise ValueError("Baseline entries must be a mapping")
        pairs: dict[str, tuple[int, int]] = {}
        for name, value in entries.items():
            if not isinstance(value, (list, tuple)) or len(value) != 2:
                raise ValueError(f"Baseline entry {name} must be a pair")
            pairs[str(name)] = (int(value[0]), int(value[1]))
        return cls(entries=pairs, label=str(raw.get("label", "")))


@dataclass(frozen=True, slots=True)
class BudgetComparison:
    """One budget measured against its baseline."""

    name: str
    baseline_ticks: int
    current_ticks: int
    baseline_allocations: int
    current_allocations: int
    threshold: float = 0.1

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", require_key(self.name, "comparison budget"))
        for field_name in (
            "baseline_ticks",
            "current_ticks",
            "baseline_allocations",
            "current_allocations",
        ):
            object.__setattr__(
                self,
                field_name,
                require_int(getattr(self, field_name), field_name, minimum=0),
            )
        threshold = _require_number(self.threshold, "regression threshold")
        if threshold > 1.0:
            raise ValueError("regression threshold must be between 0 and 1")
        object.__setattr__(self, "threshold", threshold)

    @property
    def tick_delta(self) -> int:
        """Return the signed tick change."""
        return self.current_ticks - self.baseline_ticks

    @property
    def allocation_delta(self) -> int:
        """Return the signed allocation change."""
        return self.current_allocations - self.baseline_allocations

    @property
    def tick_ratio(self) -> float:
        """Return the current ticks relative to the baseline."""
        return ratio(self.current_ticks, self.baseline_ticks) if self.baseline_ticks else 1.0

    @property
    def allocation_ratio(self) -> float:
        """Return the current allocations relative to the baseline."""
        if not self.baseline_allocations:
            return 1.0
        return self.current_allocations / self.baseline_allocations

    @property
    def verdict(self) -> RegressionVerdict:
        """Classify the change as improved, stable or regressed."""
        worst = max(self.tick_ratio, self.allocation_ratio)
        best = min(self.tick_ratio, self.allocation_ratio)
        if worst > 1.0 + self.threshold:
            return RegressionVerdict.REGRESSED
        if worst <= 1.0 + self.threshold and best < 1.0 - self.threshold:
            return RegressionVerdict.IMPROVED
        return RegressionVerdict.STABLE

    @property
    def regressed(self) -> bool:
        """Return whether the budget regressed beyond the threshold."""
        return self.verdict is RegressionVerdict.REGRESSED

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "baseline_ticks": self.baseline_ticks,
            "current_ticks": self.current_ticks,
            "baseline_allocations": self.baseline_allocations,
            "current_allocations": self.current_allocations,
            "threshold": self.threshold,
            "tick_delta": self.tick_delta,
            "allocation_delta": self.allocation_delta,
            "verdict": self.verdict.value,
        }


@dataclass(frozen=True, slots=True)
class RegressionReport:
    """The comparison of every evaluated budget against a baseline."""

    comparisons: tuple[BudgetComparison, ...]
    threshold: float = 0.1

    def __post_init__(self) -> None:
        object.__setattr__(self, "comparisons", tuple(self.comparisons))
        names = [comparison.name for comparison in self.comparisons]
        if len(names) != len(set(names)):
            raise ValueError("Regression report contains duplicate budgets")

    @property
    def ok(self) -> bool:
        """Return whether no budget regressed."""
        return not self.regressions()

    def regressions(self) -> tuple[BudgetComparison, ...]:
        """Return comparisons that regressed beyond the threshold."""
        return tuple(
            comparison
            for comparison in self.comparisons
            if comparison.verdict is RegressionVerdict.REGRESSED
        )

    def improvements(self) -> tuple[BudgetComparison, ...]:
        """Return comparisons that improved beyond the threshold."""
        return tuple(
            comparison
            for comparison in self.comparisons
            if comparison.verdict is RegressionVerdict.IMPROVED
        )

    def stable(self) -> tuple[BudgetComparison, ...]:
        """Return comparisons inside the threshold band."""
        return tuple(
            comparison
            for comparison in self.comparisons
            if comparison.verdict is RegressionVerdict.STABLE
        )

    def by_name(self, name: str) -> BudgetComparison | None:
        """Return one comparison by budget name."""
        return next((item for item in self.comparisons if item.name == name), None)

    def summary(self) -> dict[str, int]:
        """Return counts per verdict."""
        return {
            "total": len(self.comparisons),
            "improved": len(self.improvements()),
            "stable": len(self.stable()),
            "regressed": len(self.regressions()),
        }

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "ok": self.ok,
            "threshold": self.threshold,
            "summary": self.summary(),
            "comparisons": [comparison.as_dict() for comparison in self.comparisons],
        }


def compare_to_baseline(
    baseline: BudgetBaseline,
    evaluations: Iterable[BudgetEvaluation],
    *,
    threshold: float = 0.1,
) -> RegressionReport:
    """Compare current evaluations against a stored baseline."""
    comparisons: list[BudgetComparison] = []
    seen: set[str] = set()
    for evaluation in evaluations:
        name = evaluation.budget.name
        if name in seen:
            raise BudgetError(f"Duplicate evaluation for budget: {name}")
        seen.add(name)
        reference = baseline.get(name)
        if reference is None:
            raise BudgetError(f"Baseline has no entry for budget: {name}")
        comparisons.append(
            BudgetComparison(
                name=name,
                baseline_ticks=reference[0],
                current_ticks=evaluation.measurement.ticks,
                baseline_allocations=reference[1],
                current_allocations=evaluation.measurement.allocations,
                threshold=threshold,
            )
        )
    return RegressionReport(comparisons=tuple(comparisons), threshold=threshold)


def summarize(evaluations: Iterable[BudgetEvaluation]) -> dict[str, int]:
    """Count evaluations per outcome."""
    counts = {"pass": 0, "warn": 0, "fail": 0}
    for evaluation in evaluations:
        counts[evaluation.outcome.value] += 1
    return counts


def format_evaluation(evaluation: BudgetEvaluation) -> str:
    """Render one evaluation as a compact line."""
    return (
        f"{evaluation.budget.name}: {evaluation.outcome.value} "
        f"(ticks {evaluation.measurement.ticks}/{evaluation.budget.max_ticks}, "
        f"allocations {evaluation.measurement.allocations}/{evaluation.budget.max_allocations})"
    )


class BudgetSuite:
    """A validated collection of budgets that evaluates measurements."""

    def __init__(self, budgets: Iterable[PerformanceBudget] = ()) -> None:
        self._budgets: dict[str, PerformanceBudget] = {}
        for budget in budgets:
            self.register(budget)

    def __len__(self) -> int:
        """Return the number of budgets."""
        return len(self._budgets)

    def __contains__(self, name: object) -> bool:
        """Return whether a budget name is registered."""
        return isinstance(name, str) and name in self._budgets

    def register(self, budget: PerformanceBudget, *, replace: bool = False) -> PerformanceBudget:
        """Add a budget, refusing duplicates unless a replacement is explicit."""
        if not isinstance(budget, PerformanceBudget):
            raise BudgetError("Budgets must be PerformanceBudget values")
        if budget.name in self._budgets and not replace:
            raise BudgetError(f"Duplicate budget: {budget.name}")
        self._budgets[budget.name] = budget
        return budget

    def unregister(self, name: str) -> bool:
        """Remove a budget and report whether it existed."""
        return self._budgets.pop(name, None) is not None

    def get(self, name: str) -> PerformanceBudget | None:
        """Return a budget by name."""
        return self._budgets.get(name)

    def require(self, name: str) -> PerformanceBudget:
        """Return a budget by name or raise ``KeyError``."""
        budget = self.get(name)
        if budget is None:
            raise KeyError(f"Unknown budget: {name}")
        return budget

    def names(self) -> tuple[str, ...]:
        """Return budget names in stable order."""
        return tuple(sorted(self._budgets))

    def ordered(self) -> tuple[PerformanceBudget, ...]:
        """Return budgets in name order."""
        return tuple(self._budgets[name] for name in self.names())

    def evaluate(self, name: str, measurement: Measurement) -> BudgetEvaluation:
        """Evaluate one measurement against a named budget."""
        return evaluate(self.require(name), measurement)

    def evaluate_all(self, measurements: Iterable[Measurement]) -> tuple[BudgetEvaluation, ...]:
        """Evaluate several measurements, preserving input order."""
        return tuple(self.evaluate(measurement.budget, measurement) for measurement in measurements)

    def baseline_from(
        self, measurements: Iterable[Measurement], *, label: str = ""
    ) -> BudgetBaseline:
        """Build a baseline from measurements."""
        return BudgetBaseline.from_measurements(measurements, label=label)

    def validate(self) -> tuple[ValidationIssue, ...]:
        """Check suite invariants."""
        issues: list[ValidationIssue] = []
        if not self._budgets:
            issues.append(
                ValidationIssue(
                    code="release.budget.empty_suite",
                    message="The budget suite has no entries",
                    path="budgets",
                )
            )
        operations: dict[str, str] = {}
        for budget in self.ordered():
            previous = operations.get(budget.operation)
            if previous is not None:
                issues.append(
                    ValidationIssue(
                        code="release.budget.duplicate_operation",
                        message=(
                            f"Budgets {previous} and {budget.name} measure the same operation"
                        ),
                        path=budget.name,
                    )
                )
            operations[budget.operation] = budget.name
        return tuple(issues)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"budgets": [budget.as_dict() for budget in self.ordered()]}


DEFAULT_BUDGETS: tuple[PerformanceBudget, ...] = (
    PerformanceBudget(
        name="vault_read",
        operation="vault.read",
        max_ticks=40,
        max_allocations=8,
        description="Read one checksummed document from the vault",
    ),
    PerformanceBudget(
        name="graph_layout",
        operation="graph.layout",
        max_ticks=120,
        max_allocations=64,
        description="Lay out an entity graph of one hundred nodes",
    ),
    PerformanceBudget(
        name="search_query",
        operation="search.query",
        max_ticks=60,
        max_allocations=16,
        description="Resolve a full-text search query",
    ),
    PerformanceBudget(
        name="notes_render",
        operation="notes.render",
        max_ticks=30,
        max_allocations=12,
        description="Render release notes markdown",
    ),
)


def default_budget_suite() -> BudgetSuite:
    """Build the budget suite shipped with RedScribe."""
    return BudgetSuite(DEFAULT_BUDGETS)
