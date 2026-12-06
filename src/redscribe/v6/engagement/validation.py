"""Validation rules for engagement values and transitions.

Validation is deliberately separate from the services so the API can return a
list of issues instead of an exception, and the CLI can render the same issues
in a table. Reports are immutable and composable: validators return one report
each, callers merge them, and a single ``require_ok`` call raises when errors
would make a write unsafe. Warnings never block an operation.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Final

from .scope import normalize_domain, normalize_repository, parse_ipv4_range
from .state import StateMachine
from .types import (
    ISSUE_ERROR,
    ISSUE_INFO,
    ISSUE_WARNING,
    MAX_DESCRIPTION_LENGTH,
    MAX_TAG_LENGTH,
    MAX_TITLE_LENGTH,
    ActivityEntry,
    Engagement,
    EngagementState,
    EvidenceRef,
    FindingRef,
    Milestone,
    MilestoneState,
    Objective,
    ObjectiveStatus,
    ReportLink,
    ScopeEntry,
    ScopeKind,
    Stakeholder,
    ValidationIssue,
    coerce_state,
    format_tick,
    normalize_token,
    read_int,
    read_records,
    read_str,
    read_str_tuple,
)

__all__ = [
    "RESERVED_IDS",
    "EngagementValidationError",
    "ValidationReport",
    "ValidationSeverity",
    "validate_activity",
    "validate_all",
    "validate_dependency",
    "validate_engagement",
    "validate_evidence",
    "validate_finding",
    "validate_id",
    "validate_milestone",
    "validate_objective",
    "validate_report",
    "validate_scope_value",
    "validate_stakeholder",
    "validate_tick_order",
    "validate_title",
    "validate_transition",
]

RESERVED_IDS: Final[frozenset[str]] = frozenset(
    {"new", "all", "none", "default", "null", "self", "root", "index"}
)
ID_MIN_LENGTH: Final[int] = 3
ID_MAX_LENGTH: Final[int] = 80
EMAIL_MARKERS: Final[frozenset[str]] = frozenset({"@", "."})


class ValidationSeverity(str, Enum):
    """Severity values exposed by the validation layer."""

    ERROR = ISSUE_ERROR
    WARNING = ISSUE_WARNING
    INFO = ISSUE_INFO

    @property
    def label(self) -> str:
        """Return the display label for this severity."""
        return self.value.title()

    @property
    def blocks(self) -> bool:
        """Return whether this severity prevents a write."""
        return self == ValidationSeverity.ERROR

    @classmethod
    def coerce(cls, value: object) -> ValidationSeverity:
        """Coerce a raw value to a severity."""
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            for candidate in cls:
                if candidate.value == value or candidate.name == value:
                    return candidate
        return ValidationSeverity.ERROR


class EngagementValidationError(ValueError):
    """Raised when a validated write contains blocking issues."""

    def __init__(self, report: ValidationReport) -> None:
        detail = "; ".join(item.message for item in report.errors)
        message = f"{report.summary_line}: {detail}" if detail else report.summary_line
        super().__init__(message)
        self.report = report

    @property
    def issues(self) -> tuple[ValidationIssue, ...]:
        """Return the blocking issues that caused this error."""
        return self.report.errors


@dataclass(frozen=True, slots=True)
class ValidationReport:
    """A composable collection of validation issues."""

    subject: str = "engagement"
    issues: tuple[ValidationIssue, ...] = ()
    tick: int = 0
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "subject", self.subject.strip() or "engagement")
        object.__setattr__(self, "issues", tuple(self.issues))
        object.__setattr__(self, "tick", max(0, self.tick))
        object.__setattr__(self, "tags", normalize_token_tags(self.tags))

    @property
    def ok(self) -> bool:
        """Return whether no error-level issues were found."""
        return not self.errors

    @property
    def failed(self) -> bool:
        """Return whether any error-level issue was found."""
        return not self.ok

    @property
    def errors(self) -> tuple[ValidationIssue, ...]:
        """Return error-level issues."""
        return tuple(item for item in self.issues if item.severity == ISSUE_ERROR)

    @property
    def warnings(self) -> tuple[ValidationIssue, ...]:
        """Return warning-level issues."""
        return tuple(item for item in self.issues if item.severity == ISSUE_WARNING)

    @property
    def infos(self) -> tuple[ValidationIssue, ...]:
        """Return informational issues."""
        return tuple(item for item in self.issues if item.severity == ISSUE_INFO)

    @property
    def count(self) -> int:
        """Return the total number of issues."""
        return len(self.issues)

    @property
    def is_empty(self) -> bool:
        """Return whether the report has no issues."""
        return not self.issues

    @property
    def summary_line(self) -> str:
        """Return a one-line summary of the report."""
        return (
            f"{self.subject}: {len(self.errors)} errors, "
            f"{len(self.warnings)} warnings at {format_tick(self.tick)}"
        )

    @property
    def codes(self) -> tuple[str, ...]:
        """Return all issue codes in order."""
        return tuple(item.code for item in self.issues)

    def has_code(self, code: str) -> bool:
        """Return whether an issue with a code is present."""
        return normalize_token(code) in self.codes

    def first(self) -> ValidationIssue | None:
        """Return the first issue, if any."""
        return self.issues[0] if self.issues else None

    def first_error(self) -> ValidationIssue | None:
        """Return the first blocking issue, if any."""
        return self.errors[0] if self.errors else None

    def with_issue(
        self,
        code: str,
        path: str,
        message: str,
        severity: ValidationSeverity | str = ValidationSeverity.ERROR,
    ) -> ValidationReport:
        """Return a report with one more issue appended."""
        value = severity.value if isinstance(severity, ValidationSeverity) else severity
        issue = ValidationIssue(code, path, message, value, self.tick)
        return ValidationReport(self.subject, (*self.issues, issue), self.tick, self.tags)

    def merge(self, other: ValidationReport) -> ValidationReport:
        """Combine two reports into one."""
        tags = (*self.tags, *other.tags)
        return ValidationReport(
            self.subject if self.subject != "engagement" else other.subject,
            (*self.issues, *other.issues),
            max(self.tick, other.tick),
            tuple(dict.fromkeys(tags)),
        )

    def filtered(self, severity: ValidationSeverity | str) -> ValidationReport:
        """Return only issues at a given severity."""
        resolved = severity.value if isinstance(severity, ValidationSeverity) else severity
        return ValidationReport(
            self.subject,
            tuple(item for item in self.issues if item.severity == resolved),
            self.tick,
            self.tags,
        )

    def require_ok(self) -> None:
        """Raise when the report contains blocking issues."""
        if not self.ok:
            raise EngagementValidationError(self)

    def lines(self) -> tuple[str, ...]:
        """Return one rendered line per issue."""
        return tuple(
            f"{item.severity}: {item.path}: {item.message} ({item.code})" for item in self.issues
        )

    def to_dict(self) -> dict[str, object]:
        """Serialize this report to a dictionary."""
        return {
            "subject": self.subject,
            "issues": [item.to_dict() for item in self.issues],
            "tick": self.tick,
            "tags": list(self.tags),
            "ok": self.ok,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ValidationReport:
        """Rebuild a report from a decoded dictionary."""
        return cls(
            subject=read_str(raw.get("subject"), "engagement"),
            issues=tuple(
                ValidationIssue.from_dict(item) for item in read_records(raw.get("issues"))
            ),
            tick=read_int(raw.get("tick")),
            tags=read_str_tuple(raw.get("tags")),
        )


def normalize_token_tags(tags: Sequence[str]) -> tuple[str, ...]:
    """Normalize a sequence of report tags."""
    gathered: list[str] = []
    for tag in tags:
        token = normalize_token(tag)
        if token and token not in gathered:
            gathered.append(token)
    return tuple(gathered)


def validate_id(value: str, path: str = "id", tick: int = 0) -> ValidationReport:
    """Check that an identifier is stable, safe, and not reserved."""
    report = ValidationReport(path, tick=tick)
    token = value.strip()
    if not token:
        return report.with_issue("id_missing", path, "identifier must not be empty")
    if len(token) < ID_MIN_LENGTH:
        report = report.with_issue(
            "id_too_short", path, f"identifier must be at least {ID_MIN_LENGTH} characters"
        )
    if len(token) > ID_MAX_LENGTH:
        report = report.with_issue(
            "id_too_long", path, f"identifier must be at most {ID_MAX_LENGTH} characters"
        )
    allowed = "abcdefghijklmnopqrstuvwxyz0123456789-_:."
    if any(char not in allowed for char in token):
        report = report.with_issue(
            "id_unsafe_characters", path, "identifier contains unsupported characters"
        )
    if token.lower() in RESERVED_IDS:
        report = report.with_issue("id_reserved", path, f"identifier {token} is reserved")
    if token != token.strip() or token.lower() != token:
        report = report.with_issue(
            "id_not_normalized",
            path,
            "identifier should be lowercase and trimmed",
            ValidationSeverity.WARNING,
        )
    return report


def validate_title(value: str, path: str = "title", tick: int = 0) -> ValidationReport:
    """Check that a title is present and reasonably sized."""
    report = ValidationReport(path, tick=tick)
    title = value.strip()
    if not title:
        return report.with_issue("title_missing", path, "title must not be empty")
    if len(title) > MAX_TITLE_LENGTH:
        report = report.with_issue(
            "title_too_long", path, f"title must be at most {MAX_TITLE_LENGTH} characters"
        )
    if "\n" in title or "\r" in title:
        report = report.with_issue(
            "title_multiline", path, "title must be a single line", ValidationSeverity.WARNING
        )
    if title != value:
        report = report.with_issue(
            "title_untrimmed",
            path,
            "title has leading or trailing whitespace",
            ValidationSeverity.WARNING,
        )
    return report


def validate_description(value: str, path: str = "description", tick: int = 0) -> ValidationReport:
    """Check that a description fits the storage limit."""
    report = ValidationReport(path, tick=tick)
    if len(value) > MAX_DESCRIPTION_LENGTH:
        report = report.with_issue(
            "description_too_long",
            path,
            f"description must be at most {MAX_DESCRIPTION_LENGTH} characters",
        )
    return report


def validate_tags(tags: Sequence[str], path: str = "tags", tick: int = 0) -> ValidationReport:
    """Check tag values and count."""
    report = ValidationReport(path, tick=tick)
    for index, tag in enumerate(tags):
        if len(tag) > MAX_TAG_LENGTH:
            report = report.with_issue(
                "tag_too_long", f"{path}[{index}]", f"tag exceeds {MAX_TAG_LENGTH} characters"
            )
        if normalize_token(tag) != tag:
            report = report.with_issue(
                "tag_not_normalized",
                f"{path}[{index}]",
                "tag should be lowercase with underscores",
                ValidationSeverity.WARNING,
            )
    return report


def validate_scope_value(
    kind: ScopeKind,
    value: str,
    path: str = "scope.value",
    tick: int = 0,
) -> ValidationReport:
    """Validate a scope value against its declared kind."""
    report = ValidationReport(path, tick=tick)
    resolved = ScopeKind.coerce(kind)
    token = value.strip()
    if not token:
        return report.with_issue("scope_value_missing", path, "scope value must not be empty")
    if resolved in {ScopeKind.DOMAIN, ScopeKind.HOST}:
        normalized = normalize_domain(token)
        if not normalized:
            report = report.with_issue(
                "scope_invalid_domain", path, f"{token} is not a valid hostname"
            )
        elif resolved == ScopeKind.DOMAIN and "." not in normalized:
            report = report.with_issue(
                "scope_domain_requires_dot", path, "domain scope must include a dot"
            )
    elif resolved in {ScopeKind.IP_RANGE, ScopeKind.NETWORK}:
        if parse_ipv4_range(token) is None:
            report = report.with_issue(
                "scope_invalid_ipv4", path, f"{token} is not an IPv4 host, range, or CIDR"
            )
    elif resolved == ScopeKind.REPOSITORY:
        normalized_repo = normalize_repository(token)
        if not normalized_repo or not any(char.isalnum() for char in normalized_repo):
            report = report.with_issue(
                "scope_invalid_repository",
                path,
                "repository scope must name an owner or owner/repo",
            )
    elif not normalize_token(token):
        report = report.with_issue(
            "scope_invalid_application", path, "application scope must not be empty"
        )
    if resolved.supports_children and "*" in token:
        report = report.with_issue(
            "scope_wildcard",
            path,
            "wildcards are normalized away; use a domain prefix",
            ValidationSeverity.WARNING,
        )
    return report


def validate_tick_order(
    created_tick: int,
    updated_tick: int,
    tick: int = 0,
    due_tick: int | None = None,
    completed_tick: int | None = None,
    path: str = "ticks",
) -> ValidationReport:
    """Check that timestamps and deadlines are monotonic."""
    report = ValidationReport(path, tick=tick)
    if created_tick < 0 or updated_tick < 0:
        report = report.with_issue("tick_negative", path, "ticks must be zero or positive")
    if updated_tick < created_tick:
        report = report.with_issue(
            "tick_order_inverted",
            f"{path}.updated_tick",
            "updated tick precedes created tick",
        )
    if due_tick is not None and due_tick < 0:
        report = report.with_issue("due_tick_negative", f"{path}.due_tick", "due tick is negative")
    if completed_tick is not None and completed_tick < created_tick:
        report = report.with_issue(
            "completed_before_creation",
            f"{path}.completed_tick",
            "completion precedes creation",
        )
    if due_tick is not None and completed_tick is not None and completed_tick > due_tick:
        report = report.with_issue(
            "completed_after_due",
            f"{path}.completed_tick",
            "completion is later than the due tick",
            ValidationSeverity.WARNING,
        )
    return report


def validate_dependency(
    objective_id: str,
    depends_on: Sequence[str],
    known_ids: Sequence[str],
    tick: int = 0,
    path: str = "objective.depends_on",
) -> ValidationReport:
    """Check one objective's dependency list."""
    report = ValidationReport(path, tick=tick)
    known = set(known_ids)
    seen: set[str] = set()
    for prerequisite in depends_on:
        if prerequisite == objective_id:
            report = report.with_issue(
                "dependency_self_reference", path, f"{objective_id} depends on itself"
            )
        if prerequisite not in known:
            report = report.with_issue(
                "dependency_unknown", path, f"unknown prerequisite {prerequisite}"
            )
        if prerequisite in seen:
            report = report.with_issue(
                "dependency_duplicate",
                path,
                f"duplicate prerequisite {prerequisite}",
                ValidationSeverity.WARNING,
            )
        seen.add(prerequisite)
    return report


