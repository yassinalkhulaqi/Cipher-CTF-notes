"""Immutable primitive contracts for the v6 platform foundation.

The types in this module are shared by the service, API, CLI and the JavaScript
client. They deliberately carry no wall-clock values: ordering is expressed with
monotonic integer sequences so that snapshots and digests are reproducible.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, fields
from enum import Enum
from typing import Any, Generic, TypeVar, cast

T = TypeVar("T")

MAX_ID_LENGTH = 128
MAX_TITLE_LENGTH = 256
MAX_TOPIC_LENGTH = 160
MAX_TOPIC_SEGMENTS = 8
MAX_FIELD_KEYS = 64
API_VERSION = "6.0"

_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_TOPIC_SEGMENT = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_THEMES: frozenset[str] = frozenset({"dark", "light", "system"})
_DENSITIES: frozenset[str] = frozenset({"compact", "comfortable", "spacious"})
_MOTIONS: frozenset[str] = frozenset({"reduced", "normal", "full"})
_LOCALES: frozenset[str] = frozenset({"en", "fr", "de", "es", "ar"})


class EventKind(str, Enum):
    """Classification of an event appended to the foundation bus."""

    DOMAIN = "domain"
    COMMAND = "command"
    PREFERENCE = "preference"
    STORAGE = "storage"
    SECURITY = "security"
    SYSTEM = "system"
    AUDIT = "audit"

    @classmethod
    def parse(cls, value: EventKind | str) -> EventKind:
        """Parse an event kind, accepting enum members and case-insensitive text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown event kind: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class Severity(str, Enum):
    """Ordered severity attached to events and validation results."""

    INFO = "info"
    SUCCESS = "success"
    WARNING = "warning"
    ERROR = "error"

    @classmethod
    def parse(cls, value: Severity | str) -> Severity:
        """Parse a severity value with a stable error message."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown severity: {value}")

    @property
    def rank(self) -> int:
        """Return the comparison rank, where error dominates info."""
        return {Severity.INFO: 0, Severity.SUCCESS: 1, Severity.WARNING: 2, Severity.ERROR: 3}[self]

    def dominates(self, other: Severity | str) -> bool:
        """Return whether this severity is at least as loud as another."""
        return self.rank >= Severity.parse(other).rank

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class EntityKind(str, Enum):
    """First-class entity discriminators understood by the v6 client."""

    NOTE = "note"
    FINDING = "finding"
    EVIDENCE = "evidence"
    ENGAGEMENT = "engagement"
    REPORT = "report"
    PLAYBOOK = "playbook"
    USER = "user"
    TAG = "tag"
    ARTIFACT = "artifact"

    @classmethod
    def parse(cls, value: EntityKind | str) -> EntityKind:
        """Parse an entity kind from text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown entity kind: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class Capability(str, Enum):
    """Permission token used by command dispatch and capability checks."""

    READ = "read"
    WRITE = "write"
    EXPORT = "export"
    VAULT = "vault"
    AUTOMATION = "automation"
    GRAPH = "graph"
    ADMIN = "admin"

    @classmethod
    def parse(cls, value: Capability | str) -> Capability:
        """Parse a capability from text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown capability: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class SchemaVersion(str, Enum):
    """Supported on-disk schema generations."""

    V7 = "v7"
    V8 = "v8"

    @classmethod
    def parse(cls, value: SchemaVersion | str | int) -> SchemaVersion:
        """Parse a schema version from enum, text or an integer generation."""
        if isinstance(value, cls):
            return value
        if isinstance(value, int):
            text = f"v{value}"
        else:
            text = value.strip().casefold()
            if text.isdigit():
                text = f"v{text}"
        for member in cls:
            if member.value == text:
                return member
        raise ValueError(f"Unknown schema version: {value}")

    @property
    def generation(self) -> int:
        """Return the numeric generation."""
        return {"v7": 7, "v8": 8}[self.value]

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


def canonical_json(value: object) -> str:
    """Serialize a value deterministically for checksums and ETags."""
    return json.dumps(
        _render_json(value),
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _render_json(value: object) -> object:
    """Convert dataclasses, enums and mappings into JSON-native values."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): _render_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        rendered = [_render_json(item) for item in value]
        if isinstance(value, (set, frozenset)):
            rendered.sort(key=lambda item: canonical_json(item))
        return rendered
    if hasattr(value, "as_dict"):
        return _render_json(cast("Any", value).as_dict())
    return value


