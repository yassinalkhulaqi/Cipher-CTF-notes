"""Shared vocabulary for the v6 release polish layer.

Release polish is the product-quality surface of RedScribe: a structured error
taxonomy, performance budgets, onboarding tours, empty states, skeleton
layouts, release notes and feature flags. Every model is a frozen slotted
dataclass and every collection is a tuple, so snapshots and checksums are
deterministic. No value in this module depends on the wall clock or on random
identifiers; ordering is expressed with monotonic integer sequences.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, TypeVar, cast

E = TypeVar("E", bound=Enum)

API_VERSION = "6.0"
MAX_CODE_LENGTH = 96
MAX_MESSAGE_LENGTH = 512
MAX_REMEDIATION_LENGTH = 512
MAX_TITLE_LENGTH = 160
MAX_BODY_LENGTH = 2000
MAX_KEY_LENGTH = 96
MAX_SUBJECT_LENGTH = 128
MAX_STEPS = 24
MAX_ENTRIES = 200
MAX_LINKS = 8
MAX_FLAGS = 128

CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)+$")
KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_-]*$")
REF_KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_-]*(?:\.[a-z0-9_-]+)*$")
VERSION_PATTERN = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:-([a-z0-9.]+))?$")


def parse_member(enum_type: type[E], value: E | str, label: str) -> E:
    """Parse one enum member from a member instance or case-insensitive text."""
    if isinstance(value, enum_type):
        return value
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a string, got {type(value).__name__}")
    normalized = value.strip().casefold()
    for member in enum_type:
        if str(member.value).casefold() == normalized:
            return member
    raise ValueError(f"Unknown {label}: {value}")


def require_text(value: object, label: str, max_length: int) -> str:
    """Return trimmed text, raising when it is blank or too long."""
    if not isinstance(value, str):
        raise ValueError(f"{label} must be text")
    text = value.strip()
    if not text:
        raise ValueError(f"{label} cannot be blank")
    if len(text) > max_length:
        raise ValueError(f"{label} exceeds {max_length} characters")
    return text


def require_key(value: object, label: str) -> str:
    """Return a normalized machine key made of lowercase words and separators."""
    text = require_text(value, label, MAX_KEY_LENGTH).casefold()
    if not KEY_PATTERN.match(text):
        raise ValueError(
            f"{label} must start with a letter and use lowercase letters, digits, "
            f"dashes or underscores: {text}"
        )
    return text


def require_ref_key(value: object, label: str) -> str:
    """Return a normalized dotted reference key such as a command id."""
    text = require_text(value, label, MAX_KEY_LENGTH).casefold()
    if not REF_KEY_PATTERN.match(text):
        raise ValueError(f"{label} must be a lowercase dotted key: {text}")
    return text


def require_int(
    value: object,
    label: str,
    *,
    minimum: int = 0,
    maximum: int | None = None,
) -> int:
    """Return an integer within bounds, rejecting booleans and floats."""
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{label} must be an integer")
    if value < minimum:
        raise ValueError(f"{label} must be at least {minimum}")
    if maximum is not None and value > maximum:
        raise ValueError(f"{label} must be at most {maximum}")
    return value


def require_bool(value: object, label: str) -> bool:
    """Return a boolean, rejecting truthy substitutes."""
    if not isinstance(value, bool):
        raise ValueError(f"{label} must be a boolean")
    return value


def is_error_code(value: str) -> bool:
    """Return whether text is a dotted, lowercase error code."""
    return isinstance(value, str) and CODE_PATTERN.match(value) is not None


def is_machine_key(value: str) -> bool:
    """Return whether text is a valid machine key."""
    return isinstance(value, str) and KEY_PATTERN.match(value) is not None


def is_semantic_version(value: str) -> bool:
    """Return whether text is a three-part semantic version."""
    return isinstance(value, str) and VERSION_PATTERN.match(value) is not None


def as_int(value: object, default: int = 0) -> int:
    """Coerce a decoded JSON scalar to an integer without raising."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return default
    return default


