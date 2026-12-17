"""Deterministic services for the v6 testing harness.

This module contains the executable half of the harness: the fixture factory,
the property-test engine with shrinking, golden-file and snapshot management,
report renderers, the suite runner and the facade service that composes them.
Everything is pure Python and deterministic; targets are ordinary callables and
randomness only ever comes from explicit :class:`PrngState` values.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from enum import Enum
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue, canonical_json
from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.harness.storage import (
    ContentStore,
    RunStore,
    StoreError,
    checksum_mapping,
)
from redscribe.v6.harness.types import (
    DEFAULT_EXAMPLES,
    DEFAULT_SEED,
    HARNESS_VERSION,
    MAX_SEED,
    ApprovalStatus,
    CaseKind,
    CaseSpec,
    CaseStatus,
    Counterexample,
    CoverageBudget,
    FixtureKind,
    FixtureRecord,
    FixtureSet,
    FixtureSpec,
    GoldenDiff,
    GoldenEntry,
    GoldenResult,
    GoldenStatus,
    HarnessRun,
    IntRange,
    PrngState,
    PropertyOutcome,
    PropertySpec,
    PropertyStats,
    ReportFormat,
    RunRecord,
    ShrinkStep,
    SnapshotApproval,
    SuiteReport,
    SuiteSpec,
    TestCaseResult,
    TestFailure,
    TestReport,
    diff_lines,
    generate,
    normalize_relative_path,
    sequence_id,
    shrink_candidates,
)
from redscribe.v6.harness.validation import (
    validate_fixture_spec,
    validate_property_spec,
    validate_report_payload,
    validate_run_payload,
    validate_suite_spec,
)

Target = Callable[..., Any]


class HarnessError(RuntimeError):
    """Base class for harness service errors."""


class UnknownTargetError(HarnessError):
    """Raised when a case references an unregistered target."""


class UnknownFixtureError(HarnessError):
    """Raised when a case references an unregistered fixture."""


class UnknownPropertyError(HarnessError):
    """Raised when a case references an unregistered property."""


class UnknownSuiteError(HarnessError):
    """Raised when a suite identifier is not registered."""


class GoldenError(HarnessError):
    """Raised for invalid golden-file operations."""


class DiscardExampleError(Exception):
    """Raised by a target to discard an unsuitable generated example."""


class GoldenMode(str, Enum):
    """Whether golden checks may write the approved baseline."""

    COMPARE = "compare"
    UPDATE = "update"

    @classmethod
    def parse(cls, value: GoldenMode | str) -> GoldenMode:
        """Parse a golden mode from text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown golden mode: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


_FIXTURE_DEFAULTS: dict[FixtureKind, dict[str, Any]] = {
    FixtureKind.ENTITY: {
        "title": "Fixture entity",
        "entity_kind": "note",
        "tags": ["fixture"],
        "revision": 1,
    },
    FixtureKind.EVENT: {
        "topic": "harness.fixture",
        "event_kind": "domain",
        "severity": "info",
    },
    FixtureKind.DOCUMENT: {
        "label": "fixture",
        "body": {"ok": True, "source": "harness"},
        "version": 1,
    },
    FixtureKind.COMMAND: {
        "title": "Fixture command",
        "category": "harness",
        "requires": ["read"],
    },
    FixtureKind.FINDING: {
        "title": "Fixture finding",
        "severity": "medium",
        "cvss": 5.0,
        "status": "open",
    },
}


class FixtureFactory:
    """Builds deterministic fixture records from declarative specs."""

    def __init__(self) -> None:
        self._specs: dict[str, FixtureSpec] = {}
        self._counters: dict[FixtureKind, int] = {}

    def register(self, spec: FixtureSpec) -> FixtureSpec:
        """Register or replace a fixture spec by name."""
        if not isinstance(spec, FixtureSpec):
            raise HarnessError("Fixture registration requires a FixtureSpec")
        self._specs[spec.name] = spec
        return spec

    def register_many(self, specs: Iterable[FixtureSpec]) -> tuple[FixtureSpec, ...]:
        """Register several specs and return them in input order."""
        return tuple(self.register(spec) for spec in specs)

    def specs(self) -> tuple[FixtureSpec, ...]:
        """Return registered specs sorted by name."""
        return tuple(self._specs[name] for name in sorted(self._specs))

    def spec(self, name: str) -> FixtureSpec | None:
        """Return one registered spec by name."""
        return self._specs.get(name)

    def require_spec(self, name: str) -> FixtureSpec:
        """Return one registered spec or raise."""
        spec = self.spec(name)
        if spec is None:
            raise UnknownFixtureError(f"Unknown fixture spec: {name}")
        return spec

    def unregister(self, name: str) -> bool:
        """Remove a fixture spec."""
        return self._specs.pop(name, None) is not None

    def reset(self) -> None:
        """Clear specs and the ad-hoc sequence counters."""
        self._specs.clear()
        self._counters.clear()

    def next_sequence(self, kind: FixtureKind | str) -> int:
        """Return the next ad-hoc sequence number for a kind."""
        resolved = FixtureKind.parse(kind)
        sequence = self._counters.get(resolved, 0) + 1
        self._counters[resolved] = sequence
        return sequence

    def defaults(self, kind: FixtureKind | str) -> dict[str, Any]:
        """Return a deep copy of the default fields for a kind."""
        resolved = FixtureKind.parse(kind)
        return copy.deepcopy(_FIXTURE_DEFAULTS[resolved])

    def build(self, spec: FixtureSpec | str) -> FixtureSet:
        """Materialize a fixture set from a spec or registered name."""
        resolved = self.require_spec(spec) if isinstance(spec, str) else spec
        if not isinstance(resolved, FixtureSpec):
            raise HarnessError("Fixture build requires a FixtureSpec or name")
        records: list[FixtureRecord] = []
        for sequence in range(resolved.start, resolved.end + 1):
            fields = self.defaults(resolved.kind)
            fields.update(resolved.overrides_for(sequence))
            records.append(
                FixtureRecord(
                    id=sequence_id(resolved.kind.value, sequence),
                    sequence=sequence,
                    kind=resolved.kind,
                    fields=fields,
                )
            )
        return FixtureSet(spec=resolved, records=tuple(records))

    def build_one(
        self,
        kind: FixtureKind | str,
        overrides: Mapping[str, Any] | None = None,
    ) -> FixtureRecord:
        """Build a single record with a stateful sequence-derived id."""
        resolved = FixtureKind.parse(kind)
        sequence = self.next_sequence(resolved)
        spec = FixtureSpec(
            name=f"{resolved.value}.adhoc",
            kind=resolved,
            count=1,
            start=sequence,
            overrides=dict(overrides or {}),
        )
        return self.build(spec).records[0]

    def build_many(self, names: Iterable[str]) -> tuple[FixtureSet, ...]:
        """Build several registered fixture sets in name order."""
        return tuple(self.build(name) for name in sorted(set(names)))


