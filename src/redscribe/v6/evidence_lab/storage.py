"""Append-only custody storage and evidence bundle registry.

``CustodyLog`` is an immutable, hash-chained sequence of events: appending
returns a new log, and ``verify`` recomputes every link from the genesis value.
``EvidenceStore`` keeps one custody log plus a name-addressed bundle registry
and serializes both into a deterministic snapshot.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.evidence_lab.types import (
    GENESIS_CHAIN,
    BundleItem,
    CustodyAction,
    CustodyEvent,
    CustodyVerification,
    EvidenceBundle,
    ValidationIssue,
    canonical_json,
    sha256_hex,
)
from redscribe.v6.evidence_lab.validation import (
    ValidationReport,
    validate_actor,
    validate_bundle,
    validate_custody_log,
    validate_digest,
    validate_note,
)


class CustodyIntegrityError(RuntimeError):
    """Raised when a custody chain is structurally or cryptographically broken."""


def _issues_message(issues: Sequence[ValidationIssue]) -> str:
    first = issues[0] if issues else None
    return first.message if first is not None else "Invalid custody log"


@dataclass(frozen=True, slots=True)
class CustodyLog:
    """An immutable, hash-chained custody record."""

    events: tuple[CustodyEvent, ...] = ()

    def __post_init__(self) -> None:
        entries = tuple(self.events)
        object.__setattr__(self, "events", entries)
        expected = 1
        previous: CustodyEvent | None = None
        for event in entries:
            if not isinstance(event, CustodyEvent):
                raise CustodyIntegrityError("Custody entries must be CustodyEvent values")
            if event.sequence != expected:
                raise CustodyIntegrityError(
                    f"Non-contiguous custody sequence: expected {expected}, got {event.sequence}"
                )
            if not event.linked_to(previous):
                raise CustodyIntegrityError(
                    f"Custody event {event.sequence} does not link to its predecessor"
                )
            expected += 1
            previous = event

    @classmethod
    def empty(cls) -> CustodyLog:
        """Return the genesis log."""
        return cls()

    @classmethod
    def from_events(cls, events: Iterable[CustodyEvent]) -> CustodyLog:
        """Build a log from events, validating structure."""
        return cls(events=tuple(events))

    @property
    def size(self) -> int:
        """Return the number of recorded events."""
        return len(self.events)

    @property
    def is_empty(self) -> bool:
        """Return whether the log has no events."""
        return not self.events

    @property
    def head(self) -> str:
        """Return the chain digest of the last event (genesis when empty)."""
        return self.events[-1].chain if self.events else GENESIS_CHAIN

    @property
    def sequence(self) -> int:
        """Return the last recorded sequence (zero when empty)."""
        return self.events[-1].sequence if self.events else 0

    @property
    def last(self) -> CustodyEvent | None:
        """Return the most recent event."""
        return self.events[-1] if self.events else None

    def event(self, sequence: int) -> CustodyEvent | None:
        """Look up an event by sequence number."""
        for entry in self.events:
            if entry.sequence == sequence:
                return entry
        return None

    def append(
        self,
        actor: str,
        action: CustodyAction | str,
        digest: str,
        note: str = "",
    ) -> CustodyLog:
        """Append a new event and return the extended log."""
        report = ValidationReport()
        report.merge(validate_actor(actor))
        report.merge(validate_digest(digest))
        report.merge(validate_note(note))
        try:
            resolved = CustodyAction.parse(action)
        except ValueError as error:
            raise CustodyIntegrityError(str(error)) from error
        if not report.ok:
            raise CustodyIntegrityError(_issues_message(report.errors))
        draft = CustodyEvent(
            sequence=self.sequence + 1,
            actor=actor,
            action=resolved,
            digest=digest,
            note=note,
            previous=self.head,
        )
        return CustodyLog(events=(*self.events, draft.with_chain(draft.expected_chain())))

    def verify(self) -> CustodyVerification:
        """Recompute the chain and report the first broken link."""
        previous_chain = GENESIS_CHAIN
        for position, event in enumerate(self.events):
            if event.sequence != position + 1:
                return CustodyVerification(
                    ok=False,
                    checked=position,
                    broken_at=event.sequence,
                    reason=f"Unexpected sequence {event.sequence} at position {position + 1}",
                    head=previous_chain,
                )
            if event.previous != previous_chain:
                return CustodyVerification(
                    ok=False,
                    checked=position,
                    broken_at=event.sequence,
                    reason="Previous link does not match the prior chain digest",
                    head=previous_chain,
                )
            expected = event.expected_chain()
            if event.chain != expected:
                return CustodyVerification(
                    ok=False,
                    checked=position,
                    broken_at=event.sequence,
                    reason="Chain digest does not match the event content",
                    head=previous_chain,
                )
            previous_chain = event.chain
        return CustodyVerification(ok=True, checked=self.size, head=previous_chain)

    def require_valid(self) -> CustodyLog:
        """Return this log or raise when verification fails."""
        result = self.verify()
        if not result.ok:
            raise CustodyIntegrityError(result.reason)
        return self

    def by_action(self, action: CustodyAction | str) -> tuple[CustodyEvent, ...]:
        """Return every event for an action."""
        resolved = CustodyAction.parse(action)
        return tuple(entry for entry in self.events if entry.action is resolved)

    def by_actor(self, actor: str) -> tuple[CustodyEvent, ...]:
        """Return every event recorded by an actor."""
        normalized = actor.strip().casefold()
        return tuple(entry for entry in self.events if entry.actor.casefold() == normalized)

    def actors(self) -> tuple[str, ...]:
        """Return distinct actors in first-seen order."""
        seen: list[str] = []
        for entry in self.events:
            if entry.actor not in seen:
                seen.append(entry.actor)
        return tuple(seen)

    def digest(self) -> str:
        """Return the SHA-256 of the full canonical log."""
        return sha256_hex(canonical_json(self.as_dict()).encode("utf-8"))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"events": [entry.as_dict() for entry in self.events]}

    def to_json(self) -> str:
        """Serialize the log as canonical JSON."""
        return canonical_json(self.as_dict())

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> CustodyLog:
        """Decode and validate a custody log payload."""
        report = validate_custody_log(raw)
        if report.errors:
            raise CustodyIntegrityError(_issues_message(report.errors))
        entries = raw.get("events", [])
        if isinstance(entries, (str, bytes)) or not isinstance(entries, Sequence):
            raise CustodyIntegrityError("Custody events must be a sequence")
        events: list[CustodyEvent] = []
        for entry in entries:
            if not isinstance(entry, Mapping):
                raise CustodyIntegrityError("Custody event must be a mapping")
            events.append(
                CustodyEvent(
                    sequence=int(entry["sequence"]),
                    actor=str(entry["actor"]),
                    action=CustodyAction.parse(str(entry["action"])),
                    digest=str(entry["digest"]),
                    note=str(entry.get("note", "")),
                    previous=str(entry["previous"]),
                    chain=str(entry["chain"]),
                )
            )
        return cls(events=tuple(events))

    @classmethod
    def from_json(cls, text: str) -> CustodyLog:
        """Decode a log from JSON and verify its chain."""
        try:
            parsed: object = json.loads(text)
        except json.JSONDecodeError as error:
            raise CustodyIntegrityError(f"Invalid custody JSON: {error}") from error
        if not isinstance(parsed, Mapping):
            raise CustodyIntegrityError("Custody JSON must be an object")
        return cls.from_dict(parsed).require_valid()


@dataclass(slots=True)
class EvidenceStore:
    """A mutable registry of bundles guarded by an append-only custody log."""

    _custody: CustodyLog = field(default_factory=CustodyLog.empty)
    _bundles: dict[str, EvidenceBundle] = field(default_factory=dict)

    @property
    def custody(self) -> CustodyLog:
        """Return the current custody log."""
        return self._custody

    def record(
        self,
        actor: str,
        action: CustodyAction | str,
        digest: str,
        note: str = "",
    ) -> CustodyEvent:
        """Append a custody event and return it."""
        self._custody = self._custody.append(actor, action, digest, note)
        last = self._custody.last
        if last is None:  # pragma: no cover - append always yields an event
            raise CustodyIntegrityError("Custody append produced no event")
        return last

    def register(self, bundle: EvidenceBundle) -> EvidenceBundle:
        """Add or replace a bundle under its name."""
        if not isinstance(bundle, EvidenceBundle):
            raise CustodyIntegrityError("Only EvidenceBundle values can be registered")
        self._bundles[bundle.name] = bundle
        return bundle

    def bundle(self, name: str) -> EvidenceBundle | None:
        """Look up a bundle by name."""
        return self._bundles.get(name)

    def require(self, name: str) -> EvidenceBundle:
        """Look up a bundle or raise ``KeyError``."""
        if name not in self._bundles:
            raise KeyError(name)
        return self._bundles[name]

    def bundles(self) -> tuple[EvidenceBundle, ...]:
        """Return bundles sorted by name."""
        return tuple(self._bundles[name] for name in sorted(self._bundles))

    def names(self) -> tuple[str, ...]:
        """Return registered bundle names in sorted order."""
        return tuple(sorted(self._bundles))

    def verify(self) -> CustodyVerification:
        """Verify the custody chain."""
        return self._custody.verify()

    def snapshot(self) -> dict[str, object]:
        """Return a deterministic snapshot of the store."""
        return {
            "schema": 1,
            "custody": self._custody.as_dict(),
            "custody_digest": self._custody.digest(),
            "bundles": [
                {"name": bundle.name, "items": [item.as_dict() for item in bundle.items]}
                for bundle in self.bundles()
            ],
        }

    @classmethod
    def from_snapshot(cls, raw: Mapping[str, Any]) -> EvidenceStore:
        """Restore a store from a snapshot, verifying the custody chain."""
        if not isinstance(raw, Mapping):
            raise CustodyIntegrityError("Snapshot must be a mapping")
        custody_raw = raw.get("custody", {"events": []})
        if not isinstance(custody_raw, Mapping):
            raise CustodyIntegrityError("Snapshot custody must be a mapping")
        custody = CustodyLog.from_dict(custody_raw).require_valid()
        store = cls(_custody=custody)
        bundles_raw = raw.get("bundles", [])
        if isinstance(bundles_raw, (str, bytes)) or not isinstance(bundles_raw, Sequence):
            raise CustodyIntegrityError("Snapshot bundles must be a sequence")
        for entry in bundles_raw:
            report = validate_bundle(entry)
            if report.errors:
                raise CustodyIntegrityError(_issues_message(report.errors))
            if not isinstance(entry, Mapping):
                raise CustodyIntegrityError("Snapshot bundle must be a mapping")
            store.register(EvidenceBundle.from_dict(entry))
        expected = raw.get("custody_digest")
        if expected is not None and expected != custody.digest():
            raise CustodyIntegrityError("Snapshot custody digest does not match")
        return store

    def __len__(self) -> int:
        """Return the number of registered bundles."""
        return len(self._bundles)


def custody_from_items(
    actor: str,
    items: Iterable[tuple[str, bytes]],
    action: CustodyAction | str = CustodyAction.REGISTERED,
) -> CustodyLog:
    """Build a custody log registering a sequence of named buffers."""
    log = CustodyLog.empty()
    for name, data in items:
        log = log.append(
            actor=actor,
            action=action,
            digest=sha256_hex(data),
            note=f"registered {name} ({len(data)} bytes)",
        )
    return log


def bundle_items_by_name(bundle: EvidenceBundle) -> dict[str, BundleItem]:
    """Index bundle items by name."""
    return {item.name: item for item in bundle.items}