def validate_entity_id(raw: EntityId | str) -> EntityId:
    """Parse and validate an entity identifier from text or a typed value."""
    if isinstance(raw, EntityId):
        return raw
    if not isinstance(raw, str) or ":" not in raw:
        raise ValueError(f"Invalid entity id: {raw}")
    kind_text, value = raw.split(":", 1)
    return EntityId(value=value, kind=EntityKind.parse(kind_text))


def canonical_topic(raw: str) -> str:
    """Normalize an event topic into a stable dotted namespace."""
    if not isinstance(raw, str):
        raise ValueError("Topic must be a string")
    normalized = raw.strip().replace("/", ".").replace(" ", ".")
    normalized = re.sub(r"\.+", ".", normalized).strip(".").casefold()
    if not normalized or len(normalized) > MAX_TOPIC_LENGTH:
        raise ValueError(f"Topic must be 1-{MAX_TOPIC_LENGTH} characters: {raw}")
    if normalized == "*":
        return normalized
    wildcard = normalized.endswith(".*")
    segments = normalized.split(".")
    if len(segments) > MAX_TOPIC_SEGMENTS:
        raise ValueError(f"Topic supports at most {MAX_TOPIC_SEGMENTS} segments: {raw}")
    for position, segment in enumerate(segments):
        if wildcard and position == len(segments) - 1 and segment == "*":
            continue
        if not _TOPIC_SEGMENT.match(segment):
            raise ValueError(f"Invalid topic segment: {segment}")
    return normalized


def parse_version(raw: SchemaVersion | str | int) -> SchemaVersion:
    """Parse a supported schema version."""
    return SchemaVersion.parse(raw)


@dataclass(frozen=True, slots=True)
class EntityId:
    """A validated identifier composed of a value and an entity kind."""

    value: str
    kind: EntityKind = EntityKind.NOTE

    def __post_init__(self) -> None:
        if isinstance(self.kind, str):
            object.__setattr__(self, "kind", EntityKind.parse(self.kind))
        if not isinstance(self.value, str) or not _ID_PATTERN.match(self.value):
            raise ValueError(f"Invalid entity id value: {self.value}")
        if len(self.value) > MAX_ID_LENGTH:
            raise ValueError(f"Entity id value exceeds {MAX_ID_LENGTH} characters")

    @classmethod
    def parse(cls, raw: EntityId | str) -> EntityId:
        """Parse the canonical ``kind:value`` wire representation."""
        return validate_entity_id(raw)

    def __str__(self) -> str:
        """Render the canonical wire form."""
        return f"{self.kind.value}:{self.value}"

    def with_kind(self, kind: EntityKind | str) -> EntityId:
        """Return the same value with a different kind."""
        return EntityId(value=self.value, kind=EntityKind.parse(kind))

    def is_kind(self, kind: EntityKind | str) -> bool:
        """Return whether this identifier belongs to a kind."""
        return self.kind is EntityKind.parse(kind)

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {"value": self.value, "kind": self.kind.value, "ref": str(self)}


@dataclass(frozen=True, slots=True)
class EntityRef:
    """A pointer to an entity with a human-readable title."""

    id: EntityId
    title: str
    kind: EntityKind | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, EntityId):
            raise ValueError("EntityRef.id must be an EntityId")
        resolved = self.id.kind if self.kind is None else EntityKind.parse(self.kind)
        if resolved is not self.id.kind:
            raise ValueError("EntityRef kind must match its identifier kind")
        object.__setattr__(self, "kind", resolved)
        if not isinstance(self.title, str) or not self.title.strip():
            raise ValueError("EntityRef title cannot be blank")
        if len(self.title) > MAX_TITLE_LENGTH:
            raise ValueError(f"EntityRef title exceeds {MAX_TITLE_LENGTH} characters")

    @classmethod
    def of(cls, kind: EntityKind | str, value: str, title: str) -> EntityRef:
        """Build a reference from a kind, value and title."""
        return cls(id=EntityId(value=value, kind=EntityKind.parse(kind)), title=title)

    @property
    def entity_id(self) -> EntityId:
        """Return the typed identifier."""
        return self.id

    @property
    def value(self) -> str:
        """Return the raw identifier value."""
        return self.id.value

    def renamed(self, title: str) -> EntityRef:
        """Return a copy with a new title."""
        return EntityRef(id=self.id, title=title, kind=self.kind)

    def __str__(self) -> str:
        """Render the canonical reference string."""
        return str(self.id)

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {"id": str(self.id), "title": self.title, "kind": self.id.kind.value}