class PropertyRunner:
    """Executes declarative properties with deterministic shrinking."""

    def __init__(self) -> None:
        self._specs: dict[str, PropertySpec] = {}
        self._targets: dict[str, Target] = {}

    def register(self, spec: PropertySpec) -> PropertySpec:
        """Register or replace a property spec by name."""
        if not isinstance(spec, PropertySpec):
            raise HarnessError("Property registration requires a PropertySpec")
        self._specs[spec.name] = spec
        return spec

    def register_many(self, specs: Iterable[PropertySpec]) -> tuple[PropertySpec, ...]:
        """Register several property specs."""
        return tuple(self.register(spec) for spec in specs)

    def specs(self) -> tuple[PropertySpec, ...]:
        """Return registered specs sorted by name."""
        return tuple(self._specs[name] for name in sorted(self._specs))

    def spec(self, name: str) -> PropertySpec | None:
        """Return one registered spec by name."""
        return self._specs.get(name)

    def require_spec(self, name: str) -> PropertySpec:
        """Return one registered spec or raise."""
        spec = self.spec(name)
        if spec is None:
            raise UnknownPropertyError(f"Unknown property: {name}")
        return spec

    def register_target(self, name: str, target: Target) -> Target:
        """Register or replace a predicate callable."""
        if not isinstance(name, str) or not name:
            raise HarnessError("Target name cannot be blank")
        if not callable(target):
            raise HarnessError("Target must be callable")
        self._targets[name] = target
        return target

    def target(self, name: str) -> Target | None:
        """Return a registered target by name."""
        return self._targets.get(name)

    def require_target(self, name: str) -> Target:
        """Return a registered target or raise."""
        target = self.target(name)
        if target is None:
            raise UnknownTargetError(f"Unknown target: {name}")
        return target

    def reset(self) -> None:
        """Clear specs and targets."""
        self._specs.clear()
        self._targets.clear()

    def _generate(self, spec: PropertySpec, rng: PrngState) -> tuple[PrngState, dict[str, Any]]:
        """Draw one parameter mapping."""
        state = rng
        params: dict[str, Any] = {}
        for name, generator in spec.generators:
            state, params[name] = generate(generator, state)
        return state, params

    def _evaluate(self, predicate: Target, params: Mapping[str, Any]) -> tuple[bool | None, str]:
        """Call a predicate, mapping outcomes to (ok, message).

        ``None`` means the example was discarded by raising ``DiscardExampleError``.
        """
        try:
            result = predicate(**params)
        except DiscardExampleError:
            return None, ""
        except AssertionError as error:
            return False, str(error) or "assertion failed"
        except Exception as error:
            return False, f"{type(error).__name__}: {error}"
        if result is False:
            return False, "predicate returned False"
        return True, ""

    def _shrink(
        self,
        spec: PropertySpec,
        predicate: Target,
        params: Mapping[str, Any],
        message: str,
    ) -> tuple[dict[str, Any], tuple[ShrinkStep, ...], int, str]:
        """Greedily shrink a failing example, returning the minimal one."""
        current = dict(params)
        current_message = message
        steps: list[ShrinkStep] = []
        attempts = 0
        improved = True
        while improved and attempts < spec.shrink_limit:
            improved = False
            for name, generator in spec.generators:
                if name not in current:
                    continue
                for candidate_value in shrink_candidates(generator, current[name]):
                    if attempts >= spec.shrink_limit:
                        break
                    attempts += 1
                    candidate = dict(current)
                    candidate[name] = candidate_value
                    ok, candidate_message = self._evaluate(predicate, candidate)
                    if ok is False:
                        current = candidate
                        current_message = candidate_message or current_message
                        steps.append(
                            ShrinkStep(
                                attempt=attempts,
                                params=candidate,
                                message=current_message,
                            )
                        )
                        improved = True
                        break
                if improved:
                    break
        return current, tuple(steps), attempts, current_message

    def run(self, spec: PropertySpec | str, target: Target | None = None) -> PropertyOutcome:
        """Run a property for up to ``max_examples`` successful examples."""
        resolved = self.require_spec(spec) if isinstance(spec, str) else spec
        if not isinstance(resolved, PropertySpec):
            raise HarnessError("Property run requires a PropertySpec or name")
        predicate = target if target is not None else self.require_target(resolved.target)
        rng = PrngState(seed=resolved.seed)
        trace: list[Mapping[str, Any]] = []
        counterexample: Counterexample | None = None
        status = CaseStatus.PASSED
        examples = 0
        passed = 0
        failed = 0
        discarded = 0
        shrink_attempts = 0
        max_attempts = resolved.max_examples * 2
        attempt = 0
        while examples < resolved.max_examples and attempt < max_attempts:
            attempt += 1
            rng, params = self._generate(resolved, rng)
            if len(trace) < 10:
                trace.append(params)
            ok, message = self._evaluate(predicate, params)
            if ok is None:
                discarded += 1
                continue
            examples += 1
            if ok:
                passed += 1
                continue
            failed = 1
            status = CaseStatus.FAILED
            minimal, steps, used, final_message = self._shrink(
                resolved,
                predicate,
                params,
                message,
            )
            shrink_attempts += used
            counterexample = Counterexample(
                params=minimal,
                example_index=examples,
                shrink_steps=steps,
                message=final_message or message,
            )
            break
        stats = PropertyStats(
            examples=examples,
            passed=passed,
            failed=failed,
            discarded=discarded,
            shrink_attempts=shrink_attempts,
            ticks=examples + shrink_attempts,
        )
        return PropertyOutcome(
            spec=resolved,
            status=status,
            stats=stats,
            counterexample=counterexample,
            trace=tuple(trace),
        )


