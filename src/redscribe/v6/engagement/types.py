"""Immutable domain types for the v6 engagement lifecycle.

An engagement is the long-lived record of an authorized assessment: the scope
that was agreed, the objectives that were planned, the milestones that bound the
work, and the evidence that backs the final report. This module defines those
values as frozen, slotted dataclasses so they can move through the state machine,
the repository, the API, and the CLI without ever being mutated in place.

There is deliberately no wall-clock time here. Every ordering question is
answered with a monotonic integer tick supplied by the service layer, which
keeps replays, snapshots, and tests deterministic. Serialization is explicit and
total: every value type can be converted to a JSON-compatible dictionary and
back again using only the standard library.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Final, cast

__all__ = [
    "ActivityEntry",
    "Engagement",
    "EngagementDigest",
    "EngagementKind",
    "EngagementQuery",
    "EngagementSnapshot",
    "EngagementState",
    "EvidenceRef",
    "FindingRef",
    "Milestone",
    "MilestoneState",
    "Objective",
    "ObjectiveStatus",
    "Priority",
    "ReportLink",
    "ScopeEntry",
    "ScopeKind",
    "Stakeholder",
    "StateTransition",
    "ValidationIssue",
    "coerce_kind",
    "coerce_milestone_state",
    "coerce_objective_status",
    "coerce_priority",
    "coerce_scope_kind",
    "coerce_state",
    "default_query",
    "format_tick",
    "is_active_state",
    "is_terminal_state",
    "kind_label",
    "normalize_tags",
    "normalize_token",
    "priority_weight",
    "state_label",
    "state_rank",
    "valid_kinds",
    "valid_states",
]

MAX_TITLE_LENGTH: Final[int] = 160
MAX_DESCRIPTION_LENGTH: Final[int] = 4000
MAX_TAG_LENGTH: Final[int] = 40
DEFAULT_PER_PAGE: Final[int] = 50
MAX_PER_PAGE: Final[int] = 250

ISSUE_ERROR: Final[str] = "error"
ISSUE_WARNING: Final[str] = "warning"
ISSUE_INFO: Final[str] = "info"


class EngagementKind(str, Enum):
    """The authorization shape an engagement was created under."""

    PENTEST = "pentest"
    BUG_BOUNTY = "bug_bounty"
    CTF = "ctf"
    INTERNAL = "internal"
    RESEARCH = "research"

    @property
    def label(self) -> str:
        """Display label used by pickers and table renderers."""
        return {
            EngagementKind.PENTEST: "Penetration test",
            EngagementKind.BUG_BOUNTY: "Bug bounty",
            EngagementKind.CTF: "CTF event",
            EngagementKind.INTERNAL: "Internal assessment",
            EngagementKind.RESEARCH: "Research",
        }[self]

    @property
    def code(self) -> str:
        """Short uppercase code suitable for compact identifiers."""
        return self.name

    @property
    def description(self) -> str:
        """One-sentence explanation of the authorization shape."""
        return {
            EngagementKind.PENTEST: "Time-boxed assessment under a signed scope.",
            EngagementKind.BUG_BOUNTY: "Continuous work against a published program scope.",
            EngagementKind.CTF: "Challenge event with synthetic or shared targets.",
            EngagementKind.INTERNAL: "Assessment performed by the owning organization.",
            EngagementKind.RESEARCH: "Open-ended study with a reducedformal scope.",
        }[self]

    @property
    def requires_signed_scope(self) -> bool:
        """Whether this kind normally needs explicit written authorization."""
        return self in {
            EngagementKind.PENTEST,
            EngagementKind.BUG_BOUNTY,
            EngagementKind.INTERNAL,
        }

    @classmethod
    def coerce(cls, value: object) -> EngagementKind:
        """Return a kind from a stored value, falling back to research."""
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            for candidate in cls:
                if candidate.value == value.lower() or candidate.name == value.upper():
                    return candidate
        return EngagementKind.RESEARCH


class EngagementState(str, Enum):
    """Lifecycle states, ordered from preparation to immutable archive."""

    DRAFT = "draft"
    ACTIVE = "active"
    PAUSED = "paused"
    REPORTING = "reporting"
    CLOSED = "closed"
    ARCHIVED = "archived"

    @property
    def label(self) -> str:
        """Display label used by pickers and table renderers."""
        return {
            EngagementState.DRAFT: "Draft",
            EngagementState.ACTIVE: "Active",
            EngagementState.PAUSED: "Paused",
            EngagementState.REPORTING: "Reporting",
            EngagementState.CLOSED: "Closed",
            EngagementState.ARCHIVED: "Archived",
        }[self]

    @property
    def description(self) -> str:
        """Explain what work is expected while in this state."""
        return {
            EngagementState.DRAFT: "Scope and objectives are still being agreed.",
            EngagementState.ACTIVE: "Authorized testing is under way.",
            EngagementState.PAUSED: "Work is suspended but the record is live.",
            EngagementState.REPORTING: "Findings are being written up and reviewed.",
            EngagementState.CLOSED: "Deliverables are complete and accepted.",
            EngagementState.ARCHIVED: "The record is retained for historical reference.",
        }[self]

    @property
    def is_terminal(self) -> bool:
        """Whether no further ordinary transitions leave this state."""
        return self in {EngagementState.CLOSED, EngagementState.ARCHIVED}

    @property
    def is_working(self) -> bool:
        """Whether testing activity is expected in this state."""
        return self in {EngagementState.ACTIVE, EngagementState.PAUSED}

    @property
    def rank(self) -> int:
        """Monotonic position of the state in the lifecycle."""
        return {
            EngagementState.DRAFT: 0,
            EngagementState.ACTIVE: 1,
            EngagementState.PAUSED: 2,
            EngagementState.REPORTING: 3,
            EngagementState.CLOSED: 4,
            EngagementState.ARCHIVED: 5,
        }[self]

    @classmethod
    def coerce(cls, value: object) -> EngagementState:
        """Return a state from a stored value, falling back to draft."""
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            for candidate in cls:
                if candidate.value == value.lower() or candidate.name == value.upper():
                    return candidate
        return EngagementState.DRAFT


class ScopeKind(str, Enum):
    """Kinds of target that can appear in a signed scope statement."""

    DOMAIN = "domain"
    IP_RANGE = "ip_range"
    APPLICATION = "application"
    REPOSITORY = "repository"
    HOST = "host"
    NETWORK = "network"

    @property
    def label(self) -> str:
        """Display label for the scope editor."""
        return {
            ScopeKind.DOMAIN: "Domain",
            ScopeKind.IP_RANGE: "IP range",
            ScopeKind.APPLICATION: "Application",
            ScopeKind.REPOSITORY: "Repository",
            ScopeKind.HOST: "Host",
            ScopeKind.NETWORK: "Network",
        }[self]

    @property
    def description(self) -> str:
        """Explain how this scope kind is matched."""
        return {
            ScopeKind.DOMAIN: "Exact hostnames and their subdomains.",
            ScopeKind.IP_RANGE: "A single IPv4 host, a CIDR block, or an inclusive range.",
            ScopeKind.APPLICATION: "A named application or product slug.",
            ScopeKind.REPOSITORY: "A repository owner prefix or full repository slug.",
            ScopeKind.HOST: "Exact hostname or IPv4 address only.",
            ScopeKind.NETWORK: "A broader CIDR block with explicit exclusions.",
        }[self]

    @property
    def supports_children(self) -> bool:
        """Whether descendants of the value are implicitly in scope."""
        return self in {ScopeKind.DOMAIN, ScopeKind.REPOSITORY}

    @property
    def supports_ranges(self) -> bool:
        """Whether the value describes an inclusive set of addresses."""
        return self in {ScopeKind.IP_RANGE, ScopeKind.NETWORK}

    @classmethod
    def coerce(cls, value: object) -> ScopeKind:
        """Return a scope kind from a stored value, falling back to host."""
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            for candidate in cls:
                if candidate.value == value.lower() or candidate.name == value.upper():
                    return candidate
        return ScopeKind.HOST


class ObjectiveStatus(str, Enum):
    """Lifecycle of a single piece of planned work."""

    PLANNED = "planned"
    ACTIVE = "active"
    BLOCKED = "blocked"
    DONE = "done"
    SKIPPED = "skipped"

    @property
    def label(self) -> str:
        """Display label for objective lists."""
        return {
            ObjectiveStatus.PLANNED: "Planned",
            ObjectiveStatus.ACTIVE: "Active",
            ObjectiveStatus.BLOCKED: "Blocked",
            ObjectiveStatus.DONE: "Done",
            ObjectiveStatus.SKIPPED: "Skipped",
        }[self]

    @property
    def is_terminal(self) -> bool:
        """Whether the objective no longer needs attention."""
        return self in {ObjectiveStatus.DONE, ObjectiveStatus.SKIPPED}

    @property
    def counts_as_progress(self) -> bool:
        """Whether the objective contributes to completion metrics."""
        return self == ObjectiveStatus.DONE

    @property
    def allows_activity(self) -> bool:
        """Whether findings may be attached while in this status."""
        return self in {ObjectiveStatus.ACTIVE, ObjectiveStatus.BLOCKED}

    @classmethod
    def coerce(cls, value: object) -> ObjectiveStatus:
        """Return a status from a stored value, falling back to planned."""
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            for candidate in cls:
                if candidate.value == value.lower() or candidate.name == value.upper():
                    return candidate
        return ObjectiveStatus.PLANNED


class MilestoneState(str, Enum):
    """Derived state of a dated deliverable."""

    UPCOMING = "upcoming"
    DUE = "due"
    COMPLETE = "complete"
    MISSED = "missed"

    @property
    def label(self) -> str:
        """Display label for milestone boards."""
        return {
            MilestoneState.UPCOMING: "Upcoming",
            MilestoneState.DUE: "Due",
            MilestoneState.COMPLETE: "Complete",
            MilestoneState.MISSED: "Missed",
        }[self]

    @property
    def is_open(self) -> bool:
        """Whether the milestone still needs work."""
        return self in {MilestoneState.UPCOMING, MilestoneState.DUE}

    @property
    def is_terminal(self) -> bool:
        """Whether the milestone has left the active schedule."""
        return self in {MilestoneState.COMPLETE, MilestoneState.MISSED}

    @classmethod
    def coerce(cls, value: object) -> MilestoneState:
        """Return a milestone state from a stored value."""
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            for candidate in cls:
                if candidate.value == value.lower() or candidate.name == value.upper():
                    return candidate
        return MilestoneState.UPCOMING


class Priority(str, Enum):
    """Business importance attached to work and findings."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

    @property
    def label(self) -> str:
        """Display label for priority chips."""
        return {
            Priority.LOW: "Low",
            Priority.MEDIUM: "Medium",
            Priority.HIGH: "High",
            Priority.CRITICAL: "Critical",
        }[self]

    @property
    def weight(self) -> int:
        """Numeric weight used by risk and critical-path calculations."""
        return {
            Priority.LOW: 1,
            Priority.MEDIUM: 2,
            Priority.HIGH: 3,
            Priority.CRITICAL: 4,
        }[self]

    @property
    def is_urgent(self) -> bool:
        """Whether this priority calls for immediate attention."""
        return self in {Priority.HIGH, Priority.CRITICAL}

    @classmethod
    def coerce(cls, value: object) -> Priority:
        """Return a priority from a stored value, falling back to medium."""
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            for candidate in cls:
                if candidate.value == value.lower() or candidate.name == value.upper():
                    return candidate
        return Priority.MEDIUM