@dataclass(frozen=True, slots=True)
class EntityLink:
    """A weighted, typed edge between two entity identifiers."""

    source: EntityId
    target: EntityId
    relation: str = "relates"
    weight: float = 1.0

    def __post_init__(self) -> None:
        if not isinstance(self.source, EntityId) or not isinstance(self.target, EntityId):
            raise ValueError("EntityLink endpoints must be EntityId values")
        normalized = self.relation.strip().casefold().replace(" ", "_").replace("-", "_")
        normalized = re.sub(r"_+", "_", normalized).strip("_")
        if not normalized or len(normalized) > 48 or not re.match(r"^[a-z0-9_]+$", normalized):
            raise ValueError(f"Invalid link relation: {self.relation}")
        object.__setattr__(self, "relation", normalized)
        if not isinstance(self.weight, (int, float)) or isinstance(self.weight, bool):
            raise ValueError("Link weight must be numeric")
        if not math.isfinite(float(self.weight)) or not 0.0 <= float(self.weight) <= 1.0:
            raise ValueError("Link weight must be between 0 and 1")
        object.__setattr__(self, "weight", float(self.weight))

    @property
    def key(self) -> tuple[str, str, str]:
        """Return the deduplication key."""
        return (str(self.source), str(self.target), self.relation)

    @property
    def is_self_link(self) -> bool:
        """Return whether the link points at the same entity."""
        return self.source == self.target

    def reversed(self) -> EntityLink:
        """Return the link with endpoints swapped."""
        return EntityLink(self.target, self.source, self.relation, self.weight)

    def with_weight(self, weight: float) -> EntityLink:
        """Return a copy with a different weight."""
        return EntityLink(self.source, self.target, self.relation, weight)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "source": str(self.source),
            "target": str(self.target),
            "relation": self.relation,
            "weight": self.weight,
        }


@dataclass(frozen=True, slots=True)
class EventRecord:
    """An immutable, sequenced event stored by the foundation bus."""

    sequence: int
    kind: EventKind
    topic: str
    severity: Severity
    entity: EntityId | None = None
    fields: Mapping[str, Any] = field(default_factory=dict)
    revision: int = 1

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", EventKind.parse(self.kind))
        object.__setattr__(self, "severity", Severity.parse(self.severity))
        object.__setattr__(self, "topic", canonical_topic(self.topic))
        if (
            not isinstance(self.sequence, int)
            or isinstance(self.sequence, bool)
            or self.sequence < 0
        ):
            raise ValueError("Event sequence must be a non-negative integer")
        if not isinstance(self.revision, int) or self.revision < 1:
            raise ValueError("Event revision must be a positive integer")
        if not isinstance(self.fields, Mapping):
            raise ValueError("Event fields must be a mapping")
        if len(self.fields) > MAX_FIELD_KEYS:
            raise ValueError(f"Event supports at most {MAX_FIELD_KEYS} fields")
        for key in self.fields:
            if not isinstance(key, str) or not key:
                raise ValueError("Event field keys must be non-empty strings")
        object.__setattr__(self, "fields", dict(self.fields))
        if self.entity is not None and not isinstance(self.entity, EntityId):
            raise ValueError("Event entity must be an EntityId or None")

    def with_fields(self, updates: Mapping[str, Any]) -> EventRecord:
        """Return a new record with merged fields and a bumped revision."""
        merged = dict(self.fields)
        merged.update(updates)
        return EventRecord(
            sequence=self.sequence,
            kind=self.kind,
            topic=self.topic,
            severity=self.severity,
            entity=self.entity,
            fields=merged,
            revision=self.revision + 1,
        )

    def with_severity(self, severity: Severity | str) -> EventRecord:
        """Return a copy with a different severity."""
        return EventRecord(
            sequence=self.sequence,
            kind=self.kind,
            topic=self.topic,
            severity=Severity.parse(severity),
            entity=self.entity,
            fields=dict(self.fields),
            revision=self.revision + 1,
        )

    def at(self, sequence: int) -> EventRecord:
        """Return a copy assigned to a new sequence."""
        return EventRecord(
            sequence=sequence,
            kind=self.kind,
            topic=self.topic,
            severity=self.severity,
            entity=self.entity,
            fields=dict(self.fields),
            revision=self.revision,
        )

    def matches_topic(self, pattern: str) -> bool:
        """Match an exact topic or a trailing wildcard pattern."""
        exact = canonical_topic(pattern)
        if exact == "*":
            return True
        if exact == self.topic:
            return True
        if exact.endswith(".*"):
            prefix = exact[:-2]
            return self.topic == prefix or self.topic.startswith(f"{prefix}.")
        return False

    def is_at_least(self, severity: Severity | str) -> bool:
        """Return whether the record meets a minimum severity."""
        return self.severity.dominates(severity)

    def checksum(self) -> str:
        """Return a deterministic checksum of the record content."""
        import hashlib

        return hashlib.sha256(canonical_json(self).encode("utf-8")).hexdigest()

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "kind": self.kind.value,
            "topic": self.topic,
            "severity": self.severity.value,
            "entity": None if self.entity is None else str(self.entity),
            "fields": dict(self.fields),
            "revision": self.revision,
        }