class GoldenFileManager:
    """Compares canonical outputs with approved golden files.

    In ``compare`` mode the approved baseline is never modified. In ``update``
    mode a mismatch or a missing file writes the received content through.
    Received content is always recorded so pending changes can be reviewed.
    """

    def __init__(
        self,
        store: ContentStore | None = None,
        *,
        mode: GoldenMode | str = GoldenMode.COMPARE,
    ) -> None:
        self.store = ContentStore() if store is None else store
        self.mode = GoldenMode.parse(mode)

    @property
    def revision(self) -> int:
        """Return the latest content revision."""
        return self.store.revision

    def entries(self) -> tuple[GoldenEntry, ...]:
        """Return approved golden entries in path order."""
        return tuple(
            GoldenEntry(path=entry.path, content=entry.content)
            for entry in self.store.approved_entries()
        )

    def approved_mapping(self) -> dict[str, str]:
        """Return approved content keyed by path."""
        return self.store.approved_mapping()

    def received_mapping(self) -> dict[str, str]:
        """Return received content keyed by path."""
        return self.store.received_mapping()

    def pending(self) -> tuple[str, ...]:
        """Return paths whose received content differs from the baseline."""
        return self.store.pending()

    def stale(self) -> tuple[str, ...]:
        """Return approved paths with no received content."""
        return self.store.stale()

    def checksum(self) -> str:
        """Return a checksum over the approved baseline."""
        return checksum_mapping(self.store.approved_mapping())

    def check(self, path: str, value: object) -> GoldenResult:
        """Compare a value's canonical JSON against its golden file."""
        return self.check_text(path, canonical_json(value))

    def check_text(self, path: str, received: str) -> GoldenResult:
        """Compare raw text against its golden file."""
        normalized = normalize_relative_path(path)
        if not isinstance(received, str):
            raise GoldenError("Golden content must be text")
        expected = self.store.approved(normalized)
        self.store.receive(normalized, received)
        if expected is None:
            if self.mode is GoldenMode.UPDATE:
                self.store.approve(normalized)
                return GoldenResult(
                    path=normalized,
                    status=GoldenStatus.UPDATED,
                    received=received,
                    expected=None,
                )
            return GoldenResult(
                path=normalized,
                status=GoldenStatus.MISSING,
                received=received,
                expected=None,
                diff=diff_lines(normalized, "", received),
            )
        if expected == received:
            return GoldenResult(
                path=normalized,
                status=GoldenStatus.MATCH,
                received=received,
                expected=expected,
            )
        if self.mode is GoldenMode.UPDATE:
            self.store.approve(normalized)
            return GoldenResult(
                path=normalized,
                status=GoldenStatus.UPDATED,
                received=received,
                expected=expected,
            )
        return GoldenResult(
            path=normalized,
            status=GoldenStatus.MISMATCH,
            received=received,
            expected=expected,
            diff=diff_lines(normalized, expected, received),
        )

    def update(self, path: str, value: object) -> GoldenResult:
        """Force-write a value into the approved baseline."""
        return self.update_text(path, canonical_json(value))

    def update_text(self, path: str, received: str) -> GoldenResult:
        """Force-write raw text into the approved baseline."""
        normalized = normalize_relative_path(path)
        if not isinstance(received, str):
            raise GoldenError("Golden content must be text")
        expected = self.store.approved(normalized)
        self.store.receive(normalized, received)
        self.store.approve(normalized)
        status = GoldenStatus.MATCH if expected == received else GoldenStatus.UPDATED
        return GoldenResult(
            path=normalized,
            status=status,
            received=received,
            expected=expected,
        )

    def check_many(self, outputs: Mapping[str, object]) -> tuple[GoldenResult, ...]:
        """Check a path-to-value mapping in sorted path order."""
        if not isinstance(outputs, Mapping):
            raise GoldenError("Golden outputs must be a mapping")
        return tuple(self.check(path, outputs[path]) for path in sorted(outputs))

    def approve(self, path: str) -> bool:
        """Promote received content for a path to the baseline."""
        return self.store.approve(path)

    def reject(self, path: str) -> bool:
        """Discard received content for a path."""
        return self.store.reject(path)

    def snapshot(self) -> dict[str, Any]:
        """Return a serializable manager snapshot."""
        return {
            "mode": self.mode.value,
            "revision": self.revision,
            "checksum": self.checksum(),
            "store": self.store.snapshot(),
        }