def valid_states() -> tuple[EngagementState, ...]:
    """Return all lifecycle states in rank order."""
    return tuple(sorted(EngagementState, key=lambda state: state.rank))


def valid_kinds() -> tuple[EngagementKind, ...]:
    """Return all engagement kinds in stable name order."""
    return tuple(sorted(EngagementKind, key=lambda kind: kind.name))


def state_label(state: EngagementState) -> str:
    """Return the display label for a state value."""
    return state.label


def kind_label(kind: EngagementKind) -> str:
    """Return the display label for a kind value."""
    return kind.label


def is_terminal_state(state: EngagementState) -> bool:
    """Return whether a state has no ordinary exit."""
    return state.is_terminal


def is_active_state(state: EngagementState) -> bool:
    """Return whether a state represents live testing."""
    return state.is_working


def state_rank(state: EngagementState) -> int:
    """Return the lifecycle rank of a state."""
    return state.rank


def priority_weight(priority: Priority) -> int:
    """Return the numeric weight of a priority."""
    return priority.weight


def normalize_token(value: str) -> str:
    """Reduce a label to a stable lowercase token."""
    cleaned = value.strip().lower()
    normalized = cleaned.replace(" ", "_").replace("-", "_")
    return "_".join(part for part in normalized.split("_") if part)


def normalize_tags(values: Sequence[str]) -> tuple[str, ...]:
    """Deduplicate and normalize a sequence of tags."""
    gathered: list[str] = []
    seen: set[str] = set()
    for value in values:
        token = normalize_token(value)
        if token and token not in seen:
            seen.add(token)
            gathered.append(token)
    return tuple(gathered)


def format_tick(tick: int) -> str:
    """Render a monotonic tick as a fixed-width sequence label."""
    return f"T{tick:06d}"


def coerce_state(value: object) -> EngagementState:
    """Public alias for state coercion."""
    return EngagementState.coerce(value)


def coerce_kind(value: object) -> EngagementKind:
    """Public alias for kind coercion."""
    return EngagementKind.coerce(value)


def coerce_scope_kind(value: object) -> ScopeKind:
    """Public alias for scope-kind coercion."""
    return ScopeKind.coerce(value)


def coerce_objective_status(value: object) -> ObjectiveStatus:
    """Public alias for objective-status coercion."""
    return ObjectiveStatus.coerce(value)


def coerce_milestone_state(value: object) -> MilestoneState:
    """Public alias for milestone-state coercion."""
    return MilestoneState.coerce(value)


def coerce_priority(value: object) -> Priority:
    """Public alias for priority coercion."""
    return Priority.coerce(value)


def read_str(value: object, default: str = "") -> str:
    """Read a string from a decoded JSON value."""
    if isinstance(value, str):
        return value
    return default


def read_int(value: object, default: int = 0) -> int:
    """Read an integer from a decoded JSON value, rejecting booleans."""
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    return default


def read_bool(value: object, default: bool = False) -> bool:
    """Read a boolean from a decoded JSON value."""
    if isinstance(value, bool):
        return value
    return default


def read_str_tuple(value: object) -> tuple[str, ...]:
    """Read an immutable tuple of strings from a decoded JSON value."""
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, Mapping)):
        return tuple(item for item in value if isinstance(item, str))
    return ()


def read_pairs(value: object) -> tuple[tuple[str, str], ...]:
    """Read a tuple of string pairs from a decoded JSON value."""
    pairs: list[tuple[str, str]] = []
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, Mapping)):
        for item in value:
            if isinstance(item, Sequence) and len(item) == 2:
                key, item_value = item
                if isinstance(key, str) and isinstance(item_value, str):
                    pairs.append((key, item_value))
    return tuple(pairs)


