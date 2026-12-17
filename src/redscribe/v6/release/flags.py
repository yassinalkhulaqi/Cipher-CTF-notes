"""Feature flags with deterministic rollout buckets.

Rollout is decided by hashing ``flag_key:subject`` with 32-bit FNV-1a and
mapping the digest onto one hundred buckets. The same subject always lands in
the same bucket for the same flag, on every platform, without storing any
per-subject state. Evaluation reports why a flag resolved the way it did so the
UI can explain it.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.release.types import (
    MAX_FLAGS,
    MAX_MESSAGE_LENGTH,
    MAX_SUBJECT_LENGTH,
    FlagReason,
    as_int,
    require_bool,
    require_int,
    require_text,
)

FLAG_KEY_EXTRA = "."
FNV_OFFSET_BASIS = 0x811C9DC5
FNV_PRIME = 0x01000193
BUCKET_COUNT = 100


class FlagError(RuntimeError):
    """Raised for invalid feature flag operations."""


def _require_flag_key(value: object) -> str:
    """Return a normalized dotted flag key."""
    key = require_text(value, "flag key", 96).casefold()
    if not key or not key[0].isalpha():
        raise ValueError(f"Flag key must start with a letter: {key}")
    if any(ch not in "abcdefghijklmnopqrstuvwxyz0123456789._-" for ch in key):
        raise ValueError(f"Flag key contains unsupported characters: {key}")
    if ".." in key or key.endswith(FLAG_KEY_EXTRA):
        raise ValueError(f"Flag key has empty segments: {key}")
    return key


def _require_subject(value: object) -> str:
    """Return a trimmed subject identifier."""
    return require_text(value, "flag subject", MAX_SUBJECT_LENGTH)


def fnv1a32(text: str) -> int:
    """Return the 32-bit FNV-1a digest of UTF-8 encoded text."""
    digest = FNV_OFFSET_BASIS
    for byte in text.encode("utf-8"):
        digest ^= byte
        digest = (digest * FNV_PRIME) & 0xFFFFFFFF
    return digest


def rollout_bucket(flag_key: str, subject: str) -> int:
    """Return the deterministic rollout bucket in ``[0, 100)``."""
    key = _require_flag_key(flag_key)
    who = _require_subject(subject)
    return fnv1a32(f"{key}:{who}") % BUCKET_COUNT


@dataclass(frozen=True, slots=True)
class FlagDefinition:
    """The declarative definition of one feature flag."""

    key: str
    description: str = ""
    default_enabled: bool = False
    rollout: int = 0
    allowlist: frozenset[str] = frozenset()
    denylist: frozenset[str] = frozenset()
    owner: str = ""
    archived: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "key", _require_flag_key(self.key))
        if self.description:
            object.__setattr__(
                self,
                "description",
                require_text(self.description, "flag description", MAX_MESSAGE_LENGTH),
            )
        object.__setattr__(
            self,
            "default_enabled",
            require_bool(self.default_enabled, "flag default"),
        )
        object.__setattr__(
            self,
            "rollout",
            require_int(self.rollout, "flag rollout", minimum=0, maximum=BUCKET_COUNT),
        )
        allow = frozenset(_require_subject(item) for item in self.allowlist)
        deny = frozenset(_require_subject(item) for item in self.denylist)
        overlap = allow & deny
        if overlap:
            raise ValueError(
                f"Subjects cannot be both allowed and denied: {', '.join(sorted(overlap))}"
            )
        object.__setattr__(self, "allowlist", allow)
        object.__setattr__(self, "denylist", deny)
        if self.owner:
            object.__setattr__(self, "owner", _require_subject(self.owner))
        object.__setattr__(self, "archived", require_bool(self.archived, "flag archived"))

    @property
    def rollout_ratio(self) -> float:
        """Return the rollout as a fraction between 0 and 1."""
        return self.rollout / BUCKET_COUNT

    @property
    def fully_rolled_out(self) -> bool:
        """Return whether every subject is covered."""
        return self.rollout >= BUCKET_COUNT

    def with_rollout(self, rollout: int) -> FlagDefinition:
        """Return a copy with a new rollout percentage."""
        return replace(self, rollout=rollout)

    def with_default(self, enabled: bool) -> FlagDefinition:
        """Return a copy with a new default state."""
        return replace(self, default_enabled=enabled)

    def allow(self, subject: str) -> FlagDefinition:
        """Return a copy allowing a subject."""
        return replace(self, allowlist=self.allowlist | {_require_subject(subject)})

    def deny(self, subject: str) -> FlagDefinition:
        """Return a copy denying a subject."""
        return replace(self, denylist=self.denylist | {_require_subject(subject)})

    def archive(self) -> FlagDefinition:
        """Return a copy marked as archived."""
        return replace(self, archived=True)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "key": self.key,
            "description": self.description,
            "default_enabled": self.default_enabled,
            "rollout": self.rollout,
            "allowlist": sorted(self.allowlist),
            "denylist": sorted(self.denylist),
            "owner": self.owner,
            "archived": self.archived,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> FlagDefinition:
        """Build a definition from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Flag payload must be a mapping")

        def subjects(key: str) -> frozenset[str]:
            value = raw.get(key, ())
            if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
                raise ValueError(f"Flag {key} must be a sequence")
            return frozenset(str(item) for item in value)

        return cls(
            key=str(raw.get("key", "")),
            description=str(raw.get("description", "")),
            default_enabled=bool(raw.get("default_enabled", False)),
            rollout=as_int(raw.get("rollout"), 0),
            allowlist=subjects("allowlist"),
            denylist=subjects("denylist"),
            owner=str(raw.get("owner", "")),
            archived=bool(raw.get("archived", False)),
        )


