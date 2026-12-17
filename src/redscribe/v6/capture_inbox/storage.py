"""In-memory storage for inbox items, duplicates and the audit trail.

The store owns three monotonic structures:

- a capture sequence that numbers every ingest attempt (duplicates included),
  from which item ids are derived as ``cap-<sequence:06d>``;
- a fingerprint index mapping canonical digests to the first stored item, so a
  repeated capture is recorded as a :class:`DuplicateRecord` instead of a new
  item;
- an append-only :class:`AuditLog` whose entries are numbered ``1..head``.

Nothing is time-based: snapshots serialize these counters and can be restored
into an identical state.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.capture_inbox.types import (
    API_VERSION,
    AuditAction,
    AuditEntry,
    CaptureItem,
    CaptureKind,
    DuplicateRecord,
    Fingerprint,
    IngestEntry,
    TriageAction,
    TriageState,
    ValidationIssue,
    checksum_value,
)
from redscribe.v6.capture_inbox.validation import (
    ValidationReport,
    validate_snapshot_payload,
)

MAX_AUDIT_ENTRIES = 100_000


class InboxStoreError(RuntimeError):
    """Raised when a store operation violates an invariant."""


@dataclass(slots=True)
class AuditLog:
    """An append-only, monotonically sequenced audit trail."""

    _entries: list[AuditEntry] = field(default_factory=list)

    def __len__(self) -> int:
        """Return the number of recorded entries."""
        return len(self._entries)

    @property
    def sequence(self) -> int:
        """Return the sequence of the newest entry, or zero when empty."""
        return self._entries[-1].sequence if self._entries else 0

    @property
    def head(self) -> AuditEntry | None:
        """Return the newest entry, if any."""
        return self._entries[-1] if self._entries else None

    def append(
        self,
        action: AuditAction | str,
        *,
        item_id: str = "",
        from_state: TriageState | None = None,
        to_state: TriageState | None = None,
        reason: str = "",
        detail: Mapping[str, str] | None = None,
    ) -> AuditEntry:
        """Append one entry with the next sequence number."""
        if len(self._entries) >= MAX_AUDIT_ENTRIES:
            raise InboxStoreError(f"Audit trail is full ({MAX_AUDIT_ENTRIES} entries)")
        entry = AuditEntry(
            sequence=self.sequence + 1,
            action=AuditAction.parse(action),
            item_id=item_id,
            from_state=from_state,
            to_state=to_state,
            reason=reason,
            detail={} if detail is None else dict(detail),
        )
        self._entries.append(entry)
        return entry

    def entries(
        self,
        *,
        since: int = 0,
        limit: int = 50,
        item_id: str = "",
    ) -> tuple[AuditEntry, ...]:
        """Return a page of entries after a sequence, optionally per item."""
        if since < 0:
            raise ValueError("Audit cursor cannot be negative")
        if limit < 1:
            raise ValueError("Audit limit must be positive")
        result: list[AuditEntry] = []
        for entry in self._entries:
            if entry.sequence <= since:
                continue
            if item_id and entry.item_id != item_id:
                continue
            result.append(entry)
            if len(result) >= limit:
                break
        return tuple(result)

    def by_item(self, item_id: str) -> tuple[AuditEntry, ...]:
        """Return every entry referencing an item."""
        return tuple(entry for entry in self._entries if entry.item_id == item_id)

    def by_action(self, action: AuditAction | str) -> tuple[AuditEntry, ...]:
        """Return every entry with an action."""
        resolved = AuditAction.parse(action)
        return tuple(entry for entry in self._entries if entry.action is resolved)

    def actions(self) -> dict[str, int]:
        """Count entries per action, key-sorted."""
        counts: dict[str, int] = {}
        for entry in self._entries:
            counts[entry.action.value] = counts.get(entry.action.value, 0) + 1
        return {key: counts[key] for key in sorted(counts)}

    def snapshot(self) -> dict[str, object]:
        """Return a serializable audit snapshot."""
        return {
            "entries": [entry.as_dict() for entry in self._entries],
            "head": self.sequence,
        }

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Replace the log from a snapshot."""
        raw = payload.get("entries", ())
        if isinstance(raw, (str, bytes)) or not isinstance(raw, Iterable):
            raise InboxStoreError("Audit entries must be a sequence")
        entries = [AuditEntry.from_dict(entry) for entry in raw]
        expected = list(range(1, len(entries) + 1))
        if [entry.sequence for entry in entries] != expected:
            raise InboxStoreError("Audit sequences must be contiguous from 1")
        head = payload.get("head", len(entries))
        if head != len(entries):
            raise InboxStoreError("Audit head does not match its entries")
        self._entries = entries

    def clear(self) -> None:
        """Drop every entry."""
        self._entries.clear()


