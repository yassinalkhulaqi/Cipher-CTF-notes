"""A tamper-evident audit log for security events.

Entries form a hash chain: every entry embeds the checksum of its predecessor,
so deleting or editing an entry breaks verification. Entry payloads are
restricted to bounded scalars and are scanned for secret material before they
are accepted, which keeps passphrases, tokens and recovery codes out of the log
by construction.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import Enum

from redscribe.v6.foundation.types import Severity, ValidationIssue, canonical_json
from redscribe.v6.security.scanning import DEFAULT_RULES, contains_secret
from redscribe.v6.security.types import (
    MAX_AUDIT_DETAILS,
    MAX_AUDIT_VALUE,
    AuditKind,
    count_by,
    issue,
)

_FORBIDDEN_KEY = re.compile(
    r"(?i)(passphrase|password|secret|token|recovery[_-]?code|api[_-]?key|private[_-]?key)"
)
_CHECKSUM = re.compile(r"^[0-9a-f]{64}$")
_SUBJECT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,95}$")

CODE_INVALID_DETAIL = "invalid_audit_detail"
CODE_SECRET_IN_DETAIL = "secret_in_audit_detail"
CODE_BROKEN_CHAIN = "broken_audit_chain"
CODE_INVALID_SEQUENCE = "invalid_audit_sequence"
CODE_INVALID_CHECKSUM = "invalid_audit_checksum"


def detail_value(value: object, key: str) -> str | int | bool:
    """Validate one audit detail value.

    Strings are length-bounded, scanned for secrets and rejected when the key
    names sensitive material. Numbers and booleans pass through unchanged.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        if len(value) > MAX_AUDIT_VALUE:
            raise ValueError(f"Audit detail '{key}' exceeds {MAX_AUDIT_VALUE} characters")
        if _FORBIDDEN_KEY.search(key):
            raise ValueError(f"Audit detail key is sensitive: {key}")
        if contains_secret(value, DEFAULT_RULES):
            raise ValueError(f"Audit detail '{key}' contains secret material")
        return value
    raise ValueError(f"Audit detail '{key}' must be a string, integer or boolean")


def normalize_details(details: Mapping[str, object] | None) -> dict[str, str | int | bool]:
    """Validate and normalize an audit detail mapping."""
    if details is None:
        return {}
    if not isinstance(details, Mapping):
        raise ValueError("Audit details must be a mapping")
    if len(details) > MAX_AUDIT_DETAILS:
        raise ValueError(f"Audit entries support at most {MAX_AUDIT_DETAILS} details")
    normalized: dict[str, str | int | bool] = {}
    for key in sorted(details):
        if not isinstance(key, str) or not key:
            raise ValueError("Audit detail keys must be non-empty strings")
        if len(key) > 48:
            raise ValueError("Audit detail keys must stay under 48 characters")
        normalized[key] = detail_value(details[key], key)
    return normalized