def validate_stakeholder(
    stakeholder: Stakeholder, path: str = "stakeholder", tick: int = 0
) -> ValidationReport:
    """Check stakeholder identity and contact details."""
    report = ValidationReport(path, tick=tick)
    report = report.merge(validate_id(stakeholder.id, f"{path}.id", tick))
    if not stakeholder.name:
        report = report.with_issue(
            "stakeholder_name_missing", f"{path}.name", "stakeholder name must not be empty"
        )
    if not stakeholder.role:
        report = report.with_issue(
            "stakeholder_role_missing",
            f"{path}.role",
            "stakeholder role must not be empty",
            ValidationSeverity.WARNING,
        )
    email = stakeholder.email
    if email and ("@" not in email or "." not in email.split("@")[-1]):
        report = report.with_issue(
            "stakeholder_email_invalid", f"{path}.email", f"invalid email address {email}"
        )
    if not any(marker in email for marker in EMAIL_MARKERS):
        report = report.with_issue(
            "stakeholder_email_missing",
            f"{path}.email",
            "no email address recorded",
            ValidationSeverity.INFO,
        )
    return report


def validate_objective(
    objective: Objective,
    known_ids: Sequence[str] | None = None,
    path: str = "objective",
    tick: int = 0,
) -> ValidationReport:
    """Check an objective's fields and dependencies."""
    report = ValidationReport(path, tick=tick)
    report = report.merge(validate_id(objective.id, f"{path}.id", tick))
    report = report.merge(validate_title(objective.title, f"{path}.title", tick))
    report = report.merge(validate_description(objective.description, f"{path}.description", tick))
    report = report.merge(validate_tags(objective.tags, f"{path}.tags", tick))
    known = list(known_ids) if known_ids is not None else list(objective.depends_on)
    report = report.merge(
        validate_dependency(objective.id, objective.depends_on, known, tick, f"{path}.depends_on")
    )
    report = report.merge(
        validate_tick_order(
            objective.created_tick,
            max(objective.created_tick, objective.completed_tick or objective.created_tick),
            tick,
            objective.due_tick,
            objective.completed_tick,
            f"{path}.ticks",
        )
    )
    if objective.status.is_terminal and objective.completed_tick is None:
        report = report.with_issue(
            "objective_completion_missing",
            f"{path}.completed_tick",
            "terminal objective has no completion tick",
            ValidationSeverity.WARNING,
        )
    if objective.status == ObjectiveStatus.BLOCKED and not objective.blocked_reason:
        report = report.with_issue(
            "objective_block_reason_missing",
            f"{path}.blocked_reason",
            "blocked objective should record a reason",
            ValidationSeverity.WARNING,
        )
    return report


