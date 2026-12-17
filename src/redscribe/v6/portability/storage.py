"""Archive codecs, the working document vault and backup snapshots.

This module owns everything that touches persisted shapes:

* :func:`encode_archive` / :func:`decode_archive` are the canonical JSON codec
  for archives. Decoding accepts legacy payloads and upgrades them through the
  migration adapters before verification.
* :class:`DocumentVault` is the in-memory working copy of a vault keyed by
  archive path. Revisions are monotonic per path so imports and restores are
  deterministic.
* :class:`SnapshotStore` keeps named archives with monotonic ``snap-000001``
  identifiers and a retention policy that prunes without wall-clock input.

No function in this module reads the clock or generates identifiers randomly.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue, canonical_json
from redscribe.v6.foundation.validation import CODE_INVALID_VALUE, ValidationReport
from redscribe.v6.portability.types import (
    DEFAULT_COLLECTION,
    FORMAT_NAME,
    Archive,
    ArchiveDocument,
    ArchiveIntegrityError,
    ArchiveManifest,
    ArchiveVersion,
    LocalDocument,
    MigrationOutcome,
    MigrationStep,
    PortabilityError,
    RetentionPolicy,
    SnapshotRecord,
    body_digest,
    normalize_archive_path,
    normalize_collection,
)
from redscribe.v6.portability.validation import (
    validate_archive_payload,
    validate_body,
    verify_archive,
)


def encode_archive(archive: Archive) -> str:
    """Encode an archive as canonical JSON text."""
    if not isinstance(archive, Archive):
        raise PortabilityError("Only an Archive can be encoded", code="invalid_archive")
    return canonical_json(archive.as_dict())


def decode_archive(text: str) -> Archive:
    """Decode and verify an archive from JSON text.

    Legacy v1/v2 payloads are upgraded to v3 first, so callers do not need to
    know which generation a file is.
    """
    if not isinstance(text, str):
        raise ArchiveIntegrityError("Archive input must be text")
    try:
        decoded = json.loads(text)
    except json.JSONDecodeError as error:
        raise ArchiveIntegrityError(f"Invalid archive JSON: {error.msg}") from error
    return decode_archive_payload(decoded)


def decode_archive_payload(raw: object) -> Archive:
    """Decode and verify an archive from a decoded JSON value."""
    if not isinstance(raw, Mapping):
        raise ArchiveIntegrityError("Archive payload must be a JSON object")
    payload, _, _ = upgrade_payload(raw)
    report = validate_archive_payload(payload)
    if report.errors:
        first = report.first()
        raise ArchiveIntegrityError(
            first.message if first is not None else "Invalid archive payload",
            details={"issues": [issue.as_dict() for issue in report.issues]},
        )
    manifest = ArchiveManifest.from_dict(_mapping(payload.get("manifest"), "manifest"))
    documents: list[ArchiveDocument] = []
    for entry in _sequence(payload.get("documents"), "documents"):
        if not isinstance(entry, Mapping):
            raise ArchiveIntegrityError("Archive documents must be mappings")
        documents.append(ArchiveDocument.from_dict(entry))
    archive = Archive(manifest=manifest, documents=tuple(documents))
    verification = verify_archive(archive)
    if verification.errors:
        first = verification.first()
        raise ArchiveIntegrityError(
            first.message if first is not None else "Archive failed verification",
            details={"issues": [issue.as_dict() for issue in verification.issues]},
        )
    return archive


def migrate_payload(raw: Mapping[str, Any]) -> MigrationOutcome:
    """Upgrade a legacy archive payload and report the adapters that ran."""
    if not isinstance(raw, Mapping):
        raise ArchiveIntegrityError("Archive payload must be a JSON object")
    _, steps, source = upgrade_payload(raw)
    archive = decode_archive_payload(raw)
    return MigrationOutcome(
        archive=archive,
        source=source,
        target=ArchiveVersion.V3,
        steps=steps,
    )


def detect_version(raw: Mapping[str, Any]) -> ArchiveVersion:
    """Infer the archive generation of a decoded payload."""
    if "manifest" in raw:
        return ArchiveVersion.V3
    explicit = raw.get("format_version", raw.get("archive_version"))
    if explicit is not None:
        return ArchiveVersion.parse(explicit)
    if "entries" in raw:
        return ArchiveVersion.V2
    return ArchiveVersion.V1


def upgrade_payload(
    raw: Mapping[str, Any],
) -> tuple[dict[str, Any], tuple[MigrationStep, ...], ArchiveVersion]:
    """Run the v1 -> v2 -> v3 adapter chain on a decoded payload."""
    if not isinstance(raw, Mapping):
        raise ArchiveIntegrityError("Archive payload must be a JSON object")
    try:
        source = detect_version(raw)
    except ValueError as error:
        raise ArchiveIntegrityError(
            f"Unsupported archive format: {error}",
            details={"supported": [member.value for member in ArchiveVersion]},
        ) from error
    payload: dict[str, Any] = dict(raw)
    steps: list[MigrationStep] = []
    if source is ArchiveVersion.V1:
        payload = _v1_to_v2(payload)
        steps.append(
            MigrationStep(
                source=ArchiveVersion.V1,
                target=ArchiveVersion.V2,
                description="Wrap bare documents into a hashed entry table",
            )
        )
    if source.number <= ArchiveVersion.V2.number and "manifest" not in payload:
        payload = _v2_to_v3(payload)
        steps.append(
            MigrationStep(
                source=ArchiveVersion.V2,
                target=ArchiveVersion.V3,
                description="Rename legacy digest fields and stamp the manifest checksum",
            )
        )
    return payload, tuple(steps), source


def _v1_to_v2(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Upgrade a v1 payload: documents gain paths, digests and sizes."""
    schema = str(raw.get("schema", "v7"))
    documents = raw.get("documents", ())
    pairs = _legacy_documents(documents)
    entries: list[dict[str, object]] = []
    converted: dict[str, object] = {}
    for identifier, body in pairs:
        path = normalize_archive_path(str(identifier).replace(":", "/"))
        converted[path] = body
        collection = path.split("/")[0] if "/" in path else DEFAULT_COLLECTION
        entries.append(
            {
                "path": path,
                "sha256": body_digest(body),
                "size": len(canonical_json(body).encode("utf-8")),
                "kind": "document",
                "collection": collection,
                "revision": 1,
            }
        )
    return {
        "format_version": 2,
        "schema": schema,
        "label": raw.get("label", ""),
        "sequence": raw.get("sequence", 0),
        "entries": entries,
        "documents": converted,
    }