@dataclass(frozen=True, slots=True)
class FlagEvaluation:
    """The resolved value of one flag for one subject."""

    key: str
    subject: str
    enabled: bool
    reason: FlagReason
    bucket: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "key", _require_flag_key(self.key))
        object.__setattr__(self, "subject", _require_subject(self.subject))
        object.__setattr__(self, "enabled", require_bool(self.enabled, "evaluation enabled"))
        object.__setattr__(self, "reason", FlagReason.parse(self.reason))
        object.__setattr__(
            self,
            "bucket",
            require_int(self.bucket, "evaluation bucket", minimum=0, maximum=99),
        )

    @property
    def explanation(self) -> str:
        """Return the reason's user-facing explanation."""
        return self.reason.explanation

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "key": self.key,
            "subject": self.subject,
            "enabled": self.enabled,
            "reason": self.reason.value,
            "bucket": self.bucket,
            "explanation": self.explanation,
        }


def evaluate_definition(definition: FlagDefinition, subject: str) -> FlagEvaluation:
    """Resolve one definition for one subject."""
    who = _require_subject(subject)
    bucket = rollout_bucket(definition.key, who)

    def result(enabled: bool, reason: FlagReason) -> FlagEvaluation:
        return FlagEvaluation(
            key=definition.key,
            subject=who,
            enabled=enabled,
            reason=reason,
            bucket=bucket,
        )

    if definition.archived:
        return result(False, FlagReason.DISABLED)
    if who in definition.denylist:
        return result(False, FlagReason.DENYLIST)
    if who in definition.allowlist:
        return result(True, FlagReason.ALLOWLIST)
    if definition.rollout <= 0:
        return result(definition.default_enabled, FlagReason.DEFAULT)
    if definition.fully_rolled_out:
        return result(True, FlagReason.ROLLOUT_FULL)
    if bucket < definition.rollout:
        return result(True, FlagReason.ROLLOUT_INCLUDED)
    return result(False, FlagReason.ROLLOUT_EXCLUDED)