class SnapshotAsserter:
    """Path-based snapshot assertions with explicit approvals.

    Approved and received files are plain in-memory mappings. Assertions always
    record received content and report whether it is already approved, needs a
    review, or has no baseline yet.
    """

    def __init__(self, store: ContentStore | None = None) -> None:
        self.store = ContentStore() if store is None else store

    def assert_value(self, path: str, value: object) -> SnapshotApproval:
        """Assert a value's canonical JSON against its approved snapshot."""
        return self.assert_text(path, canonical_json(value))

    def assert_text(self, path: str, received: str) -> SnapshotApproval:
        """Assert raw text against its approved snapshot."""
        normalized = normalize_relative_path(path)
        if not isinstance(received, str):
            raise HarnessError("Snapshot content must be text")
        approved = self.store.approved(normalized)
        self.store.receive(normalized, received)
        if approved is None:
            return SnapshotApproval(
                path=normalized,
                received=received,
                status=ApprovalStatus.MISSING,
            )
        if approved == received:
            return SnapshotApproval(
                path=normalized,
                received=received,
                status=ApprovalStatus.APPROVED,
                approved=approved,
            )
        return SnapshotApproval(
            path=normalized,
            received=received,
            status=ApprovalStatus.RECEIVED,
            approved=approved,
            diff=diff_lines(normalized, approved, received),
        )

    def assert_many(self, snapshots: Mapping[str, object]) -> tuple[SnapshotApproval, ...]:
        """Assert a path-to-value mapping in sorted path order."""
        if not isinstance(snapshots, Mapping):
            raise HarnessError("Snapshots must be a mapping")
        return tuple(self.assert_value(path, snapshots[path]) for path in sorted(snapshots))

    def approve(self, path: str) -> bool:
        """Promote received content for a path to approved."""
        return self.store.approve(path)

    def approve_all(self) -> int:
        """Approve every pending snapshot and return the count."""
        return self.store.approve_all()

    def reject(self, path: str) -> bool:
        """Discard received content for a path."""
        return self.store.reject(path)

    def pending(self) -> tuple[str, ...]:
        """Return paths awaiting review."""
        return self.store.pending()

    def stale(self) -> tuple[str, ...]:
        """Return approved paths with no received content."""
        return self.store.stale()

    def approved_mapping(self) -> dict[str, str]:
        """Return approved snapshots keyed by path."""
        return self.store.approved_mapping()

    def received_mapping(self) -> dict[str, str]:
        """Return received snapshots keyed by path."""
        return self.store.received_mapping()

    def snapshot(self) -> dict[str, Any]:
        """Return a serializable asserter snapshot."""
        return {
            "revision": self.store.revision,
            "pending": list(self.pending()),
            "store": self.store.snapshot(),
        }


_STATUS_MARKERS: dict[str, str] = {
    CaseStatus.PASSED.value: "ok",
    CaseStatus.FAILED.value: "FAIL",
    CaseStatus.SKIPPED.value: "skip",
    CaseStatus.ERROR.value: "ERR",
}


def render_report_text(report: TestReport) -> str:
    """Render a report as a deterministic plain-text summary."""
    summary = report.summary
    lines = [
        f"RedScribe harness report #{report.sequence} (seed {report.seed})",
        (
            f"suites={summary.suites} cases={summary.cases} passed={summary.passed} "
            f"failed={summary.failed} skipped={summary.skipped} "
            f"errors={summary.errors} ticks={summary.ticks}"
        ),
        "",
    ]
    for suite in report.suites:
        lines.append(f"suite {suite.id} - {suite.name} [{suite.status.value}]")
        for case in suite.cases:
            marker = _STATUS_MARKERS[case.status.value]
            lines.append(f"  [{marker}] {case.name} ({case.ticks} ticks)")
            if case.failure is not None:
                if case.failure.expected:
                    lines.append(f"      expected: {case.failure.expected}")
                if case.failure.actual:
                    lines.append(f"      actual:   {case.failure.actual}")
                lines.append(f"      {case.failure.message}")
        lines.append("")
    lines.append(f"RESULT: {'PASS' if report.ok else 'FAIL'}")
    return "\n".join(lines)


def render_report_json(report: TestReport) -> str:
    """Render a report as stable, sorted, indented JSON."""
    return json.dumps(report.as_dict(), indent=2, sort_keys=True)


def _escape_cell(value: str) -> str:
    """Escape markdown table cell content."""
    return value.replace("|", "\\|").replace("\n", " ")