def as_float(value: object, default: float = 0.0) -> float:
    """Coerce a decoded JSON scalar to a float without raising."""
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return default
    return default


def ratio(value: int, limit: int) -> float:
    """Return ``value / limit`` with a deterministic zero-limit fallback."""
    if limit <= 0:
        return 0.0 if value <= 0 else float(value)
    return value / limit


def slugify(raw: str) -> str:
    """Normalize free text into a lowercase dash-separated slug."""
    normalized = re.sub(r"[^a-z0-9]+", "-", raw.strip().casefold())
    return normalized.strip("-")


def title_case(raw: str) -> str:
    """Render a machine key as capitalized words."""
    parts = [part for part in re.split(r"[\s_.-]+", raw.strip()) if part]
    return " ".join(part[:1].upper() + part[1:] for part in parts)


def truncate_text(value: str, limit: int) -> str:
    """Shorten text to a maximum length with an ellipsis."""
    if limit < 1:
        return ""
    return value if len(value) <= limit else f"{value[: limit - 1]}…"


def to_jsonable(value: object) -> object:
    """Convert dataclasses, enums and mappings into JSON-native values."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(item) for item in value]
    if isinstance(value, (set, frozenset)):
        rendered = [to_jsonable(item) for item in value]
        rendered.sort(key=lambda item: canonical_json(item))
        return rendered
    if hasattr(value, "as_dict"):
        return to_jsonable(cast("Any", value).as_dict())
    return value


def canonical_json(value: object) -> str:
    """Serialize a value deterministically for checksums and ETags."""
    return json.dumps(
        to_jsonable(value),
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def checksum(value: object) -> str:
    """Return the SHA-256 hex digest of a value's canonical JSON."""
    import hashlib

    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