class InboxStore:
    """Item storage with fingerprint de-duplication and an audit trail."""

    def __init__(self, audit: AuditLog | None = None) -> None:
        self._items: dict[str, CaptureItem] = {}
        self._order: list[str] = []
        self._fingerprints: dict[str, str] = {}
        self._duplicates: list[DuplicateRecord] = []
        self._sequence = 0
        self._audit = AuditLog() if audit is None else audit

    def __len__(self) -> int:
        """Return the number of stored items."""
        return len(self._items)

    @property
    def sequence(self) -> int:
        """Return the last ingest sequence."""
        return self._sequence

    @property
    def audit(self) -> AuditLog:
        """Return the audit log."""
        return self._audit

    @property
    def fingerprint_count(self) -> int:
        """Return the number of indexed fingerprints."""
        return len(self._fingerprints)

    def ingest(
        self,
        kind: CaptureKind | str,
        text: str,
        fingerprint: Fingerprint,
        *,
        score: int = 0,
        metadata: Mapping[str, str] | None = None,
        evidence: Iterable[str] = (),
        source: str = "",
        tags: Iterable[str] = (),
    ) -> IngestEntry:
        """Store a candidate or record it as a duplicate."""
        resolved = CaptureKind.parse(kind)
        if not isinstance(fingerprint, Fingerprint):
            raise ValueError("Ingest requires a Fingerprint")
        if fingerprint.kind is not resolved:
            raise ValueError("Fingerprint kind must match the ingested kind")
        self._sequence += 1
        sequence = self._sequence
        original = self._fingerprints.get(fingerprint.digest)
        if original is not None:
            self._duplicates.append(
                DuplicateRecord(
                    sequence=sequence,
                    fingerprint=fingerprint.digest,
                    kind=resolved,
                    text=text,
                    original_id=original,
                    source=source,
                )
            )
            self._audit.append(
                AuditAction.DUPLICATE,
                item_id=original,
                detail={"fingerprint": fingerprint.digest, "sequence": str(sequence)},
            )
            return IngestEntry(
                kind=resolved,
                text=text,
                fingerprint=fingerprint.digest,
                score=score,
                duplicate_of=original,
            )
        item = CaptureItem(
            id=f"cap-{sequence:06d}",
            kind=resolved,
            text=text,
            sequence=sequence,
            score=score,
            fingerprint=fingerprint.digest,
            source=source,
            tags=tuple(tags),
            evidence=tuple(evidence),
            metadata={} if metadata is None else dict(metadata),
        )
        self._items[item.id] = item
        self._order.append(item.id)
        self._fingerprints[fingerprint.digest] = item.id
        self._audit.append(
            AuditAction.CAPTURED,
            item_id=item.id,
            detail={"kind": resolved.value, "fingerprint": fingerprint.digest},
        )
        return IngestEntry(
            kind=resolved,
            text=item.text,
            fingerprint=fingerprint.digest,
            score=score,
            item_id=item.id,
        )

    def get(self, item_id: str) -> CaptureItem | None:
        """Return an item by id."""
        return self._items.get(item_id)

    def require(self, item_id: str) -> CaptureItem:
        """Return an item by id or raise ``KeyError``."""
        item = self.get(item_id)
        if item is None:
            raise KeyError(f"Unknown item: {item_id}")
        return item

    def list(self) -> tuple[CaptureItem, ...]:
        """Return every item in capture order."""
        return tuple(self._items[item_id] for item_id in self._order)

    def ids(self) -> tuple[str, ...]:
        """Return every item id in capture order."""
        return tuple(self._order)

    def by_kind(self, kind: CaptureKind | str) -> tuple[CaptureItem, ...]:
        """Return items of one kind in capture order."""
        resolved = CaptureKind.parse(kind)
        return tuple(item for item in self.list() if item.kind is resolved)

    def by_state(self, state: TriageState | str) -> tuple[CaptureItem, ...]:
        """Return items in one triage state in capture order."""
        resolved = TriageState.parse(state)
        return tuple(item for item in self.list() if item.state is resolved)

    def open_items(self) -> tuple[CaptureItem, ...]:
        """Return items that still need attention."""
        return tuple(item for item in self.list() if item.open)

    def set_state(
        self,
        item_id: str,
        state: TriageState | str,
        *,
        action: TriageAction | str,
        reason: str = "",
        detail: Mapping[str, str] | None = None,
    ) -> tuple[CaptureItem, AuditEntry]:
        """Apply a state change and append its audit entry."""
        item = self.require(item_id)
        resolved_action = TriageAction.parse(action)
        target = TriageState.parse(state)
        updated = item.with_state(target, snooze=target is TriageState.SNOOZED)
        self._items[item_id] = updated
        audit_action = (
            AuditAction.CONVERTED
            if resolved_action is TriageAction.CONVERT
            else AuditAction.TRIAGED
        )
        entry = self._audit.append(
            audit_action,
            item_id=item_id,
            from_state=item.state,
            to_state=target,
            reason=reason,
            detail={} if detail is None else dict(detail),
        )
        return updated, entry

    def record_batch(
        self,
        action: TriageAction | str,
        *,
        requested: int,
        applied: int,
        skipped: int,
    ) -> AuditEntry:
        """Append a summary entry for a batch operation."""
        return self._audit.append(
            AuditAction.BATCH,
            detail={
                "action": TriageAction.parse(action).value,
                "requested": str(requested),
                "applied": str(applied),
                "skipped": str(skipped),
            },
        )

    def record_template(self, template_id: str, *, replaced: bool) -> AuditEntry:
        """Append an entry for a template registration."""
        return self._audit.append(
            AuditAction.TEMPLATE_REGISTERED,
            detail={"template": template_id, "replaced": "true" if replaced else "false"},
        )

    def duplicates(self, item_id: str = "") -> tuple[DuplicateRecord, ...]:
        """Return duplicate records, optionally for one original item."""
        if not item_id:
            return tuple(self._duplicates)
        return tuple(record for record in self._duplicates if record.original_id == item_id)

    def duplicate_counts(self) -> dict[str, int]:
        """Count duplicates per original item id, key-sorted."""
        counts: dict[str, int] = {}
        for record in self._duplicates:
            counts[record.original_id] = counts.get(record.original_id, 0) + 1
        return {key: counts[key] for key in sorted(counts)}

    def fingerprint_index(self) -> dict[str, str]:
        """Return a copy of the fingerprint-to-item index."""
        return dict(self._fingerprints)

    def fingerprint_for(self, digest: str) -> str | None:
        """Return the original item id for a fingerprint digest."""
        return self._fingerprints.get(digest)

    def snapshot(self) -> dict[str, object]:
        """Return a fully serializable store snapshot."""
        payload: dict[str, object] = {
            "version": API_VERSION,
            "sequence": self._sequence,
            "items": [item.as_dict() for item in self.list()],
            "duplicates": [record.as_dict() for record in self._duplicates],
            "audit": self._audit.snapshot(),
        }
        return {**payload, "checksum": checksum_value(payload)}

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Restore the store from a snapshot after validating it."""
        if not isinstance(payload, Mapping):
            raise InboxStoreError("Snapshot must be a mapping")
        report = validate_snapshot_payload(payload)
        if not report.ok:
            first = report.first()
            raise InboxStoreError(first.message if first is not None else "Invalid snapshot")
        stored_checksum = str(payload.get("checksum", ""))
        content = {key: value for key, value in payload.items() if key != "checksum"}
        if stored_checksum and stored_checksum != checksum_value(content):
            raise InboxStoreError("Snapshot checksum does not match its content")
        items: dict[str, CaptureItem] = {}
        order: list[str] = []
        for entry in payload.get("items", ()):
            item = CaptureItem.from_dict(entry)
            if item.id in items:
                raise InboxStoreError(f"Duplicate item id in snapshot: {item.id}")
            items[item.id] = item
            order.append(item.id)
        duplicates = [DuplicateRecord.from_dict(entry) for entry in payload.get("duplicates", ())]
        audit = AuditLog()
        audit_payload = payload.get("audit", {})
        if not isinstance(audit_payload, Mapping):
            raise InboxStoreError("Audit snapshot must be a mapping")
        audit.restore(audit_payload)
        sequence = int(payload.get("sequence", 0))
        highest = max(
            [0, *(item.sequence for item in items.values()), *(d.sequence for d in duplicates)],
        )
        if sequence < highest:
            raise InboxStoreError("Snapshot sequence precedes its entries")
        fingerprints: dict[str, str] = {}
        for item in items.values():
            if item.fingerprint and item.fingerprint not in fingerprints:
                fingerprints[item.fingerprint] = item.id
        for record in duplicates:
            if record.original_id not in items:
                raise InboxStoreError(f"Duplicate references unknown item: {record.original_id}")
        self._items = items
        self._order = order
        self._duplicates = duplicates
        self._fingerprints = fingerprints
        self._sequence = sequence
        self._audit = audit
        self._audit.append(AuditAction.RESTORED, detail={"items": str(len(items))})

    def validate(self) -> tuple[ValidationIssue, ...]:
        """Validate identities, fingerprints, duplicates and audit continuity."""
        report = ValidationReport()
        seen_ids: set[str] = set()
        for item in self.list():
            if item.id in seen_ids:
                report.error("invalid_id", f"Duplicate item id: {item.id}", item.id)
            seen_ids.add(item.id)
            if item.id != f"cap-{item.sequence:06d}":
                report.error(
                    "invalid_sequence",
                    "Item id does not match its sequence",
                    item.id,
                )
            if item.fingerprint and self._fingerprints.get(item.fingerprint) != item.id:
                report.error(
                    "invalid_fingerprint",
                    "Fingerprint index does not point at the item",
                    item.id,
                )
        if set(self._order) != set(self._items) or len(self._order) != len(self._items):
            report.error("invalid_value", "Item order is inconsistent", "order")
        for record in self._duplicates:
            original = self._items.get(record.original_id)
            if original is None:
                report.error(
                    "invalid_id",
                    "Duplicate references an unknown item",
                    record.original_id,
                )
            elif original.fingerprint != record.fingerprint:
                report.error(
                    "invalid_fingerprint",
                    "Duplicate fingerprint differs from its original",
                    record.original_id,
                )
            if record.sequence > self._sequence:
                report.error(
                    "invalid_sequence",
                    "Duplicate sequence precedes the store sequence",
                    original.id if original is not None else record.original_id,
                )
        sequences = [entry.sequence for entry in self._audit.entries(limit=MAX_AUDIT_ENTRIES)]
        if sequences != list(range(1, len(sequences) + 1)):
            report.error("invalid_sequence", "Audit sequences are not contiguous", "audit")
        if any(item.sequence > self._sequence for item in self.list()):
            report.error(
                "invalid_sequence", "Item sequence precedes the store sequence", "sequence"
            )
        return report.issues

    def is_valid(self) -> bool:
        """Return whether the store passes its integrity checks."""
        return not self.validate()

    def clear(self) -> None:
        """Reset items, duplicates, fingerprints and audit history."""
        count = len(self._items)
        self._items.clear()
        self._order.clear()
        self._fingerprints.clear()
        self._duplicates.clear()
        self._sequence = 0
        self._audit.clear()
        self._audit.append(AuditAction.CLEARED, detail={"items": str(count)})