def validate_milestone(
    milestone: Milestone, path: str = "milestone", tick: int = 0
) -> ValidationReport:
    """Check a milestone's identity, date, and state."""
    report = ValidationReport(path, tick=tick)
    report = report.merge(validate_id(milestone.id, f"{path}.id", tick))
    report = report.merge(validate_title(milestone.title, f"{path}.title", tick))
    report = report.merge(validate_description(milestone.description, f"{path}.description", tick))
    report = report.merge(validate_tags(milestone.tags, f"{path}.tags", tick))
    if milestone.due_tick < 0:
        report = report.with_issue(
            "milestone_due_negative", f"{path}.due_tick", "due tick must not be negative"
        )
    if milestone.state == MilestoneState.COMPLETE and milestone.completed_tick is None:
        report = report.with_issue(
            "milestone_completion_missing",
            f"{path}.completed_tick",
            "complete milestone has no completion tick",
            ValidationSeverity.WARNING,
        )
    if milestone.state == MilestoneState.MISSED and milestone.completed_tick is not None:
        report = report.with_issue(
            "milestone_missed_with_completion",
            f"{path}.completed_tick",
            "missed milestone unexpectedly has a completion tick",
            ValidationSeverity.WARNING,
        )
    return report


def validate_finding(
    finding: FindingRef,
    objective_ids: Sequence[str] | None = None,
    path: str = "finding",
    tick: int = 0,
) -> ValidationReport:
    """Check a finding reference and its objective link."""
    report = ValidationReport(path, tick=tick)
    report = report.merge(validate_id(finding.id, f"{path}.id", tick))
    report = report.merge(validate_title(finding.title, f"{path}.title", tick))
    if objective_ids is not None and finding.objective_id not in objective_ids:
        report = report.with_issue(
            "finding_objective_unknown",
            f"{path}.objective_id",
            f"unknown objective {finding.objective_id}",
            ValidationSeverity.WARNING,
        )
    if not finding.objective_id:
        report = report.with_issue(
            "finding_objective_missing",
            f"{path}.objective_id",
            "finding is not linked to an objective",
            ValidationSeverity.WARNING,
        )
    return report