@dataclass(frozen=True, slots=True)
class AuditEntry:
    """One immutable link in the audit hash chain."""

    sequence: int
    kind: AuditKind
    subject: str = ""
    details: Mapping[str, str | int | bool] = field(default_factory=dict)
    severity: Severity = Severity.INFO
    previous: str = ""
    checksum: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.sequence, int) or self.sequence < 1:
            raise ValueError("Audit sequence must be a positive integer")
        object.__setattr__(self, "kind", AuditKind.parse(self.kind))
        object.__setattr__(self, "severity", Severity.parse(self.severity))
        if self.subject and not _SUBJECT.match(self.subject):
            raise ValueError(f"Invalid audit subject: {self.subject}")
        object.__setattr__(self, "details", normalize_details(self.details))
        if self.previous and not _CHECKSUM.match(self.previous):
            raise ValueError("Audit previous checksum must be 64 lowercase hex characters")
        expected = self.compute_checksum()
        if self.checksum and self.checksum != expected:
            raise ValueError("Audit checksum does not match the entry content")
        object.__setattr__(self, "checksum", expected)

    def compute_checksum(self) -> str:
        """Return the checksum over the content and the previous link."""
        payload = {
            "sequence": self.sequence,
            "kind": self.kind.value,
            "subject": self.subject,
            "details": dict(self.details),
            "severity": self.severity.value,
            "previous": self.previous,
        }
        return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()

    @property
    def fingerprint(self) -> str:
        """Return a short display fingerprint."""
        return self.checksum[:16]

    def verify(self) -> bool:
        """Return whether the stored checksum still matches the content."""
        return self.checksum == self.compute_checksum()

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "kind": self.kind.value,
            "subject": self.subject,
            "details": dict(self.details),
            "severity": self.severity.value,
            "previous": self.previous,
            "checksum": self.checksum,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> AuditEntry:
        """Rebuild an entry from a snapshot mapping."""
        details = raw.get("details", {})
        if not isinstance(details, Mapping):
            raise ValueError("Audit details must be a mapping")
        return cls(
            sequence=int(str(raw["sequence"])),
            kind=AuditKind.parse(str(raw["kind"])),
            subject=str(raw.get("subject", "")),
            details={str(key): value for key, value in details.items()},
            severity=Severity.parse(str(raw.get("severity", Severity.INFO.value))),
            previous=str(raw.get("previous", "")),
            checksum=str(raw.get("checksum", "")),
        )


@dataclass(frozen=True, slots=True)
class AuditDigest:
    """A compact deterministic summary of the audit chain."""

    count: int = 0
    by_kind: Mapping[str, int] = field(default_factory=dict)
    by_severity: Mapping[str, int] = field(default_factory=dict)
    first_sequence: int = 0
    last_sequence: int = 0
    head: str = ""

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "count": self.count,
            "by_kind": dict(sorted(self.by_kind.items())),
            "by_severity": dict(sorted(self.by_severity.items())),
            "first_sequence": self.first_sequence,
            "last_sequence": self.last_sequence,
            "head": self.head,
        }


