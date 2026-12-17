"""Generic registries, command discovery and capability enforcement.

Registries keep insertion-independent ordering so the frontend and the CLI see
identical rankings for the same query. All queries return immutable tuples.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

from redscribe.v6.foundation.types import (
    Capability,
    ValidationIssue,
    capability_set,
)
from redscribe.v6.foundation.validation import (
    CODE_INVALID_VALUE,
    ValidationReport,
    validate_capability_values,
    validate_command_payload,
    validate_id_value,
)

T = TypeVar("T")

MAX_KEYWORDS = 24
MAX_QUERY_LENGTH = 200


@dataclass(frozen=True, slots=True)
class Registration(Generic[T]):
    """A keyed and grouped registry entry."""

    key: str
    value: T
    group: str = "default"
    priority: int = 0

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe description of the entry."""
        return {
            "key": self.key,
            "group": self.group,
            "priority": self.priority,
            "value": getattr(self.value, "id", ""),
        }


class Registry(Generic[T]):
    """A validated, deterministic registry of typed values."""

    def __init__(self) -> None:
        self._entries: dict[str, Registration[T]] = {}

    def __len__(self) -> int:
        """Return the number of registered values."""
        return len(self._entries)

    def __contains__(self, key: object) -> bool:
        """Return whether a key is registered."""
        return key in self._entries

    def register(
        self,
        key: str,
        value: T,
        *,
        group: str = "default",
        priority: int = 0,
    ) -> T:
        """Register a value, raising on duplicate keys."""
        if key in self._entries:
            raise ValueError(f"Already registered: {key}")
        report = self._validate_key(key)
        first = report.first()
        if first is not None:
            raise ValueError(first.message)
        self._entries[key] = Registration(key=key, value=value, group=group, priority=priority)
        return value

    def get(self, key: str) -> T | None:
        """Return a value by key, if present."""
        entry = self._entries.get(key)
        return None if entry is None else entry.value

    def require(self, key: str) -> T:
        """Return a value by key or raise."""
        entry = self._entries.get(key)
        if entry is None:
            raise KeyError(f"Not registered: {key}")
        return entry.value

    def all(self) -> tuple[T, ...]:
        """Return all values in stable display order."""
        return tuple(entry.value for entry in self._ordered())

    def entries(self) -> tuple[Registration[T], ...]:
        """Return all registrations in stable display order."""
        return self._ordered()

    def keys(self) -> tuple[str, ...]:
        """Return all keys in stable order."""
        return tuple(entry.key for entry in self._ordered())

    def groups(self) -> tuple[str, ...]:
        """Return the sorted set of group names."""
        return tuple(sorted({entry.group for entry in self._entries.values()}))

    def by_group(self, group: str) -> tuple[T, ...]:
        """Return values belonging to one group."""
        return tuple(entry.value for entry in self._ordered() if entry.group == group)

    def replace(self, key: str, value: T) -> T:
        """Replace an existing value while preserving its group and priority."""
        entry = self._entries.get(key)
        if entry is None:
            raise KeyError(f"Not registered: {key}")
        self._entries[key] = Registration(
            key=key,
            value=value,
            group=entry.group,
            priority=entry.priority,
        )
        return value

    def unregister(self, key: str) -> bool:
        """Remove a key, returning whether it existed."""
        if key not in self._entries:
            return False
        del self._entries[key]
        return True

    def clear(self) -> None:
        """Remove every registration."""
        self._entries.clear()

    def validate(self) -> tuple[ValidationIssue, ...]:
        """Return issues for malformed keys, groups and priorities."""
        report = ValidationReport()
        for entry in sorted(self._entries.values(), key=lambda item: item.key):
            report.merge(self._validate_key(entry.key))
            if not isinstance(entry.group, str) or not entry.group.strip():
                report.error(CODE_INVALID_VALUE, "Registry group cannot be blank", entry.key)
            if not isinstance(entry.priority, int) or isinstance(entry.priority, bool):
                report.error(CODE_INVALID_VALUE, "Registry priority must be an integer", entry.key)
            report.extend(self._validate_value(entry))
        return report.issues

    def snapshot(self) -> tuple[Registration[T], ...]:
        """Return an immutable snapshot of registrations."""
        return self._ordered()

    def restore(self, entries: Iterable[Registration[T]]) -> None:
        """Replace registrations from an immutable snapshot."""
        restored: dict[str, Registration[T]] = {}
        for entry in entries:
            if entry.key in restored:
                raise ValueError(f"Duplicate snapshot key: {entry.key}")
            restored[entry.key] = entry
        self._entries = restored

    def _ordered(self) -> tuple[Registration[T], ...]:
        """Return registrations sorted by group, priority and key."""
        return tuple(
            sorted(
                self._entries.values(),
                key=lambda entry: (entry.group, -entry.priority, entry.key),
            )
        )

    def _validate_key(self, key: str) -> ValidationReport:
        """Validate a registry key."""
        report = ValidationReport()
        report.extend(validate_id_value(key, "key"))
        return report

    def _validate_value(self, entry: Registration[T]) -> tuple[ValidationIssue, ...]:
        """Hook for subclasses that validate registered values."""
        return ()