def read_map(value: object) -> Mapping[str, str]:
    """Read a string-to-string mapping from a decoded JSON value."""
    if isinstance(value, Mapping):
        return {
            str(key): item if isinstance(item, str) else str(item) for key, item in value.items()
        }
    return {}


def read_object_map(value: object) -> dict[str, object]:
    """Read a mapping while preserving nested JSON values."""
    if isinstance(value, Mapping):
        return {str(key): item for key, item in value.items()}
    return {}


def read_records(value: object) -> tuple[Mapping[str, object], ...]:
    """Read a sequence of object records from a decoded JSON value."""
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, Mapping)):
        return tuple(
            cast(Mapping[str, object], item) for item in value if isinstance(item, Mapping)
        )
    return ()


def canonical_bytes(value: object) -> bytes:
    """Serialize a value deterministically for checksums."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode(
        "utf-8"
    )


def checksum_of(value: object) -> str:
    """Return a stable SHA-256 checksum for a serializable value."""
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


@dataclass(frozen=True, slots=True)
class Stakeholder:
    """A person or team with an interest in the engagement outcome."""

    id: str
    name: str
    role: str
    email: str = ""
    primary: bool = False
    notes: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", self.id.strip())
        object.__setattr__(self, "name", self.name.strip())
        object.__setattr__(self, "role", normalize_token(self.role))
        object.__setattr__(self, "email", self.email.strip().lower())
        object.__setattr__(self, "notes", self.notes.strip())

    @property
    def display(self) -> str:
        """Human-readable identifier for lists and audit lines."""
        return f"{self.name} ({self.role or 'contact'})"

    @property
    def is_contact(self) -> bool:
        """Return whether this stakeholder is the primary contact."""
        return self.primary

    def with_role(self, role: str) -> Stakeholder:
        """Return a copy with a different role."""
        return Stakeholder(self.id, self.name, role, self.email, self.primary, self.notes)

    def to_dict(self) -> dict[str, object]:
        """Serialize this stakeholder to a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "role": self.role,
            "email": self.email,
            "primary": self.primary,
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> Stakeholder:
        """Rebuild a stakeholder from a decoded dictionary."""
        return cls(
            id=read_str(raw.get("id")),
            name=read_str(raw.get("name")),
            role=read_str(raw.get("role")),
            email=read_str(raw.get("email")),
            primary=read_bool(raw.get("primary")),
            notes=read_str(raw.get("notes")),
        )


@dataclass(frozen=True, slots=True)
class ScopeEntry:
    """One explicitly authorized target statement."""

    id: str
    kind: ScopeKind
    value: str
    description: str = ""
    includes: tuple[str, ...] = ()
    excludes: tuple[str, ...] = ()
    priority: Priority = Priority.MEDIUM
    added_tick: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", self.id.strip())
        object.__setattr__(self, "kind", ScopeKind.coerce(self.kind))
        object.__setattr__(self, "value", self.value.strip())
        object.__setattr__(self, "description", self.description.strip())
        object.__setattr__(self, "includes", normalize_tags(self.includes))
        object.__setattr__(self, "excludes", normalize_tags(self.excludes))
        object.__setattr__(self, "priority", Priority.coerce(self.priority))
        object.__setattr__(self, "added_tick", max(0, self.added_tick))

    @property
    def label(self) -> str:
        """Compact label for the scope table."""
        return f"{self.kind.label}: {self.value}"

    @property
    def has_exclusions(self) -> bool:
        """Return whether this entry narrows itself with exclusions."""
        return bool(self.excludes)

    def with_exclusion(self, value: str) -> ScopeEntry:
        """Return a copy with one more exclusion."""
        exclusions = normalize_tags((*self.excludes, value))
        return ScopeEntry(
            self.id,
            self.kind,
            self.value,
            self.description,
            self.includes,
            exclusions,
            self.priority,
            self.added_tick,
        )

    def to_dict(self) -> dict[str, object]:
        """Serialize this scope entry to a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "kind": self.kind.value,
            "value": self.value,
            "description": self.description,
            "includes": list(self.includes),
            "excludes": list(self.excludes),
            "priority": self.priority.value,
            "added_tick": self.added_tick,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ScopeEntry:
        """Rebuild a scope entry from a decoded dictionary."""
        return cls(
            id=read_str(raw.get("id")),
            kind=coerce_scope_kind(raw.get("kind")),
            value=read_str(raw.get("value")),
            description=read_str(raw.get("description")),
            includes=read_str_tuple(raw.get("includes")),
            excludes=read_str_tuple(raw.get("excludes")),
            priority=coerce_priority(raw.get("priority")),
            added_tick=read_int(raw.get("added_tick")),
        )


@dataclass(frozen=True, slots=True)
class Objective:
    """A discrete, dependency-aware unit of assessment work."""

    id: str
    title: str
    description: str = ""
    status: ObjectiveStatus = ObjectiveStatus.PLANNED
    priority: Priority = Priority.MEDIUM
    depends_on: tuple[str, ...] = ()
    owner: str = ""
    tags: tuple[str, ...] = ()
    due_tick: int | None = None
    created_tick: int = 0
    completed_tick: int | None = None
    evidence: tuple[str, ...] = ()
    blocked_reason: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", self.id.strip())
        object.__setattr__(self, "title", self.title.strip())
        object.__setattr__(self, "description", self.description.strip())
        object.__setattr__(self, "status", ObjectiveStatus.coerce(self.status))
        object.__setattr__(self, "priority", Priority.coerce(self.priority))
        dependencies = tuple(
            dict.fromkeys(item.strip() for item in self.depends_on if item.strip())
        )
        object.__setattr__(self, "depends_on", dependencies)
        object.__setattr__(self, "owner", self.owner.strip().lower())
        object.__setattr__(self, "tags", normalize_tags(self.tags))
        object.__setattr__(
            self, "due_tick", self.due_tick if self.due_tick is None else max(0, self.due_tick)
        )
        object.__setattr__(self, "created_tick", max(0, self.created_tick))
        object.__setattr__(self, "evidence", tuple(dict.fromkeys(self.evidence)))
        object.__setattr__(self, "blocked_reason", self.blocked_reason.strip())
        if self.status.is_terminal and self.completed_tick is None:
            object.__setattr__(self, "completed_tick", self.created_tick)

    @property
    def is_done(self) -> bool:
        """Return whether this objective has been completed."""
        return self.status == ObjectiveStatus.DONE

    @property
    def is_blocked(self) -> bool:
        """Return whether this objective cannot proceed."""
        return self.status == ObjectiveStatus.BLOCKED

    @property
    def needs_attention(self) -> bool:
        """Return whether this objective is unfinished and actionable."""
        return not self.status.is_terminal

    @property
    def dependency_count(self) -> int:
        """Return the number of prerequisite objectives."""
        return len(self.depends_on)

    @property
    def evidence_count(self) -> int:
        """Return the number of attached evidence items."""
        return len(self.evidence)

    def with_status(
        self, status: ObjectiveStatus, tick: int, reason: str = "", request_id: str = ""
    ) -> Objective:
        """Return a copy with a new status and completion bookkeeping."""
        resolved = ObjectiveStatus.coerce(status)
        completed: int | None = self.completed_tick
        if resolved == ObjectiveStatus.DONE:
            completed = tick
        elif resolved in {ObjectiveStatus.PLANNED, ObjectiveStatus.ACTIVE, ObjectiveStatus.BLOCKED}:
            completed = None
        del request_id
        blocked_reason = self.blocked_reason if resolved == ObjectiveStatus.BLOCKED else ""
        if resolved == ObjectiveStatus.BLOCKED and reason:
            blocked_reason = reason
        return Objective(
            self.id,
            self.title,
            self.description,
            resolved,
            self.priority,
            self.depends_on,
            self.owner,
            self.tags,
            self.due_tick,
            self.created_tick,
            completed,
            self.evidence,
            blocked_reason,
        )

    def with_evidence(self, evidence_id: str) -> Objective:
        """Return a copy with an evidence reference attached."""
        if evidence_id in self.evidence:
            return self
        return Objective(
            self.id,
            self.title,
            self.description,
            self.status,
            self.priority,
            self.depends_on,
            self.owner,
            self.tags,
            self.due_tick,
            self.created_tick,
            self.completed_tick,
            (*self.evidence, evidence_id),
            self.blocked_reason,
        )

    def to_dict(self) -> dict[str, object]:
        """Serialize this objective to a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "status": self.status.value,
            "priority": self.priority.value,
            "depends_on": list(self.depends_on),
            "owner": self.owner,
            "tags": list(self.tags),
            "due_tick": self.due_tick,
            "created_tick": self.created_tick,
            "completed_tick": self.completed_tick,
            "evidence": list(self.evidence),
            "blocked_reason": self.blocked_reason,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> Objective:
        """Rebuild an objective from a decoded dictionary."""
        due = raw.get("due_tick")
        completed = raw.get("completed_tick")
        return cls(
            id=read_str(raw.get("id")),
            title=read_str(raw.get("title")),
            description=read_str(raw.get("description")),
            status=coerce_objective_status(raw.get("status")),
            priority=coerce_priority(raw.get("priority")),
            depends_on=read_str_tuple(raw.get("depends_on")),
            owner=read_str(raw.get("owner")),
            tags=read_str_tuple(raw.get("tags")),
            due_tick=read_int(due) if isinstance(due, int) and not isinstance(due, bool) else None,
            created_tick=read_int(raw.get("created_tick")),
            completed_tick=(
                read_int(completed)
                if isinstance(completed, int) and not isinstance(completed, bool)
                else None
            ),
            evidence=read_str_tuple(raw.get("evidence")),
            blocked_reason=read_str(raw.get("blocked_reason")),
        )