def validate_evidence(
    evidence: EvidenceRef, path: str = "evidence", tick: int = 0
) -> ValidationReport:
    """Check an evidence reference and its optional checksum."""
    report = ValidationReport(path, tick=tick)
    report = report.merge(validate_id(evidence.id, f"{path}.id", tick))
    if not evidence.path:
        report = report.with_issue(
            "evidence_path_missing", f"{path}.path", "evidence path is empty"
        )
    if evidence.sha256 and len(evidence.sha256) != 64:
        report = report.with_issue(
            "evidence_bad_checksum",
            f"{path}.sha256",
            "checksum must be a 64-character SHA-256 hex digest",
        )
    if evidence.size_bytes < 0:
        report = report.with_issue(
            "evidence_negative_size", f"{path}.size_bytes", "size is negative"
        )
    return report


def validate_report(
    report_link: ReportLink, path: str = "report", tick: int = 0
) -> ValidationReport:
    """Check a report link's identity and target."""
    report = ValidationReport(path, tick=tick)
    report = report.merge(validate_id(report_link.id, f"{path}.id", tick))
    report = report.merge(validate_title(report_link.title, f"{path}.title", tick))
    if not report_link.path:
        report = report.with_issue("report_path_missing", f"{path}.path", "report path is empty")
    if report_link.status not in {"draft", "review", "final", "accepted", "published"}:
        report = report.with_issue(
            "report_status_unknown",
            f"{path}.status",
            f"unrecognized status {report_link.status}",
            ValidationSeverity.WARNING,
        )
    return report