def render_report_markdown(report: TestReport) -> str:
    """Render a report as a deterministic markdown document."""
    summary = report.summary
    lines = [
        f"# Harness report #{report.sequence}",
        "",
        f"- seed: `{report.seed}`",
        (
            f"- cases: {summary.cases} ({summary.passed} passed, "
            f"{summary.failed} failed, {summary.skipped} skipped, "
            f"{summary.errors} errored)"
        ),
        f"- ticks: {summary.ticks}",
        f"- result: **{'PASS' if report.ok else 'FAIL'}**",
        "",
        "| Suite | Case | Status | Ticks |",
        "| --- | --- | --- | --- |",
    ]
    for suite in report.suites:
        for case in suite.cases:
            lines.append(
                f"| {_escape_cell(suite.id)} | {_escape_cell(case.name)} "
                f"| {case.status.value} | {case.ticks} |"
            )
    failures = report.failures()
    if failures:
        lines.extend(["", "## Failures", ""])
        for case in failures:
            lines.append(f"### {case.id} ({case.status.value})")
            if case.failure is not None:
                lines.append("")
                lines.append(case.failure.message)
                if case.failure.expected:
                    lines.append(f"- expected: `{case.failure.expected}`")
                if case.failure.actual:
                    lines.append(f"- actual: `{case.failure.actual}`")
            lines.append("")
    return "\n".join(lines)


def render_report(report: TestReport, fmt: ReportFormat | str = ReportFormat.TEXT) -> str:
    """Render a report in the requested format."""
    resolved = ReportFormat.parse(fmt)
    if resolved is ReportFormat.JSON:
        return render_report_json(report)
    if resolved is ReportFormat.MARKDOWN:
        return render_report_markdown(report)
    return render_report_text(report)