@dataclass(frozen=True, slots=True)
class Milestone:
    """A dated deliverable whose state is derived from the current tick."""

    id: str
    title: str
    description: str = ""
    due_tick: int = 0
    state: MilestoneState = MilestoneState.UPCOMING
    completed_tick: int | None = None
    owner: str = ""
    tags: tuple[str, ...] = ()
    reminder_ticks: int = 2

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", self.id.strip())
        object.__setattr__(self, "title", self.title.strip())
        object.__setattr__(self, "description", self.description.strip())
        object.__setattr__(self, "due_tick", max(0, self.due_tick))
        object.__setattr__(self, "state", MilestoneState.coerce(self.state))
        object.__setattr__(self, "owner", self.owner.strip().lower())
        object.__setattr__(self, "tags", normalize_tags(self.tags))
        object.__setattr__(self, "reminder_ticks", max(0, self.reminder_ticks))
        if self.state == MilestoneState.COMPLETE and self.completed_tick is None:
            object.__setattr__(self, "completed_tick", self.due_tick)

    @property
    def ticks_remaining(self) -> int:
        """Distance from completion, or zero once completed."""
        if self.state == MilestoneState.COMPLETE and self.completed_tick is not None:
            return max(0, self.completed_tick - self.due_tick)
        return self.due_tick

    @property
    def is_open(self) -> bool:
        """Return whether this milestone is still on the schedule."""
        return self.state.is_open

    @property
    def is_missed(self) -> bool:
        """Return whether the due tick passed without completion."""
        return self.state == MilestoneState.MISSED

    def with_state(self, state: MilestoneState, tick: int) -> Milestone:
        """Return a copy with a new milestone state."""
        resolved = MilestoneState.coerce(state)
        completed = self.completed_tick
        if resolved == MilestoneState.COMPLETE:
            completed = tick
        elif resolved != MilestoneState.MISSED:
            completed = None
        return Milestone(
            self.id,
            self.title,
            self.description,
            self.due_tick,
            resolved,
            completed,
            self.owner,
            self.tags,
            self.reminder_ticks,
        )

    def to_dict(self) -> dict[str, object]:
        """Serialize this milestone to a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "due_tick": self.due_tick,
            "state": self.state.value,
            "completed_tick": self.completed_tick,
            "owner": self.owner,
            "tags": list(self.tags),
            "reminder_ticks": self.reminder_ticks,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> Milestone:
        """Rebuild a milestone from a decoded dictionary."""
        completed = raw.get("completed_tick")
        return cls(
            id=read_str(raw.get("id")),
            title=read_str(raw.get("title")),
            description=read_str(raw.get("description")),
            due_tick=read_int(raw.get("due_tick")),
            state=coerce_milestone_state(raw.get("state")),
            completed_tick=(
                read_int(completed)
                if isinstance(completed, int) and not isinstance(completed, bool)
                else None
            ),
            owner=read_str(raw.get("owner")),
            tags=read_str_tuple(raw.get("tags")),
            reminder_ticks=read_int(raw.get("reminder_ticks"), 2),
        )


@dataclass(frozen=True, slots=True)
class FindingRef:
    """A reference to a finding recorded elsewhere in the notes app."""

    id: str
    title: str
    severity: Priority
    objective_id: str = ""
    tick: int = 0
    note: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", self.id.strip())
        object.__setattr__(self, "title", self.title.strip())
        object.__setattr__(self, "severity", Priority.coerce(self.severity))
        object.__setattr__(self, "objective_id", self.objective_id.strip())
        object.__setattr__(self, "tick", max(0, self.tick))
        object.__setattr__(self, "note", self.note.strip())

    @property
    def is_high_impact(self) -> bool:
        """Return whether this finding warrants immediate reporting."""
        return self.severity.is_urgent

    def to_dict(self) -> dict[str, object]:
        """Serialize this finding reference to a dictionary."""
        return {
            "id": self.id,
            "title": self.title,
            "severity": self.severity.value,
            "objective_id": self.objective_id,
            "tick": self.tick,
            "note": self.note,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> FindingRef:
        """Rebuild a finding reference from a decoded dictionary."""
        return cls(
            id=read_str(raw.get("id")),
            title=read_str(raw.get("title")),
            severity=coerce_priority(raw.get("severity")),
            objective_id=read_str(raw.get("objective_id")),
            tick=read_int(raw.get("tick")),
            note=read_str(raw.get("note")),
        )


@dataclass(frozen=True, slots=True)
class EvidenceRef:
    """A content-addressed artifact supporting one or more findings."""

    id: str
    kind: str
    path: str
    sha256: str = ""
    objective_id: str = ""
    tick: int = 0
    note: str = ""
    size_bytes: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", self.id.strip())
        object.__setattr__(self, "kind", normalize_token(self.kind))
        object.__setattr__(self, "path", self.path.strip())
        object.__setattr__(self, "sha256", self.sha256.strip().lower())
        object.__setattr__(self, "objective_id", self.objective_id.strip())
        object.__setattr__(self, "tick", max(0, self.tick))
        object.__setattr__(self, "note", self.note.strip())
        object.__setattr__(self, "size_bytes", max(0, self.size_bytes))

    @property
    def has_hash(self) -> bool:
        """Return whether a content checksum was recorded."""
        return len(self.sha256) == 64

    @property
    def display_name(self) -> str:
        """Return the final path component for compact displays."""
        return self.path.rsplit("/", 1)[-1] or self.path

    def to_dict(self) -> dict[str, object]:
        """Serialize this evidence reference to a dictionary."""
        return {
            "id": self.id,
            "kind": self.kind,
            "path": self.path,
            "sha256": self.sha256,
            "objective_id": self.objective_id,
            "tick": self.tick,
            "note": self.note,
            "size_bytes": self.size_bytes,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> EvidenceRef:
        """Rebuild an evidence reference from a decoded dictionary."""
        return cls(
            id=read_str(raw.get("id")),
            kind=read_str(raw.get("kind")),
            path=read_str(raw.get("path")),
            sha256=read_str(raw.get("sha256")),
            objective_id=read_str(raw.get("objective_id")),
            tick=read_int(raw.get("tick")),
            note=read_str(raw.get("note")),
            size_bytes=read_int(raw.get("size_bytes")),
        )


@dataclass(frozen=True, slots=True)
class ReportLink:
    """A link between the engagement and a report artifact."""

    id: str
    title: str
    path: str
    section: str = ""
    tick: int = 0
    status: str = "draft"

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", self.id.strip())
        object.__setattr__(self, "title", self.title.strip())
        object.__setattr__(self, "path", self.path.strip())
        object.__setattr__(self, "section", normalize_token(self.section))
        object.__setattr__(self, "tick", max(0, self.tick))
        object.__setattr__(self, "status", normalize_token(self.status) or "draft")

    @property
    def is_final(self) -> bool:
        """Return whether this report has been finalized."""
        return self.status in {"final", "accepted", "published"}

    def with_status(self, status: str) -> ReportLink:
        """Return a copy with a new publication status."""
        return ReportLink(self.id, self.title, self.path, self.section, self.tick, status)

    def to_dict(self) -> dict[str, object]:
        """Serialize this report link to a dictionary."""
        return {
            "id": self.id,
            "title": self.title,
            "path": self.path,
            "section": self.section,
            "tick": self.tick,
            "status": self.status,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ReportLink:
        """Rebuild a report link from a decoded dictionary."""
        return cls(
            id=read_str(raw.get("id")),
            title=read_str(raw.get("title")),
            path=read_str(raw.get("path")),
            section=read_str(raw.get("section")),
            tick=read_int(raw.get("tick")),
            status=read_str(raw.get("status"), "draft"),
        )


@dataclass(frozen=True, slots=True)
class ActivityEntry:
    """An append-only audit line describing one engagement change."""

    id: str
    tick: int
    actor: str
    action: str
    detail: str = ""
    request_id: str = ""
    metadata: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", self.id.strip())
        object.__setattr__(self, "tick", max(0, self.tick))
        object.__setattr__(self, "actor", self.actor.strip() or "system")
        object.__setattr__(self, "action", normalize_token(self.action))
        object.__setattr__(self, "detail", self.detail.strip())
        object.__setattr__(self, "request_id", self.request_id.strip())

    @property
    def label(self) -> str:
        """Compact one-line description of the activity."""
        return f"{format_tick(self.tick)} {self.action} by {self.actor}"

    def metadata_value(self, key: str) -> str:
        """Return a metadata value or an empty string."""
        for item_key, item_value in self.metadata:
            if item_key == key:
                return item_value
        return ""

    def with_metadata(self, key: str, value: str) -> ActivityEntry:
        """Return a copy with one metadata pair added or replaced."""
        pairs = [
            (item_key, item_value) for item_key, item_value in self.metadata if item_key != key
        ]
        pairs.append((key, value))
        return ActivityEntry(
            self.id, self.tick, self.actor, self.action, self.detail, self.request_id, tuple(pairs)
        )

    def to_dict(self) -> dict[str, object]:
        """Serialize this activity entry to a dictionary."""
        return {
            "id": self.id,
            "tick": self.tick,
            "actor": self.actor,
            "action": self.action,
            "detail": self.detail,
            "request_id": self.request_id,
            "metadata": [[key, value] for key, value in self.metadata],
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ActivityEntry:
        """Rebuild an activity entry from a decoded dictionary."""
        return cls(
            id=read_str(raw.get("id")),
            tick=read_int(raw.get("tick")),
            actor=read_str(raw.get("actor")),
            action=read_str(raw.get("action")),
            detail=read_str(raw.get("detail")),
            request_id=read_str(raw.get("request_id")),
            metadata=read_pairs(raw.get("metadata")),
        )


@dataclass(frozen=True, slots=True)
class StateTransition:
    """An auditable record of a change from one lifecycle state to another."""

    id: str
    engagement_id: str
    from_state: EngagementState
    to_state: EngagementState
    tick: int
    actor: str = "system"
    reason: str = ""
    forced: bool = False
    request_id: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", self.id.strip())
        object.__setattr__(self, "engagement_id", self.engagement_id.strip())
        object.__setattr__(self, "from_state", EngagementState.coerce(self.from_state))
        object.__setattr__(self, "to_state", EngagementState.coerce(self.to_state))
        object.__setattr__(self, "tick", max(0, self.tick))
        object.__setattr__(self, "actor", self.actor.strip() or "system")
        object.__setattr__(self, "reason", self.reason.strip())
        object.__setattr__(self, "request_id", self.request_id.strip())

    @property
    def label(self) -> str:
        """Compact transition description for audit tables."""
        arrow = "=>" if self.forced else "->"
        return f"{self.from_state.value} {arrow} {self.to_state.value}"

    @property
    def is_forced(self) -> bool:
        """Return whether this transition bypassed a guard."""
        return self.forced

    def to_dict(self) -> dict[str, object]:
        """Serialize this transition to a dictionary."""
        return {
            "id": self.id,
            "engagement_id": self.engagement_id,
            "from_state": self.from_state.value,
            "to_state": self.to_state.value,
            "tick": self.tick,
            "actor": self.actor,
            "reason": self.reason,
            "forced": self.forced,
            "request_id": self.request_id,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> StateTransition:
        """Rebuild a transition from a decoded dictionary."""
        return cls(
            id=read_str(raw.get("id")),
            engagement_id=read_str(raw.get("engagement_id")),
            from_state=coerce_state(raw.get("from_state")),
            to_state=coerce_state(raw.get("to_state")),
            tick=read_int(raw.get("tick")),
            actor=read_str(raw.get("actor")),
            reason=read_str(raw.get("reason")),
            forced=read_bool(raw.get("forced")),
            request_id=read_str(raw.get("request_id")),
        )


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    """A single problem found while validating an engagement value."""

    code: str
    path: str
    message: str
    severity: str = ISSUE_ERROR
    tick: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "code", normalize_token(self.code))
        object.__setattr__(self, "path", self.path.strip())
        object.__setattr__(self, "message", self.message.strip())
        severity = normalize_token(self.severity)
        object.__setattr__(
            self,
            "severity",
            severity if severity in {ISSUE_ERROR, ISSUE_WARNING, ISSUE_INFO} else ISSUE_ERROR,
        )
        object.__setattr__(self, "tick", max(0, self.tick))

    @property
    def is_error(self) -> bool:
        """Return whether this issue blocks the operation."""
        return self.severity == ISSUE_ERROR

    @property
    def is_warning(self) -> bool:
        """Return whether this issue is advisory only."""
        return self.severity == ISSUE_WARNING

    @property
    def label(self) -> str:
        """Compact one-line rendering of the issue."""
        return f"{self.severity}: {self.path} {self.code}"

    def to_dict(self) -> dict[str, object]:
        """Serialize this issue to a dictionary."""
        return {
            "code": self.code,
            "path": self.path,
            "message": self.message,
            "severity": self.severity,
            "tick": self.tick,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ValidationIssue:
        """Rebuild an issue from a decoded dictionary."""
        return cls(
            code=read_str(raw.get("code")),
            path=read_str(raw.get("path")),
            message=read_str(raw.get("message")),
            severity=read_str(raw.get("severity"), ISSUE_ERROR),
            tick=read_int(raw.get("tick")),
        )


@dataclass(frozen=True, slots=True)
class Engagement:
    """The complete, immutable record of one assessment."""

    id: str
    title: str
    kind: EngagementKind = EngagementKind.PENTEST
    state: EngagementState = EngagementState.DRAFT
    owner: str = ""
    description: str = ""
    tags: tuple[str, ...] = ()
    created_tick: int = 0
    updated_tick: int = 0
    revision: int = 1
    stakeholders: tuple[Stakeholder, ...] = ()
    scope: tuple[ScopeEntry, ...] = ()
    objectives: tuple[Objective, ...] = ()
    milestones: tuple[Milestone, ...] = ()
    findings: tuple[FindingRef, ...] = ()
    evidence: tuple[EvidenceRef, ...] = ()
    reports: tuple[ReportLink, ...] = ()
    activity: tuple[ActivityEntry, ...] = ()
    transitions: tuple[StateTransition, ...] = ()
    metadata: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", self.id.strip())
        object.__setattr__(self, "title", self.title.strip())
        object.__setattr__(self, "kind", EngagementKind.coerce(self.kind))
        object.__setattr__(self, "state", EngagementState.coerce(self.state))
        object.__setattr__(self, "owner", self.owner.strip().lower())
        object.__setattr__(self, "description", self.description.strip())
        object.__setattr__(self, "tags", normalize_tags(self.tags))
        object.__setattr__(self, "created_tick", max(0, self.created_tick))
        object.__setattr__(self, "updated_tick", max(self.created_tick, self.updated_tick))
        object.__setattr__(self, "revision", max(1, self.revision))
        object.__setattr__(self, "metadata", dict(self.metadata))

    @property
    def display_name(self) -> str:
        """Return a compact label for tables and CLI output."""
        return f"{self.id}: {self.title}"

    @property
    def scope_count(self) -> int:
        """Return the number of authorized scope entries."""
        return len(self.scope)

    @property
    def objective_count(self) -> int:
        """Return the total number of objectives."""
        return len(self.objectives)

    @property
    def done_objectives(self) -> tuple[Objective, ...]:
        """Return all completed objectives."""
        return tuple(item for item in self.objectives if item.is_done)

    @property
    def open_objectives(self) -> tuple[Objective, ...]:
        """Return all objectives that still need work."""
        return tuple(item for item in self.objectives if item.needs_attention)

    @property
    def high_severity_findings(self) -> tuple[FindingRef, ...]:
        """Return high and critical findings."""
        return tuple(item for item in self.findings if item.is_high_impact)

    @property
    def latest_activity(self) -> ActivityEntry | None:
        """Return the most recent activity line, if any."""
        return self.activity[-1] if self.activity else None

    @property
    def age_ticks(self) -> int:
        """Return the number of ticks between creation and last update."""
        return self.updated_tick - self.created_tick

    @property
    def progress_ratio(self) -> float:
        """Return the fraction of objectives that are done."""
        if not self.objectives:
            return 0.0
        return len(self.done_objectives) / len(self.objectives)

    @property
    def risk_score(self) -> int:
        """Return a bounded score summarizing open high-impact work."""
        finding_weight = sum(item.severity.weight for item in self.findings)
        objective_weight = sum(item.priority.weight for item in self.open_objectives)
        return min(100, finding_weight * 2 + objective_weight)

    @property
    def is_archived(self) -> bool:
        """Return whether this engagement is in the archive."""
        return self.state == EngagementState.ARCHIVED

    def objective_by_id(self, objective_id: str) -> Objective | None:
        """Find an objective by its identifier."""
        for objective in self.objectives:
            if objective.id == objective_id:
                return objective
        return None

    def scope_by_id(self, scope_id: str) -> ScopeEntry | None:
        """Find a scope entry by its identifier."""
        for entry in self.scope:
            if entry.id == scope_id:
                return entry
        return None

    def milestone_by_id(self, milestone_id: str) -> Milestone | None:
        """Find a milestone by its identifier."""
        for milestone in self.milestones:
            if milestone.id == milestone_id:
                return milestone
        return None

    def finding_by_id(self, finding_id: str) -> FindingRef | None:
        """Find a finding reference by its identifier."""
        for finding in self.findings:
            if finding.id == finding_id:
                return finding
        return None

    def has_tag(self, tag: str) -> bool:
        """Return whether a normalized tag is attached."""
        return normalize_token(tag) in self.tags

    def metadata_value(self, key: str) -> str:
        """Return a metadata value or an empty string."""
        return self.metadata.get(key, "")

    def with_state(self, state: EngagementState) -> Engagement:
        """Return a copy with a different lifecycle state."""
        return Engagement(
            self.id,
            self.title,
            self.kind,
            EngagementState.coerce(state),
            self.owner,
            self.description,
            self.tags,
            self.created_tick,
            self.updated_tick,
            self.revision,
            self.stakeholders,
            self.scope,
            self.objectives,
            self.milestones,
            self.findings,
            self.evidence,
            self.reports,
            self.activity,
            self.transitions,
            self.metadata,
        )

    def with_fields(
        self,
        title: str | None = None,
        description: str | None = None,
        owner: str | None = None,
        kind: EngagementKind | None = None,
        tags: Sequence[str] | None = None,
    ) -> Engagement:
        """Return a copy with selected descriptive fields replaced."""
        return Engagement(
            self.id,
            self.title if title is None else title,
            self.kind if kind is None else kind,
            self.state,
            self.owner if owner is None else owner,
            self.description if description is None else description,
            self.tags if tags is None else normalize_tags(tags),
            self.created_tick,
            self.updated_tick,
            self.revision,
            self.stakeholders,
            self.scope,
            self.objectives,
            self.milestones,
            self.findings,
            self.evidence,
            self.reports,
            self.activity,
            self.transitions,
            self.metadata,
        )

    def with_committed(
        self,
        tick: int,
        activity_entry: ActivityEntry | None = None,
        transition: StateTransition | None = None,
        extra_activity: Sequence[ActivityEntry] = (),
    ) -> Engagement:
        """Return a copy with a bumped tick, revision, and audit records."""
        activity = self.activity if activity_entry is None else (*self.activity, activity_entry)
        activity = (*activity, *extra_activity)
        transitions = self.transitions if transition is None else (*self.transitions, transition)
        return Engagement(
            self.id,
            self.title,
            self.kind,
            self.state,
            self.owner,
            self.description,
            self.tags,
            self.created_tick,
            tick,
            self.revision + 1,
            self.stakeholders,
            self.scope,
            self.objectives,
            self.milestones,
            self.findings,
            self.evidence,
            self.reports,
            activity,
            transitions,
            self.metadata,
        )

    def with_collections(
        self,
        stakeholders: Sequence[Stakeholder] | None = None,
        scope: Sequence[ScopeEntry] | None = None,
        objectives: Sequence[Objective] | None = None,
        milestones: Sequence[Milestone] | None = None,
        findings: Sequence[FindingRef] | None = None,
        evidence: Sequence[EvidenceRef] | None = None,
        reports: Sequence[ReportLink] | None = None,
        activity: Sequence[ActivityEntry] | None = None,
        transitions: Sequence[StateTransition] | None = None,
        metadata: Mapping[str, str] | None = None,
    ) -> Engagement:
        """Return a copy with any of the child collections replaced."""
        return Engagement(
            self.id,
            self.title,
            self.kind,
            self.state,
            self.owner,
            self.description,
            self.tags,
            self.created_tick,
            self.updated_tick,
            self.revision,
            self.stakeholders if stakeholders is None else tuple(stakeholders),
            self.scope if scope is None else tuple(scope),
            self.objectives if objectives is None else tuple(objectives),
            self.milestones if milestones is None else tuple(milestones),
            self.findings if findings is None else tuple(findings),
            self.evidence if evidence is None else tuple(evidence),
            self.reports if reports is None else tuple(reports),
            self.activity if activity is None else tuple(activity),
            self.transitions if transitions is None else tuple(transitions),
            self.metadata if metadata is None else dict(metadata),
        )

    def to_dict(self) -> dict[str, object]:
        """Serialize the entire engagement to a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "title": self.title,
            "kind": self.kind.value,
            "state": self.state.value,
            "owner": self.owner,
            "description": self.description,
            "tags": list(self.tags),
            "created_tick": self.created_tick,
            "updated_tick": self.updated_tick,
            "revision": self.revision,
            "stakeholders": [item.to_dict() for item in self.stakeholders],
            "scope": [item.to_dict() for item in self.scope],
            "objectives": [item.to_dict() for item in self.objectives],
            "milestones": [item.to_dict() for item in self.milestones],
            "findings": [item.to_dict() for item in self.findings],
            "evidence": [item.to_dict() for item in self.evidence],
            "reports": [item.to_dict() for item in self.reports],
            "activity": [item.to_dict() for item in self.activity],
            "transitions": [item.to_dict() for item in self.transitions],
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> Engagement:
        """Rebuild an engagement from a decoded dictionary."""
        return cls(
            id=read_str(raw.get("id")),
            title=read_str(raw.get("title")),
            kind=coerce_kind(raw.get("kind")),
            state=coerce_state(raw.get("state")),
            owner=read_str(raw.get("owner")),
            description=read_str(raw.get("description")),
            tags=read_str_tuple(raw.get("tags")),
            created_tick=read_int(raw.get("created_tick")),
            updated_tick=read_int(raw.get("updated_tick")),
            revision=read_int(raw.get("revision"), 1),
            stakeholders=tuple(
                Stakeholder.from_dict(item) for item in read_records(raw.get("stakeholders"))
            ),
            scope=tuple(ScopeEntry.from_dict(item) for item in read_records(raw.get("scope"))),
            objectives=tuple(
                Objective.from_dict(item) for item in read_records(raw.get("objectives"))
            ),
            milestones=tuple(
                Milestone.from_dict(item) for item in read_records(raw.get("milestones"))
            ),
            findings=tuple(
                FindingRef.from_dict(item) for item in read_records(raw.get("findings"))
            ),
            evidence=tuple(
                EvidenceRef.from_dict(item) for item in read_records(raw.get("evidence"))
            ),
            reports=tuple(ReportLink.from_dict(item) for item in read_records(raw.get("reports"))),
            activity=tuple(
                ActivityEntry.from_dict(item) for item in read_records(raw.get("activity"))
            ),
            transitions=tuple(
                StateTransition.from_dict(item) for item in read_records(raw.get("transitions"))
            ),
            metadata=read_map(raw.get("metadata")),
        )