class ErrorDomain(str, Enum):
    """Namespace that groups related error codes."""

    VALIDATION = "validation"
    STORAGE = "storage"
    NETWORK = "network"
    AUTH = "auth"
    RELEASE = "release"
    PERFORMANCE = "performance"
    ONBOARDING = "onboarding"
    SURFACES = "surfaces"
    NOTES = "notes"
    FLAGS = "flags"
    PLUGIN = "plugin"
    RENDER = "render"

    @classmethod
    def parse(cls, value: ErrorDomain | str) -> ErrorDomain:
        """Parse a domain from a member or text."""
        return parse_member(cls, value, "error domain")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class ErrorSeverity(str, Enum):
    """Ordered severity attached to catalogued errors."""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"

    @classmethod
    def parse(cls, value: ErrorSeverity | str) -> ErrorSeverity:
        """Parse a severity from a member or text."""
        return parse_member(cls, value, "error severity")

    @property
    def rank(self) -> int:
        """Return the comparison rank, where critical dominates info."""
        return {
            ErrorSeverity.INFO: 0,
            ErrorSeverity.WARNING: 1,
            ErrorSeverity.ERROR: 2,
            ErrorSeverity.CRITICAL: 3,
        }[self]

    def dominates(self, other: ErrorSeverity | str) -> bool:
        """Return whether this severity is at least as loud as another."""
        return self.rank >= ErrorSeverity.parse(other).rank

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class RetryPolicy(str, Enum):
    """How a failed operation may be retried."""

    NONE = "none"
    IMMEDIATE = "immediate"
    BACKOFF = "backoff"
    USER_ACTION = "user_action"

    @classmethod
    def parse(cls, value: RetryPolicy | str) -> RetryPolicy:
        """Parse a retry policy from a member or text."""
        return parse_member(cls, value, "retry policy")

    @property
    def retryable(self) -> bool:
        """Return whether an automatic or user retry is possible."""
        return self is not RetryPolicy.NONE

    @property
    def hint(self) -> str:
        """Return short user-facing retry guidance."""
        return {
            RetryPolicy.NONE: "This action cannot be retried.",
            RetryPolicy.IMMEDIATE: "Retry the action now.",
            RetryPolicy.BACKOFF: "Wait a moment, then retry.",
            RetryPolicy.USER_ACTION: "Fix the input or permission, then retry.",
        }[self]

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class FlagReason(str, Enum):
    """Why a feature flag evaluated to its value."""

    DEFAULT = "default"
    DISABLED = "disabled"
    ALLOWLIST = "allowlist"
    DENYLIST = "denylist"
    ROLLOUT_FULL = "rollout_full"
    ROLLOUT_ZERO = "rollout_zero"
    ROLLOUT_INCLUDED = "rollout_included"
    ROLLOUT_EXCLUDED = "rollout_excluded"

    @classmethod
    def parse(cls, value: FlagReason | str) -> FlagReason:
        """Parse a flag reason from a member or text."""
        return parse_member(cls, value, "flag reason")

    @property
    def explanation(self) -> str:
        """Return a user-facing explanation of the decision."""
        return {
            FlagReason.DEFAULT: "The flag is at its default state.",
            FlagReason.DISABLED: "The flag is archived and evaluates off.",
            FlagReason.ALLOWLIST: "The subject is explicitly allowed.",
            FlagReason.DENYLIST: "The subject is explicitly denied.",
            FlagReason.ROLLOUT_FULL: "The rollout covers every subject.",
            FlagReason.ROLLOUT_ZERO: "The rollout covers no subject.",
            FlagReason.ROLLOUT_INCLUDED: "The subject falls inside the rollout bucket.",
            FlagReason.ROLLOUT_EXCLUDED: "The subject falls outside the rollout bucket.",
        }[self]

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class TourStatus(str, Enum):
    """Lifecycle of one onboarding tour for a user."""

    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    SKIPPED = "skipped"

    @classmethod
    def parse(cls, value: TourStatus | str) -> TourStatus:
        """Parse a tour status from a member or text."""
        return parse_member(cls, value, "tour status")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class Placement(str, Enum):
    """Where a tour callout is anchored relative to its target."""

    AUTO = "auto"
    TOP = "top"
    BOTTOM = "bottom"
    LEFT = "left"
    RIGHT = "right"
    CENTER = "center"

    @classmethod
    def parse(cls, value: Placement | str) -> Placement:
        """Parse a placement from a member or text."""
        return parse_member(cls, value, "placement")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class CompletionRule(str, Enum):
    """What a user must do before a tour step counts as complete."""

    ACKNOWLEDGE = "acknowledge"
    INTERACT = "interact"
    AUTO_ADVANCE = "auto_advance"

    @classmethod
    def parse(cls, value: CompletionRule | str) -> CompletionRule:
        """Parse a completion rule from a member or text."""
        return parse_member(cls, value, "completion rule")

    @property
    def requires_interaction(self) -> bool:
        """Return whether completing the step needs interaction evidence."""
        return self is CompletionRule.INTERACT

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class EmptySurface(str, Enum):
    """Screens that can show a contextual empty state."""

    NOTES = "notes"
    FINDINGS = "findings"
    EVIDENCE = "evidence"
    GRAPH = "graph"
    SEARCH = "search"
    REPORTS = "reports"
    ACTIVITY = "activity"
    PLAYBOOKS = "playbooks"
    FLAGS = "flags"
    TOURS = "tours"

    @classmethod
    def parse(cls, value: EmptySurface | str) -> EmptySurface:
        """Parse a surface from a member or text."""
        return parse_member(cls, value, "empty surface")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class IllustrationKind(str, Enum):
    """Rendering family of an empty-state illustration."""

    GLYPH = "glyph"
    OUTLINE = "outline"
    PATTERN = "pattern"

    @classmethod
    def parse(cls, value: IllustrationKind | str) -> IllustrationKind:
        """Parse an illustration kind from a member or text."""
        return parse_member(cls, value, "illustration kind")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class SkeletonKind(str, Enum):
    """Shape of one placeholder block in a loading skeleton."""

    BLOCK = "block"
    TEXT = "text"
    TABLE = "table"
    CHART = "chart"
    LIST = "list"
    CARD = "card"
    AVATAR = "avatar"

    @classmethod
    def parse(cls, value: SkeletonKind | str) -> SkeletonKind:
        """Parse a skeleton kind from a member or text."""
        return parse_member(cls, value, "skeleton kind")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class ReleaseSection(str, Enum):
    """Canonical section of a release note document."""

    ADDED = "added"
    CHANGED = "changed"
    FIXED = "fixed"
    SECURITY = "security"

    @classmethod
    def parse(cls, value: ReleaseSection | str) -> ReleaseSection:
        """Parse a section from a member or text."""
        return parse_member(cls, value, "release section")

    @property
    def heading(self) -> str:
        """Return the rendered section heading."""
        return {
            ReleaseSection.ADDED: "Added",
            ReleaseSection.CHANGED: "Changed",
            ReleaseSection.FIXED: "Fixed",
            ReleaseSection.SECURITY: "Security",
        }[self]

    @property
    def position(self) -> int:
        """Return the canonical rendering position."""
        return RELEASE_SECTIONS.index(self)

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


