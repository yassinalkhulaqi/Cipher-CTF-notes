"""Core typed models for findings.

These dataclasses are intentionally explicit and serializable so they can be
used by storage, API, CLI, and reporting layers without extra adapters.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, replace
from enum import Enum
from typing import Any

JsonScalar = str | int | float | bool | None
JsonValue = JsonScalar | list["JsonValue"] | dict[str, "JsonValue"]


class FindingState(str, Enum):
    """Lifecycle state for a finding."""

    DRAFT = "draft"
    OPEN = "open"
    IN_REVIEW = "in_review"
    REMEDIATION = "remediation"
    RETEST = "retest"
    CLOSED = "closed"
    ACCEPTED = "accepted"

    @property
    def is_terminal(self) -> bool:
        return self in {FindingState.CLOSED, FindingState.ACCEPTED}

    @property
    def is_actionable(self) -> bool:
        return self in {
            FindingState.OPEN,
            FindingState.IN_REVIEW,
            FindingState.REMEDIATION,
            FindingState.RETEST,
        }

    @property
    def label(self) -> str:
        return STATE_LABELS[self]


STATE_LABELS: dict[FindingState, str] = {
    FindingState.DRAFT: "Draft",
    FindingState.OPEN: "Open",
    FindingState.IN_REVIEW: "In review",
    FindingState.REMEDIATION: "Remediation",
    FindingState.RETEST: "Retest",
    FindingState.CLOSED: "Closed",
    FindingState.ACCEPTED: "Accepted risk",
}


class Severity(str, Enum):
    """Normalized severity labels."""

    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

    @property
    def rank(self) -> int:
        return SEVERITY_RANK[self]

    @property
    def label(self) -> str:
        return self.value.upper() if self is not Severity.INFO else "Info"

    @property
    def color_token(self) -> str:
        return SEVERITY_COLORS[self]


SEVERITY_RANK: dict[Severity, int] = {
    Severity.INFO: 0,
    Severity.LOW: 1,
    Severity.MEDIUM: 2,
    Severity.HIGH: 3,
    Severity.CRITICAL: 4,
}

SEVERITY_COLORS: dict[Severity, str] = {
    Severity.INFO: "slate",
    Severity.LOW: "blue",
    Severity.MEDIUM: "yellow",
    Severity.HIGH: "orange",
    Severity.CRITICAL: "red",
}


class Confidence(str, Enum):
    """How confident the finding is."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CONFIRMED = "confirmed"

    @property
    def rank(self) -> int:
        return CONFIDENCE_RANK[self]


CONFIDENCE_RANK: dict[Confidence, int] = {
    Confidence.LOW: 0,
    Confidence.MEDIUM: 1,
    Confidence.HIGH: 2,
    Confidence.CONFIRMED: 3,
}


class RemediationState(str, Enum):
    """Remediation progress state."""

    PLANNED = "planned"
    IN_PROGRESS = "in_progress"
    BLOCKED = "blocked"
    READY = "ready"
    VERIFIED = "verified"

    @property
    def is_done(self) -> bool:
        return self is RemediationState.VERIFIED

    @property
    def is_active(self) -> bool:
        return self in {
            RemediationState.PLANNED,
            RemediationState.IN_PROGRESS,
            RemediationState.READY,
        }


def _clean_text(value: object, *, field_name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string")
    return value.strip()


def _clean_optional_text(value: object, *, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string or None")
    cleaned = value.strip()
    return cleaned or None


def _clean_str_tuple(value: object, *, field_name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)):
        raise TypeError(f"{field_name} must be a list/tuple of strings")
    items: list[str] = []
    for index, item in enumerate(value):
        if not isinstance(item, str):
            raise TypeError(f"{field_name}[{index}] must be a string")
        cleaned = item.strip()
        if cleaned:
            items.append(cleaned)
    return tuple(items)


def _enum_from_value(enum_type: type[Enum], value: object, *, field_name: str) -> Enum:
    if isinstance(value, enum_type):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        for member in enum_type:
            if member.value == normalized or member.name.lower() == normalized:
                return member
    raise ValueError(f"{field_name} must be one of {[m.value for m in enum_type]}")


def _score_number(value: object, *, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{field_name} must be a number")
    score = float(value)
    if score < 0.0 or score > 10.0:
        raise ValueError(f"{field_name} must be between 0.0 and 10.0")
    return round(score, 1)


def _non_negative_int(value: object, *, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field_name} must be an integer")
    if value < 0:
        raise ValueError(f"{field_name} must be non-negative")
    return value


def _coerce_int(value: object, *, field_name: str) -> int:
    if isinstance(value, bool):
        raise TypeError(f"{field_name} must be an integer")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError as exc:
            raise TypeError(f"{field_name} must be an integer") from exc
    raise TypeError(f"{field_name} must be an integer")


def _as_json_value(value: object) -> JsonValue:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (list, tuple)):
        return [_as_json_value(item) for item in value]
    if isinstance(value, Mapping):
        return {str(key): _as_json_value(item) for key, item in value.items()}
    return str(value)


def _json_mapping(value: object) -> dict[str, JsonValue]:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): _as_json_value(item) for key, item in value.items()}


