"""Deterministic scope matching for authorized engagements.

Scope is the security boundary of an engagement, so this module treats it as a
closed, offline problem. It normalizes values and answers questions with plain
string and integer arithmetic: domain suffixes, exact hosts, inclusive IPv4
ranges and CIDR blocks, repository prefixes, and application names. There are no
DNS lookups, no sockets, and no network access of any kind, which keeps matches
reproducible in tests and safe to use while offline.

Exclusions always win over inclusions. A match carries the reason it matched so
the UI can show *why* a target was accepted, and overlap checks expose scope
statements that accidentally cover the same ground.
"""

from __future__ import annotations

import builtins
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

from .types import (
    Priority,
    ScopeEntry,
    ScopeKind,
    coerce_priority,
    coerce_scope_kind,
    format_tick,
    normalize_token,
    read_bool,
    read_int,
    read_str,
    read_str_tuple,
)

__all__ = [
    "CoverageReport",
    "OverlapResult",
    "RegistryChange",
    "ScopeMatch",
    "ScopeProbe",
    "ScopeRegistry",
    "candidate_kinds",
    "domain_matches",
    "int_to_ipv4",
    "ipv4_to_int",
    "match_repository",
    "normalize_application",
    "normalize_domain",
    "normalize_repository",
    "normalize_scope_value",
    "parse_ipv4_range",
    "scope_overlaps",
]

KNOWN_HOSTS: Final[frozenset[str]] = frozenset(
    {"github.com", "gitlab.com", "bitbucket.org", "codeberg.org"}
)

IPV4_MAX: Final[int] = 4294967295


def normalize_domain(value: str) -> str:
    """Reduce a URL or hostname to a bare lowercase domain."""
    candidate = value.strip().lower()
    if not candidate:
        return ""
    if "://" in candidate:
        candidate = candidate.split("://", 1)[1]
    candidate = candidate.split("/", 1)[0]
    candidate = candidate.split("?", 1)[0]
    candidate = candidate.split("#", 1)[0]
    candidate = candidate.split("@", 1)[-1]
    candidate = candidate.split(":", 1)[0]
    while candidate.startswith("*.") or candidate.startswith("."):
        candidate = candidate.lstrip("*.")
    candidate = candidate.rstrip(".")
    if not candidate:
        return ""
    parts = candidate.split(".")
    allowed = "abcdefghijklmnopqrstuvwxyz0123456789-"
    if any(not part or any(char not in allowed for char in part) for part in parts):
        return ""
    return candidate


def normalize_host(value: str) -> str:
    """Reduce a value to a bare host token."""
    domain = normalize_domain(value)
    if domain:
        return domain
    return normalize_token(value)


def ipv4_to_int(value: str) -> int | None:
    """Convert a dotted IPv4 address to its integer value."""
    parts = value.strip().split(".")
    if len(parts) != 4:
        return None
    number = 0
    for part in parts:
        if not part.isdigit():
            return None
        octet = int(part)
        if octet < 0 or octet > 255:
            return None
        number = (number << 8) | octet
    return number


def int_to_ipv4(number: int) -> str:
    """Convert an integer in the IPv4 space to dotted notation."""
    bounded = max(0, min(IPV4_MAX, number))
    return ".".join(str((bounded >> shift) & 255) for shift in (24, 16, 8, 0))


def parse_ipv4_range(value: str) -> tuple[int, int] | None:
    """Parse a single address, an inclusive range, or a CIDR block."""
    candidate = value.strip()
    if not candidate:
        return None
    if "/" in candidate:
        address, _, prefix_text = candidate.partition("/")
        first = ipv4_to_int(address)
        if first is None or not prefix_text.isdigit():
            return None
        prefix = int(prefix_text)
        if prefix < 0 or prefix > 32:
            return None
        if prefix == 0:
            return (0, IPV4_MAX)
        size = 1 << (32 - prefix)
        start = first & ~(size - 1)
        return (start, start + size - 1)
    if "-" in candidate:
        left, _, right = candidate.partition("-")
        first = ipv4_to_int(left)
        last = ipv4_to_int(right)
        if first is None or last is None:
            return None
        return (min(first, last), max(first, last))
    single = ipv4_to_int(candidate)
    if single is None:
        return None
    return (single, single)