@dataclass(frozen=True, slots=True)
class CommandSpec:
    """A command exposed to the palette, CLI and API."""

    id: str
    title: str
    category: str
    summary: str
    binding: str = ""
    keywords: tuple[str, ...] = ()
    requires: tuple[Capability, ...] = ()
    icon: str = ""
    priority: int = 0
    hidden: bool = False
    danger: bool = False

    def __post_init__(self) -> None:
        report = validate_command_payload(self.as_dict())
        if not report.ok:
            first = report.first()
            raise ValueError(first.message if first is not None else "Invalid command")
        object.__setattr__(self, "binding", normalize_binding(self.binding))
        object.__setattr__(
            self,
            "keywords",
            tuple(_normalize_keyword(word) for word in self.keywords),
        )
        object.__setattr__(
            self,
            "requires",
            tuple(sorted(capability_set(self.requires), key=lambda item: item.value)),
        )
        if len(set(self.keywords)) != len(self.keywords):
            raise ValueError("Command keywords must be unique")
        if len(self.keywords) > MAX_KEYWORDS:
            raise ValueError(f"Command supports at most {MAX_KEYWORDS} keywords")
        if not isinstance(self.hidden, bool) or not isinstance(self.danger, bool):
            raise ValueError("Command flags must be booleans")

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> CommandSpec:
        """Build a command from a decoded mapping."""
        for flag_name in ("hidden", "danger"):
            if flag_name in raw and not isinstance(raw[flag_name], bool):
                raise ValueError(f"Command flag {flag_name} must be a boolean")
        return cls(
            id=str(raw["id"]),
            title=str(raw["title"]),
            category=str(raw["category"]),
            summary=str(raw["summary"]),
            binding=str(raw.get("binding", "")),
            keywords=tuple(str(word) for word in raw.get("keywords", ())),
            requires=tuple(Capability.parse(cap) for cap in raw.get("requires", ())),
            icon=str(raw.get("icon", "")),
            priority=int(raw.get("priority", 0)),
            hidden=bool(raw.get("hidden", False)),
            danger=bool(raw.get("danger", False)),
        )

    @property
    def search_text(self) -> str:
        """Return the lowercased text used for fuzzy matching."""
        parts = (self.id, self.title, self.category, self.summary, *self.keywords)
        return " ".join(part.casefold() for part in parts if part)

    def matches_capabilities(self, available: Iterable[Capability | str]) -> bool:
        """Return whether a set of capabilities satisfies this command."""
        granted = capability_set(available)
        return all(capability in granted for capability in self.requires)

    def with_binding(self, binding: str) -> CommandSpec:
        """Return a copy with a different key binding."""
        return CommandSpec(
            id=self.id,
            title=self.title,
            category=self.category,
            summary=self.summary,
            binding=binding,
            keywords=self.keywords,
            requires=self.requires,
            icon=self.icon,
            priority=self.priority,
            hidden=self.hidden,
            danger=self.danger,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "title": self.title,
            "category": self.category,
            "summary": self.summary,
            "binding": self.binding,
            "keywords": list(self.keywords),
            "requires": [cap.value for cap in self.requires],
            "icon": self.icon,
            "priority": self.priority,
            "hidden": self.hidden,
            "danger": self.danger,
        }


