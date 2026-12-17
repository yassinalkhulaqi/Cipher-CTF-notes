"""Service layer orchestrating the v6 engagement lifecycle.

The service is the only component that assigns ticks and request ids, so every
write is ordered and attributable. It composes the repository, the state
machine, the scope registry, the objective store, and the milestone tracker;
each mutation is validated before it is committed and produces an activity line
in the same transaction. Reads return immutable values, never live collections.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

from .milestones import MilestoneTracker, MilestoneUpdate
from .objectives import CriticalPath, ObjectiveProgress, ObjectiveStore, ObjectiveUpdate, ReadySet
from .repository import EngagementRepository
from .scope import ScopeMatch, ScopeRegistry
from .state import StateMachine, TransitionResult
from .types import (
    ActivityEntry,
    Engagement,
    EngagementDigest,
    EngagementKind,
    EngagementSnapshot,
    EngagementState,
    EvidenceRef,
    FindingRef,
    Milestone,
    Objective,
    Priority,
    ReportLink,
    ScopeEntry,
    ScopeKind,
    Stakeholder,
    ValidationIssue,
    format_tick,
)
from .validation import (
    EngagementValidationError,
    ValidationReport,
    validate_dependency,
    validate_id,
    validate_scope_value,
    validate_stakeholder,
    validate_title,
    validate_transition,
)

__all__ = ["SERVICE_TICK_START", "EngagementService"]

SERVICE_TICK_START: Final[int] = 0


@dataclass(slots=True)
class EngagementService:
    """Coordinates all engagement writes with monotonic audit metadata."""

    repository: EngagementRepository = field(default_factory=EngagementRepository)
    machine: StateMachine = field(default_factory=StateMachine)
    start_tick: int = SERVICE_TICK_START
    strict_validation: bool = True
    _tick: int = field(default=0, repr=False, compare=False)
    _sequence: int = field(default=0, repr=False, compare=False)
    _request_sequence: int = field(default=0, repr=False, compare=False)

    def __post_init__(self) -> None:
        self._tick = max(0, self.start_tick, self.repository.latest_tick())
        self._sequence = 0
        self._request_sequence = 0

    @property
    def tick(self) -> int:
        """Return the current monotonic tick."""
        return self._tick

    @property
    def sequence(self) -> int:
        """Return the number of generated identifiers."""
        return self._sequence

    @property
    def request_count(self) -> int:
        """Return the number of generated request ids."""
        return self._request_sequence

    def next_tick(self) -> int:
        """Advance and return the next monotonic tick."""
        self._tick += 1
        return self._tick

    def next_request_id(self, action: str) -> str:
        """Generate a unique, ordered request identifier."""
        self._request_sequence += 1
        token = action.strip().lower().replace(" ", "_") or "operation"
        return f"req-{self._request_sequence:06d}-{token}"

    def next_id(self, prefix: str) -> str:
        """Generate a unique identifier with a readable prefix."""
        self._sequence += 1
        token = prefix.strip().lower().replace(" ", "_") or "item"
        return f"{token}-{self._sequence:06d}"

    def get(self, engagement_id: str) -> Engagement:
        """Return an engagement or raise a repository error."""
        return self.repository.require(engagement_id)

    def find(self, engagement_id: str) -> Engagement | None:
        """Return an engagement if it exists."""
        return self.repository.get(engagement_id)

    def list_all(self) -> tuple[Engagement, ...]:
        """Return all engagements in insertion order."""
        return self.repository.list_all()

    def delete(self, engagement_id: str, actor: str = "system") -> bool:
        """Remove an engagement from the repository."""
        engagement = self.get(engagement_id)
        self.repository = self.repository.delete(engagement.id)
        return True

    def ensure_valid(self, report: ValidationReport) -> ValidationReport:
        """Raise when strict validation is enabled and errors exist."""
        if self.strict_validation and not report.ok:
            raise EngagementValidationError(report)
        return report

    def _commit(
        self,
        engagement: Engagement,
        actor: str,
        action: str,
        detail: str = "",
        metadata: Mapping[str, str] | None = None,
        tick: int | None = None,
        request_id: str = "",
    ) -> Engagement:
        resolved_tick = self.next_tick() if tick is None else tick
        resolved_request = request_id or self.next_request_id(action)
        pairs = tuple(sorted((metadata or {}).items()))
        activity = ActivityEntry(
            self.next_id("activity"),
            resolved_tick,
            actor,
            action,
            detail,
            resolved_request,
            pairs,
        )
        updated = engagement.with_committed(resolved_tick, activity)
        self.repository = self.repository.save(updated)
        return updated

    def create(
        self,
        kind: EngagementKind | str,
        title: str,
        owner: str = "",
        description: str = "",
        tags: Sequence[str] = (),
        engagement_id: str | None = None,
        actor: str = "system",
        metadata: Mapping[str, str] | None = None,
    ) -> Engagement:
        """Create a draft engagement and record its first activity line."""
        resolved_id = engagement_id or self.next_id("eng")
        resolved_kind = kind if isinstance(kind, EngagementKind) else EngagementKind.coerce(kind)
        report = validate_id(resolved_id, "id", self.tick).merge(
            validate_title(title, "title", self.tick)
        )
        if self.repository.contains(resolved_id):
            report = report.with_issue("id_duplicate", "id", f"{resolved_id} already exists")
        self.ensure_valid(report)
        tick = self.next_tick()
        activity = ActivityEntry(
            self.next_id("activity"),
            tick,
            actor,
            "engagement_created",
            f"Created {resolved_kind.label.lower()} engagement: {title}",
            self.next_request_id("create"),
            (("kind", resolved_kind.value), ("owner", owner.lower())),
        )
        engagement = Engagement(
            id=resolved_id,
            title=title,
            kind=resolved_kind,
            state=EngagementState.DRAFT,
            owner=owner,
            description=description,
            tags=tuple(tags),
            created_tick=tick,
            updated_tick=tick,
            revision=1,
            activity=(activity,),
            metadata=metadata or {},
        )
        self.repository = self.repository.save(engagement)
        return engagement

    def update(
        self,
        engagement_id: str,
        actor: str = "system",
        title: str | None = None,
        description: str | None = None,
        owner: str | None = None,
        kind: EngagementKind | None = None,
        tags: Sequence[str] | None = None,
        reason: str = "",
    ) -> Engagement:
        """Update descriptive fields of an engagement."""
        engagement = self.get(engagement_id)
        report = ValidationReport(engagement.id, tick=self.tick)
        if title is not None:
            report = report.merge(validate_title(title, "title", self.tick))
        self.ensure_valid(report)
        updated = engagement.with_fields(title, description, owner, kind, tags)
        return self._commit(
            engagement=updated,
            actor=actor,
            action="engagement_updated",
            detail=reason or "Descriptive fields updated",
            metadata={"title": updated.title, "owner": updated.owner},
        )

    def rename(self, engagement_id: str, title: str, actor: str = "system") -> Engagement:
        """Rename an engagement."""
        return self.update(engagement_id, actor, title=title, reason=f"Renamed to {title}")

    def set_description(
        self, engagement_id: str, description: str, actor: str = "system"
    ) -> Engagement:
        """Replace the engagement description."""
        return self.update(
            engagement_id, actor, description=description, reason="Description updated"
        )

    def set_owner(self, engagement_id: str, owner: str, actor: str = "system") -> Engagement:
        """Assign an owner to the engagement."""
        return self.update(engagement_id, actor, owner=owner, reason=f"Owner set to {owner}")

    def set_kind(
        self, engagement_id: str, kind: EngagementKind | str, actor: str = "system"
    ) -> Engagement:
        """Change the authorization kind of the engagement."""
        resolved = kind if isinstance(kind, EngagementKind) else EngagementKind.coerce(kind)
        return self.update(
            engagement_id, actor, kind=resolved, reason=f"Kind set to {resolved.value}"
        )

    def add_tag(self, engagement_id: str, tag: str, actor: str = "system") -> Engagement:
        """Attach a normalized tag."""
        engagement = self.get(engagement_id)
        updated = engagement.with_fields(tags=(*engagement.tags, tag))
        return self._commit(updated, actor, "tag_added", tag, {"tag": tag})

    def remove_tag(self, engagement_id: str, tag: str, actor: str = "system") -> Engagement:
        """Detach a tag."""
        engagement = self.get(engagement_id)
        token = tag.strip().lower()
        remaining = tuple(item for item in engagement.tags if item != token)
        updated = engagement.with_fields(tags=remaining)
        return self._commit(updated, actor, "tag_removed", token, {"tag": token})

    def set_metadata(
        self, engagement_id: str, key: str, value: str, actor: str = "system"
    ) -> Engagement:
        """Set one metadata key on the engagement."""
        engagement = self.get(engagement_id)
        metadata = dict(engagement.metadata)
        metadata[key] = value
        updated = engagement.with_collections(metadata=metadata)
        return self._commit(updated, actor, "metadata_updated", f"{key}={value}", {key: value})

    def add_stakeholder(
        self,
        engagement_id: str,
        stakeholder_id: str,
        name: str,
        role: str = "",
        email: str = "",
        primary: bool = False,
        notes: str = "",
        actor: str = "system",
    ) -> Engagement:
        """Add a stakeholder after validating their identity."""
        engagement = self.get(engagement_id)
        stakeholder = Stakeholder(stakeholder_id, name, role, email, primary, notes)
        self.ensure_valid(validate_stakeholder(stakeholder, "stakeholder", self.tick))
        if any(item.id == stakeholder.id for item in engagement.stakeholders):
            updated = tuple(
                stakeholder if item.id == stakeholder.id else item
                for item in engagement.stakeholders
            )
        else:
            updated = (*engagement.stakeholders, stakeholder)
        return self._commit(
            engagement.with_collections(stakeholders=updated),
            actor,
            "stakeholder_added",
            stakeholder.display,
            {"stakeholder_id": stakeholder.id},
        )

    def remove_stakeholder(
        self, engagement_id: str, stakeholder_id: str, actor: str = "system"
    ) -> Engagement:
        """Remove a stakeholder by identifier."""
        engagement = self.get(engagement_id)
        remaining = tuple(item for item in engagement.stakeholders if item.id != stakeholder_id)
        return self._commit(
            engagement.with_collections(stakeholders=remaining),
            actor,
            "stakeholder_removed",
            stakeholder_id,
            {"stakeholder_id": stakeholder_id},
        )

    def transition(
        self,
        engagement_id: str,
        to_state: EngagementState | str,
        actor: str = "system",
        reason: str = "",
        forced: bool = False,
    ) -> TransitionResult:
        """Commit a lifecycle transition with validation and audit metadata."""
        engagement = self.get(engagement_id)
        target = (
            to_state if isinstance(to_state, EngagementState) else EngagementState.coerce(to_state)
        )
        tick = self.next_tick()
        request_id = self.next_request_id("transition")
        report = validate_transition(
            engagement, target, self.machine, actor, reason, tick, forced
        ).filtered("error")
        self.ensure_valid(report)
        result = self.machine.transition(
            engagement, target, actor, reason, tick, request_id, forced
        )
        self.repository = self.repository.save(result.engagement)
        return result

    def force_transition(
        self,
        engagement_id: str,
        to_state: EngagementState | str,
        reason: str,
        actor: str = "system",
    ) -> TransitionResult:
        """Commit a forced transition with a mandatory reason."""
        if not reason.strip():
            raise EngagementValidationError(
                ValidationReport("transition").with_issue(
                    "force_reason_missing", "reason", "forced transitions require a reason"
                )
            )
        return self.transition(engagement_id, to_state, actor, reason, True)

    def scope_registry(self, engagement_id: str) -> ScopeRegistry:
        """Return the scope registry for an engagement."""
        return ScopeRegistry.from_entries(self.get(engagement_id).scope)

    def add_scope(
        self,
        engagement_id: str,
        scope_id: str,
        kind: ScopeKind | str,
        value: str,
        description: str = "",
        priority: Priority = Priority.MEDIUM,
        excludes: Sequence[str] = (),
        includes: Sequence[str] = (),
        actor: str = "system",
    ) -> Engagement:
        """Add a validated scope entry."""
        engagement = self.get(engagement_id)
        resolved_kind = kind if isinstance(kind, ScopeKind) else ScopeKind.coerce(kind)
        self.ensure_valid(validate_id(scope_id, "scope.id", self.tick))
        self.ensure_valid(validate_scope_value(resolved_kind, value, "scope.value", self.tick))
        registry = self.scope_registry(engagement_id)
        if registry.has(scope_id):
            raise EngagementValidationError(
                ValidationReport("scope").with_issue(
                    "scope_id_duplicate", "scope.id", f"{scope_id} already exists"
                )
            )
        entry = ScopeEntry(
            scope_id,
            resolved_kind,
            value,
            description,
            tuple(includes),
            tuple(excludes),
            priority,
            self.tick,
        )
        updated = registry.add(entry)
        return self._commit(
            engagement.with_collections(scope=updated.entries),
            actor,
            "scope_added",
            entry.label,
            {"scope_id": entry.id, "kind": entry.kind.value},
        )

    def remove_scope(self, engagement_id: str, scope_id: str, actor: str = "system") -> Engagement:
        """Remove a scope entry."""
        engagement = self.get(engagement_id)
        registry = self.scope_registry(engagement_id)
        if not registry.has(scope_id):
            raise EngagementValidationError(
                ValidationReport("scope").with_issue(
                    "scope_id_unknown", "scope.id", f"{scope_id} is not registered"
                )
            )
        updated = registry.remove(scope_id)
        return self._commit(
            engagement.with_collections(scope=updated.entries),
            actor,
            "scope_removed",
            scope_id,
            {"scope_id": scope_id},
        )

    def scope_match(
        self, engagement_id: str, value: str, kind: ScopeKind | None = None
    ) -> ScopeMatch:
        """Return the scope decision for a target value."""
        return self.scope_registry(engagement_id).contains(value, kind)

    def scope_report(self, engagement_id: str) -> Mapping[str, str]:
        """Return a summary of an engagement's scope registry."""
        return self.scope_registry(engagement_id).summary()

    def objective_store(self, engagement_id: str) -> ObjectiveStore:
        """Return the objective store for an engagement."""
        return ObjectiveStore.from_objectives(self.get(engagement_id).objectives)

    def add_objective(
        self,
        engagement_id: str,
        objective_id: str,
        title: str,
        description: str = "",
        priority: Priority = Priority.MEDIUM,
        depends_on: Sequence[str] = (),
        owner: str = "",
        tags: Sequence[str] = (),
        due_tick: int | None = None,
        actor: str = "system",
    ) -> Engagement:
        """Add an objective with dependency validation."""
        engagement = self.get(engagement_id)
        known_ids = tuple(item.id for item in engagement.objectives)
        report = validate_id(objective_id, "objective.id", self.tick).merge(
            validate_title(title, "objective.title", self.tick)
        )
        report = report.merge(validate_dependency(objective_id, depends_on, known_ids, self.tick))
        self.ensure_valid(report)
        store = self.objective_store(engagement_id)
        result = store.add(
            objective_id,
            title,
            self.next_tick(),
            description,
            priority,
            depends_on,
            owner,
            tags,
            due_tick,
        )
        return self._commit(
            engagement.with_collections(objectives=result.store.objectives),
            actor,
            result.action,
            result.label,
            {"objective_id": objective_id},
        )

    def _apply_objective_update(
        self,
        engagement: Engagement,
        update: ObjectiveUpdate,
        actor: str,
    ) -> Engagement:
        return self._commit(
            engagement.with_collections(objectives=update.store.objectives),
            actor,
            update.action,
            update.label,
            {"objective_id": update.objective.id},
            tick=update.tick,
        )

    def update_objective(
        self,
        engagement_id: str,
        objective_id: str,
        actor: str = "system",
        title: str | None = None,
        description: str | None = None,
        priority: Priority | None = None,
        owner: str | None = None,
        tags: Sequence[str] | None = None,
        depends_on: Sequence[str] | None = None,
        due_tick: int | None = None,
        clear_due: bool = False,
    ) -> Engagement:
        """Replace selected fields of an objective."""
        engagement = self.get(engagement_id)
        store = self.objective_store(engagement_id)
        candidates = (
            tuple(depends_on) if depends_on is not None else store.dependencies_of(objective_id)
        )
        known_ids = tuple(item.id for item in engagement.objectives)
        self.ensure_valid(validate_dependency(objective_id, candidates, known_ids, self.tick))
        update = store.update(
            objective_id,
            self.next_tick(),
            title,
            description,
            priority,
            owner,
            tags,
            depends_on,
            due_tick,
            clear_due,
        )
        return self._apply_objective_update(engagement, update, actor)

    def complete_objective(
        self,
        engagement_id: str,
        objective_id: str,
        actor: str = "system",
        evidence_ids: Sequence[str] = (),
    ) -> Engagement:
        """Mark an objective done."""
        engagement = self.get(engagement_id)
        update = self.objective_store(engagement_id).complete(
            objective_id, self.next_tick(), evidence_ids
        )
        return self._apply_objective_update(engagement, update, actor)

    def block_objective(
        self, engagement_id: str, objective_id: str, reason: str, actor: str = "system"
    ) -> Engagement:
        """Mark an objective blocked with a reason."""
        if not reason.strip():
            raise EngagementValidationError(
                ValidationReport("objective").with_issue(
                    "block_reason_missing", "reason", "blocking an objective requires a reason"
                )
            )
        engagement = self.get(engagement_id)
        update = self.objective_store(engagement_id).block(objective_id, reason, self.next_tick())
        return self._apply_objective_update(engagement, update, actor)

    def unblock_objective(
        self, engagement_id: str, objective_id: str, actor: str = "system"
    ) -> Engagement:
        """Unblock an objective."""
        engagement = self.get(engagement_id)
        update = self.objective_store(engagement_id).unblock(objective_id, self.next_tick())
        return self._apply_objective_update(engagement, update, actor)

    def activate_objective(
        self, engagement_id: str, objective_id: str, actor: str = "system"
    ) -> Engagement:
        """Mark an objective active."""
        engagement = self.get(engagement_id)
        update = self.objective_store(engagement_id).activate(objective_id, self.next_tick())
        return self._apply_objective_update(engagement, update, actor)

    def skip_objective(
        self, engagement_id: str, objective_id: str, reason: str = "", actor: str = "system"
    ) -> Engagement:
        """Skip an objective."""
        engagement = self.get(engagement_id)
        update = self.objective_store(engagement_id).skip(objective_id, self.next_tick(), reason)
        return self._apply_objective_update(engagement, update, actor)

    def remove_objective(
        self, engagement_id: str, objective_id: str, actor: str = "system"
    ) -> Engagement:
        """Remove an objective and clean dependency references."""
        engagement = self.get(engagement_id)
        update = self.objective_store(engagement_id).remove(objective_id, self.next_tick())
        if update is None:
            raise EngagementValidationError(
                ValidationReport("objective").with_issue(
                    "objective_unknown", "objective.id", f"{objective_id} does not exist"
                )
            )
        return self._apply_objective_update(engagement, update, actor)

    def add_dependency(
        self,
        engagement_id: str,
        objective_id: str,
        prerequisite_id: str,
        actor: str = "system",
    ) -> Engagement:
        """Add a dependency edge between two objectives."""
        engagement = self.get(engagement_id)
        store = self.objective_store(engagement_id)
        update = store.add_dependency(objective_id, prerequisite_id, self.next_tick())
        if update.action == "dependency_exists":
            return engagement
        if store.replace(update.objective).has_cycle():
            raise EngagementValidationError(
                ValidationReport("objective").with_issue(
                    "dependency_cycle",
                    "objective.depends_on",
                    f"{prerequisite_id} would create a cycle for {objective_id}",
                )
            )
        return self._apply_objective_update(engagement, update, actor)

    def remove_dependency(
        self,
        engagement_id: str,
        objective_id: str,
        prerequisite_id: str,
        actor: str = "system",
    ) -> Engagement:
        """Remove a dependency edge."""
        engagement = self.get(engagement_id)
        update = self.objective_store(engagement_id).remove_dependency(
            objective_id, prerequisite_id, self.next_tick()
        )
        return self._apply_objective_update(engagement, update, actor)

    def objective_progress(self, engagement_id: str) -> ObjectiveProgress:
        """Return progress metrics for an engagement."""
        return self.objective_store(engagement_id).progress()

    def objective_ready(self, engagement_id: str) -> ReadySet:
        """Return ready objectives and blockers."""
        return self.objective_store(engagement_id).ready()

    def objective_critical_path(self, engagement_id: str) -> CriticalPath:
        """Return the critical path of an engagement's objective DAG."""
        return self.objective_store(engagement_id).critical_path()

    def milestone_tracker(self, engagement_id: str) -> MilestoneTracker:
        """Return the milestone tracker for an engagement."""
        return MilestoneTracker.from_milestones(
            self.get(engagement_id).milestones, self.get(engagement_id).updated_tick
        )

    def _apply_milestone_update(
        self, engagement: Engagement, update: MilestoneUpdate, actor: str
    ) -> Engagement:
        return self._commit(
            engagement.with_collections(milestones=update.tracker.milestones),
            actor,
            update.action,
            update.label,
            {"milestone_id": update.milestone.id},
            tick=update.tick,
        )

    def add_milestone(
        self,
        engagement_id: str,
        milestone_id: str,
        title: str,
        due_tick: int,
        description: str = "",
        owner: str = "",
        tags: Sequence[str] = (),
        reminder_ticks: int = 2,
        actor: str = "system",
    ) -> Engagement:
        """Add a milestone and derive its state from the current tick."""
        engagement = self.get(engagement_id)
        self.ensure_valid(validate_id(milestone_id, "milestone.id", self.tick))
        self.ensure_valid(validate_title(title, "milestone.title", self.tick))
        if due_tick < 0:
            raise EngagementValidationError(
                ValidationReport("milestone").with_issue(
                    "milestone_due_negative", "due_tick", "due tick must not be negative"
                )
            )
        if self.milestone_tracker(engagement_id).has(milestone_id):
            raise EngagementValidationError(
                ValidationReport("milestone").with_issue(
                    "milestone_duplicate_id", "milestone.id", f"{milestone_id} already exists"
                )
            )
        tracker = self.milestone_tracker(engagement_id)
        update = tracker.add(
            milestone_id,
            title,
            due_tick,
            self.next_tick(),
            description,
            owner,
            tags,
            reminder_ticks,
        )
        return self._apply_milestone_update(engagement, update, actor)

    def complete_milestone(
        self, engagement_id: str, milestone_id: str, actor: str = "system"
    ) -> Engagement:
        """Mark a milestone complete at the current tick."""
        engagement = self.get(engagement_id)
        update = self.milestone_tracker(engagement_id).complete(milestone_id, self.next_tick())
        return self._apply_milestone_update(engagement, update, actor)

    def defer_milestone(
        self,
        engagement_id: str,
        milestone_id: str,
        new_due_tick: int,
        actor: str = "system",
    ) -> Engagement:
        """Defer a milestone to a later tick."""
        engagement = self.get(engagement_id)
        update = self.milestone_tracker(engagement_id).defer(
            milestone_id, new_due_tick, self.next_tick()
        )
        return self._apply_milestone_update(engagement, update, actor)

    def reopen_milestone(
        self,
        engagement_id: str,
        milestone_id: str,
        new_due_tick: int,
        actor: str = "system",
    ) -> Engagement:
        """Reopen a missed or complete milestone."""
        engagement = self.get(engagement_id)
        update = self.milestone_tracker(engagement_id).reopen(
            milestone_id, new_due_tick, self.next_tick()
        )
        return self._apply_milestone_update(engagement, update, actor)

    def remove_milestone(
        self, engagement_id: str, milestone_id: str, actor: str = "system"
    ) -> Engagement:
        """Remove a milestone from the schedule."""
        engagement = self.get(engagement_id)
        update = self.milestone_tracker(engagement_id).remove(milestone_id, self.next_tick())
        if update is None:
            raise EngagementValidationError(
                ValidationReport("milestone").with_issue(
                    "milestone_unknown", "milestone.id", f"{milestone_id} does not exist"
                )
            )
        return self._apply_milestone_update(engagement, update, actor)

    def refresh_milestones(self, engagement_id: str) -> Engagement:
        """Re-derive milestone states at the engagement's update tick."""
        engagement = self.get(engagement_id)
        tracker = self.milestone_tracker(engagement_id).refresh(engagement.updated_tick)
        return self._commit(
            engagement.with_collections(milestones=tracker.milestones),
            "system",
            "milestones_refreshed",
            f"Refreshed {tracker.count} milestones",
        )

    def link_finding(
        self,
        engagement_id: str,
        finding_id: str,
        title: str,
        severity: Priority = Priority.MEDIUM,
        objective_id: str = "",
        note: str = "",
        actor: str = "system",
    ) -> Engagement:
        """Attach a finding reference to the engagement."""
        engagement = self.get(engagement_id)
        self.ensure_valid(validate_id(finding_id, "finding.id", self.tick))
        self.ensure_valid(validate_title(title, "finding.title", self.tick))
        if objective_id and engagement.objective_by_id(objective_id) is None:
            raise EngagementValidationError(
                ValidationReport("finding").with_issue(
                    "finding_objective_unknown",
                    "finding.objective_id",
                    f"unknown objective {objective_id}",
                )
            )
        tick = self.next_tick()
        finding = FindingRef(finding_id, title, severity, objective_id, tick, note)
        if any(item.id == finding.id for item in engagement.findings):
            findings = tuple(
                finding if item.id == finding.id else item for item in engagement.findings
            )
        else:
            findings = (*engagement.findings, finding)
        return self._commit(
            engagement.with_collections(findings=findings),
            actor,
            "finding_linked",
            finding.title,
            {"finding_id": finding.id, "severity": finding.severity.value},
            tick=tick,
        )

    def link_evidence(
        self,
        engagement_id: str,
        evidence_id: str,
        kind: str,
        path: str,
        sha256: str = "",
        objective_id: str = "",
        note: str = "",
        size_bytes: int = 0,
        actor: str = "system",
    ) -> Engagement:
        """Attach a content-addressed evidence artifact."""
        engagement = self.get(engagement_id)
        self.ensure_valid(validate_id(evidence_id, "evidence.id", self.tick))
        if sha256 and len(sha256) != 64:
            raise EngagementValidationError(
                ValidationReport("evidence").with_issue(
                    "evidence_bad_checksum", "sha256", "checksum must be 64 hex characters"
                )
            )
        tick = self.next_tick()
        evidence = EvidenceRef(
            evidence_id, kind, path, sha256, objective_id, tick, note, size_bytes
        )
        updated = (*engagement.evidence, evidence)
        result = self._commit(
            engagement.with_collections(evidence=updated),
            actor,
            "evidence_linked",
            evidence.display_name,
            {"evidence_id": evidence.id, "kind": evidence.kind},
            tick=tick,
        )
        if objective_id:
            store = ObjectiveStore.from_objectives(result.objectives)
            target = store.get(objective_id)
            if target is not None:
                linked = store.replace(target.with_evidence(evidence.id))
                result = result.with_collections(objectives=linked.objectives)
                self.repository = self.repository.save(result)
        return result

    def link_report(
        self,
        engagement_id: str,
        report_id: str,
        title: str,
        path: str,
        section: str = "",
        status: str = "draft",
        actor: str = "system",
    ) -> Engagement:
        """Attach a report link to the engagement."""
        engagement = self.get(engagement_id)
        self.ensure_valid(validate_id(report_id, "report.id", self.tick))
        self.ensure_valid(validate_title(title, "report.title", self.tick))
        tick = self.next_tick()
        report = ReportLink(report_id, title, path, section, tick, status)
        return self._commit(
            engagement.with_collections(reports=(*engagement.reports, report)),
            actor,
            "report_linked",
            f"{report.title} ({report.status})",
            {"report_id": report.id, "status": report.status},
            tick=tick,
        )

    def finalize_report(
        self, engagement_id: str, report_id: str, actor: str = "system"
    ) -> Engagement:
        """Mark a report link final."""
        engagement = self.get(engagement_id)
        reports = tuple(
            item.with_status("final") if item.id == report_id else item
            for item in engagement.reports
        )
        return self._commit(
            engagement.with_collections(reports=reports),
            actor,
            "report_finalized",
            report_id,
            {"report_id": report_id},
        )

    def activity(
        self,
        engagement_id: str,
        action: str,
        detail: str = "",
        actor: str = "system",
        metadata: Mapping[str, str] | None = None,
    ) -> Engagement:
        """Append a free-form activity line."""
        engagement = self.get(engagement_id)
        return self._commit(engagement, actor, action, detail, metadata)

    def audit_trail(self, engagement_id: str) -> tuple[ActivityEntry, ...]:
        """Return transition and audit activity lines only."""
        actions = {"state_transition", "guard_override", "forced_review_required"}
        return tuple(item for item in self.get(engagement_id).activity if item.action in actions)

    def digest(self, engagement_id: str) -> EngagementDigest:
        """Compute the current engagement digest."""
        engagement = self.get(engagement_id)
        return EngagementDigest.from_engagement(engagement, engagement.updated_tick)

    def snapshot(self, engagement_id: str) -> EngagementSnapshot:
        """Create a checksummed snapshot with derived metrics."""
        engagement = self.get(engagement_id)
        digest = self.digest(engagement_id)
        metrics = {
            **self.scope_report(engagement_id),
            **self.objective_store(engagement_id).summary(),
            **self.milestone_tracker(engagement_id).summary(engagement.updated_tick),
        }
        return EngagementSnapshot(
            engagement,
            digest,
            self.next_tick(),
            self.next_request_id("snapshot"),
            metrics,
        )

    def health(self, engagement_id: str) -> Mapping[str, str]:
        """Return a compact health report for an engagement."""
        engagement = self.get(engagement_id)
        progress = self.objective_progress(engagement_id)
        milestone_digest = self.milestone_tracker(engagement_id).digest(engagement.updated_tick)
        return {
            "state": engagement.state.value,
            "progress": progress.label,
            "blockers": str(progress.blocked),
            "missed_milestones": str(milestone_digest.missed),
            "scope_entries": str(engagement.scope_count),
            "risk_score": str(engagement.risk_score),
            "revision": str(engagement.revision),
        }

    def findings_for(self, engagement_id: str, objective_id: str) -> tuple[FindingRef, ...]:
        """Return findings attached to an objective."""
        return tuple(
            item for item in self.get(engagement_id).findings if item.objective_id == objective_id
        )

    def evidence_for(self, engagement_id: str, objective_id: str) -> tuple[EvidenceRef, ...]:
        """Return evidence attached to an objective."""
        return tuple(
            item for item in self.get(engagement_id).evidence if item.objective_id == objective_id
        )

    def reports_for(self, engagement_id: str) -> tuple[ReportLink, ...]:
        """Return all report links."""
        return self.get(engagement_id).reports

    def objective(self, engagement_id: str, objective_id: str) -> Objective:
        """Return one objective or raise."""
        found = self.get(engagement_id).objective_by_id(objective_id)
        if found is None:
            raise EngagementValidationError(
                ValidationReport("objective").with_issue(
                    "objective_unknown", "objective.id", f"{objective_id} does not exist"
                )
            )
        return found

    def milestone(self, engagement_id: str, milestone_id: str) -> Milestone:
        """Return one milestone or raise."""
        found = self.get(engagement_id).milestone_by_id(milestone_id)
        if found is None:
            raise EngagementValidationError(
                ValidationReport("milestone").with_issue(
                    "milestone_unknown", "milestone.id", f"{milestone_id} does not exist"
                )
            )
        return found

    def validation_report(self, engagement_id: str) -> ValidationReport:
        """Validate a complete engagement with transition history checks."""
        from .validation import validate_engagement

        engagement = self.get(engagement_id)
        return validate_engagement(engagement, engagement.updated_tick, self.machine)

    def history(self, engagement_id: str) -> tuple[str, ...]:
        """Return readable activity history lines."""
        return tuple(item.label for item in self.get(engagement_id).activity)

    def issues(self, engagement_id: str) -> tuple[ValidationIssue, ...]:
        """Return all validation issues for an engagement."""
        return self.validation_report(engagement_id).issues

    def summary(self) -> Mapping[str, str]:
        """Return a service-level summary."""
        return {
            **self.repository.summary(),
            "service_tick": format_tick(self.tick),
            "requests": str(self.request_count),
            "identifiers": str(self.sequence),
        }

    def advance_milestone_clock(self, engagement_id: str, tick: int) -> Engagement:
        """Advance the milestone clock and refresh derived states."""
        engagement = self.get(engagement_id)
        allocated = self.next_tick()
        tracker = self.milestone_tracker(engagement_id).advance(max(tick, allocated))
        return self._commit(
            engagement.with_collections(milestones=tracker.milestones),
            "system",
            "milestone_clock_advanced",
            f"Advanced to {max(tick, allocated)}",
            {"tick": str(max(tick, allocated))},
            tick=max(tick, allocated),
        )