RELEASE_SECTIONS: tuple[ReleaseSection, ...] = (
    ReleaseSection.ADDED,
    ReleaseSection.CHANGED,
    ReleaseSection.FIXED,
    ReleaseSection.SECURITY,
)


class BudgetOutcome(str, Enum):
    """Result of evaluating one performance measurement."""

    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"

    @classmethod
    def parse(cls, value: BudgetOutcome | str) -> BudgetOutcome:
        """Parse an outcome from a member or text."""
        return parse_member(cls, value, "budget outcome")

    @property
    def rank(self) -> int:
        """Return the comparison rank, where fail dominates pass."""
        return {BudgetOutcome.PASS: 0, BudgetOutcome.WARN: 1, BudgetOutcome.FAIL: 2}[self]

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class RegressionVerdict(str, Enum):
    """Comparison of a measurement against a stored baseline."""

    IMPROVED = "improved"
    STABLE = "stable"
    REGRESSED = "regressed"

    @classmethod
    def parse(cls, value: RegressionVerdict | str) -> RegressionVerdict:
        """Parse a verdict from a member or text."""
        return parse_member(cls, value, "regression verdict")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


@dataclass(frozen=True, slots=True)
class ServiceEvent:
    """One sequenced event emitted by the release service."""

    sequence: int
    topic: str
    revision: int
    fields: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if (
            not isinstance(self.sequence, int)
            or isinstance(self.sequence, bool)
            or self.sequence < 1
        ):
            raise ValueError("Service event sequence must be a positive integer")
        if (
            not isinstance(self.revision, int)
            or isinstance(self.revision, bool)
            or self.revision < 1
        ):
            raise ValueError("Service event revision must be a positive integer")
        if not isinstance(self.topic, str) or not self.topic.strip():
            raise ValueError("Service event topic cannot be blank")
        if not isinstance(self.fields, Mapping):
            raise ValueError("Service event fields must be a mapping")
        for key in self.fields:
            if not isinstance(key, str) or not key:
                raise ValueError("Service event field keys must be non-empty strings")
        object.__setattr__(self, "topic", self.topic.strip().casefold())
        object.__setattr__(self, "fields", dict(self.fields))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "topic": self.topic,
            "revision": self.revision,
            "fields": dict(self.fields),
        }


def unique_tuple(values: Iterable[str]) -> tuple[str, ...]:
    """Return values de-duplicated in first-seen order."""
    seen: dict[str, None] = {}
    for value in values:
        seen.setdefault(value, None)
    return tuple(seen)