@dataclass(frozen=True, slots=True)
class CommandMatch:
    """A scored command search result."""

    spec: CommandSpec
    score: int
    reasons: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "command": self.spec.as_dict(),
            "score": self.score,
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True, slots=True)
class CommandConflict:
    """Two commands competing for the same key binding."""

    binding: str
    first: str
    second: str

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"binding": self.binding, "first": self.first, "second": self.second}


@dataclass(frozen=True, slots=True)
class CommandResult:
    """The outcome of dispatching a command."""

    command_id: str
    status: str
    reason: str = ""
    data: object = None

    def __post_init__(self) -> None:
        if self.status not in {"ok", "denied", "missing", "ambiguous", "failed"}:
            raise ValueError(f"Unknown command result status: {self.status}")

    @property
    def ok(self) -> bool:
        """Return whether the command succeeded."""
        return self.status == "ok"

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "command_id": self.command_id,
            "status": self.status,
            "reason": self.reason,
            "data": self.data,
        }


def normalize_binding(raw: str) -> str:
    """Normalize a keyboard binding into a canonical modifier order."""
    if not raw.strip():
        return ""
    aliases = {
        "control": "ctrl",
        "command": "meta",
        "cmd": "meta",
        "option": "alt",
        "return": "enter",
        "esc": "escape",
        "spacebar": "space",
    }
    parts = [part.strip().casefold() for part in raw.split("+") if part.strip()]
    if not parts:
        return ""
    normalized = [aliases.get(part, part) for part in parts]
    modifiers = list(normalized[:-1])
    key = normalized[-1]
    if len(set(modifiers)) != len(modifiers):
        raise ValueError(f"Duplicate modifier in binding: {raw}")
    order = {"ctrl": 0, "alt": 1, "shift": 2, "meta": 3}
    modifiers.sort(key=lambda part: (order.get(part, 4), part))
    return "+".join([*modifiers, key])


def _normalize_keyword(raw: str) -> str:
    """Normalize a search keyword."""
    word = raw.strip().casefold().replace(" ", "-")
    word = "-".join(part for part in word.split("-") if part)
    if not word or len(word) > 64:
        raise ValueError(f"Invalid command keyword: {raw}")
    return word


def fuzzy_score(query: str, text: str) -> int:
    """Score a query against text using ordered subsequence matching."""
    needle = query.strip().casefold()
    haystack = text.strip().casefold()
    if not needle or not haystack:
        return 0
    if needle == haystack:
        return 100
    if haystack.startswith(needle):
        return 90
    if needle in haystack:
        return 70
    position = 0
    hits = 0
    gaps = 0
    for char in haystack:
        if position < len(needle) and char == needle[position]:
            position += 1
            hits += 1
        elif hits:
            gaps += 1
    if position < len(needle):
        return 0
    coverage = (hits * 100) // len(needle)
    return max(1, coverage - gaps)