def _coerce_float(value: object, *, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise TypeError(f"{field_name} must be a number")
    try:
        return float(value)
    except ValueError as exc:
        raise TypeError(f"{field_name} must be a number") from exc


def parse_severity(value: object) -> Severity:
    """Parse a severity enum/string value."""
    return _enum_from_value(Severity, value, field_name="severity")  # type: ignore[return-value]


def parse_confidence(value: object) -> Confidence:
    """Parse a confidence enum/string value."""
    return _enum_from_value(Confidence, value, field_name="confidence")  # type: ignore[return-value]


def parse_state(value: object) -> FindingState:
    """Parse a finding state enum/string value."""
    return _enum_from_value(FindingState, value, field_name="state")  # type: ignore[return-value]


def parse_remediation_state(value: object) -> RemediationState:
    """Parse a remediation state enum/string value."""
    return _enum_from_value(RemediationState, value, field_name="remediation_state")  # type: ignore[return-value]


def severity_from_score(score: float) -> Severity:
    """Map a 0.0-10.0 score to a severity label.

    Mapping follows common CVSS boundaries:
    0.0 -> INFO, 0.1-3.9 -> LOW, 4.0-6.9 -> MEDIUM, 7.0-8.9 -> HIGH, 9.0-10.0 -> CRITICAL.
    """
    score = _score_number(score, field_name="score")
    if score == 0.0:
        return Severity.INFO
    if score < 4.0:
        return Severity.LOW
    if score < 7.0:
        return Severity.MEDIUM
    if score < 9.0:
        return Severity.HIGH
    return Severity.CRITICAL


def _normalize_tags(tags: tuple[str, ...]) -> tuple[str, ...]:
    seen: set[str] = set()
    normalized: list[str] = []
    for tag in tags:
        cleaned = tag.strip().lower()
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        normalized.append(cleaned)
    return tuple(normalized)


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    """A machine-readable validation issue."""

    path: str
    message: str
    code: str = "invalid"
    severity: str = "error"

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", _clean_text(self.path, field_name="path") or "$")
        object.__setattr__(self, "message", _clean_text(self.message, field_name="message"))
        object.__setattr__(self, "code", _clean_text(self.code, field_name="code") or "invalid")
        sev = _clean_text(self.severity, field_name="severity").lower() or "error"
        if sev not in {"error", "warning"}:
            raise ValueError("severity must be 'error' or 'warning'")
        object.__setattr__(self, "severity", sev)

    @property
    def is_error(self) -> bool:
        return self.severity == "error"

    def as_dict(self) -> dict[str, JsonValue]:
        return {
            "path": self.path,
            "message": self.message,
            "code": self.code,
            "severity": self.severity,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> ValidationIssue:
        return cls(
            path=str(data.get("path", "$")),
            message=str(data.get("message", "")),
            code=str(data.get("code", "invalid")),
            severity=str(data.get("severity", "error")),
        )


@dataclass(frozen=True, slots=True)
class CvssScore:
    """A computed CVSS score with vector and explanation."""

    score: float
    severity: Severity
    vector: str
    version: str = "4.0"
    base_score: float | None = None
    temporal_score: float | None = None
    exploitability: float | None = None
    impact: float | None = None
    notes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "score", _score_number(self.score, field_name="score"))
        object.__setattr__(self, "severity", parse_severity(self.severity))
        object.__setattr__(self, "vector", _clean_text(self.vector, field_name="vector"))
        object.__setattr__(
            self, "version", _clean_text(self.version, field_name="version") or "4.0"
        )
        for name in ("base_score", "temporal_score", "exploitability", "impact"):
            value = getattr(self, name)
            if value is None:
                continue
            object.__setattr__(self, name, _score_number(value, field_name=name))
        object.__setattr__(self, "notes", _clean_str_tuple(self.notes, field_name="notes"))
        expected = severity_from_score(self.score)
        if self.severity != expected:
            # normalize to deterministic mapping
            object.__setattr__(self, "severity", expected)

    def as_dict(self) -> dict[str, JsonValue]:
        return {
            "score": self.score,
            "severity": self.severity.value,
            "vector": self.vector,
            "version": self.version,
            "base_score": self.base_score,
            "temporal_score": self.temporal_score,
            "exploitability": self.exploitability,
            "impact": self.impact,
            "notes": list(self.notes),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> CvssScore:
        notes_raw = data.get("notes", ())
        notes = notes_raw if isinstance(notes_raw, (list, tuple)) else ()
        return cls(
            score=_coerce_float(data.get("score", 0.0), field_name="score"),
            severity=parse_severity(data.get("severity", "info")),
            vector=str(data.get("vector", "")),
            version=str(data.get("version", "4.0")),
            base_score=_optional_float(data.get("base_score")),
            temporal_score=_optional_float(data.get("temporal_score")),
            exploitability=_optional_float(data.get("exploitability")),
            impact=_optional_float(data.get("impact")),
            notes=tuple(str(n) for n in notes),
        )


def _optional_float(value: object) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError("optional score field must be a number or None")
    return float(value)


@dataclass(frozen=True, slots=True)
class EvidenceLink:
    """Reference to evidence backing a finding."""

    id: str
    kind: str
    uri: str
    title: str = ""
    description: str = ""
    hash_sha256: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", _clean_text(self.id, field_name="id"))
        object.__setattr__(self, "kind", _clean_text(self.kind, field_name="kind").lower())
        object.__setattr__(self, "uri", _clean_text(self.uri, field_name="uri"))
        object.__setattr__(self, "title", _clean_text(self.title, field_name="title"))
        object.__setattr__(
            self, "description", _clean_text(self.description, field_name="description")
        )
        object.__setattr__(
            self, "hash_sha256", _clean_optional_text(self.hash_sha256, field_name="hash_sha256")
        )
        if not self.id:
            raise ValueError("id must not be empty")
        if not self.kind:
            raise ValueError("kind must not be empty")
        if not self.uri:
            raise ValueError("uri must not be empty")

    def as_dict(self) -> dict[str, JsonValue]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> EvidenceLink:
        return cls(
            id=str(data.get("id", "")),
            kind=str(data.get("kind", "")),
            uri=str(data.get("uri", "")),
            title=str(data.get("title", "")),
            description=str(data.get("description", "")),
            hash_sha256=_opt_str(data.get("hash_sha256")),
        )


def _opt_str(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError("expected string or None")
    return value


@dataclass(frozen=True, slots=True)
class ReproductionStep:
    """One reproducible step."""

    order: int
    instruction: str
    expected: str = ""
    command: str = ""
    evidence_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "order", _non_negative_int(self.order, field_name="order"))
        object.__setattr__(
            self, "instruction", _clean_text(self.instruction, field_name="instruction")
        )
        object.__setattr__(self, "expected", _clean_text(self.expected, field_name="expected"))
        object.__setattr__(self, "command", _clean_text(self.command, field_name="command"))
        object.__setattr__(
            self, "evidence_ids", _clean_str_tuple(self.evidence_ids, field_name="evidence_ids")
        )
        if self.order <= 0:
            raise ValueError("order must be positive")
        if not self.instruction:
            raise ValueError("instruction must not be empty")

    def as_dict(self) -> dict[str, JsonValue]:
        return {
            "order": self.order,
            "instruction": self.instruction,
            "expected": self.expected,
            "command": self.command,
            "evidence_ids": list(self.evidence_ids),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> ReproductionStep:
        raw = data.get("evidence_ids", ())
        evidence_ids = raw if isinstance(raw, (list, tuple)) else ()
        return cls(
            order=_coerce_int(data.get("order", 0), field_name="order"),
            instruction=str(data.get("instruction", "")),
            expected=str(data.get("expected", "")),
            command=str(data.get("command", "")),
            evidence_ids=tuple(str(x) for x in evidence_ids),
        )


@dataclass(frozen=True, slots=True)
class RemediationStep:
    """One remediation action item."""

    id: str
    description: str
    state: RemediationState = RemediationState.PLANNED
    owner: str = ""
    due_date: str | None = None
    notes: str = ""
    blocked_reason: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", _clean_text(self.id, field_name="id"))
        object.__setattr__(
            self, "description", _clean_text(self.description, field_name="description")
        )
        object.__setattr__(self, "state", parse_remediation_state(self.state))
        object.__setattr__(self, "owner", _clean_text(self.owner, field_name="owner"))
        object.__setattr__(
            self, "due_date", _clean_optional_text(self.due_date, field_name="due_date")
        )
        object.__setattr__(self, "notes", _clean_text(self.notes, field_name="notes"))
        object.__setattr__(
            self, "blocked_reason", _clean_text(self.blocked_reason, field_name="blocked_reason")
        )
        if not self.id:
            raise ValueError("id must not be empty")
        if not self.description:
            raise ValueError("description must not be empty")
        if self.state is RemediationState.BLOCKED and not self.blocked_reason:
            raise ValueError("blocked_reason is required when state is blocked")

    @property
    def is_done(self) -> bool:
        return self.state.is_done

    @property
    def is_blocked(self) -> bool:
        return self.state is RemediationState.BLOCKED

    def mark(
        self, state: RemediationState, *, notes: str = "", blocked_reason: str = ""
    ) -> RemediationStep:
        return replace(
            self,
            state=state,
            notes=notes if notes else self.notes,
            blocked_reason=blocked_reason
            if blocked_reason
            else ("" if state is not RemediationState.BLOCKED else self.blocked_reason),
        )

    def as_dict(self) -> dict[str, JsonValue]:
        return {
            "id": self.id,
            "description": self.description,
            "state": self.state.value,
            "owner": self.owner,
            "due_date": self.due_date,
            "notes": self.notes,
            "blocked_reason": self.blocked_reason,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> RemediationStep:
        return cls(
            id=str(data.get("id", "")),
            description=str(data.get("description", "")),
            state=parse_remediation_state(data.get("state", "planned")),
            owner=str(data.get("owner", "")),
            due_date=_opt_str(data.get("due_date")),
            notes=str(data.get("notes", "")),
            blocked_reason=str(data.get("blocked_reason", "")),
        )


@dataclass(frozen=True, slots=True)
class FindingRevision:
    """Audit revision for a finding."""

    revision_id: str
    finding_id: str
    revision: int
    state: FindingState
    actor: str
    summary: str
    timestamp: str
    changes: dict[str, JsonValue] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "revision_id", _clean_text(self.revision_id, field_name="revision_id")
        )
        object.__setattr__(
            self, "finding_id", _clean_text(self.finding_id, field_name="finding_id")
        )
        object.__setattr__(
            self, "revision", _non_negative_int(self.revision, field_name="revision")
        )
        object.__setattr__(self, "state", parse_state(self.state))
        object.__setattr__(self, "actor", _clean_text(self.actor, field_name="actor") or "system")
        object.__setattr__(self, "summary", _clean_text(self.summary, field_name="summary"))
        object.__setattr__(self, "timestamp", _clean_text(self.timestamp, field_name="timestamp"))
        if not isinstance(self.changes, dict):
            raise TypeError("changes must be a dict")
        if self.revision <= 0:
            raise ValueError("revision must be positive")
        if not self.revision_id:
            raise ValueError("revision_id must not be empty")
        if not self.finding_id:
            raise ValueError("finding_id must not be empty")
        if not self.timestamp:
            raise ValueError("timestamp must not be empty")

    def as_dict(self) -> dict[str, JsonValue]:
        return {
            "revision_id": self.revision_id,
            "finding_id": self.finding_id,
            "revision": self.revision,
            "state": self.state.value,
            "actor": self.actor,
            "summary": self.summary,
            "timestamp": self.timestamp,
            "changes": dict(self.changes),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> FindingRevision:
        changes = data.get("changes", {})
        if not isinstance(changes, dict):
            changes = {}
        return cls(
            revision_id=str(data.get("revision_id", "")),
            finding_id=str(data.get("finding_id", "")),
            revision=_coerce_int(data.get("revision", 0), field_name="revision"),
            state=parse_state(data.get("state", "draft")),
            actor=str(data.get("actor", "system")),
            summary=str(data.get("summary", "")),
            timestamp=str(data.get("timestamp", "")),
            changes=_json_mapping(changes),
        )


@dataclass(frozen=True, slots=True)
class Finding:
    """Primary finding model."""

    id: str
    title: str
    summary: str
    state: FindingState = FindingState.DRAFT
    severity: Severity = Severity.INFO
    confidence: Confidence = Confidence.MEDIUM
    owner: str = ""
    asset: str = ""
    category: str = ""
    cvss: CvssScore | None = None
    evidence: tuple[EvidenceLink, ...] = ()
    reproduction_steps: tuple[ReproductionStep, ...] = ()
    remediation_steps: tuple[RemediationStep, ...] = ()
    tags: tuple[str, ...] = ()
    affected_assets: tuple[str, ...] = ()
    references: tuple[str, ...] = ()
    related_finding_ids: tuple[str, ...] = ()
    duplicate_of: str | None = None
    created_at: str = ""
    updated_at: str = ""
    reported_at: str | None = None
    closed_at: str | None = None
    risk_accepted: bool = False
    template_id: str | None = None
    source: str = "manual"
    external_id: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", _clean_text(self.id, field_name="id"))
        object.__setattr__(self, "title", _clean_text(self.title, field_name="title"))
        object.__setattr__(self, "summary", _clean_text(self.summary, field_name="summary"))
        object.__setattr__(self, "state", parse_state(self.state))
        object.__setattr__(self, "severity", parse_severity(self.severity))
        object.__setattr__(self, "confidence", parse_confidence(self.confidence))
        object.__setattr__(self, "owner", _clean_text(self.owner, field_name="owner"))
        object.__setattr__(self, "asset", _clean_text(self.asset, field_name="asset"))
        object.__setattr__(self, "category", _clean_text(self.category, field_name="category"))
        if self.cvss is not None and not isinstance(self.cvss, CvssScore):
            raise TypeError("cvss must be a CvssScore or None")
        object.__setattr__(self, "evidence", _coerce_tuple(self.evidence, EvidenceLink, "evidence"))
        object.__setattr__(
            self,
            "reproduction_steps",
            _coerce_tuple(self.reproduction_steps, ReproductionStep, "reproduction_steps"),
        )
        object.__setattr__(
            self,
            "remediation_steps",
            _coerce_tuple(self.remediation_steps, RemediationStep, "remediation_steps"),
        )
        object.__setattr__(
            self, "tags", _normalize_tags(_clean_str_tuple(self.tags, field_name="tags"))
        )
        object.__setattr__(
            self,
            "affected_assets",
            _clean_str_tuple(self.affected_assets, field_name="affected_assets"),
        )
        object.__setattr__(
            self, "references", _clean_str_tuple(self.references, field_name="references")
        )
        object.__setattr__(
            self,
            "related_finding_ids",
            _clean_str_tuple(self.related_finding_ids, field_name="related_finding_ids"),
        )
        object.__setattr__(
            self, "duplicate_of", _clean_optional_text(self.duplicate_of, field_name="duplicate_of")
        )
        object.__setattr__(
            self, "created_at", _clean_text(self.created_at, field_name="created_at")
        )
        object.__setattr__(
            self, "updated_at", _clean_text(self.updated_at, field_name="updated_at")
        )
        object.__setattr__(
            self, "reported_at", _clean_optional_text(self.reported_at, field_name="reported_at")
        )
        object.__setattr__(
            self, "closed_at", _clean_optional_text(self.closed_at, field_name="closed_at")
        )
        if not isinstance(self.risk_accepted, bool):
            raise TypeError("risk_accepted must be a bool")
        object.__setattr__(
            self, "template_id", _clean_optional_text(self.template_id, field_name="template_id")
        )
        object.__setattr__(
            self, "source", _clean_text(self.source, field_name="source") or "manual"
        )
        object.__setattr__(
            self, "external_id", _clean_optional_text(self.external_id, field_name="external_id")
        )
        if not self.id:
            raise ValueError("id must not be empty")
        if not self.title:
            raise ValueError("title must not be empty")
        if not self.summary:
            raise ValueError("summary must not be empty")
        if self.state is FindingState.ACCEPTED and not self.risk_accepted:
            object.__setattr__(self, "risk_accepted", True)
        if self.cvss is not None and self.severity != self.cvss.severity:
            # keep severity consistent with computed score when present
            object.__setattr__(self, "severity", self.cvss.severity)

    @property
    def severity_rank(self) -> int:
        return self.severity.rank

    @property
    def is_open(self) -> bool:
        return self.state.is_actionable

    @property
    def is_terminal(self) -> bool:
        return self.state.is_terminal

    @property
    def has_evidence(self) -> bool:
        return bool(self.evidence)

    @property
    def has_reproduction(self) -> bool:
        return bool(self.reproduction_steps)

    @property
    def score(self) -> float:
        return self.cvss.score if self.cvss else 0.0

    @property
    def identity_key(self) -> str:
        base = self.asset or "unscoped"
        return f"{base.lower()}::{self.category.lower()}::{self.title.lower()}"

    def with_state(self, state: FindingState, *, updated_at: str) -> Finding:
        closed_at = self.closed_at
        if state in {FindingState.CLOSED, FindingState.ACCEPTED}:
            closed_at = updated_at
        elif state not in {FindingState.CLOSED, FindingState.ACCEPTED}:
            closed_at = None
        return replace(
            self,
            state=state,
            updated_at=updated_at,
            closed_at=closed_at,
            risk_accepted=state is FindingState.ACCEPTED,
        )

    def touch(self, *, updated_at: str) -> Finding:
        return replace(self, updated_at=updated_at)

    def to_digest(self) -> FindingDigest:
        return FindingDigest(
            id=self.id,
            title=self.title,
            state=self.state,
            severity=self.severity,
            score=self.score,
            owner=self.owner,
            asset=self.asset,
            category=self.category,
            duplicate_of=self.duplicate_of,
            updated_at=self.updated_at,
            tags=self.tags,
        )

    def as_dict(self) -> dict[str, JsonValue]:
        return {
            "id": self.id,
            "title": self.title,
            "summary": self.summary,
            "state": self.state.value,
            "severity": self.severity.value,
            "confidence": self.confidence.value,
            "owner": self.owner,
            "asset": self.asset,
            "category": self.category,
            "cvss": self.cvss.as_dict() if self.cvss else None,
            "evidence": [item.as_dict() for item in self.evidence],
            "reproduction_steps": [step.as_dict() for step in self.reproduction_steps],
            "remediation_steps": [step.as_dict() for step in self.remediation_steps],
            "tags": list(self.tags),
            "affected_assets": list(self.affected_assets),
            "references": list(self.references),
            "related_finding_ids": list(self.related_finding_ids),
            "duplicate_of": self.duplicate_of,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "reported_at": self.reported_at,
            "closed_at": self.closed_at,
            "risk_accepted": self.risk_accepted,
            "template_id": self.template_id,
            "source": self.source,
            "external_id": self.external_id,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> Finding:
        cvss_data = data.get("cvss")
        cvss = CvssScore.from_dict(cvss_data) if isinstance(cvss_data, Mapping) else None
        return cls(
            id=str(data.get("id", "")),
            title=str(data.get("title", "")),
            summary=str(data.get("summary", "")),
            state=parse_state(data.get("state", "draft")),
            severity=parse_severity(data.get("severity", "info")),
            confidence=parse_confidence(data.get("confidence", "medium")),
            owner=str(data.get("owner", "")),
            asset=str(data.get("asset", "")),
            category=str(data.get("category", "")),
            cvss=cvss,
            evidence=_coerce_mapping_tuple(data.get("evidence", ()), EvidenceLink.from_dict),
            reproduction_steps=_coerce_mapping_tuple(
                data.get("reproduction_steps", ()), ReproductionStep.from_dict
            ),
            remediation_steps=_coerce_mapping_tuple(
                data.get("remediation_steps", ()), RemediationStep.from_dict
            ),
            tags=_tuple_of_strings(data.get("tags", ())),
            affected_assets=_tuple_of_strings(data.get("affected_assets", ())),
            references=_tuple_of_strings(data.get("references", ())),
            related_finding_ids=_tuple_of_strings(data.get("related_finding_ids", ())),
            duplicate_of=_opt_str(data.get("duplicate_of")),
            created_at=str(data.get("created_at", "")),
            updated_at=str(data.get("updated_at", "")),
            reported_at=_opt_str(data.get("reported_at")),
            closed_at=_opt_str(data.get("closed_at")),
            risk_accepted=bool(data.get("risk_accepted", False)),
            template_id=_opt_str(data.get("template_id")),
            source=str(data.get("source", "manual")),
            external_id=_opt_str(data.get("external_id")),
        )


def _coerce_tuple(value: object, item_type: type[Any], field_name: str) -> tuple[Any, ...]:
    if not isinstance(value, (list, tuple)):
        raise TypeError(f"{field_name} must be a list/tuple")
    items: list[Any] = []
    for index, item in enumerate(value):
        if not isinstance(item, item_type):
            raise TypeError(f"{field_name}[{index}] must be {item_type.__name__}")
        items.append(item)
    return tuple(items)


def _coerce_mapping_tuple(value: object, factory: Any) -> tuple[Any, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    result: list[Any] = []
    for item in value:
        if isinstance(item, Mapping):
            result.append(factory(item))
    return tuple(result)


def _tuple_of_strings(value: object) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(str(item) for item in value if isinstance(item, str))


@dataclass(frozen=True, slots=True)
class FindingDigest:
    """Compact finding representation for lists and indexes."""

    id: str
    title: str
    state: FindingState
    severity: Severity
    score: float
    owner: str = ""
    asset: str = ""
    category: str = ""
    duplicate_of: str | None = None
    updated_at: str = ""
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", _clean_text(self.id, field_name="id"))
        object.__setattr__(self, "title", _clean_text(self.title, field_name="title"))
        object.__setattr__(self, "state", parse_state(self.state))
        object.__setattr__(self, "severity", parse_severity(self.severity))
        object.__setattr__(self, "score", _score_number(self.score, field_name="score"))
        object.__setattr__(self, "owner", _clean_text(self.owner, field_name="owner"))
        object.__setattr__(self, "asset", _clean_text(self.asset, field_name="asset"))
        object.__setattr__(self, "category", _clean_text(self.category, field_name="category"))
        object.__setattr__(
            self, "duplicate_of", _clean_optional_text(self.duplicate_of, field_name="duplicate_of")
        )
        object.__setattr__(
            self, "updated_at", _clean_text(self.updated_at, field_name="updated_at")
        )
        object.__setattr__(
            self, "tags", _normalize_tags(_clean_str_tuple(self.tags, field_name="tags"))
        )

    def as_dict(self) -> dict[str, JsonValue]:
        return {
            "id": self.id,
            "title": self.title,
            "state": self.state.value,
            "severity": self.severity.value,
            "score": self.score,
            "owner": self.owner,
            "asset": self.asset,
            "category": self.category,
            "duplicate_of": self.duplicate_of,
            "updated_at": self.updated_at,
            "tags": list(self.tags),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> FindingDigest:
        return cls(
            id=str(data.get("id", "")),
            title=str(data.get("title", "")),
            state=parse_state(data.get("state", "draft")),
            severity=parse_severity(data.get("severity", "info")),
            score=_coerce_float(data.get("score", 0.0), field_name="score"),
            owner=str(data.get("owner", "")),
            asset=str(data.get("asset", "")),
            category=str(data.get("category", "")),
            duplicate_of=_opt_str(data.get("duplicate_of")),
            updated_at=str(data.get("updated_at", "")),
            tags=_tuple_of_strings(data.get("tags", ())),
        )


@dataclass(frozen=True, slots=True)
class FindingQuery:
    """Filters and sort options for findings."""

    text: str = ""
    states: tuple[FindingState, ...] = ()
    severities: tuple[Severity, ...] = ()
    owners: tuple[str, ...] = ()
    assets: tuple[str, ...] = ()
    categories: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    min_score: float | None = None
    max_score: float | None = None
    include_duplicates: bool = True
    only_open: bool = False
    sort_by: str = "updated_at"
    descending: bool = True
    limit: int | None = None
    offset: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "text", _clean_text(self.text, field_name="text"))
        object.__setattr__(self, "states", tuple(parse_state(s) for s in self.states))
        object.__setattr__(self, "severities", tuple(parse_severity(s) for s in self.severities))
        object.__setattr__(
            self, "owners", _normalize_tags(_clean_str_tuple(self.owners, field_name="owners"))
        )
        object.__setattr__(
            self,
            "assets",
            tuple(a.lower() for a in _clean_str_tuple(self.assets, field_name="assets")),
        )
        object.__setattr__(
            self,
            "categories",
            tuple(c.lower() for c in _clean_str_tuple(self.categories, field_name="categories")),
        )
        object.__setattr__(
            self, "tags", _normalize_tags(_clean_str_tuple(self.tags, field_name="tags"))
        )
        if self.min_score is not None:
            object.__setattr__(
                self, "min_score", _score_number(self.min_score, field_name="min_score")
            )
        if self.max_score is not None:
            object.__setattr__(
                self, "max_score", _score_number(self.max_score, field_name="max_score")
            )
        if (
            self.min_score is not None
            and self.max_score is not None
            and self.min_score > self.max_score
        ):
            raise ValueError("min_score cannot be greater than max_score")
        if not isinstance(self.include_duplicates, bool):
            raise TypeError("include_duplicates must be a bool")
        if not isinstance(self.only_open, bool):
            raise TypeError("only_open must be a bool")
        sort_by = _clean_text(self.sort_by, field_name="sort_by") or "updated_at"
        allowed = {
            "updated_at",
            "created_at",
            "severity",
            "score",
            "title",
            "state",
            "owner",
            "asset",
        }
        if sort_by not in allowed:
            raise ValueError(f"sort_by must be one of {sorted(allowed)}")
        object.__setattr__(self, "sort_by", sort_by)
        if not isinstance(self.descending, bool):
            raise TypeError("descending must be a bool")
        if self.limit is not None:
            limit = _non_negative_int(self.limit, field_name="limit")
            if limit == 0:
                raise ValueError("limit must be positive when provided")
            object.__setattr__(self, "limit", limit)
        object.__setattr__(self, "offset", _non_negative_int(self.offset, field_name="offset"))

    def as_dict(self) -> dict[str, JsonValue]:
        return {
            "text": self.text,
            "states": [s.value for s in self.states],
            "severities": [s.value for s in self.severities],
            "owners": list(self.owners),
            "assets": list(self.assets),
            "categories": list(self.categories),
            "tags": list(self.tags),
            "min_score": self.min_score,
            "max_score": self.max_score,
            "include_duplicates": self.include_duplicates,
            "only_open": self.only_open,
            "sort_by": self.sort_by,
            "descending": self.descending,
            "limit": self.limit,
            "offset": self.offset,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> FindingQuery:
        def _vals(key: str) -> tuple[str, ...]:
            raw = data.get(key, ())
            if not isinstance(raw, (list, tuple)):
                return ()
            return tuple(str(v) for v in raw)

        min_score = data.get("min_score")
        max_score = data.get("max_score")
        limit = data.get("limit")
        return cls(
            text=str(data.get("text", "")),
            states=tuple(parse_state(v) for v in _vals("states")),
            severities=tuple(parse_severity(v) for v in _vals("severities")),
            owners=_vals("owners"),
            assets=_vals("assets"),
            categories=_vals("categories"),
            tags=_vals("tags"),
            min_score=float(min_score)
            if isinstance(min_score, (int, float)) and not isinstance(min_score, bool)
            else None,
            max_score=float(max_score)
            if isinstance(max_score, (int, float)) and not isinstance(max_score, bool)
            else None,
            include_duplicates=bool(data.get("include_duplicates", True)),
            only_open=bool(data.get("only_open", False)),
            sort_by=str(data.get("sort_by", "updated_at")),
            descending=bool(data.get("descending", True)),
            limit=int(limit) if isinstance(limit, int) and not isinstance(limit, bool) else None,
            offset=(
                _coerce_int(data.get("offset", 0), field_name="offset")
                if isinstance(data.get("offset", 0), int)
                and not isinstance(data.get("offset", 0), bool)
                else 0
            ),
        )

    def matches(self, finding: Finding) -> bool:
        if not self.include_duplicates and finding.duplicate_of:
            return False
        if self.only_open and not finding.is_open:
            return False
        if self.states and finding.state not in self.states:
            return False
        if self.severities and finding.severity not in self.severities:
            return False
        if self.owners and finding.owner.strip().lower() not in self.owners:
            return False
        if self.assets and finding.asset.strip().lower() not in self.assets:
            return False
        if self.categories and finding.category.strip().lower() not in self.categories:
            return False
        if self.tags and not set(self.tags).issubset(set(finding.tags)):
            return False
        if self.min_score is not None and finding.score < self.min_score:
            return False
        if self.max_score is not None and finding.score > self.max_score:
            return False
        if self.text:
            haystack = " ".join(
                [
                    finding.id,
                    finding.title,
                    finding.summary,
                    finding.asset,
                    finding.category,
                    finding.owner,
                    " ".join(finding.tags),
                    " ".join(finding.affected_assets),
                ]
            ).lower()
            needle = self.text.lower()
            if needle not in haystack:
                return False
        return True