def normalize_repository(value: str) -> str:
    """Reduce a repository URL or slug to an owner prefix or full slug."""
    candidate = value.strip().lower()
    if "://" in candidate:
        candidate = candidate.split("://", 1)[1]
    elif "@" in candidate and ":" in candidate:
        candidate = candidate.split("@", 1)[1].replace(":", "/", 1)
    candidate = candidate.split("?", 1)[0]
    candidate = candidate.split("#", 1)[0]
    candidate = candidate.removesuffix(".git")
    parts = [part for part in candidate.split("/") if part]
    if parts and parts[0] in KNOWN_HOSTS:
        parts = parts[1:]
    if not parts:
        return ""
    return "/".join(parts[:2])


def normalize_application(value: str) -> str:
    """Reduce an application name to a comparable slug."""
    return normalize_token(value)


def normalize_scope_value(kind: ScopeKind, value: str) -> str:
    """Normalize a scope value according to its kind."""
    resolved = ScopeKind.coerce(kind)
    if resolved in {ScopeKind.DOMAIN, ScopeKind.HOST}:
        return normalize_domain(value)
    if resolved in {ScopeKind.IP_RANGE, ScopeKind.NETWORK}:
        bounds = parse_ipv4_range(value)
        if bounds is not None:
            if bounds[0] == bounds[1]:
                return int_to_ipv4(bounds[0])
            return f"{int_to_ipv4(bounds[0])}-{int_to_ipv4(bounds[1])}"
        return value.strip().lower()
    if resolved == ScopeKind.REPOSITORY:
        return normalize_repository(value)
    return normalize_application(value)


def candidate_kinds(value: str) -> tuple[ScopeKind, ...]:
    """Return plausible scope kinds for a raw target value."""
    candidates: list[ScopeKind] = []
    bounds = parse_ipv4_range(value)
    if bounds is not None:
        candidates.append(ScopeKind.IP_RANGE)
    if "/" in value or ".git" in value or any(host in value for host in KNOWN_HOSTS):
        candidates.append(ScopeKind.REPOSITORY)
    normalized_domain = normalize_domain(value)
    if normalized_domain and "." in normalized_domain:
        candidates.append(ScopeKind.DOMAIN)
    if normalized_domain:
        candidates.append(ScopeKind.HOST)
    if not candidates:
        candidates.append(ScopeKind.APPLICATION)
    return tuple(dict.fromkeys(candidates))


def domain_matches(pattern: str, target: str) -> bool:
    """Return whether a target equals a domain pattern or is its subdomain."""
    first = normalize_domain(pattern)
    second = normalize_domain(target)
    if not first or not second:
        return False
    return second == first or second.endswith(f".{first}")


def match_repository(pattern: str, target: str) -> bool:
    """Return whether a target lives under a repository prefix."""
    first = normalize_repository(pattern)
    second = normalize_repository(target)
    if not first or not second:
        return False
    return second == first or second.startswith(f"{first}/")


def _range_contains(pattern: str, target: str) -> bool:
    bounds = parse_ipv4_range(pattern)
    point = ipv4_to_int(target)
    if bounds is None or point is None:
        return False
    return bounds[0] <= point <= bounds[1]


def _application_matches(pattern: str, target: str) -> bool:
    first = normalize_application(pattern)
    second = normalize_application(target)
    if not first or not second:
        return False
    return second == first or second.startswith(f"{first}-") or second.startswith(f"{first}_")