class HarnessRunner:
    """Discovers suite specs and executes their cases in declaration order."""

    def __init__(self, fixtures: FixtureFactory, properties: PropertyRunner) -> None:
        self.fixtures = fixtures
        self.properties = properties
        self._targets: dict[str, Target] = {}
        self._suites: dict[str, SuiteSpec] = {}

    def register_target(self, name: str, target: Target) -> Target:
        """Register or replace a case target."""
        if not isinstance(name, str) or not name:
            raise HarnessError("Target name cannot be blank")
        if not callable(target):
            raise HarnessError("Target must be callable")
        self._targets[name] = target
        return target

    def target(self, name: str) -> Target | None:
        """Return a registered target by name."""
        return self._targets.get(name)

    def require_target(self, name: str) -> Target:
        """Return a registered target or raise."""
        target = self.target(name)
        if target is None:
            raise UnknownTargetError(f"Unknown target: {name}")
        return target

    def register_suite(self, spec: SuiteSpec) -> SuiteSpec:
        """Register or replace a suite spec by id."""
        if not isinstance(spec, SuiteSpec):
            raise HarnessError("Suite registration requires a SuiteSpec")
        self._suites[spec.id] = spec
        return spec

    def register_many(self, specs: Iterable[SuiteSpec]) -> tuple[SuiteSpec, ...]:
        """Register several suite specs in input order."""
        return tuple(self.register_suite(spec) for spec in specs)

    def discover(self, specs: Iterable[SuiteSpec]) -> tuple[SuiteSpec, ...]:
        """Register specs and return them in declaration order."""
        registered = self.register_many(specs)
        return registered

    def suites(self) -> tuple[SuiteSpec, ...]:
        """Return suites in declaration order."""
        return tuple(self._suites.values())

    def suite(self, suite_id: str) -> SuiteSpec | None:
        """Return one suite by id."""
        return self._suites.get(suite_id)

    def require_suite(self, suite_id: str) -> SuiteSpec:
        """Return one suite or raise."""
        suite = self.suite(suite_id)
        if suite is None:
            raise UnknownSuiteError(f"Unknown suite: {suite_id}")
        return suite

    def unregister(self, suite_id: str) -> bool:
        """Remove a suite."""
        return self._suites.pop(suite_id, None) is not None

    def run(
        self,
        suite: SuiteSpec | str,
        *,
        seed: int | None = None,
    ) -> tuple[SuiteReport, tuple[RunRecord, ...]]:
        """Execute every case of a suite in declaration order."""
        resolved = self.require_suite(suite) if isinstance(suite, str) else suite
        if not isinstance(resolved, SuiteSpec):
            raise HarnessError("Suite run requires a SuiteSpec or id")
        run_seed = resolved.seed if seed is None else seed
        if not isinstance(run_seed, int) or isinstance(run_seed, bool):
            raise HarnessError("Run seed must be an integer")
        if not 0 <= run_seed <= MAX_SEED:
            raise HarnessError(f"Run seed must be between 0 and {MAX_SEED}")
        results: list[TestCaseResult] = []
        records: list[RunRecord] = []
        for position, case in enumerate(resolved.cases, start=1):
            result = self._run_case(resolved, case)
            results.append(result)
            records.append(
                RunRecord(
                    sequence=position,
                    suite=resolved.id,
                    case=case.name,
                    status=result.status,
                    ticks=result.ticks,
                    message="" if result.failure is None else result.failure.message,
                )
            )
        report = SuiteReport(id=resolved.id, name=resolved.name, cases=tuple(results))
        return report, tuple(records)

    def _run_case(self, suite: SuiteSpec, case: CaseSpec) -> TestCaseResult:
        """Execute one case and normalize its outcome."""
        case_id = f"{suite.id}.{case.name}"
        if case.skip:
            return TestCaseResult(
                id=case_id,
                suite=suite.id,
                name=case.name,
                status=CaseStatus.SKIPPED,
                ticks=0,
            )
        try:
            target = self._resolve_target(case)
        except UnknownTargetError as error:
            return TestCaseResult(
                id=case_id,
                suite=suite.id,
                name=case.name,
                status=CaseStatus.ERROR,
                failure=TestFailure(message=str(error), path="target"),
            )
        if case.mode is CaseKind.FIXTURE:
            return self._run_fixture(suite, case, target)
        if case.mode is CaseKind.PROPERTY:
            return self._run_property(suite, case, target)
        return self._run_assertion(suite, case, target)

    def _resolve_target(self, case: CaseSpec) -> Target:
        """Resolve a case target, preferring the property registry for properties."""
        if case.mode is CaseKind.PROPERTY:
            target = self.properties.target(case.target)
            if target is not None:
                return target
        return self.require_target(case.target)

    def _run_assertion(self, suite: SuiteSpec, case: CaseSpec, target: Target) -> TestCaseResult:
        """Execute a zero-argument assertion case."""
        case_id = f"{suite.id}.{case.name}"
        try:
            value = target()
        except AssertionError as error:
            return self._failed(case_id, suite, case, str(error) or "assertion failed")
        except Exception as error:
            return self._errored(case_id, suite, case, f"{type(error).__name__}: {error}")
        if value is False:
            return self._failed(case_id, suite, case, "target returned False")
        if case.expected:
            actual = canonical_json(value)
            if actual != case.expected:
                return self._failed(
                    case_id,
                    suite,
                    case,
                    "output does not match the expected text",
                    expected=case.expected,
                    actual=actual,
                )
        return TestCaseResult(
            id=case_id,
            suite=suite.id,
            name=case.name,
            status=CaseStatus.PASSED,
            ticks=case.ticks,
        )

    def _run_fixture(self, suite: SuiteSpec, case: CaseSpec, target: Target) -> TestCaseResult:
        """Execute a case against every record of a fixture set."""
        case_id = f"{suite.id}.{case.name}"
        try:
            fixture_set = self.fixtures.build(case.fixture)
        except (HarnessError, ValueError) as error:
            return self._errored(case_id, suite, case, str(error))
        ticks = 0
        for record in fixture_set.records:
            ticks += case.ticks
            try:
                value = target(record)
            except AssertionError as error:
                return self._failed(
                    case_id,
                    suite,
                    case,
                    str(error) or f"fixture {record.id} failed",
                    actual=record.id,
                    ticks=ticks,
                )
            except Exception as error:
                return self._errored(
                    case_id,
                    suite,
                    case,
                    f"{type(error).__name__}: {error}",
                    ticks=ticks,
                )
            if value is False:
                return self._failed(
                    case_id,
                    suite,
                    case,
                    f"target rejected fixture {record.id}",
                    actual=record.id,
                    ticks=ticks,
                )
        return TestCaseResult(
            id=case_id,
            suite=suite.id,
            name=case.name,
            status=CaseStatus.PASSED,
            ticks=ticks,
        )

    def _run_property(self, suite: SuiteSpec, case: CaseSpec, target: Target) -> TestCaseResult:
        """Execute a property case and surface its counterexample."""
        case_id = f"{suite.id}.{case.name}"
        try:
            spec = self.properties.require_spec(case.property_name)
            outcome = self.properties.run(spec, target)
        except (HarnessError, ValueError) as error:
            return self._errored(case_id, suite, case, str(error))
        if outcome.ok:
            return TestCaseResult(
                id=case_id,
                suite=suite.id,
                name=case.name,
                status=CaseStatus.PASSED,
                ticks=outcome.stats.ticks,
            )
        failure = TestFailure(
            message=(
                "property failed"
                if outcome.counterexample is None
                else outcome.counterexample.message or "property failed"
            ),
            expected=spec.name,
            actual=(
                ""
                if outcome.counterexample is None
                else canonical_json(outcome.counterexample.minimal_params)
            ),
            path="counterexample",
        )
        return TestCaseResult(
            id=case_id,
            suite=suite.id,
            name=case.name,
            status=CaseStatus.FAILED,
            ticks=outcome.stats.ticks,
            failure=failure,
        )

    def _failed(
        self,
        case_id: str,
        suite: SuiteSpec,
        case: CaseSpec,
        message: str,
        *,
        expected: str = "",
        actual: str = "",
        ticks: int | None = None,
    ) -> TestCaseResult:
        """Build a failed case result."""
        return TestCaseResult(
            id=case_id,
            suite=suite.id,
            name=case.name,
            status=CaseStatus.FAILED,
            ticks=case.ticks if ticks is None else ticks,
            failure=TestFailure(message=message, expected=expected, actual=actual),
        )

    def _errored(
        self,
        case_id: str,
        suite: SuiteSpec,
        case: CaseSpec,
        message: str,
        *,
        ticks: int | None = None,
    ) -> TestCaseResult:
        """Build an errored case result."""
        return TestCaseResult(
            id=case_id,
            suite=suite.id,
            name=case.name,
            status=CaseStatus.ERROR,
            ticks=case.ticks if ticks is None else ticks,
            failure=TestFailure(message=message),
        )