class AuditLog:
    """An append-only, hash-chained log of security events."""

    def __init__(self, entries: Iterable[AuditEntry] = ()) -> None:
        self._entries: list[AuditEntry] = []
        for entry in entries:
            self.append_entry(entry)

    def __len__(self) -> int:
        """Return the number of entries."""
        return len(self._entries)

    @property
    def head(self) -> str:
        """Return the checksum of the last entry, or an empty string."""
        return self._entries[-1].checksum if self._entries else ""

    @property
    def last_sequence(self) -> int:
        """Return the last allocated sequence, or zero."""
        return self._entries[-1].sequence if self._entries else 0

    def entries(self) -> tuple[AuditEntry, ...]:
        """Return all entries in sequence order."""
        return tuple(self._entries)

    def append(
        self,
        kind: AuditKind | str,
        *,
        subject: str = "",
        details: Mapping[str, object] | None = None,
        severity: Severity | str = Severity.INFO,
    ) -> AuditEntry:
        """Append a new entry chained to the current head."""
        entry = AuditEntry(
            sequence=self.last_sequence + 1,
            kind=AuditKind.parse(kind),
            subject=subject,
            details=normalize_details(details),
            severity=Severity.parse(severity),
            previous=self.head,
        )
        self._entries.append(entry)
        return entry

    def append_entry(self, entry: AuditEntry) -> AuditEntry:
        """Append a pre-built entry, enforcing chain continuity."""
        expected = self.last_sequence + 1
        if entry.sequence != expected:
            raise ValueError(
                f"Audit entry sequence {entry.sequence} does not follow {expected - 1}"
            )
        if entry.previous != self.head:
            raise ValueError("Audit entry does not link to the current head")
        self._entries.append(entry)
        return entry

    def get(self, sequence: int) -> AuditEntry | None:
        """Return one entry by sequence."""
        for entry in self._entries:
            if entry.sequence == sequence:
                return entry
        return None

    def by_kind(self, kind: AuditKind | str) -> tuple[AuditEntry, ...]:
        """Return entries of one kind."""
        resolved = AuditKind.parse(kind)
        return tuple(entry for entry in self._entries if entry.kind is resolved)

    def query(
        self,
        *,
        kind: AuditKind | str | None = None,
        minimum: Severity | str | None = None,
        limit: int = 50,
    ) -> tuple[AuditEntry, ...]:
        """Return the newest entries matching filters, newest last."""
        if limit < 1:
            raise ValueError("Audit limit must be positive")
        resolved = None if kind is None else AuditKind.parse(kind)
        floor = None if minimum is None else Severity.parse(minimum)
        selected = [
            entry
            for entry in self._entries
            if (resolved is None or entry.kind is resolved)
            and (floor is None or entry.severity.dominates(floor))
        ]
        return tuple(selected[-limit:])

    def digest(self) -> AuditDigest:
        """Return aggregate counts and the chain head."""
        return AuditDigest(
            count=len(self._entries),
            by_kind=count_by(entry.kind.value for entry in self._entries),
            by_severity=count_by(entry.severity.value for entry in self._entries),
            first_sequence=self._entries[0].sequence if self._entries else 0,
            last_sequence=self.last_sequence,
            head=self.head,
        )

    def verify_chain(self) -> tuple[ValidationIssue, ...]:
        """Validate sequence continuity, linkage and per-entry checksums."""
        issues: list[ValidationIssue] = []
        previous = ""
        expected = 1
        for entry in self._entries:
            if entry.sequence != expected:
                issues.append(
                    issue(
                        CODE_INVALID_SEQUENCE,
                        f"Expected audit sequence {expected} but found {entry.sequence}",
                        str(entry.sequence),
                    )
                )
            if entry.previous != previous:
                issues.append(
                    issue(
                        CODE_BROKEN_CHAIN,
                        "Audit entry does not link to its predecessor",
                        str(entry.sequence),
                    )
                )
            if not entry.verify():
                issues.append(
                    issue(
                        CODE_INVALID_CHECKSUM,
                        "Audit entry checksum does not match its content",
                        str(entry.sequence),
                    )
                )
            previous = entry.checksum
            expected = entry.sequence + 1
        return tuple(issues)

    def is_valid(self) -> bool:
        """Return whether the whole chain verifies."""
        return not self.verify_chain()

    def snapshot(self) -> dict[str, object]:
        """Return a serializable snapshot with a digest."""
        entries = [entry.as_dict() for entry in self._entries]
        payload = {"entries": entries, "digest": self.digest().as_dict()}
        return {
            **payload,
            "checksum": hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest(),
        }

    def restore(self, payload: Mapping[str, object]) -> None:
        """Restore entries from a snapshot, validating the chain."""
        raw = payload.get("entries", ())
        if not isinstance(raw, (list, tuple)):
            raise ValueError("Audit snapshot entries must be a sequence")
        entries = [AuditEntry.from_dict(item) for item in raw if isinstance(item, Mapping)]
        if len(entries) != len(raw):
            raise ValueError("Audit snapshot contains invalid entries")
        restored = AuditLog(entries)
        problems = restored.verify_chain()
        if problems:
            raise ValueError(problems[0].message)
        self._entries = list(restored.entries())

    def clear(self) -> None:
        """Remove every entry."""
        self._entries.clear()


def audit_kind_names(kinds: Iterable[AuditKind]) -> tuple[str, ...]:
    """Return sorted wire values for a collection of kinds."""
    return tuple(sorted(kind.value for kind in kinds))


def is_audit_kind(value: object) -> bool:
    """Return whether a value parses as an audit kind."""
    if isinstance(value, AuditKind):
        return True
    if not isinstance(value, str):
        return False
    try:
        AuditKind.parse(value)
    except ValueError:
        return False
    return True


def severity_rank(severity: Severity | str) -> int:
    """Return the rank of a severity, accepting text."""
    return Severity.parse(severity).rank


def kind_counts(entries: Iterable[AuditEntry]) -> dict[str, int]:
    """Count entries by kind into a sorted mapping."""
    return count_by(entry.kind.value for entry in entries)


def enum_values(enum: type[Enum]) -> tuple[str, ...]:
    """Return sorted member values of an enum."""
    return tuple(sorted(str(member.value) for member in enum))