@dataclass(frozen=True, slots=True)
class ScopeMatch:
    """The result of asking whether a target is in scope."""

    matched: bool
    value: str
    entry_id: str = ""
    kind: ScopeKind = ScopeKind.HOST
    reason: str = "no matching scope entry"
    excluded: bool = False
    probes: tuple[str, ...] = ()

    @property
    def symbol(self) -> str:
        """Return a compact in-scope marker."""
        return "IN" if self.matched else "OUT"

    @property
    def label(self) -> str:
        """Return a one-line explanation of the match."""
        return f"{self.symbol} {self.value}: {self.reason}"

    def to_dict(self) -> dict[str, object]:
        """Serialize this match to a dictionary."""
        return {
            "matched": self.matched,
            "value": self.value,
            "entry_id": self.entry_id,
            "kind": self.kind.value,
            "reason": self.reason,
            "excluded": self.excluded,
            "probes": list(self.probes),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ScopeMatch:
        """Rebuild a match from a decoded dictionary."""
        return cls(
            matched=read_bool(raw.get("matched")),
            value=read_str(raw.get("value")),
            entry_id=read_str(raw.get("entry_id")),
            kind=coerce_scope_kind(raw.get("kind")),
            reason=read_str(raw.get("reason")),
            excluded=read_bool(raw.get("excluded")),
            probes=read_str_tuple(raw.get("probes")),
        )


@dataclass(frozen=True, slots=True)
class ScopeProbe:
    """One normalized target checked during a coverage report."""

    value: str
    matched: bool
    entry_id: str = ""
    kind: ScopeKind = ScopeKind.HOST
    reason: str = ""

    @property
    def label(self) -> str:
        """Return a compact description of the probe."""
        return f"{self.value} -> {self.reason}"

    def to_dict(self) -> dict[str, object]:
        """Serialize this probe to a dictionary."""
        return {
            "value": self.value,
            "matched": self.matched,
            "entry_id": self.entry_id,
            "kind": self.kind.value,
            "reason": self.reason,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ScopeProbe:
        """Rebuild a probe from a decoded dictionary."""
        return cls(
            value=read_str(raw.get("value")),
            matched=read_bool(raw.get("matched")),
            entry_id=read_str(raw.get("entry_id")),
            kind=coerce_scope_kind(raw.get("kind")),
            reason=read_str(raw.get("reason")),
        )


@dataclass(frozen=True, slots=True)
class OverlapResult:
    """A description of two scope entries that cover shared ground."""

    first_id: str
    second_id: str
    overlaps: bool
    kind: ScopeKind
    reason: str = ""

    @property
    def label(self) -> str:
        """Return a compact overlap description."""
        return f"{self.first_id} <-> {self.second_id}: {self.reason}"

    def to_dict(self) -> dict[str, object]:
        """Serialize this result to a dictionary."""
        return {
            "first_id": self.first_id,
            "second_id": self.second_id,
            "overlaps": self.overlaps,
            "kind": self.kind.value,
            "reason": self.reason,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> OverlapResult:
        """Rebuild an overlap result from a decoded dictionary."""
        return cls(
            first_id=read_str(raw.get("first_id")),
            second_id=read_str(raw.get("second_id")),
            overlaps=read_bool(raw.get("overlaps")),
            kind=coerce_scope_kind(raw.get("kind")),
            reason=read_str(raw.get("reason")),
        )


@dataclass(frozen=True, slots=True)
class CoverageReport:
    """Aggregate coverage statistics for a set of scope entries."""

    probes: tuple[ScopeProbe, ...] = ()
    counts_by_kind: Mapping[str, int] = field(default_factory=dict)
    duplicate_values: tuple[str, ...] = ()
    overlaps: tuple[OverlapResult, ...] = ()
    exclusions: int = 0
    generated_tick: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "counts_by_kind", dict(self.counts_by_kind))

    @property
    def probe_count(self) -> int:
        """Return the number of probes in the report."""
        return len(self.probes)

    @property
    def matched_count(self) -> int:
        """Return the number of probes that matched."""
        return sum(1 for item in self.probes if item.matched)

    @property
    def unmatched(self) -> tuple[ScopeProbe, ...]:
        """Return probes that did not match any entry."""
        return tuple(item for item in self.probes if not item.matched)

    @property
    def overlap_count(self) -> int:
        """Return the number of overlapping entry pairs."""
        return len(self.overlaps)

    @property
    def is_clean(self) -> bool:
        """Return whether there are no duplicates or overlaps."""
        return not self.duplicate_values and not self.overlaps

    def kind_count(self, kind: ScopeKind) -> int:
        """Return the number of entries of a given kind."""
        return self.counts_by_kind.get(ScopeKind.coerce(kind).value, 0)

    def to_dict(self) -> dict[str, object]:
        """Serialize this report to a dictionary."""
        return {
            "probes": [item.to_dict() for item in self.probes],
            "counts_by_kind": dict(self.counts_by_kind),
            "duplicate_values": list(self.duplicate_values),
            "overlaps": [item.to_dict() for item in self.overlaps],
            "exclusions": self.exclusions,
            "generated_tick": self.generated_tick,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> CoverageReport:
        """Rebuild a report from a decoded dictionary."""
        from .types import read_object_map

        return cls(
            probes=tuple(ScopeProbe.from_dict(item) for item in _records(raw.get("probes"))),
            counts_by_kind={
                key: read_int(value)
                for key, value in read_object_map(raw.get("counts_by_kind")).items()
            },
            duplicate_values=read_str_tuple(raw.get("duplicate_values")),
            overlaps=tuple(OverlapResult.from_dict(item) for item in _records(raw.get("overlaps"))),
            exclusions=read_int(raw.get("exclusions")),
            generated_tick=read_int(raw.get("generated_tick")),
        )


@dataclass(frozen=True, slots=True)
class RegistryChange:
    """An audit-ready description of a registry mutation."""

    action: str
    entry: ScopeEntry
    tick: int
    reason: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "action", normalize_token(self.action))
        object.__setattr__(self, "tick", max(0, self.tick))
        object.__setattr__(self, "reason", self.reason.strip())

    @property
    def label(self) -> str:
        """Return a one-line change description."""
        return f"{format_tick(self.tick)} {self.action} {self.entry.label}"

    def to_dict(self) -> dict[str, object]:
        """Serialize this change to a dictionary."""
        return {
            "action": self.action,
            "entry": self.entry.to_dict(),
            "tick": self.tick,
            "reason": self.reason,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> RegistryChange:
        """Rebuild a change from a decoded dictionary."""
        from .types import read_map

        return cls(
            action=read_str(raw.get("action")),
            entry=ScopeEntry.from_dict(read_map(raw.get("entry"))),
            tick=read_int(raw.get("tick")),
            reason=read_str(raw.get("reason")),
        )


def _records(value: object) -> tuple[Mapping[str, object], ...]:
    from .types import read_records

    return read_records(value)


def scope_overlaps(first: ScopeEntry, second: ScopeEntry) -> OverlapResult:
    """Determine whether two scope entries cover any of the same targets."""
    kind = first.kind if first.kind == second.kind else ScopeKind.HOST
    first_value = normalize_scope_value(first.kind, first.value)
    second_value = normalize_scope_value(second.kind, second.value)
    if not first_value or not second_value:
        return OverlapResult(first.id, second.id, False, kind, "empty scope value")
    if first.kind != second.kind:
        first_candidates = candidate_kinds(first.value)
        second_candidates = candidate_kinds(second.value)
        shared = set(first_candidates).intersection(second_candidates)
        if not shared:
            return OverlapResult(first.id, second.id, False, kind, "different target kinds")
        if ScopeKind.IP_RANGE in shared:
            left = parse_ipv4_range(first.value)
            right = parse_ipv4_range(second.value)
            if left and right:
                hit = left[0] <= right[1] and right[0] <= left[1]
                return OverlapResult(first.id, second.id, hit, ScopeKind.IP_RANGE, "address ranges")
        if ScopeKind.DOMAIN in shared and domain_matches(first_value, second_value):
            return OverlapResult(first.id, second.id, True, ScopeKind.DOMAIN, "domain suffix")
        return OverlapResult(first.id, second.id, False, kind, "no shared candidates")
    if first.kind in {ScopeKind.IP_RANGE, ScopeKind.NETWORK}:
        left = parse_ipv4_range(first.value)
        right = parse_ipv4_range(second.value)
        if left is None or right is None:
            return OverlapResult(first.id, second.id, False, kind, "invalid range")
        hit = left[0] <= right[1] and right[0] <= left[1]
        return OverlapResult(first.id, second.id, hit, kind, "address ranges")
    if first.kind == ScopeKind.DOMAIN:
        hit = domain_matches(first_value, second_value) or domain_matches(second_value, first_value)
        return OverlapResult(first.id, second.id, hit, kind, "domain suffix")
    if first.kind == ScopeKind.REPOSITORY:
        hit = match_repository(first_value, second_value) or match_repository(
            second_value, first_value
        )
        return OverlapResult(first.id, second.id, hit, kind, "repository prefix")
    if first.kind == ScopeKind.APPLICATION:
        hit = _application_matches(first_value, second_value) or _application_matches(
            second_value, first_value
        )
        return OverlapResult(first.id, second.id, hit, kind, "application slug")
    return OverlapResult(
        first.id, second.id, first_value == second_value, kind, "exact host equality"
    )


@dataclass(frozen=True, slots=True)
class ScopeRegistry:
    """An immutable registry of scope entries with offline matching."""

    _entries: Mapping[str, ScopeEntry] = field(default_factory=dict)

    def __post_init__(self) -> None:
        ordered = dict(sorted(self._entries.items(), key=lambda pair: pair[0]))
        object.__setattr__(self, "_entries", ordered)

    @classmethod
    def from_entries(cls, entries: Sequence[ScopeEntry]) -> ScopeRegistry:
        """Build a registry from a sequence of scope entries."""
        return cls({entry.id: entry for entry in entries})

    @property
    def count(self) -> int:
        """Return the number of registered entries."""
        return len(self._entries)

    @property
    def entries(self) -> tuple[ScopeEntry, ...]:
        """Return entries in stable identifier order."""
        return tuple(self._entries.values())

    @property
    def kinds(self) -> tuple[ScopeKind, ...]:
        """Return the distinct kinds present in the registry."""
        return tuple(dict.fromkeys(entry.kind for entry in self.entries))

    @property
    def exclusion_count(self) -> int:
        """Return the total number of exclusion patterns."""
        return sum(len(entry.excludes) for entry in self.entries)

    def list(self) -> tuple[ScopeEntry, ...]:
        """Return all scope entries."""
        return self.entries

    def get(self, scope_id: str) -> ScopeEntry | None:
        """Return one entry by identifier."""
        return self._entries.get(scope_id.strip())

    def has(self, scope_id: str) -> bool:
        """Return whether an identifier is registered."""
        return scope_id.strip() in self._entries

    def add(self, entry: ScopeEntry) -> ScopeRegistry:
        """Return a registry with one entry added or replaced."""
        updated = dict(self._entries)
        updated[entry.id] = entry
        return ScopeRegistry(updated)

    def remove(self, scope_id: str) -> ScopeRegistry:
        """Return a registry with one entry removed."""
        updated = dict(self._entries)
        updated.pop(scope_id.strip(), None)
        return ScopeRegistry(updated)

    def remove_entry(self, scope_id: str) -> tuple[ScopeRegistry, ScopeEntry | None]:
        """Return the reduced registry together with the removed entry."""
        removed = self.get(scope_id)
        return self.remove(scope_id), removed

    def filter_by_kind(self, kind: ScopeKind) -> tuple[ScopeEntry, ...]:
        """Return entries of a single kind."""
        resolved = ScopeKind.coerce(kind)
        return tuple(entry for entry in self.entries if entry.kind == resolved)

    def filter_by_priority(self, priority: Priority) -> tuple[ScopeEntry, ...]:
        """Return entries at or above a priority threshold."""
        threshold = coerce_priority(priority).weight
        return tuple(entry for entry in self.entries if entry.priority.weight >= threshold)

    def normalize(self, kind: ScopeKind, value: str) -> str:
        """Normalize a value using this registry's rules."""
        return normalize_scope_value(kind, value)

    def match_kind(self, value: str) -> ScopeKind:
        """Return the single most plausible kind for a raw value."""
        candidates = candidate_kinds(value)
        return candidates[0] if candidates else ScopeKind.APPLICATION

    def _entry_matches(self, entry: ScopeEntry, value: str) -> tuple[bool, str] | None:
        resolved = entry.kind
        normalized = normalize_scope_value(resolved, value)
        if not normalized:
            return None
        if resolved == ScopeKind.DOMAIN:
            if domain_matches(entry.value, value):
                return True, "domain suffix"
        elif resolved == ScopeKind.HOST:
            if normalize_host(entry.value) == normalize_host(value):
                return True, "exact host"
        elif resolved in {ScopeKind.IP_RANGE, ScopeKind.NETWORK}:
            if _range_contains(entry.value, value):
                return True, "ipv4 range"
        elif resolved == ScopeKind.REPOSITORY:
            if match_repository(entry.value, value):
                return True, "repository prefix"
        elif resolved == ScopeKind.APPLICATION and _application_matches(entry.value, value):
            return True, "application slug"
        for extra in entry.includes:
            extra_kind = self.match_kind(extra)
            if extra_kind == resolved and self._pattern_matches(extra_kind, extra, value):
                return True, "explicit include"
        return None

    def _pattern_matches(self, kind: ScopeKind, pattern: str, value: str) -> bool:
        if kind == ScopeKind.DOMAIN:
            return domain_matches(pattern, value)
        if kind == ScopeKind.HOST:
            return normalize_host(pattern) == normalize_host(value)
        if kind in {ScopeKind.IP_RANGE, ScopeKind.NETWORK}:
            return _range_contains(pattern, value)
        if kind == ScopeKind.REPOSITORY:
            return match_repository(pattern, value)
        return _application_matches(pattern, value)

    def is_excluded(self, entry: ScopeEntry, value: str) -> bool:
        """Return whether an entry's exclusions cover a value."""
        for excluded in entry.excludes:
            kind = self.match_kind(excluded)
            if self._pattern_matches(kind, excluded, value):
                return True
        return False

    def contains(self, value: str, kind_hint: ScopeKind | None = None) -> ScopeMatch:
        """Return a detailed match decision for a target value."""
        candidates: tuple[ScopeKind, ...]
        if kind_hint is None:
            candidates = candidate_kinds(value)
        else:
            resolved_hint = coerce_scope_kind(kind_hint)
            candidates = (resolved_hint, *candidate_kinds(value))
        probes: list[str] = []
        for kind in candidates:
            normalized = normalize_scope_value(kind, value)
            if normalized and normalized not in probes:
                probes.append(normalized)
        for entry in self.entries:
            match = self._entry_matches(entry, value)
            if match is None:
                continue
            if self.is_excluded(entry, value):
                return ScopeMatch(
                    False,
                    value,
                    entry.id,
                    entry.kind,
                    f"excluded by {entry.label}",
                    True,
                    tuple(probes),
                )
            return ScopeMatch(True, value, entry.id, entry.kind, match[1], False, tuple(probes))
        return ScopeMatch(
            False, value, "", candidates[0], "no matching scope entry", False, tuple(probes)
        )

    def matches(self, value: str, kind_hint: ScopeKind | None = None) -> bool:
        """Return a boolean in-scope decision."""
        return self.contains(value, kind_hint).matched

    def first_match(self, values: Sequence[str]) -> ScopeMatch:
        """Return the first in-scope decision from a sequence of targets."""
        for value in values:
            match = self.contains(value)
            if match.matched:
                return match
        return ScopeMatch(False, "", kind=ScopeKind.HOST, reason="no values supplied")

    def overlaps(self, first_id: str, second_id: str) -> OverlapResult | None:
        """Compare two registered entries for overlap."""
        first = self.get(first_id)
        second = self.get(second_id)
        if first is None or second is None:
            return None
        return scope_overlaps(first, second)

    def overlap_report(self) -> tuple[OverlapResult, ...]:
        """Return overlap results for every pair of registered entries."""
        results: list[OverlapResult] = []
        entries = self.entries
        for index, first in enumerate(entries):
            for second in entries[index + 1 :]:
                result = scope_overlaps(first, second)
                if result.overlaps:
                    results.append(result)
        return tuple(results)

    def duplicate_values(self) -> tuple[str, ...]:
        """Return normalized values that appear in more than one entry."""
        seen: dict[str, int] = {}
        for entry in self.entries:
            normalized = normalize_scope_value(entry.kind, entry.value)
            seen[normalized] = seen.get(normalized, 0) + 1
        return tuple(sorted(value for value, count in seen.items() if count > 1 and value))

    def probe_values(self, extra: Sequence[str] = ()) -> tuple[str, ...]:
        """Build a deterministic probe list from entries and extra values."""
        probes: list[str] = []
        for entry in self.entries:
            normalized = normalize_scope_value(entry.kind, entry.value)
            if normalized and normalized not in probes:
                probes.append(normalized)
            if entry.kind == ScopeKind.DOMAIN and normalized:
                child = f"host.{normalized}"
                if child not in probes:
                    probes.append(child)
        for value in extra:
            if value and value not in probes:
                probes.append(value)
        return tuple(probes)

    def coverage_report(self, extra_probes: Sequence[str] = (), tick: int = 0) -> CoverageReport:
        """Probe the registry and return aggregate coverage information."""
        probe_values = self.probe_values(extra_probes)
        probes = tuple(
            ScopeProbe(
                value,
                self.matches(value),
                self.contains(value).entry_id,
                self.match_kind(value),
                self.contains(value).reason,
            )
            for value in probe_values
        )
        counts: dict[str, int] = {}
        for entry in self.entries:
            key = entry.kind.value
            counts[key] = counts.get(key, 0) + 1
        return CoverageReport(
            probes=probes,
            counts_by_kind=counts,
            duplicate_values=self.duplicate_values(),
            overlaps=self.overlap_report(),
            exclusions=self.exclusion_count,
            generated_tick=max(0, tick),
        )

    def highest_priority(self) -> ScopeEntry | None:
        """Return the highest-priority entry, breaking ties by identifier."""
        if not self.entries:
            return None
        return min(self.entries, key=lambda entry: (-entry.priority.weight, entry.id))

    def summary(self) -> Mapping[str, str]:
        """Return a compact summary of the registry."""
        report = self.coverage_report()
        return {
            "entries": str(self.count),
            "kinds": ", ".join(item.value for item in self.kinds),
            "exclusions": str(self.exclusion_count),
            "overlaps": str(report.overlap_count),
            "last_probe_tick": format_tick(report.generated_tick),
        }

    def to_dict(self) -> builtins.list[dict[str, object]]:
        """Serialize all registry entries to a list of dictionaries."""
        return [entry.to_dict() for entry in self.entries]

    @classmethod
    def from_dict(cls, raw: Sequence[Mapping[str, object]]) -> ScopeRegistry:
        """Rebuild a registry from decoded entry dictionaries."""
        return cls.from_entries(tuple(ScopeEntry.from_dict(item) for item in raw))