@dataclass(frozen=True, slots=True)
class EngagementDigest:
    """A compact, computed summary used by dashboards and API clients."""

    engagement_id: str
    state: EngagementState
    kind: EngagementKind
    scope_count: int = 0
    objective_count: int = 0
    objectives_done: int = 0
    objectives_blocked: int = 0
    milestone_count: int = 0
    milestones_complete: int = 0
    milestones_missed: int = 0
    findings_count: int = 0
    high_severity_count: int = 0
    evidence_count: int = 0
    reports_count: int = 0
    activity_count: int = 0
    transition_count: int = 0
    progress_percent: int = 0
    risk_score: int = 0
    last_tick: int = 0
    generated_tick: int = 0

    @property
    def state_label(self) -> str:
        """Return the display label of the recorded state."""
        return self.state.label

    @property
    def kind_label(self) -> str:
        """Return the display label of the recorded kind."""
        return self.kind.label

    @property
    def is_stale(self) -> bool:
        """Return whether the digest was generated before the last change."""
        return self.generated_tick < self.last_tick

    @property
    def has_blockers(self) -> bool:
        """Return whether any objective is currently blocked."""
        return self.objectives_blocked > 0

    @classmethod
    def from_engagement(
        cls, engagement: Engagement, generated_tick: int | None = None
    ) -> EngagementDigest:
        """Compute a digest from an engagement value."""
        done = len(engagement.done_objectives)
        total = engagement.objective_count
        percent = round(100 * done / total) if total else 0
        return cls(
            engagement_id=engagement.id,
            state=engagement.state,
            kind=engagement.kind,
            scope_count=engagement.scope_count,
            objective_count=total,
            objectives_done=done,
            objectives_blocked=sum(
                1 for item in engagement.objectives if item.status == ObjectiveStatus.BLOCKED
            ),
            milestone_count=len(engagement.milestones),
            milestones_complete=sum(
                1 for item in engagement.milestones if item.state == MilestoneState.COMPLETE
            ),
            milestones_missed=sum(
                1 for item in engagement.milestones if item.state == MilestoneState.MISSED
            ),
            findings_count=len(engagement.findings),
            high_severity_count=len(engagement.high_severity_findings),
            evidence_count=len(engagement.evidence),
            reports_count=len(engagement.reports),
            activity_count=len(engagement.activity),
            transition_count=len(engagement.transitions),
            progress_percent=percent,
            risk_score=engagement.risk_score,
            last_tick=engagement.updated_tick,
            generated_tick=engagement.updated_tick if generated_tick is None else generated_tick,
        )

    def to_dict(self) -> dict[str, object]:
        """Serialize this digest to a dictionary."""
        return {
            "engagement_id": self.engagement_id,
            "state": self.state.value,
            "kind": self.kind.value,
            "scope_count": self.scope_count,
            "objective_count": self.objective_count,
            "objectives_done": self.objectives_done,
            "objectives_blocked": self.objectives_blocked,
            "milestone_count": self.milestone_count,
            "milestones_complete": self.milestones_complete,
            "milestones_missed": self.milestones_missed,
            "findings_count": self.findings_count,
            "high_severity_count": self.high_severity_count,
            "evidence_count": self.evidence_count,
            "reports_count": self.reports_count,
            "activity_count": self.activity_count,
            "transition_count": self.transition_count,
            "progress_percent": self.progress_percent,
            "risk_score": self.risk_score,
            "last_tick": self.last_tick,
            "generated_tick": self.generated_tick,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> EngagementDigest:
        """Rebuild a digest from a decoded dictionary."""
        return cls(
            engagement_id=read_str(raw.get("engagement_id")),
            state=coerce_state(raw.get("state")),
            kind=coerce_kind(raw.get("kind")),
            scope_count=read_int(raw.get("scope_count")),
            objective_count=read_int(raw.get("objective_count")),
            objectives_done=read_int(raw.get("objectives_done")),
            objectives_blocked=read_int(raw.get("objectives_blocked")),
            milestone_count=read_int(raw.get("milestone_count")),
            milestones_complete=read_int(raw.get("milestones_complete")),
            milestones_missed=read_int(raw.get("milestones_missed")),
            findings_count=read_int(raw.get("findings_count")),
            high_severity_count=read_int(raw.get("high_severity_count")),
            evidence_count=read_int(raw.get("evidence_count")),
            reports_count=read_int(raw.get("reports_count")),
            activity_count=read_int(raw.get("activity_count")),
            transition_count=read_int(raw.get("transition_count")),
            progress_percent=read_int(raw.get("progress_percent")),
            risk_score=read_int(raw.get("risk_score")),
            last_tick=read_int(raw.get("last_tick")),
            generated_tick=read_int(raw.get("generated_tick")),
        )


@dataclass(frozen=True, slots=True)
class EngagementQuery:
    """A value object describing how engagement lists are filtered and paged."""

    states: tuple[EngagementState, ...] = ()
    kinds: tuple[EngagementKind, ...] = ()
    tags: tuple[str, ...] = ()
    owners: tuple[str, ...] = ()
    min_tick: int | None = None
    max_tick: int | None = None
    search: str = ""
    sort_by: str = "updated_tick"
    descending: bool = True
    limit: int = DEFAULT_PER_PAGE
    offset: int = 0
    include_archived: bool = True
    require_all_tags: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "states", tuple(dict.fromkeys(self.states)))
        object.__setattr__(self, "kinds", tuple(dict.fromkeys(self.kinds)))
        object.__setattr__(self, "tags", normalize_tags(self.tags))
        object.__setattr__(
            self, "owners", tuple(dict.fromkeys(item.lower() for item in self.owners))
        )
        object.__setattr__(self, "search", normalize_token(self.search) or "")
        object.__setattr__(self, "sort_by", normalize_token(self.sort_by) or "updated_tick")
        object.__setattr__(self, "limit", min(MAX_PER_PAGE, max(1, self.limit)))
        object.__setattr__(self, "offset", max(0, self.offset))

    @property
    def page(self) -> int:
        """Return the zero-based page implied by offset and limit."""
        return self.offset // self.limit

    @property
    def has_filters(self) -> bool:
        """Return whether any selective filter is active."""
        return bool(
            self.states
            or self.kinds
            or self.tags
            or self.owners
            or self.search
            or self.min_tick is not None
            or self.max_tick is not None
            or not self.include_archived
        )

    def with_page(self, page: int, per_page: int | None = None) -> EngagementQuery:
        """Return a query positioned at a one-based page number."""
        size = self.limit if per_page is None else per_page
        return EngagementQuery(
            self.states,
            self.kinds,
            self.tags,
            self.owners,
            self.min_tick,
            self.max_tick,
            self.search,
            self.sort_by,
            self.descending,
            size,
            max(0, page - 1) * size,
            self.include_archived,
            self.require_all_tags,
        )

    def with_sort(self, field_name: str, descending: bool | None = None) -> EngagementQuery:
        """Return a query with a different sort field."""
        return EngagementQuery(
            self.states,
            self.kinds,
            self.tags,
            self.owners,
            self.min_tick,
            self.max_tick,
            self.search,
            field_name,
            self.descending if descending is None else descending,
            self.limit,
            self.offset,
            self.include_archived,
            self.require_all_tags,
        )

    def matches(self, engagement: Engagement) -> bool:
        """Return whether an engagement satisfies this query."""
        if not self.include_archived and engagement.is_archived:
            return False
        if self.states and engagement.state not in self.states:
            return False
        if self.kinds and engagement.kind not in self.kinds:
            return False
        if self.owners and engagement.owner not in self.owners:
            return False
        if self.tags:
            attached = set(engagement.tags)
            expected = set(self.tags)
            if self.require_all_tags:
                if not expected.issubset(attached):
                    return False
            elif not expected.intersection(attached):
                return False
        if self.min_tick is not None and engagement.updated_tick < self.min_tick:
            return False
        if self.max_tick is not None and engagement.updated_tick > self.max_tick:
            return False
        if self.search:
            haystack = normalize_token(
                " ".join(
                    (engagement.title, engagement.description, engagement.owner, *engagement.tags)
                )
            )
            if self.search not in haystack:
                return False
        return True

    def to_dict(self) -> dict[str, object]:
        """Serialize this query to a dictionary."""
        return {
            "states": [item.value for item in self.states],
            "kinds": [item.value for item in self.kinds],
            "tags": list(self.tags),
            "owners": list(self.owners),
            "min_tick": self.min_tick,
            "max_tick": self.max_tick,
            "search": self.search,
            "sort_by": self.sort_by,
            "descending": self.descending,
            "limit": self.limit,
            "offset": self.offset,
            "include_archived": self.include_archived,
            "require_all_tags": self.require_all_tags,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> EngagementQuery:
        """Rebuild a query from a decoded dictionary."""
        min_tick = raw.get("min_tick")
        max_tick = raw.get("max_tick")
        return cls(
            states=tuple(coerce_state(item) for item in read_str_tuple(raw.get("states"))),
            kinds=tuple(coerce_kind(item) for item in read_str_tuple(raw.get("kinds"))),
            tags=read_str_tuple(raw.get("tags")),
            owners=read_str_tuple(raw.get("owners")),
            min_tick=(
                read_int(min_tick)
                if isinstance(min_tick, int) and not isinstance(min_tick, bool)
                else None
            ),
            max_tick=(
                read_int(max_tick)
                if isinstance(max_tick, int) and not isinstance(max_tick, bool)
                else None
            ),
            search=read_str(raw.get("search")),
            sort_by=read_str(raw.get("sort_by"), "updated_tick"),
            descending=read_bool(raw.get("descending"), True),
            limit=read_int(raw.get("limit"), DEFAULT_PER_PAGE),
            offset=read_int(raw.get("offset")),
            include_archived=read_bool(raw.get("include_archived"), True),
            require_all_tags=read_bool(raw.get("require_all_tags")),
        )


def default_query() -> EngagementQuery:
    """Return the canonical unfiltered query."""
    return EngagementQuery()


@dataclass(frozen=True, slots=True)
class EngagementSnapshot:
    """A checksummed point-in-time export of an engagement and its digest."""

    engagement: Engagement
    digest: EngagementDigest
    tick: int
    request_id: str = ""
    metrics: Mapping[str, str] = field(default_factory=dict)
    checksum: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "tick", max(0, self.tick))
        object.__setattr__(self, "request_id", self.request_id.strip())
        object.__setattr__(self, "metrics", dict(self.metrics))
        if not self.checksum:
            object.__setattr__(self, "checksum", self.compute_checksum())

    @property
    def engagement_id(self) -> str:
        """Return the identifier of the snapshotted engagement."""
        return self.engagement.id

    def compute_checksum(self) -> str:
        """Compute the canonical checksum of the snapshotted engagement."""
        return checksum_of(self.engagement.to_dict())

    def verify(self) -> bool:
        """Return whether the stored checksum still matches the engagement."""
        return self.checksum == self.compute_checksum()

    def metrics_value(self, key: str) -> str:
        """Return a metric value or an empty string."""
        return self.metrics.get(key, "")

    def with_metric(self, key: str, value: str) -> EngagementSnapshot:
        """Return a copy with one metric added."""
        metrics = dict(self.metrics)
        metrics[key] = value
        return EngagementSnapshot(
            self.engagement, self.digest, self.tick, self.request_id, metrics, self.checksum
        )

    def to_dict(self) -> dict[str, object]:
        """Serialize this snapshot to a dictionary."""
        return {
            "engagement": self.engagement.to_dict(),
            "digest": self.digest.to_dict(),
            "tick": self.tick,
            "request_id": self.request_id,
            "metrics": dict(self.metrics),
            "checksum": self.checksum,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> EngagementSnapshot:
        """Rebuild a snapshot from a decoded dictionary."""
        engagement = Engagement.from_dict(read_object_map(raw.get("engagement")))
        digest = EngagementDigest.from_dict(read_object_map(raw.get("digest")))
        return cls(
            engagement=engagement,
            digest=digest,
            tick=read_int(raw.get("tick")),
            request_id=read_str(raw.get("request_id")),
            metrics=read_map(raw.get("metrics")),
            checksum=read_str(raw.get("checksum")),
        )
