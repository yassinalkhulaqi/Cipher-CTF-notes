"""The playbook orchestrator service.

The service is the use-case facade over the deterministic executor and the
in-memory store: it registers validated playbooks, plans their DAG, performs
recorded dry runs, exposes run history and rollback plans, and drives
tick-based schedules. It never executes an action and never reads a clock.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.playbooks.dag import StepGraph
from redscribe.v6.playbooks.executor import (
    DryRunOptions,
    ExecutionResult,
    execute_dry_run,
    plan_playbook,
    plan_rollback,
)
from redscribe.v6.playbooks.storage import PlaybookRevision, PlaybookStore
from redscribe.v6.playbooks.types import (
    ExecutionPlan,
    ExecutionTrace,
    Playbook,
    RollbackPlan,
    RunRecord,
    Schedule,
    summarize_issues,
)
from redscribe.v6.playbooks.validation import (
    PlaybookValidationError,
    PlaybookValidationOptions,
    PlaybookValidationReport,
    validate_playbook,
    validate_playbook_payload,
    validate_schedule_payload,
)


class PlaybookServiceError(RuntimeError):
    """Raised for invalid service-level operations."""


@dataclass(frozen=True, slots=True)
class PlanSummary:
    """A compact, display-ready view of an execution plan."""

    playbook_id: str
    steps: int
    edges: int
    depth: int
    width: int
    estimated_ticks: int
    levels: tuple[tuple[str, ...], ...]

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "playbook_id": self.playbook_id,
            "steps": self.steps,
            "edges": self.edges,
            "depth": self.depth,
            "width": self.width,
            "estimated_ticks": self.estimated_ticks,
            "levels": [list(level) for level in self.levels],
        }


class PlaybookService:
    """Coordinates validation, planning, dry runs, history and schedules."""

    def __init__(self, store: PlaybookStore | None = None) -> None:
        self.store = PlaybookStore() if store is None else store

    def __len__(self) -> int:
        """Return the number of registered playbooks."""
        return len(self.store)

    def register(
        self,
        playbook: Playbook | Mapping[str, Any],
        *,
        label: str = "",
        options: PlaybookValidationOptions | None = None,
    ) -> PlaybookRevision:
        """Validate and store a playbook, returning its revision."""
        document = self._coerce(playbook, options)
        return self.store.put(document, label=label or "register")

    def _coerce(
        self,
        playbook: Playbook | Mapping[str, Any],
        options: PlaybookValidationOptions | None = None,
    ) -> Playbook:
        """Validate a document or raw payload into a Playbook."""
        if isinstance(playbook, Playbook):
            report = validate_playbook(playbook, options)
            if report.has_errors:
                raise PlaybookValidationError(report)
            return playbook
        if isinstance(playbook, Mapping):
            report = validate_playbook_payload(playbook, options)
            if report.has_errors:
                raise PlaybookValidationError(report)
            return Playbook.from_dict(playbook)
        raise PlaybookServiceError("Playbook input must be a Playbook or mapping")

    def get(self, playbook_id: str) -> Playbook | None:
        """Return a registered playbook."""
        return self.store.get(playbook_id)

    def require(self, playbook_id: str) -> Playbook:
        """Return a registered playbook or raise ``KeyError``."""
        return self.store.require(playbook_id)

    def list(self) -> tuple[Playbook, ...]:
        """Return every registered playbook in identifier order."""
        return self.store.list()

    def delete(self, playbook_id: str) -> bool:
        """Delete a playbook and its revision record."""
        return self.store.delete(playbook_id)

    def search(self, term: str) -> tuple[Playbook, ...]:
        """Search registered playbooks."""
        return self.store.search(term)

    def versions(self, playbook_id: str) -> tuple[PlaybookRevision, ...]:
        """Return the revision history of one playbook."""
        return self.store.versions(playbook_id)

    def validate(
        self,
        playbook_id: str,
        options: PlaybookValidationOptions | None = None,
    ) -> PlaybookValidationReport:
        """Validate a registered playbook."""
        return validate_playbook(self.require(playbook_id), options)

    def graph(self, playbook_id: str) -> StepGraph:
        """Return the dependency graph of a registered playbook."""
        return StepGraph.from_steps(self.require(playbook_id).steps)

    def plan(self, playbook_id: str) -> ExecutionPlan:
        """Return the deterministic execution plan of a registered playbook."""
        playbook = self.require(playbook_id)
        report = validate_playbook(playbook)
        if report.has_errors:
            raise PlaybookValidationError(report)
        return plan_playbook(playbook)

    def plan_summary(self, playbook_id: str) -> PlanSummary:
        """Return a compact summary of the execution plan."""
        plan = self.plan(playbook_id)
        return PlanSummary(
            playbook_id=plan.playbook_id,
            steps=len(plan.order),
            edges=len(plan.edges),
            depth=plan.depth,
            width=plan.width,
            estimated_ticks=plan.estimated_ticks,
            levels=plan.levels,
        )

    def preview(
        self,
        playbook_id: str,
        variables: Mapping[str, Any] | None = None,
    ) -> ExecutionResult:
        """Simulate a run without recording it in the history."""
        playbook = self.require(playbook_id)
        report = validate_playbook(playbook)
        if report.has_errors:
            raise PlaybookValidationError(report)
        run_id = self.store.next_run_id()
        return execute_dry_run(
            playbook,
            run_id=run_id,
            options=DryRunOptions(variables={} if variables is None else variables),
        )

    def dry_run(
        self,
        playbook_id: str,
        variables: Mapping[str, Any] | None = None,
    ) -> RunRecord:
        """Simulate a run and append it to the run history."""
        playbook = self.require(playbook_id)
        report = validate_playbook(playbook)
        if report.has_errors:
            raise PlaybookValidationError(report)
        run_id = self.store.next_run_id()
        result = execute_dry_run(
            playbook,
            run_id=run_id,
            options=DryRunOptions(variables={} if variables is None else variables),
        )
        payload = {name: result.variables.get(name) for name in result.variables.names()}
        return self.store.record_run(result.trace, variables=payload)

    def runs(
        self,
        playbook_id: str | None = None,
        *,
        limit: int | None = None,
    ) -> tuple[RunRecord, ...]:
        """Return run records in sequence order, optionally limited."""
        records = self.store.runs(playbook_id)
        if limit is None:
            return records
        if limit < 1:
            raise PlaybookServiceError("Run limit must be positive")
        return records[-limit:]

    def recent_runs(self, limit: int = 10) -> tuple[RunRecord, ...]:
        """Return the newest runs first."""
        return tuple(reversed(self.runs(limit=limit)))

    def run(self, run_id: str) -> RunRecord | None:
        """Return one run record."""
        return self.store.run(run_id)

    def require_run(self, run_id: str) -> RunRecord:
        """Return one run record or raise ``KeyError``."""
        record = self.run(run_id)
        if record is None:
            raise KeyError(f"Unknown run: {run_id}")
        return record

    def trace(self, run_id: str) -> ExecutionTrace:
        """Return the trace of a recorded run."""
        record = self.require_run(run_id)
        if record.trace is None:
            raise PlaybookServiceError(f"Run has no trace: {run_id}")
        return record.trace

    def rollback_plan(self, run_id: str) -> RollbackPlan:
        """Recompute the rollback plan of a recorded run."""
        record = self.require_run(run_id)
        playbook = self.require(record.playbook_id)
        if record.trace is None:
            raise PlaybookServiceError(f"Run has no trace: {run_id}")
        return plan_rollback(record.trace, playbook)

    def schedule(
        self,
        schedule_id: str,
        playbook_id: str,
        interval_ticks: int,
        *,
        enabled: bool = True,
        start_tick: int = 0,
    ) -> Schedule:
        """Create or replace a tick-based schedule."""
        payload = {
            "id": schedule_id,
            "playbook_id": playbook_id,
            "interval_ticks": interval_ticks,
            "enabled": enabled,
            "next_tick": start_tick,
        }
        report = validate_schedule_payload(payload)
        if report.has_errors:
            raise PlaybookValidationError(report)
        return self.store.put_schedule(Schedule.from_dict(payload))

    def schedules(self, playbook_id: str | None = None) -> tuple[Schedule, ...]:
        """Return schedules in identifier order."""
        return self.store.schedules(playbook_id)

    def due_schedules(self, tick: int) -> tuple[Schedule, ...]:
        """Return schedules due at a tick."""
        return self.store.due_schedules(tick)

    def advance_schedules(self, tick: int) -> tuple[Schedule, ...]:
        """Advance every due schedule past a tick."""
        return self.store.advance_schedules(tick)

    def tick(
        self,
        tick: int,
        variables: Mapping[str, Any] | None = None,
    ) -> tuple[RunRecord, ...]:
        """Run every due schedule at a tick, then advance the schedules."""
        records: list[RunRecord] = []
        for entry in self.due_schedules(tick):
            playbook = self.get(entry.playbook_id)
            if playbook is None:
                continue
            records.append(self.dry_run(entry.playbook_id, variables))
        self.advance_schedules(tick)
        return tuple(records)

    def health_report(self) -> dict[str, object]:
        """Return a deterministic health summary."""
        issues = self.store.integrity_check()
        return {
            "status": "ok" if not issues else "degraded",
            "counters": self.store.counters(),
            "issues": [issue.as_dict() for issue in issues],
            "playbooks": list(self.store.ids()),
        }

    def snapshot(self) -> dict[str, object]:
        """Return a serializable snapshot of the store."""
        return self.store.snapshot()

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Restore the store from a snapshot."""
        self.store.restore(payload)

    def validate_all(self) -> PlaybookValidationReport:
        """Validate every registered playbook and merge their issues."""
        report = PlaybookValidationReport()
        for playbook in self.list():
            report.merge(validate_playbook(playbook))
        report.extend(self.store.integrity_check())
        return report


def create_service() -> PlaybookService:
    """Build a service with an empty store."""
    return PlaybookService()


def describe_plan(plan: ExecutionPlan) -> str:
    """Render a one-line deterministic summary of a plan."""
    return (
        f"{plan.playbook_id}: {len(plan.order)} steps, {len(plan.edges)} edges, "
        f"depth {plan.depth}, width {plan.width}, ~{plan.estimated_ticks} ticks"
    )


def describe_issues(issues: tuple[ValidationIssue, ...]) -> str:
    """Render a short summary of validation issues."""
    return summarize_issues(issues)


def issues_of(report: PlaybookValidationReport) -> tuple[ValidationIssue, ...]:
    """Return the issues of a report as a tuple."""
    return report.issues