def validate_activity(
    activity: ActivityEntry, path: str = "activity", tick: int = 0
) -> ValidationReport:
    """Check an activity line's identifier and actor."""
    report = ValidationReport(path, tick=tick)
    report = report.merge(validate_id(activity.id, f"{path}.id", tick))
    if not activity.action:
        report = report.with_issue("activity_action_missing", f"{path}.action", "action is empty")
    if not activity.actor:
        report = report.with_issue("activity_actor_missing", f"{path}.actor", "actor is empty")
    return report


def validate_transition(
    engagement: Engagement,
    to_state: EngagementState,
    machine: StateMachine | None = None,
    actor: str = "system",
    reason: str = "",
    tick: int | None = None,
    forced: bool = False,
) -> ValidationReport:
    """Validate a proposed transition using the state machine."""
    resolved_tick = engagement.updated_tick if tick is None else tick
    report = ValidationReport(
        f"transition[{engagement.state.value}->{coerce_state(to_state).value}]",
        tick=resolved_tick,
    )
    resolved_machine = machine or StateMachine()
    check = resolved_machine.can_transition(
        engagement, to_state, actor, reason, resolved_tick, forced
    )
    if not check.allowed:
        for issue in check.reasons:
            report = report.with_issue("transition_denied", "transition", issue)
    if check.forced:
        report = report.with_issue(
            "transition_forced",
            "transition",
            "forced transition requires post-hoc review",
            ValidationSeverity.WARNING,
        )
    if not reason and to_state in {EngagementState.PAUSED, EngagementState.ARCHIVED}:
        report = report.with_issue(
            "transition_reason_missing",
            "reason",
            "a reason is expected for pause and archive transitions",
            ValidationSeverity.WARNING,
        )
    return report