class HarnessService:
    """Facade composing fixtures, properties, goldens, snapshots and runs."""

    def __init__(
        self,
        *,
        seed: int = DEFAULT_SEED,
        runs: RunStore | None = None,
        golden: GoldenFileManager | None = None,
        snapshots: SnapshotAsserter | None = None,
    ) -> None:
        if not isinstance(seed, int) or isinstance(seed, bool):
            raise HarnessError("Seed must be an integer")
        if not 0 <= seed <= MAX_SEED:
            raise HarnessError(f"Seed must be between 0 and {MAX_SEED}")
        self.seed = seed
        self.fixtures = FixtureFactory()
        self.properties = PropertyRunner()
        self.runner = HarnessRunner(self.fixtures, self.properties)
        self.golden = GoldenFileManager() if golden is None else golden
        self.snapshots = SnapshotAsserter() if snapshots is None else snapshots
        self.runs = RunStore() if runs is None else runs

    def register_target(self, name: str, target: Target) -> Target:
        """Register a case target and property predicate."""
        registered = self.runner.register_target(name, target)
        self.properties.register_target(name, target)
        return registered

    def register_fixture(self, spec: FixtureSpec) -> FixtureSpec:
        """Register a fixture spec."""
        return self.fixtures.register(spec)

    def register_property(self, spec: PropertySpec) -> PropertySpec:
        """Register a property spec."""
        return self.properties.register(spec)

    def register_suite(self, spec: SuiteSpec) -> SuiteSpec:
        """Register a suite spec."""
        return self.runner.register_suite(spec)

    def discover(self, specs: Iterable[SuiteSpec]) -> tuple[SuiteSpec, ...]:
        """Register suite specs in declaration order."""
        return self.runner.discover(specs)

    def run_suite(self, suite: SuiteSpec | str, *, seed: int | None = None) -> HarnessRun:
        """Run one suite, record it and return the stored run."""
        resolved = self.runner.require_suite(suite) if isinstance(suite, str) else suite
        if not isinstance(resolved, SuiteSpec):
            raise HarnessError("Suite run requires a SuiteSpec or id")
        run_seed = resolved.seed if seed is None else seed
        suite_report, records = self.runner.run(resolved, seed=run_seed)
        report = TestReport(
            sequence=self.runs.sequence + 1,
            seed=run_seed,
            suites=(suite_report,),
        )
        return self.runs.record(
            seed=run_seed,
            suite=resolved.id,
            records=records,
            report=report,
        )

    def run_all(self, *, seed: int | None = None) -> tuple[HarnessRun, ...]:
        """Run every registered suite in declaration order."""
        return tuple(self.run_suite(suite, seed=seed) for suite in self.runner.suites())

    def latest(self) -> HarnessRun | None:
        """Return the latest recorded run."""
        return self.runs.latest()

    def history(self) -> tuple[HarnessRun, ...]:
        """Return every recorded run in sequence order."""
        return self.runs.all()

    def combined_report(self) -> TestReport:
        """Return one report merging every recorded run."""
        runs = self.runs.all()
        if not runs:
            return TestReport(sequence=1, seed=self.seed)
        reports = [run.report for run in runs if run.report is not None]
        if not reports:
            return TestReport(sequence=runs[-1].sequence, seed=runs[-1].seed)
        merged = reports[0]
        for report in reports[1:]:
            merged = merged.merged(report)
        return merged

    def render(self, fmt: ReportFormat | str = ReportFormat.TEXT) -> str:
        """Render the combined report in a format."""
        return render_report(self.combined_report(), fmt)

    def coverage(self, budget: CoverageBudget) -> dict[str, Any]:
        """Return the computed coverage budget payload."""
        if not isinstance(budget, CoverageBudget):
            raise HarnessError("Coverage requires a CoverageBudget")
        return budget.as_dict()

    def validate(self) -> ValidationReport:
        """Validate every registered spec and the latest recorded run."""
        report = ValidationReport()
        for fixture in self.fixtures.specs():
            report.merge(validate_fixture_spec(fixture.as_dict()))
        for prop in self.properties.specs():
            report.merge(validate_property_spec(prop.as_dict()))
        for suite in self.runner.suites():
            report.merge(validate_suite_spec(suite.as_dict()))
        latest = self.runs.latest()
        if latest is not None:
            report.merge(validate_run_payload(latest.as_dict()))
        report.merge(validate_report_payload(self.combined_report().as_dict()))
        return report

    def health_report(self) -> dict[str, Any]:
        """Return a deterministic harness health summary."""
        latest = self.runs.latest()
        validation = self.validate()
        status = "ok" if validation.ok else "degraded"
        return {
            "status": status,
            "version": HARNESS_VERSION,
            "seed": self.seed,
            "fixtures": len(self.fixtures.specs()),
            "properties": len(self.properties.specs()),
            "suites": len(self.runner.suites()),
            "runs": len(self.runs),
            "latest": (
                None
                if latest is None
                else {
                    "sequence": latest.sequence,
                    "suite": latest.suite,
                    "status": latest.status.value,
                    "ok": latest.ok,
                    "ticks": latest.ticks,
                }
            ),
            "golden": {
                "approved": len(self.golden.entries()),
                "pending": len(self.golden.pending()),
            },
            "snapshots": {
                "approved": len(self.snapshots.approved_mapping()),
                "pending": len(self.snapshots.pending()),
            },
            "issues": [issue.as_dict() for issue in validation.issues],
        }

    def issues(self) -> tuple[ValidationIssue, ...]:
        """Return structured issues for registered specs and runs."""
        return self.validate().issues