def _v2_to_v3(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Upgrade a v2 payload into the manifest-shaped v3 payload."""
    schema = str(raw.get("schema", "v7"))
    documents = _legacy_documents(raw.get("documents", ()))
    document_entries = [
        {"path": normalize_archive_path(str(identifier)), "body": body}
        for identifier, body in documents
    ]
    bodies = {normalize_archive_path(str(identifier)): body for identifier, body in documents}
    raw_entries = raw.get("entries", ())
    entries: list[dict[str, object]] = []
    if (
        raw_entries
        and isinstance(raw_entries, Sequence)
        and not isinstance(raw_entries, (str, bytes))
    ):
        for position, entry in enumerate(raw_entries):
            if not isinstance(entry, Mapping):
                raise ArchiveIntegrityError(f"Legacy entry {position} must be a mapping")
            path = normalize_archive_path(str(entry.get("path", "")))
            body = bodies.get(path, {})
            digest = entry.get("sha256", entry.get("hash", body_digest(body)))
            size = entry.get("size", entry.get("bytes", len(canonical_json(body).encode("utf-8"))))
            entries.append(
                {
                    "path": path,
                    "sha256": str(digest),
                    "size": int(size),
                    "kind": str(entry.get("kind", "document")),
                    "collection": str(
                        entry.get(
                            "collection", path.split("/")[0] if "/" in path else DEFAULT_COLLECTION
                        )
                    ),
                    "revision": int(entry.get("revision", 1)),
                }
            )
    else:
        for entry in document_entries:
            path = str(entry["path"])
            entry_body = entry["body"]
            if not isinstance(entry_body, Mapping):
                raise ArchiveIntegrityError(f"Legacy document body must be a mapping: {path}")
            entries.append(
                {
                    "path": path,
                    "sha256": body_digest(entry_body),
                    "size": len(canonical_json(entry_body).encode("utf-8")),
                    "kind": "document",
                    "collection": path.split("/")[0] if "/" in path else DEFAULT_COLLECTION,
                    "revision": 1,
                }
            )
    manifest = ArchiveManifest.from_dict(
        {
            "version": ArchiveVersion.V3.value,
            "schema": schema,
            "label": raw.get("label", ""),
            "sequence": raw.get("sequence", 0),
            "entries": entries,
        }
    )
    return {
        "format": FORMAT_NAME,
        "manifest": manifest.as_dict(),
        "documents": document_entries,
    }


def _legacy_documents(raw: object) -> list[tuple[str, Mapping[str, Any]]]:
    """Normalize a legacy document section into identifier/body pairs."""
    pairs: list[tuple[str, Mapping[str, Any]]] = []
    if isinstance(raw, Mapping):
        for identifier, body in raw.items():
            if not isinstance(body, Mapping):
                raise ArchiveIntegrityError(f"Legacy document body must be a mapping: {identifier}")
            pairs.append((str(identifier), body))
        return pairs
    if isinstance(raw, Sequence) and not isinstance(raw, (str, bytes)):
        for position, entry in enumerate(raw):
            if not isinstance(entry, Mapping):
                raise ArchiveIntegrityError(f"Legacy document {position} must be a mapping")
            identifier = entry.get("id", entry.get("path"))
            body = entry.get("body", entry.get("content", {}))
            if identifier is None or not isinstance(body, Mapping):
                raise ArchiveIntegrityError(f"Legacy document {position} is incomplete")
            pairs.append((str(identifier), dict(body)))
        return pairs
    raise ArchiveIntegrityError("Legacy documents must be a mapping or a sequence")


def _mapping(value: object, label: str) -> Mapping[str, Any]:
    """Require a mapping."""
    if not isinstance(value, Mapping):
        raise ArchiveIntegrityError(f"{label} must be a mapping")
    return value


def _sequence(value: object, label: str) -> Sequence[object]:
    """Require a sequence that is not text."""
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ArchiveIntegrityError(f"{label} must be a sequence")
    return value


def unique_path(path: str, taken: Iterable[str], *, suffix: str = ".archive") -> str:
    """Return a free path derived from ``path`` by inserting a suffix.

    ``notes/alpha.json`` becomes ``notes/alpha.archive.json`` and a collision
    appends a counter (``notes/alpha.archive-1.json``). Pure and deterministic.
    """
    normalized = normalize_archive_path(path)
    used = {normalize_archive_path(item) for item in taken}
    if normalized not in used:
        return normalized
    stem, dot, extension = normalized.rpartition(".")
    if not dot or "/" in extension:
        base, tail = normalized, ""
    else:
        base, tail = stem, f".{extension}"
    candidate = f"{base}{suffix}{tail}"
    counter = 1
    while candidate in used:
        candidate = f"{base}{suffix}-{counter}{tail}"
        counter += 1
    return candidate


class DocumentVault:
    """The in-memory working vault used by exports, imports and restores."""

    def __init__(self, documents: Iterable[LocalDocument] = ()) -> None:
        self._documents: dict[str, LocalDocument] = {}
        self._versions: dict[str, int] = {}
        for document in documents:
            self._store(document)

    def __len__(self) -> int:
        """Return the number of documents."""
        return len(self._documents)

    def _store(self, document: LocalDocument) -> None:
        """Insert a document and remember its revision floor."""
        self._documents[document.path] = document
        self._versions[document.path] = max(
            self._versions.get(document.path, 0),
            document.revision,
        )

    def get(self, path: str) -> LocalDocument | None:
        """Return a document by path."""
        try:
            normalized = normalize_archive_path(path)
        except ValueError:
            return None
        return self._documents.get(normalized)

    def require(self, path: str) -> LocalDocument:
        """Return a document or raise a key error."""
        document = self.get(path)
        if document is None:
            raise KeyError(f"Unknown document: {path}")
        return document

    def put(
        self,
        path: str,
        body: Mapping[str, Any],
        *,
        collection: str = DEFAULT_COLLECTION,
        revision: int | None = None,
    ) -> LocalDocument:
        """Insert or update a document with a monotonic revision."""
        normalized = normalize_archive_path(path)
        if revision is None:
            next_revision = self._versions.get(normalized, 0) + 1
        else:
            if not isinstance(revision, int) or isinstance(revision, bool) or revision < 1:
                raise ValueError("Revision must be a positive integer")
            next_revision = revision
        document = LocalDocument(
            path=normalized,
            body=body,
            collection=collection,
            revision=next_revision,
        )
        self._store(document)
        return document

    def remove(self, path: str) -> bool:
        """Remove a document, keeping its revision floor."""
        try:
            normalized = normalize_archive_path(path)
        except ValueError:
            return False
        return self._documents.pop(normalized, None) is not None

    def list(self) -> tuple[LocalDocument, ...]:
        """Return documents in path order."""
        return tuple(self._documents[key] for key in sorted(self._documents))

    def paths(self) -> tuple[str, ...]:
        """Return document paths in sorted order."""
        return tuple(sorted(self._documents))

    def collections(self) -> tuple[str, ...]:
        """Return the sorted collection names."""
        return tuple(sorted({document.collection for document in self._documents.values()}))

    def by_collection(self, collection: str) -> tuple[LocalDocument, ...]:
        """Return documents of one collection."""
        name = normalize_collection(collection)
        return tuple(document for document in self.list() if document.collection == name)

    def as_mapping(self) -> dict[str, LocalDocument]:
        """Return a fresh path to document mapping."""
        return dict(self._documents)

    def replace_all(self, documents: Iterable[LocalDocument]) -> None:
        """Replace the vault contents in one deterministic step."""
        self._documents.clear()
        for document in sorted(documents, key=lambda item: item.path):
            self._store(document)

    def clear(self) -> None:
        """Remove every document and revision floor."""
        self._documents.clear()
        self._versions.clear()

    def integrity_check(self) -> tuple[ValidationIssue, ...]:
        """Validate every stored body."""
        report = ValidationReport()
        for document in self.list():
            report.merge(validate_body(document.body, f"{document.path}.body"))
            try:
                canonical = document.sha256 == body_digest(document.body)
            except (TypeError, ValueError):
                canonical = False
            if not canonical:
                report.error(
                    CODE_INVALID_VALUE,
                    "Document digest is not canonical",
                    document.path,
                )
        return report.issues

    def is_valid(self) -> bool:
        """Return whether the integrity check passes."""
        return not self.integrity_check()


class SnapshotStore:
    """An ordered collection of named backup snapshots with retention."""

    def __init__(self, policy: RetentionPolicy | None = None) -> None:
        self.policy = RetentionPolicy() if policy is None else policy
        self._records: dict[str, SnapshotRecord] = {}
        self._sequence = 0

    def __len__(self) -> int:
        """Return the number of stored snapshots."""
        return len(self._records)

    @property
    def sequence(self) -> int:
        """Return the last assigned snapshot sequence."""
        return self._sequence

    def create(
        self,
        archive: Archive,
        *,
        label: str = "",
        tags: Iterable[str] = (),
    ) -> SnapshotRecord:
        """Store a verified archive under the next monotonic identifier."""
        report = verify_archive(archive)
        if report.errors:
            first = report.first()
            raise ArchiveIntegrityError(
                first.message if first is not None else "Snapshot archive is invalid",
                details={"issues": [issue.as_dict() for issue in report.issues]},
            )
        self._sequence += 1
        record = SnapshotRecord(
            snapshot_id=f"snap-{self._sequence:06d}",
            sequence=self._sequence,
            archive=archive,
            label=label,
            tags=tuple(tags),
        )
        self._records[record.snapshot_id] = record
        return record

    def get(self, snapshot_id: str) -> SnapshotRecord | None:
        """Return a snapshot by identifier."""
        return self._records.get(snapshot_id)

    def require(self, snapshot_id: str) -> SnapshotRecord:
        """Return a snapshot or raise a key error."""
        record = self.get(snapshot_id)
        if record is None:
            raise KeyError(f"Unknown snapshot: {snapshot_id}")
        return record

    def list(self) -> tuple[SnapshotRecord, ...]:
        """Return snapshots in ascending sequence order."""
        return tuple(self._records[key] for key in sorted(self._records))

    def newest(self) -> SnapshotRecord | None:
        """Return the most recent snapshot, if any."""
        records = self.list()
        return records[-1] if records else None

    def remove(self, snapshot_id: str) -> bool:
        """Delete a snapshot by identifier."""
        return self._records.pop(snapshot_id, None) is not None

    def prune(self, policy: RetentionPolicy | None = None) -> tuple[str, ...]:
        """Apply a retention policy and return the removed identifiers.

        Snapshots are ranked newest first. The policy always keeps the newest
        ``min_snapshots`` and everything within ``max_snapshots``; beyond that
        only labeled or tagged snapshots survive when configured to.
        """
        active = self.policy if policy is None else policy
        ranked = sorted(self._records.values(), key=lambda record: record.sequence, reverse=True)
        removed: list[str] = []
        for position, record in enumerate(ranked):
            if not active.should_keep(record, position):
                removed.append(record.snapshot_id)
        for snapshot_id in removed:
            del self._records[snapshot_id]
        return tuple(sorted(removed))

    def verify(self, snapshot_id: str) -> ValidationReport:
        """Verify one snapshot's archive integrity."""
        record = self.require(snapshot_id)
        return verify_archive(record.archive)

    def integrity_check(self) -> tuple[ValidationIssue, ...]:
        """Verify every snapshot and the identifier sequence."""
        report = ValidationReport()
        sequences: dict[int, str] = {}
        for record in self.list():
            if record.sequence in sequences:
                report.error(
                    CODE_INVALID_VALUE,
                    f"Duplicate snapshot sequence: {record.sequence}",
                    record.snapshot_id,
                )
            sequences[record.sequence] = record.snapshot_id
            report.merge(verify_archive(record.archive))
        return report.issues

    def is_valid(self) -> bool:
        """Return whether every snapshot verifies."""
        return not self.integrity_check()

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe summary of the store."""
        return {
            "sequence": self._sequence,
            "count": len(self._records),
            "policy": self.policy.as_dict(),
            "snapshots": [record.as_dict() for record in self.list()],
        }

    def clear(self) -> None:
        """Remove every snapshot and reset the sequence."""
        self._records.clear()
        self._sequence = 0


def vaults_equivalent(
    left: DocumentVault | Mapping[str, LocalDocument],
    right: DocumentVault | Mapping[str, LocalDocument],
    *,
    compare_collections: bool = True,
    compare_revisions: bool = False,
) -> bool:
    """Return whether two vaults hold the same documents.

    Bodies are compared in canonical JSON form, so key order never matters.
    Revisions are ignored by default because an import may renumber them while
    the content stays equivalent.
    """
    left_map = left.as_mapping() if isinstance(left, DocumentVault) else dict(left)
    right_map = right.as_mapping() if isinstance(right, DocumentVault) else dict(right)
    if set(left_map) != set(right_map):
        return False
    for path in sorted(left_map):
        first = left_map[path]
        second = right_map[path]
        if canonical_json(first.body) != canonical_json(second.body):
            return False
        if compare_collections and first.collection != second.collection:
            return False
        if compare_revisions and first.revision != second.revision:
            return False
    return True


def archive_matches_vault(archive: Archive, vault: DocumentVault) -> bool:
    """Return whether an archive's documents equal a vault's documents."""
    if set(archive.paths) != set(vault.paths()):
        return False
    for document in archive.documents:
        local = vault.get(document.path)
        if local is None:
            return False
        if canonical_json(local.body) != canonical_json(document.body):
            return False
        if local.collection != archive.collection_of(document.path):
            return False
    return True