class CommandRegistry(Registry[CommandSpec]):
    """A command catalog with deterministic fuzzy search."""

    def add(self, spec: CommandSpec) -> CommandSpec:
        """Register a command under its own id."""
        return self.register(spec.id, spec, group=spec.category, priority=spec.priority)

    def add_many(self, specs: Iterable[CommandSpec]) -> tuple[CommandSpec, ...]:
        """Register several commands."""
        return tuple(self.add(spec) for spec in specs)

    def by_binding(self, binding: str) -> tuple[CommandSpec, ...]:
        """Return commands with a normalized binding."""
        normalized = normalize_binding(binding)
        return tuple(
            entry.value
            for entry in self._ordered()
            if entry.value.binding == normalized and normalized
        )

    def by_category(self, category: str) -> tuple[CommandSpec, ...]:
        """Return commands in one category."""
        return self.by_group(category)

    def visible(self) -> tuple[CommandSpec, ...]:
        """Return commands that are not hidden."""
        return tuple(spec for spec in self.all() if not spec.hidden)

    def search(
        self,
        query: str,
        *,
        capabilities: Iterable[Capability | str] = (),
        limit: int = 10,
        include_hidden: bool = False,
    ) -> tuple[CommandMatch, ...]:
        """Return commands ranked against a query."""
        if limit < 1:
            raise ValueError("Search limit must be positive")
        if not isinstance(query, str) or len(query) > MAX_QUERY_LENGTH:
            raise ValueError(f"Query must be at most {MAX_QUERY_LENGTH} characters")
        granted = capability_set(capabilities)
        needle = query.strip().casefold()
        matches: list[CommandMatch] = []
        for spec in self.all():
            if spec.hidden and not include_hidden:
                continue
            if not spec.matches_capabilities(granted):
                continue
            score, reasons = self._score(spec, needle)
            if score > 0:
                matches.append(CommandMatch(spec=spec, score=score, reasons=reasons))
        matches.sort(
            key=lambda match: (
                -match.score,
                -match.spec.priority,
                match.spec.id,
            )
        )
        return tuple(matches[:limit])

    def _score(self, spec: CommandSpec, needle: str) -> tuple[int, tuple[str, ...]]:
        """Compute a command's score and human-readable reasons."""
        if not needle:
            return max(1, spec.priority), ("browse",)
        reasons: list[str] = []
        score = 0
        if spec.id.casefold() == needle:
            score += 120
            reasons.append("exact-id")
        if spec.title.casefold() == needle:
            score += 110
            reasons.append("exact-title")
        if spec.binding and spec.binding.casefold() == needle:
            score += 100
            reasons.append("binding")
        if spec.id.casefold().startswith(needle):
            score += 60
            reasons.append("id-prefix")
        for word in spec.keywords:
            if word == needle:
                score += 45
                reasons.append("keyword")
                break
            if word.startswith(needle):
                score += 25
                reasons.append("keyword-prefix")
                break
        partial = fuzzy_score(needle, spec.search_text)
        if partial:
            score += partial
            reasons.append("fuzzy")
        if spec.category.casefold() == needle:
            score += 20
            reasons.append("category")
        if score:
            score += min(max(spec.priority, -20), 20)
        return score, tuple(dict.fromkeys(reasons))

    def resolve(
        self,
        query: str,
        *,
        capabilities: Iterable[Capability | str] = (),
    ) -> CommandSpec | None:
        """Resolve a query to one command, requiring a decisive match."""
        normalized = query.strip()
        exact = self.get(normalized)
        if exact is not None and exact.matches_capabilities(capabilities):
            return exact
        for spec in self.by_binding(normalized):
            if spec.matches_capabilities(capabilities):
                return spec
        matches = self.search(query, capabilities=capabilities, limit=2)
        if not matches:
            return None
        best = matches[0]
        if len(matches) > 1 and matches[1].score == best.score:
            return None
        if best.score < 40:
            return None
        return best.spec

    def conflicts(self) -> tuple[CommandConflict, ...]:
        """Return all pairs of commands sharing a binding."""
        grouped: dict[str, list[str]] = defaultdict(list)
        for spec in self.all():
            if spec.binding:
                grouped[spec.binding].append(spec.id)
        conflicts: list[CommandConflict] = []
        for binding in sorted(grouped):
            keys = sorted(grouped[binding])
            for position in range(1, len(keys)):
                conflicts.append(CommandConflict(binding, keys[0], keys[position]))
        return tuple(conflicts)

    def dispatch(
        self,
        query: str,
        capabilities: Iterable[Capability | str],
        executor: Callable[[CommandSpec, Mapping[str, Any]], object],
        params: Mapping[str, Any] | None = None,
    ) -> CommandResult:
        """Resolve and execute a command with capability enforcement."""
        spec = self.get(query.strip()) or self.resolve(query)
        if spec is None:
            return CommandResult(command_id=query, status="missing", reason="No matching command")
        if not spec.matches_capabilities(capabilities):
            return CommandResult(
                command_id=spec.id,
                status="denied",
                reason="Missing required capability",
            )
        try:
            data = executor(spec, {} if params is None else dict(params))
        except Exception as error:
            return CommandResult(
                command_id=spec.id,
                status="failed",
                reason=f"{type(error).__name__}: {error}",
            )
        return CommandResult(command_id=spec.id, status="ok", data=data)

    def _validate_value(self, entry: Registration[CommandSpec]) -> tuple[ValidationIssue, ...]:
        """Validate a registered command."""
        report = ValidationReport()
        if entry.value.id != entry.key:
            report.error(CODE_INVALID_VALUE, "Command key must match its id", entry.key)
        report.merge(validate_command_payload(entry.value.as_dict(), entry.key))
        return report.issues