def demo_targets() -> dict[str, Target]:
    """Return the demo targets used by the sample harness service."""
    return {
        "demo.registry": _demo_registry,
        "demo.accept_entity": _demo_accept_entity,
        "demo.sum": _demo_sum,
        "demo.sum_commutes": _demo_sum_commutes,
        "demo.sum_bounded": _demo_sum_bounded,
    }


def _demo_registry() -> dict[str, Any]:
    """Return a small deterministic payload used by assertion demos."""
    return {"commands": 6, "routes": 17, "version": HARNESS_VERSION}


def _demo_accept_entity(record: FixtureRecord) -> bool:
    """Accept generated entity fixtures with a non-empty title."""
    return record.kind is FixtureKind.ENTITY and bool(str(record.value("title", "")))


def _demo_sum(left: int = 0, right: int = 0) -> int:
    """Add two integers."""
    return left + right


def _demo_sum_commutes(left: int = 0, right: int = 0) -> bool:
    """A property that always holds for addition."""
    return _demo_sum(left, right) == _demo_sum(right, left)


def _demo_sum_bounded(left: int = 0, right: int = 0) -> bool:
    """A property that fails once the sum exceeds eight, for shrink demos."""
    return _demo_sum(left, right) <= 8


def build_demo_service(seed: int = DEFAULT_SEED) -> HarnessService:
    """Build a harness with fixtures, properties and one smoke suite."""
    service = HarnessService(seed=seed)
    for name, target in demo_targets().items():
        service.register_target(name, target)
    service.register_fixture(
        FixtureSpec(
            name="demo.entities",
            kind=FixtureKind.ENTITY,
            count=3,
            template={"tags": ["demo"]},
            overrides={"revision": 2},
        )
    )
    service.register_property(
        PropertySpec(
            name="sum.commutes",
            target="demo.sum_commutes",
            generators=(("left", IntRange(0, 12)), ("right", IntRange(0, 12))),
            max_examples=25,
        )
    )
    service.register_property(
        PropertySpec(
            name="sum.bounded",
            target="demo.sum_bounded",
            generators=(("left", IntRange(0, 12)), ("right", IntRange(0, 12))),
            max_examples=25,
            shrink_limit=50,
        )
    )
    service.register_suite(
        SuiteSpec(
            id="demo.smoke",
            name="Demo smoke suite",
            cases=(
                CaseSpec(name="registry", target="demo.registry"),
                CaseSpec(
                    name="fixtures",
                    target="demo.accept_entity",
                    mode=CaseKind.FIXTURE,
                    fixture="demo.entities",
                ),
                CaseSpec(
                    name="property",
                    target="demo.sum_commutes",
                    mode=CaseKind.PROPERTY,
                    property_name="sum.commutes",
                ),
                CaseSpec(name="pending", target="demo.registry", skip=True),
            ),
        )
    )
    return service


def property_summary(outcome: PropertyOutcome) -> str:
    """Render a one-line property outcome summary."""
    stats = outcome.stats
    line = (
        f"{outcome.spec.name}: {outcome.status.value} "
        f"examples={stats.examples} passed={stats.passed} "
        f"failed={stats.failed} discarded={stats.discarded} "
        f"shrinks={stats.shrink_attempts} ticks={stats.ticks}"
    )
    if outcome.counterexample is not None:
        line += f" minimal={canonical_json(outcome.counterexample.minimal_params)}"
    return line


def golden_summary(result: GoldenResult) -> str:
    """Render a one-line golden result summary."""
    line = f"{result.path}: {result.status.value}"
    if result.diff is not None:
        line += f" (+{result.diff.added} -{result.diff.removed})"
    return line


def snapshot_summary(approval: SnapshotApproval) -> str:
    """Render a one-line snapshot result summary."""
    line = f"{approval.path}: {approval.status.value}"
    if approval.diff is not None:
        line += f" (+{approval.diff.added} -{approval.diff.removed})"
    return line


def empty_diff(path: str = "snapshot") -> GoldenDiff:
    """Return an empty diff for a path."""
    return GoldenDiff(path=normalize_relative_path(path), lines=())


def merge_sequences(*values: Sequence[int]) -> tuple[int, ...]:
    """Merge integer sequences into one sorted unique tuple."""
    merged: set[int] = set()
    for value in values:
        merged.update(int(item) for item in value)
    return tuple(sorted(merged))


def example_count(specs: Sequence[PropertySpec] = ()) -> int:
    """Return the total configured example budget."""
    if not specs:
        return DEFAULT_EXAMPLES
    return sum(spec.max_examples for spec in specs)


def store_payloads(
    content: ContentStore,
    runs: RunStore,
) -> dict[str, Any]:
    """Return a combined snapshot of the harness stores."""
    return {
        "content": content.snapshot(),
        "runs": runs.snapshot(),
        "contentChecksum": checksum_mapping(content.approved_mapping()),
    }


def restore_payloads(
    payload: Mapping[str, Any],
    content: ContentStore,
    runs: RunStore,
) -> None:
    """Restore combined store snapshots, raising on malformed input."""
    if not isinstance(payload, Mapping):
        raise StoreError("Store payload must be a mapping")
    content_payload = payload.get("content", {})
    runs_payload = payload.get("runs", {})
    if not isinstance(content_payload, Mapping) or not isinstance(runs_payload, Mapping):
        raise StoreError("Store payload sections must be mappings")
    content.restore(content_payload)
    runs.restore(runs_payload)