@dataclass(frozen=True, slots=True)
class EventCursor:
    """A read position with a bounded page size and severity floor."""

    sequence: int = 0
    limit: int = 50
    severity: Severity | None = None

    def __post_init__(self) -> None:
        if (
            not isinstance(self.sequence, int)
            or isinstance(self.sequence, bool)
            or self.sequence < 0
        ):
            raise ValueError("Cursor sequence must be a non-negative integer")
        if (
            not isinstance(self.limit, int)
            or isinstance(self.limit, bool)
            or not 1 <= self.limit <= 1000
        ):
            raise ValueError("Cursor limit must be between 1 and 1000")
        if self.severity is not None:
            object.__setattr__(self, "severity", Severity.parse(self.severity))

    def advanced(self, sequence: int) -> EventCursor:
        """Return a cursor positioned after a sequence."""
        return EventCursor(
            sequence=max(self.sequence, sequence),
            limit=self.limit,
            severity=self.severity,
        )

    def with_limit(self, limit: int) -> EventCursor:
        """Return a cursor with a different page size."""
        return EventCursor(sequence=self.sequence, limit=limit, severity=self.severity)

    def matches(self, record: EventRecord) -> bool:
        """Return whether a record is visible from this cursor."""
        if record.sequence <= self.sequence:
            return False
        return self.severity is None or record.severity.dominates(self.severity)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "limit": self.limit,
            "severity": None if self.severity is None else self.severity.value,
        }


@dataclass(frozen=True, slots=True)
class EventDigest:
    """A compact, deterministic summary of a set of events."""

    count: int = 0
    by_kind: Mapping[str, int] = field(default_factory=dict)
    by_severity: Mapping[str, int] = field(default_factory=dict)
    first_sequence: int = 0
    last_sequence: int = 0
    checksum: str = ""

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "count": self.count,
            "by_kind": dict(self.by_kind),
            "by_severity": dict(self.by_severity),
            "first_sequence": self.first_sequence,
            "last_sequence": self.last_sequence,
            "checksum": self.checksum,
        }


@dataclass(frozen=True, slots=True)
class ApiMeta:
    """Common metadata attached to every v6 API envelope."""

    request_id: str = ""
    page: int = 1
    per_page: int = 50
    total: int = 0
    etag: str = ""
    version: str = API_VERSION

    def __post_init__(self) -> None:
        if self.page < 1 or self.per_page < 1:
            raise ValueError("Page and per_page must be positive")
        if self.total < 0:
            raise ValueError("Total cannot be negative")

    @classmethod
    def for_page(cls, request_id: str, page: int, per_page: int, total: int) -> ApiMeta:
        """Build metadata for a paginated response."""
        return cls(request_id=request_id, page=page, per_page=per_page, total=total)

    def with_etag(self, etag: str) -> ApiMeta:
        """Return a copy with an entity tag."""
        return ApiMeta(
            request_id=self.request_id,
            page=self.page,
            per_page=self.per_page,
            total=self.total,
            etag=etag,
            version=self.version,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "request_id": self.request_id,
            "page": self.page,
            "per_page": self.per_page,
            "total": self.total,
            "etag": self.etag,
            "version": self.version,
        }


@dataclass(frozen=True, slots=True)
class ApiEnvelope(Generic[T]):
    """A single success envelope used by every foundation route."""

    data: T
    meta: ApiMeta = field(default_factory=ApiMeta)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"data": _render_json(self.data), "meta": self.meta.as_dict()}


@dataclass(frozen=True, slots=True)
class ApiError:
    """A structured error body returned by failed routes."""

    code: str
    message: str
    details: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.code or not self.message:
            raise ValueError("Error code and message cannot be blank")
        object.__setattr__(self, "details", dict(self.details))

    def with_detail(self, key: str, value: Any) -> ApiError:
        """Return a copy with one extra detail."""
        merged = dict(self.details)
        merged[key] = value
        return ApiError(code=self.code, message=self.message, details=merged)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"code": self.code, "message": self.message, "details": dict(self.details)}


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    """One deterministic validation finding with a stable code and path."""

    code: str
    message: str
    path: str = ""

    def __post_init__(self) -> None:
        if not self.code or not self.message:
            raise ValueError("Validation issue code and message cannot be blank")

    def at(self, path: str) -> ValidationIssue:
        """Return a copy anchored at another path."""
        return ValidationIssue(code=self.code, message=self.message, path=path)

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {"code": self.code, "message": self.message, "path": self.path}