@dataclass(frozen=True, slots=True)
class FlagSet:
    """An immutable collection of flag definitions keyed by flag key."""

    definitions: tuple[FlagDefinition, ...] = ()

    def __post_init__(self) -> None:
        definitions = tuple(self.definitions)
        if len(definitions) > MAX_FLAGS:
            raise ValueError(f"A flag set supports at most {MAX_FLAGS} flags")
        keys = [definition.key for definition in definitions]
        if len(keys) != len(set(keys)):
            raise ValueError("Flag keys must be unique")
        object.__setattr__(
            self,
            "definitions",
            tuple(sorted(definitions, key=lambda item: item.key)),
        )

    def __len__(self) -> int:
        """Return the number of flags."""
        return len(self.definitions)

    def __iter__(self) -> Iterator[FlagDefinition]:
        """Iterate definitions in key order."""
        return iter(self.definitions)

    def __contains__(self, key: object) -> bool:
        """Return whether a flag key is defined."""
        return isinstance(key, str) and any(item.key == key for item in self.definitions)

    def keys(self) -> tuple[str, ...]:
        """Return flag keys in stable order."""
        return tuple(definition.key for definition in self.definitions)

    def get(self, key: str) -> FlagDefinition | None:
        """Return a definition by key."""
        normalized = key.strip().casefold()
        return next(
            (item for item in self.definitions if item.key == normalized),
            None,
        )

    def require(self, key: str) -> FlagDefinition:
        """Return a definition by key or raise ``KeyError``."""
        definition = self.get(key)
        if definition is None:
            raise KeyError(f"Unknown feature flag: {key}")
        return definition

    def evaluate(self, key: str, subject: str) -> FlagEvaluation:
        """Resolve a flag for a subject."""
        return evaluate_definition(self.require(key), subject)

    def evaluate_all(self, subject: str) -> tuple[FlagEvaluation, ...]:
        """Resolve every flag for a subject in key order."""
        return tuple(evaluate_definition(item, subject) for item in self.definitions)

    def enabled_keys(self, subject: str) -> tuple[str, ...]:
        """Return the keys resolved to on for a subject."""
        return tuple(
            evaluation.key for evaluation in self.evaluate_all(subject) if evaluation.enabled
        )

    def with_definition(self, definition: FlagDefinition) -> FlagSet:
        """Return a copy with one definition added or replaced."""
        existing = tuple(item for item in self.definitions if item.key != definition.key)
        return FlagSet((*existing, definition))

    def without(self, key: str) -> FlagSet:
        """Return a copy without one flag."""
        normalized = key.strip().casefold()
        remaining = tuple(item for item in self.definitions if item.key != normalized)
        if len(remaining) == len(self.definitions):
            raise KeyError(f"Unknown feature flag: {key}")
        return FlagSet(remaining)

    def with_rollout(self, key: str, rollout: int) -> FlagSet:
        """Return a copy with one flag's rollout changed."""
        return self.with_definition(self.require(key).with_rollout(rollout))

    def validate(self) -> tuple[ValidationIssue, ...]:
        """Check flag-set invariants beyond construction."""
        issues: list[ValidationIssue] = []
        if not self.definitions:
            issues.append(
                ValidationIssue(
                    code="release.flags.empty_set",
                    message="The flag set has no definitions",
                    path="flags",
                )
            )
        owners = {item.owner for item in self.definitions if item.owner}
        for definition in self.definitions:
            if definition.archived and definition.rollout:
                issues.append(
                    ValidationIssue(
                        code="release.flags.archived_rollout",
                        message="Archived flags should not keep a rollout percentage",
                        path=definition.key,
                    )
                )
            if definition.owner and definition.owner not in owners:
                issues.append(
                    ValidationIssue(
                        code="release.flags.unknown_owner",
                        message=f"Owner {definition.owner} is not a known subject",
                        path=definition.key,
                    )
                )
        return tuple(issues)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"definitions": [definition.as_dict() for definition in self.definitions]}

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> FlagSet:
        """Build a flag set from a decoded mapping."""
        entries = raw.get("definitions", ()) if isinstance(raw, Mapping) else ()
        if isinstance(entries, (str, bytes)) or not isinstance(entries, Iterable):
            raise ValueError("Flag definitions must be a sequence")
        return cls(
            tuple(
                FlagDefinition.from_dict(entry) for entry in entries if isinstance(entry, Mapping)
            )
        )


DEFAULT_FLAGS: tuple[FlagDefinition, ...] = (
    FlagDefinition(
        key="release.polish",
        description="Show the release polish workspace.",
        default_enabled=True,
        rollout=100,
        owner="core-team",
    ),
    FlagDefinition(
        key="release.tour",
        description="Offer the onboarding tour on first run.",
        default_enabled=False,
        rollout=50,
        owner="ux-team",
    ),
    FlagDefinition(
        key="release.skeletons",
        description="Render skeleton placeholders while data loads.",
        default_enabled=True,
        rollout=25,
        owner="ux-team",
    ),
    FlagDefinition(
        key="release.experimental",
        description="Opt-in experimental release features.",
        default_enabled=False,
        rollout=0,
        allowlist=frozenset({"dogfood"}),
        owner="core-team",
    ),
)


def default_flag_set() -> FlagSet:
    """Build the flag set shipped with RedScribe."""
    return FlagSet(DEFAULT_FLAGS)


def bucket_distribution(flag_key: str, subjects: Iterable[str]) -> dict[int, int]:
    """Count subjects per bucket for a flag, useful for rollout sanity checks."""
    counts: dict[int, int] = {}
    for subject in subjects:
        bucket = rollout_bucket(flag_key, subject)
        counts[bucket] = counts.get(bucket, 0) + 1
    return dict(sorted(counts.items()))


def rollout_share(flag_key: str, subjects: Iterable[str], rollout: int) -> float:
    """Return the observed fraction of subjects inside a rollout."""
    who = tuple(subjects)
    if not who:
        return 0.0
    covered = sum(1 for subject in who if rollout_bucket(flag_key, subject) < rollout)
    return covered / len(who)


def changed_keys(before: FlagSet, after: FlagSet) -> tuple[str, ...]:
    """Return keys whose definition changed between two sets."""
    changed: list[str] = []
    for key in sorted(set(before.keys()) | set(after.keys())):
        if before.get(key) != after.get(key):
            changed.append(key)
    return tuple(changed)


def evaluation_table(evaluations: Iterable[FlagEvaluation]) -> tuple[tuple[str, str, str], ...]:
    """Render evaluations as ``(key, state, reason)`` rows."""
    return tuple(
        (
            evaluation.key,
            "on" if evaluation.enabled else "off",
            evaluation.reason.value,
        )
        for evaluation in evaluations
    )
