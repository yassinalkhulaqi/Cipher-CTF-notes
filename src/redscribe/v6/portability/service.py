"""Portability operations: export, import, restore planning, merge, snapshots.

The module-level functions are pure over their inputs and are what the tests
exercise directly; :class:`PortabilityService` wraps them around a working
vault, a snapshot store and a monotonic audit log so the API layer has a single
entry point.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from redscribe.v6.foundation.types import canonical_json
from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.portability.storage import (
    DocumentVault,
    SnapshotStore,
    archive_matches_vault,
    decode_archive,
    encode_archive,
    migrate_payload,
    unique_path,
    vaults_equivalent,
)
from redscribe.v6.portability.types import (
    DEFAULT_COLLECTION,
    VAULT_SCHEMA,
    Archive,
    ArchiveDocument,
    ArchiveIntegrityError,
    DiffKind,
    DuplicatePolicy,
    ExportOptions,
    ImportOptions,
    ImportResult,
    LocalDocument,
    MergeConflict,
    MergeResult,
    MergeStrategy,
    MigrationOutcome,
    PortabilityError,
    PortabilityEvent,
    ResolutionStrategy,
    RestoreEntry,
    RestoreOutcome,
    RestorePlan,
    RestorePolicy,
    RetentionPolicy,
    SnapshotRecord,
    body_digest,
    render_schema,
)
from redscribe.v6.portability.validation import (
    check_schema_compatibility,
    redact_body,
    validate_export_selection,
    validate_merge_result,
    validate_restore_plan,
    verify_archive,
)

MAX_AUDIT_EVENTS = 500


def _first_message(report: ValidationReport, fallback: str) -> str:
    """Return the first issue message of a report."""
    first = report.first()
    return fallback if first is None else first.message


def _coerce_archive(value: Archive | str) -> Archive:
    """Accept an archive object or its canonical JSON text."""
    if isinstance(value, Archive):
        return value
    return decode_archive(value)


def import_into_vault(
    archive: Archive,
    vault: DocumentVault,
    options: ImportOptions | None = None,
) -> ImportResult:
    """Validate an archive and import it with a duplicate policy.

    The archive is verified before anything is written, so a corrupted or
    schema-incompatible archive never partially mutates the vault. Duplicate
    paths whose content differs are governed by ``options.duplicates``;
    identical documents are always skipped.
    """
    active = ImportOptions() if options is None else options
    report = verify_archive(archive)
    report.merge(
        check_schema_compatibility(
            archive.manifest.schema,
            allow_upgrade=active.allow_schema_upgrade,
        )
    )
    if report.errors:
        raise ArchiveIntegrityError(
            _first_message(report, "Archive failed verification"),
            details={"issues": [issue.as_dict() for issue in report.issues]},
        )
    duplicates = [
        entry.path
        for entry in archive.manifest.entries
        if (local := vault.get(entry.path)) is not None and local.sha256 != entry.sha256
    ]
    if duplicates and active.duplicates is DuplicatePolicy.ERROR:
        raise PortabilityError(
            f"Import would overwrite {len(duplicates)} existing documents",
            code="duplicate_document",
            details={"paths": duplicates},
        )
    imported: list[str] = []
    skipped: list[str] = []
    overwritten: list[str] = []
    renamed: dict[str, str] = {}
    for entry in archive.manifest.entries:
        document = archive.get(entry.path)
        if document is None:
            raise ArchiveIntegrityError(f"Archive entry has no document: {entry.path}")
        local = vault.get(entry.path)
        if local is None:
            vault.put(
                entry.path,
                document.body,
                collection=entry.collection,
                revision=entry.revision,
            )
            imported.append(entry.path)
        elif local.sha256 == entry.sha256 or active.duplicates is DuplicatePolicy.SKIP:
            skipped.append(entry.path)
        elif active.duplicates is DuplicatePolicy.OVERWRITE:
            vault.put(entry.path, document.body, collection=entry.collection)
            overwritten.append(entry.path)
        else:
            target = unique_path(entry.path, vault.paths())
            vault.put(
                target,
                document.body,
                collection=entry.collection,
                revision=entry.revision,
            )
            renamed[entry.path] = target
    return ImportResult(
        imported=tuple(imported),
        skipped=tuple(skipped),
        overwritten=tuple(overwritten),
        renamed=renamed,
        issues=report.issues,
        checksum=archive.checksum,
    )


def diff_vault(
    archive: Archive,
    local: DocumentVault | Mapping[str, LocalDocument],
    policy: RestorePolicy | None = None,
) -> RestorePlan:
    """Build a dry-run restore plan between an archive and the local vault.

    Classification is deterministic and revision-aware:

    * ``added`` / ``removed`` when a path exists on one side only;
    * ``unchanged`` when both digests match;
    * ``changed`` when the archive revision is newer, so the archive is a safe
      fast-forward;
    * ``conflict`` when local edits are at least as new, so a human must pick.
    """
    active = RestorePolicy() if policy is None else policy
    local_map = local.as_mapping() if isinstance(local, DocumentVault) else dict(local)
    archive_map = archive.documents_by_path()
    entries: list[RestoreEntry] = []
    for path in sorted(set(local_map) | set(archive_map)):
        local_document = local_map.get(path)
        archive_document = archive_map.get(path)
        manifest_entry = archive.entry(path)
        collection = (
            manifest_entry.collection
            if manifest_entry is not None
            else local_document.collection
            if local_document is not None
            else DEFAULT_COLLECTION
        )
        archive_revision = 0 if manifest_entry is None else manifest_entry.revision
        if local_document is None:
            kind = DiffKind.ADDED
        elif archive_document is None:
            kind = DiffKind.REMOVED
        elif local_document.sha256 == archive_document.sha256:
            kind = DiffKind.UNCHANGED
        elif archive_revision > local_document.revision:
            kind = DiffKind.CHANGED
        else:
            kind = DiffKind.CONFLICT
        entries.append(
            RestoreEntry(
                path=path,
                kind=kind,
                collection=collection,
                local_sha256="" if local_document is None else local_document.sha256,
                archive_sha256="" if archive_document is None else archive_document.sha256,
                local_revision=0 if local_document is None else local_document.revision,
                archive_revision=archive_revision,
            )
        )
    return RestorePlan(entries=tuple(entries), policy=active, schema=archive.manifest.schema)


def apply_restore_plan(
    plan: RestorePlan,
    archive: Archive,
    local: DocumentVault,
) -> RestoreOutcome:
    """Apply a validated plan and return the resulting documents.

    The vault is only replaced at the end, so an error mid-plan leaves the
    caller's vault untouched. Conflicts use their explicit resolution, falling
    back to the plan policy default only when a caller pre-resolved them.
    """
    report = validate_restore_plan(plan)
    if not report.ok:
        raise PortabilityError(
            _first_message(report, "Restore plan is not applicable"),
            code="invalid_plan",
            details={"issues": [issue.as_dict() for issue in report.issues]},
        )
    working = DocumentVault(local.list())
    applied: list[str] = []
    kept: list[str] = []
    removed: list[str] = []
    renamed: dict[str, str] = {}
    for entry in plan.entries:
        archive_document = archive.get(entry.path)
        if entry.kind is DiffKind.ADDED:
            if archive_document is None:
                raise ArchiveIntegrityError(f"Added path missing from archive: {entry.path}")
            working.put(
                entry.path,
                archive_document.body,
                collection=entry.collection,
                revision=entry.archive_revision,
            )
            applied.append(entry.path)
        elif entry.kind is DiffKind.REMOVED:
            if plan.policy.delete_extra and working.remove(entry.path):
                removed.append(entry.path)
            else:
                kept.append(entry.path)
        elif entry.kind is DiffKind.CHANGED:
            if archive_document is None:
                raise ArchiveIntegrityError(f"Changed path missing from archive: {entry.path}")
            working.put(entry.path, archive_document.body, collection=entry.collection)
            applied.append(entry.path)
        elif entry.kind is DiffKind.UNCHANGED:
            kept.append(entry.path)
        else:
            strategy = entry.resolution or plan.policy.default_strategy
            if strategy is ResolutionStrategy.KEEP_LOCAL:
                kept.append(entry.path)
            elif strategy is ResolutionStrategy.KEEP_ARCHIVE:
                if archive_document is None:
                    raise ArchiveIntegrityError(f"Conflict path missing from archive: {entry.path}")
                working.put(entry.path, archive_document.body, collection=entry.collection)
                applied.append(entry.path)
            else:
                if archive_document is None:
                    raise ArchiveIntegrityError(f"Conflict path missing from archive: {entry.path}")
                target = entry.target_path
                if target == entry.path or target in working.paths():
                    target = unique_path(
                        entry.path,
                        working.paths(),
                        suffix=plan.policy.rename_suffix,
                    )
                working.put(
                    target,
                    archive_document.body,
                    collection=entry.collection,
                    revision=entry.archive_revision,
                )
                renamed[entry.path] = target
                kept.append(entry.path)
    local.replace_all(working.list())
    return RestoreOutcome(
        documents=working.list(),
        applied=tuple(applied),
        kept=tuple(kept),
        removed=tuple(removed),
        renamed=renamed,
    )


def merge_archives(
    left: Archive,
    right: Archive,
    *,
    strategy: MergeStrategy | str = MergeStrategy.KEEP_BOTH,
    label: str = "",
) -> MergeResult:
    """Merge two archives, recording every divergent path deterministically.

    Paths present on one side only are copied. Identical documents collapse to
    one. Divergent documents become a :class:`MergeConflict`; the strategy
    decides whether the left copy wins, the right copy wins, or both survive
    under distinct paths.
    """
    active = MergeStrategy.parse(strategy)
    left_documents = left.documents_by_path()
    right_documents = right.documents_by_path()
    left_entries = left.entries_by_path()
    right_entries = right.entries_by_path()
    reserved = set(left_documents) | set(right_documents)
    taken: set[str] = set()
    documents: list[ArchiveDocument] = []
    collections: dict[str, str] = {}
    revisions: dict[str, int] = {}
    conflicts: list[MergeConflict] = []

    def place(path: str, document: ArchiveDocument, collection: str, revision: int) -> str:
        target = path
        if target in taken:
            target = unique_path(path, taken | reserved)
        taken.add(target)
        documents.append(ArchiveDocument(path=target, body=document.body))
        collections[target] = collection
        revisions[target] = revision
        return target

    for path in sorted(reserved):
        left_document = left_documents.get(path)
        right_document = right_documents.get(path)
        left_entry = left_entries.get(path)
        right_entry = right_entries.get(path)
        if left_document is not None and right_document is not None:
            if left_document.sha256 == right_document.sha256:
                source = left_entry or right_entry
                place(
                    path,
                    left_document,
                    DEFAULT_COLLECTION if source is None else source.collection,
                    1 if source is None else source.revision,
                )
                continue
            left_collection = DEFAULT_COLLECTION if left_entry is None else left_entry.collection
            right_collection = DEFAULT_COLLECTION if right_entry is None else right_entry.collection
            left_revision = 1 if left_entry is None else left_entry.revision
            right_revision = 1 if right_entry is None else right_entry.revision
            if active is MergeStrategy.PREFER_LEFT:
                place(path, left_document, left_collection, left_revision)
                conflicts.append(
                    MergeConflict(
                        path=path,
                        left_sha256=left_document.sha256,
                        right_sha256=right_document.sha256,
                        resolution=active,
                        left_path=path,
                        right_path="",
                    )
                )
            elif active is MergeStrategy.PREFER_RIGHT:
                place(path, right_document, right_collection, right_revision)
                conflicts.append(
                    MergeConflict(
                        path=path,
                        left_sha256=left_document.sha256,
                        right_sha256=right_document.sha256,
                        resolution=active,
                        left_path="",
                        right_path=path,
                    )
                )
            else:
                left_target = place(path, left_document, left_collection, left_revision)
                right_target = place(path, right_document, right_collection, right_revision)
                conflicts.append(
                    MergeConflict(
                        path=path,
                        left_sha256=left_document.sha256,
                        right_sha256=right_document.sha256,
                        resolution=active,
                        left_path=left_target,
                        right_path=right_target,
                    )
                )
        elif left_document is not None:
            source = left_entry
            place(
                path,
                left_document,
                DEFAULT_COLLECTION if source is None else source.collection,
                1 if source is None else source.revision,
            )
        else:
            if right_document is None:
                continue
            source = right_entry
            place(
                path,
                right_document,
                DEFAULT_COLLECTION if source is None else source.collection,
                1 if source is None else source.revision,
            )
    archive = Archive.from_documents(
        documents,
        collections=collections,
        revisions=revisions,
        label=label or _merge_label(left.manifest.label, right.manifest.label),
        schema=render_schema(
            max(left.manifest.schema_generation, right.manifest.schema_generation)
        ),
    )
    result = MergeResult(archive=archive, conflicts=tuple(conflicts), merged=len(documents))
    check = validate_merge_result(result)
    if not check.ok:
        raise PortabilityError(
            _first_message(check, "Merge produced inconsistent conflict records"),
            code="invalid_merge",
        )
    return result


def _merge_label(left: str, right: str) -> str:
    """Compose a deterministic merge label from two archive labels."""
    parts = [part for part in (left, right) if part]
    if not parts:
        return "merged"
    return "merge:" + "+".join(parts)


@dataclass(frozen=True, slots=True)
class PortabilityConfig:
    """Tunables for a service instance."""

    schema: str = VAULT_SCHEMA
    max_events: int = MAX_AUDIT_EVENTS

    def __post_init__(self) -> None:
        from redscribe.v6.portability.types import parse_schema_generation

        parse_schema_generation(self.schema)
        if (
            not isinstance(self.max_events, int)
            or isinstance(self.max_events, bool)
            or self.max_events < 1
        ):
            raise ValueError("max_events must be a positive integer")


class PortabilityService:
    """Facade combining a working vault, snapshots and an audit log."""

    def __init__(
        self,
        *,
        vault: DocumentVault | None = None,
        snapshots: SnapshotStore | None = None,
        config: PortabilityConfig | None = None,
    ) -> None:
        self.vault = DocumentVault() if vault is None else vault
        self.snapshots = SnapshotStore() if snapshots is None else snapshots
        self.config = PortabilityConfig() if config is None else config
        self._events: list[PortabilityEvent] = []
        self._sequence = 0

    @property
    def sequence(self) -> int:
        """Return the last audit sequence."""
        return self._sequence

    def events(self) -> tuple[PortabilityEvent, ...]:
        """Return the audit log in sequence order."""
        return tuple(self._events)

    def _record(
        self,
        action: str,
        subject: str = "",
        detail: Mapping[str, Any] | None = None,
    ) -> PortabilityEvent:
        """Append one audit event with a monotonic sequence."""
        self._sequence += 1
        event = PortabilityEvent(
            sequence=self._sequence,
            action=action,
            subject=subject,
            detail={} if detail is None else detail,
        )
        self._events.append(event)
        if len(self._events) > self.config.max_events:
            self._events.pop(0)
        return event

    def export(self, options: ExportOptions | None = None) -> Archive:
        """Export the working vault as a deterministic archive."""
        active = ExportOptions() if options is None else options
        report = validate_export_selection(self.vault.list(), active)
        if report.errors:
            raise PortabilityError(
                _first_message(report, "Export selection is invalid"),
                code="export_selection",
                details={"issues": [issue.as_dict() for issue in report.issues]},
            )
        selected = [
            document for document in self.vault.list() if active.selects(document.collection)
        ]
        documents = [
            ArchiveDocument(
                path=document.path,
                body=(
                    redact_body(document.body, active.redaction)
                    if active.redaction is not None
                    else dict(document.body)
                ),
            )
            for document in selected
        ]
        archive = Archive.from_documents(
            documents,
            collections={document.path: document.collection for document in selected},
            revisions={document.path: document.revision for document in selected},
            label=active.label,
            sequence=active.sequence,
            schema=self.config.schema,
        )
        self._record(
            "archive.export",
            active.label,
            {"documents": len(documents), "checksum": archive.checksum},
        )
        return archive

    def import_archive(
        self,
        archive: Archive | str,
        options: ImportOptions | None = None,
    ) -> ImportResult:
        """Import an archive into the working vault."""
        candidate = _coerce_archive(archive)
        result = import_into_vault(candidate, self.vault, options)
        self._record(
            "archive.import",
            candidate.manifest.label,
            {
                "imported": len(result.imported),
                "overwritten": len(result.overwritten),
                "renamed": len(result.renamed),
                "checksum": result.checksum,
            },
        )
        return result

    def plan_restore(
        self,
        archive: Archive | str,
        policy: RestorePolicy | None = None,
    ) -> RestorePlan:
        """Build a dry-run restore plan."""
        candidate = _coerce_archive(archive)
        plan = diff_vault(candidate, self.vault, policy)
        self._record(
            "restore.plan",
            candidate.manifest.label,
            {"total": plan.total, "counts": plan.counts()},
        )
        return plan

    def apply_restore(self, plan: RestorePlan, archive: Archive | str) -> RestoreOutcome:
        """Apply a restore plan to the working vault."""
        candidate = _coerce_archive(archive)
        outcome = apply_restore_plan(plan, candidate, self.vault)
        self._record(
            "restore.apply",
            candidate.manifest.label,
            {
                "applied": len(outcome.applied),
                "kept": len(outcome.kept),
                "removed": len(outcome.removed),
                "renamed": len(outcome.renamed),
            },
        )
        return outcome

    def merge(
        self,
        left: Archive | str,
        right: Archive | str,
        *,
        strategy: MergeStrategy | str = MergeStrategy.KEEP_BOTH,
        label: str = "",
    ) -> MergeResult:
        """Merge two archives without touching the working vault."""
        result = merge_archives(
            _coerce_archive(left),
            _coerce_archive(right),
            strategy=strategy,
            label=label,
        )
        self._record(
            "archive.merge",
            result.archive.manifest.label,
            {"conflicts": len(result.conflicts), "merged": result.merged},
        )
        return result

    def create_snapshot(
        self,
        archive: Archive | None = None,
        *,
        label: str = "",
        tags: Iterable[str] = (),
    ) -> SnapshotRecord:
        """Store a backup snapshot, exporting the vault when none is given."""
        candidate = self.export() if archive is None else archive
        record = self.snapshots.create(candidate, label=label, tags=tags)
        self._record(
            "snapshot.create",
            record.snapshot_id,
            {"label": record.label, "documents": len(record.archive.documents)},
        )
        return record

    def prune_snapshots(self, policy: RetentionPolicy | None = None) -> tuple[str, ...]:
        """Apply a retention policy to the snapshot store."""
        removed = self.snapshots.prune(policy)
        self._record("snapshot.prune", "", {"removed": list(removed)})
        return removed

    def verify(self, archive: Archive | str) -> ValidationReport:
        """Verify an archive and record the outcome."""
        candidate = _coerce_archive(archive)
        report = verify_archive(candidate)
        self._record(
            "archive.verify",
            candidate.manifest.label,
            {"ok": report.ok, "errors": len(report.errors)},
        )
        return report

    def migrate(self, payload: Mapping[str, Any]) -> MigrationOutcome:
        """Upgrade a legacy archive payload."""
        outcome = migrate_payload(payload)
        self._record(
            "archive.migrate",
            outcome.archive.manifest.label,
            {"source": outcome.source.value, "steps": len(outcome.steps)},
        )
        return outcome

    def serialize(self, archive: Archive) -> str:
        """Serialize an archive as canonical JSON text."""
        return encode_archive(archive)

    def load(self, text: str) -> Archive:
        """Load an archive from JSON text, upgrading legacy payloads."""
        archive = decode_archive(text)
        self._record(
            "archive.load",
            archive.manifest.label,
            {"documents": len(archive.documents)},
        )
        return archive

    def round_trip(self, options: ExportOptions | None = None) -> bool:
        """Return whether export then import reproduces the exported archive."""
        archive = self.export(options)
        scratch = DocumentVault()
        import_into_vault(archive, scratch, ImportOptions(duplicates=DuplicatePolicy.RENAME))
        return archive_matches_vault(archive, scratch)

    def validate(self) -> ValidationReport:
        """Validate the vault, every snapshot and the audit log."""
        report = ValidationReport()
        for issue in self.vault.integrity_check():
            report.add(issue)
        for issue in self.snapshots.integrity_check():
            report.add(issue)
        seen: set[int] = set()
        for event in self._events:
            if event.sequence in seen:
                report.error(
                    "invalid_value",
                    f"Duplicate audit sequence: {event.sequence}",
                    "events",
                )
            seen.add(event.sequence)
        return report

    def summary(self) -> dict[str, object]:
        """Return a compact service description."""
        newest = self.snapshots.newest()
        return {
            "schema": self.config.schema,
            "documents": len(self.vault),
            "collections": list(self.vault.collections()),
            "snapshots": len(self.snapshots),
            "latest_snapshot": "" if newest is None else newest.snapshot_id,
            "events": len(self._events),
            "sequence": self._sequence,
            "vault_valid": self.vault.is_valid(),
            "snapshots_valid": self.snapshots.is_valid(),
        }

    def health_report(self) -> dict[str, object]:
        """Return a deterministic health summary."""
        report = self.validate()
        return {
            "status": "ok" if report.ok else "degraded",
            "schema": self.config.schema,
            "counts": {
                "documents": len(self.vault),
                "collections": len(self.vault.collections()),
                "snapshots": len(self.snapshots),
                "events": len(self._events),
            },
            "sequence": self._sequence,
            "issues": [issue.as_dict() for issue in report.issues],
        }

    def equivalence_signature(self) -> str:
        """Return a canonical digest of the working vault."""
        payload = [
            {
                "path": document.path,
                "collection": document.collection,
                "body": document.body,
                "digest": body_digest(document.body),
            }
            for document in self.vault.list()
        ]
        return canonical_json(payload)


def create_service(
    documents: Iterable[LocalDocument] = (),
    *,
    policy: RetentionPolicy | None = None,
) -> PortabilityService:
    """Build a service over an initial document set."""
    return PortabilityService(
        vault=DocumentVault(documents),
        snapshots=SnapshotStore(policy),
    )


def equivalent_vaults(
    left: DocumentVault | Mapping[str, LocalDocument],
    right: DocumentVault | Mapping[str, LocalDocument],
) -> bool:
    """Return whether two vaults hold equivalent documents."""
    return vaults_equivalent(left, right)