def validate_scope_entry(entry: ScopeEntry, path: str = "scope", tick: int = 0) -> ValidationReport:
    """Validate one scope entry including its exclusions."""
    report = ValidationReport(path, tick=tick)
    report = report.merge(validate_id(entry.id, f"{path}.id", tick))
    report = report.merge(validate_scope_value(entry.kind, entry.value, f"{path}.value", tick))
    for index, excluded in enumerate(entry.excludes):
        report = report.merge(
            validate_scope_value(entry.kind, excluded, f"{path}.excludes[{index}]", tick)
        )
    return report


def validate_engagement(
    engagement: Engagement, tick: int | None = None, machine: StateMachine | None = None
) -> ValidationReport:
    """Validate every part of an engagement."""
    resolved_tick = engagement.updated_tick if tick is None else tick
    report = ValidationReport(engagement.id or "engagement", tick=resolved_tick)
    report = report.merge(validate_id(engagement.id, "id", resolved_tick))
    report = report.merge(validate_title(engagement.title, "title", resolved_tick))
    report = report.merge(
        validate_description(engagement.description, "description", resolved_tick)
    )
    report = report.merge(validate_tags(engagement.tags, "tags", resolved_tick))
    report = report.merge(
        validate_tick_order(
            engagement.created_tick,
            engagement.updated_tick,
            resolved_tick,
            None,
            None,
            "ticks",
        )
    )
    if not engagement.owner:
        report = report.with_issue(
            "owner_missing", "owner", "engagement has no owner", ValidationSeverity.WARNING
        )
    objective_ids = tuple(item.id for item in engagement.objectives)
    for index, stakeholder_entry in enumerate(engagement.stakeholders):
        report = report.merge(
            validate_stakeholder(stakeholder_entry, f"stakeholders[{index}]", resolved_tick)
        )
    for index, scope_entry in enumerate(engagement.scope):
        report = report.merge(validate_scope_entry(scope_entry, f"scope[{index}]", resolved_tick))
    for index, objective in enumerate(engagement.objectives):
        report = report.merge(
            validate_objective(objective, objective_ids, f"objectives[{index}]", resolved_tick)
        )
    for index, milestone in enumerate(engagement.milestones):
        report = report.merge(validate_milestone(milestone, f"milestones[{index}]", resolved_tick))
    for index, finding in enumerate(engagement.findings):
        report = report.merge(
            validate_finding(finding, objective_ids, f"findings[{index}]", resolved_tick)
        )
    for index, evidence in enumerate(engagement.evidence):
        report = report.merge(validate_evidence(evidence, f"evidence[{index}]", resolved_tick))
    for index, report_link in enumerate(engagement.reports):
        report = report.merge(validate_report(report_link, f"reports[{index}]", resolved_tick))
    for index, activity in enumerate(engagement.activity):
        report = report.merge(validate_activity(activity, f"activity[{index}]", resolved_tick))
    if machine is not None:
        for issue in machine.validate_history(engagement):
            report = report.merge(
                ValidationReport(engagement.id, (issue,), resolved_tick, ("history",))
            )
    return report


def validate_all(engagements: Sequence[Engagement], tick: int = 0) -> ValidationReport:
    """Validate a collection of engagements into one report."""
    report = ValidationReport("engagements", tick=tick)
    for engagement in engagements:
        report = report.merge(validate_engagement(engagement, tick))
    return report


def validation_summary(report: ValidationReport) -> Mapping[str, str]:
    """Return a compact mapping suitable for API metadata."""
    return {
        "subject": report.subject,
        "ok": str(report.ok).lower(),
        "errors": str(len(report.errors)),
        "warnings": str(len(report.warnings)),
        "infos": str(len(report.infos)),
        "tick": format_tick(report.tick),
    }