@dataclass(frozen=True, slots=True)
class ValueChange:
    """A before/after pair used by undo stacks and preference diffs."""

    field: str
    before: object
    after: object

    @property
    def changed(self) -> bool:
        """Return whether the two values differ in canonical form."""
        return canonical_json(self.before) != canonical_json(self.after)

    def reversed(self) -> ValueChange:
        """Return the inverse change."""
        return ValueChange(field=self.field, before=self.after, after=self.before)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"field": self.field, "before": self.before, "after": self.after}


@dataclass(frozen=True, slots=True)
class Preference:
    """User interface preferences with closed, validated value sets."""

    theme: str = "dark"
    density: str = "comfortable"
    motion: str = "normal"
    locale: str = "en"
    reduced_motion: bool = False

    def __post_init__(self) -> None:
        values = {
            "theme": (self.theme, _THEMES),
            "density": (self.density, _DENSITIES),
            "motion": (self.motion, _MOTIONS),
            "locale": (self.locale, _LOCALES),
        }
        for name, (value, allowed) in values.items():
            if not isinstance(value, str) or value.casefold() not in allowed:
                raise ValueError(f"Invalid preference {name}: {value}")
            object.__setattr__(self, name, value.casefold())
        if not isinstance(self.reduced_motion, bool):
            raise ValueError("reduced_motion must be a boolean")

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Preference:
        """Build preferences from a partial mapping."""
        allowed = {item.name for item in fields(cls)}
        unknown = sorted(set(raw) - allowed)
        if unknown:
            raise ValueError(f"Unknown preference fields: {', '.join(unknown)}")
        if "reduced_motion" in raw and not isinstance(raw["reduced_motion"], bool):
            raise ValueError("reduced_motion must be a boolean")
        return cls(
            theme=str(raw.get("theme", "dark")),
            density=str(raw.get("density", "comfortable")),
            motion=str(raw.get("motion", "normal")),
            locale=str(raw.get("locale", "en")),
            reduced_motion=bool(raw.get("reduced_motion", False)),
        )

    def diff(self, other: Preference) -> tuple[ValueChange, ...]:
        """Return ordered differences against another preference set."""
        changes: list[ValueChange] = []
        for item in fields(self):
            name = item.name
            before = getattr(self, name)
            after = getattr(other, name)
            if before != after:
                changes.append(ValueChange(field=name, before=before, after=after))
        return tuple(changes)

    def overrides(self, values: Mapping[str, Any]) -> tuple[Preference, tuple[ValueChange, ...]]:
        """Return updated preferences and the applied changes."""
        candidate = Preference.from_dict({**self.as_dict(), **dict(values)})
        return candidate, self.diff(candidate)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "theme": self.theme,
            "density": self.density,
            "motion": self.motion,
            "locale": self.locale,
            "reduced_motion": self.reduced_motion,
        }


def severity_rank(severity: Severity | str) -> int:
    """Return the numeric rank of a severity."""
    return Severity.parse(severity).rank


def capability_set(values: Iterable[Capability | str]) -> frozenset[Capability]:
    """Build a validated set of capabilities."""
    return frozenset(Capability.parse(value) for value in values)


def render_value(value: object) -> object:
    """Render any supported value into a JSON-native structure."""
    return _render_json(value)


def parse_path(path: Iterable[str] | str) -> str:
    """Normalize a validation path into a dotted string."""
    if isinstance(path, str):
        return path.strip().strip(".")
    return ".".join(part for part in path if part)


def as_sequence(values: Iterable[T] | None) -> tuple[T, ...]:
    """Freeze an iterable into a stable tuple."""
    return () if values is None else tuple(values)


def require_mapping(value: object, label: str) -> Mapping[str, Any]:
    """Validate that a value is a string-keyed mapping."""
    if not isinstance(value, Mapping):
        raise ValueError(f"{label} must be a mapping")
    for key in value:
        if not isinstance(key, str):
            raise ValueError(f"{label} keys must be strings")
    return value


def require_sequence(value: object, label: str) -> Sequence[object]:
    """Validate that a value is a sequence, excluding text."""
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ValueError(f"{label} must be a sequence")
    return value