class CapabilityRegistry:
    """Role-to-capability grants with strict requirement checks."""

    def __init__(self) -> None:
        self._grants: dict[str, frozenset[Capability]] = {}

    def __len__(self) -> int:
        """Return the number of roles with grants."""
        return len(self._grants)

    def register_role(
        self,
        role: str,
        capabilities: Iterable[Capability | str] = (),
    ) -> frozenset[Capability]:
        """Create or replace a role's grants."""
        validated = capability_set(capabilities)
        self._grants[role] = validated
        return validated

    def grant(self, role: str, capability: Capability | str) -> frozenset[Capability]:
        """Add one capability to a role."""
        validated = Capability.parse(capability)
        updated = set(self._grants.get(role, frozenset()))
        updated.add(validated)
        self._grants[role] = frozenset(updated)
        return self._grants[role]

    def revoke(self, role: str, capability: Capability | str) -> bool:
        """Remove one capability from a role."""
        if role not in self._grants:
            return False
        validated = Capability.parse(capability)
        updated = set(self._grants[role])
        if validated not in updated:
            return False
        updated.remove(validated)
        self._grants[role] = frozenset(updated)
        return True

    def capabilities(self, role: str) -> frozenset[Capability]:
        """Return the capabilities granted to a role."""
        return self._grants.get(role, frozenset())

    def has(self, role: str, capability: Capability | str) -> bool:
        """Return whether a role holds one capability."""
        return Capability.parse(capability) in self.capabilities(role)

    def require(
        self,
        role: str,
        required: Iterable[Capability | str],
    ) -> tuple[ValidationIssue, ...]:
        """Return issues for capabilities missing from a role."""
        granted = self.capabilities(role)
        return tuple(
            ValidationIssue(
                code="missing_capability",
                message=f"Role {role} lacks {Capability.parse(capability).value}",
                path="requires",
            )
            for capability in required
            if Capability.parse(capability) not in granted
        )

    def allows(self, role: str, spec: CommandSpec) -> bool:
        """Return whether a role may execute a command."""
        return not self.require(role, spec.requires)

    def roles(self) -> tuple[str, ...]:
        """Return roles in stable order."""
        return tuple(sorted(self._grants))

    def unregister_role(self, role: str) -> bool:
        """Remove a role, returning whether it existed."""
        if role not in self._grants:
            return False
        del self._grants[role]
        return True

    def clear(self) -> None:
        """Remove every grant."""
        self._grants.clear()

    def validate(self) -> tuple[ValidationIssue, ...]:
        """Validate registered roles and capability sets."""
        report = ValidationReport()
        for role in self.roles():
            report.extend(validate_id_value(role, "role"))
            report.extend(validate_capability_values(tuple(self._grants[role]), f"roles.{role}"))
        return report.issues

    def snapshot(self) -> dict[str, tuple[str, ...]]:
        """Return a serializable snapshot of grants."""
        return {
            role: tuple(
                cap.value for cap in sorted(self._grants[role], key=lambda item: item.value)
            )
            for role in self.roles()
        }

    def restore(self, payload: Mapping[str, Sequence[str]]) -> None:
        """Replace grants from a snapshot mapping."""
        restored: dict[str, frozenset[Capability]] = {}
        for role, entries in payload.items():
            restored[role] = frozenset(Capability.parse(entry) for entry in entries)
        self._grants = restored


def command_payload(spec: CommandSpec, *, include_hidden: bool = True) -> dict[str, object]:
    """Render a command for API responses."""
    payload = spec.as_dict()
    if not include_hidden:
        payload.pop("hidden", None)
    return payload


def rank_commands(matches: Sequence[CommandMatch]) -> tuple[CommandMatch, ...]:
    """Sort command matches by score, priority and identity."""
    return tuple(
        sorted(
            matches,
            key=lambda match: (-match.score, -match.spec.priority, match.spec.id),
        )
    )
