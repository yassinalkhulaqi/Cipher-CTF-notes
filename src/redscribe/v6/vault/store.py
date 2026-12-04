"""Filesystem-backed vault storage engine.

The store owns a real directory with separate areas for object payloads,
revision metadata, snapshot records, a write-ahead journal, and a manifest.
Every mutation is performed under an exclusive lock and every payload is
written through :mod:`redscribe.v6.vault.atomic`.  Reads are lock-free and
verify the document envelope checksum before returning data.

The on-disk layout is intentionally transparent:

``objects/<kind>/<value>/<revision>.json``
    Versioned document envelopes written by the codec layer.
``revisions/<kind>__<value>.json``
    Serialized revision chains.
``snapshots/<snapshot-id>.json``
    Snapshot metadata plus compressed payload copies used for restore.
``journal/events.log``
    Append-only JSON-lines audit trail.
``manifest.json``
    Aggregate counts and the highest revision number.
"""

from __future__ import annotations

import builtins
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

from .atomic import (
    AtomicError,
    append_journal,
    exclusive_lock,
    next_journal_sequence,
    read_journal,
    read_json,
    write_bytes_atomic,
    write_json_atomic,
)
from .checksum import digest_text
from .codec import (
    CodecError,
    canonical_json,
    decode_blob,
    decode_bundle,
    decode_document,
    encode_blob,
    encode_bundle,
    encode_document,
)
from .retention import (
    document_decision,
    quota_report,
    snapshot_decision,
)
from .revisions import RevisionStore
from .snapshots import SnapshotConflictError, SnapshotManager
from .types import (
    MAX_DOCUMENT_BYTES,
    SCHEMA_VERSION,
    Document,
    DocumentId,
    DocumentKind,
    IntegrityIssue,
    IntegrityReport,
    JournalEntry,
    QuotaUsage,
    RetentionPolicy,
    Revision,
    Snapshot,
    SnapshotDiff,
    SnapshotEntry,
    SnapshotKind,
    StoreStats,
    VaultManifest,
    WritePlan,
    ensure_tick,
    normalize_tag,
    validate_kind,
    validate_snapshot_id,
)


class VaultStoreError(RuntimeError):
    """Base error for storage engine failures."""


class VaultNotFoundError(VaultStoreError):
    """Raised when a requested document or snapshot does not exist."""


class VaultConflictError(VaultStoreError):
    """Raised when an optimistic revision check fails."""


@dataclass(frozen=True, slots=True)
class VaultPaths:
    """Resolved paths for every area inside a vault root."""

    root: Path
    objects: Path
    revisions: Path
    snapshots: Path
    journal: Path
    manifest: Path
    lock: Path

    @classmethod
    def for_root(cls, root: str | Path) -> VaultPaths:
        """Build the standard path layout for ``root``."""

        base = Path(root)
        return cls(
            root=base,
            objects=base / "objects",
            revisions=base / "revisions",
            snapshots=base / "snapshots",
            journal=base / "journal",
            manifest=base / "manifest.json",
            lock=base / ".vault.lock",
        )


class VaultStore:
    """A local, crash-conscious document store with snapshots and retention."""

    def __init__(
        self,
        root: str | Path,
        *,
        retention_policy: RetentionPolicy | None = None,
        max_bytes: int = 10 * 1024 * 1024,
        initialize: bool = True,
    ) -> None:
        self.root = Path(root)
        self.paths = VaultPaths.for_root(self.root)
        self.retention_policy = retention_policy or RetentionPolicy(
            max_revisions=50,
            max_snapshot_age_ticks=0,
            keep_snapshots=20,
            max_bytes=max_bytes,
        )
        self._revision_store = RevisionStore()
        self._snapshot_manager = SnapshotManager()
        if initialize:
            self._init_layout()
            self._load_state()

    def _init_layout(self) -> None:
        for path in (
            self.paths.objects,
            self.paths.revisions,
            self.paths.snapshots,
            self.paths.journal,
        ):
            path.mkdir(parents=True, exist_ok=True)
        if not self.paths.manifest.exists():
            write_json_atomic(self.paths.manifest, VaultManifest.empty().as_dict())

    @contextmanager
    def _lock(self, *, owner: str = "vault") -> Iterator[Path]:
        with exclusive_lock(self.paths.lock, owner=owner) as path:
            yield path

    def _load_state(self) -> None:
        self._revision_store = RevisionStore()
        self._snapshot_manager = SnapshotManager()
        loaded_revision_files = 0
        for rev_file in sorted(self.paths.revisions.glob("*.json")):
            try:
                payload = read_json(rev_file)
            except (AtomicError, OSError):
                continue
            if not isinstance(payload, dict):
                continue
            chain_payload = payload.get("chain", payload)
            if not isinstance(chain_payload, dict):
                continue
            try:
                chain = _chain_from_mapping(chain_payload)
            except (TypeError, ValueError):
                continue
            self._revision_store.load_chain(chain)
            loaded_revision_files += 1
        for snapshot_file in sorted(self.paths.snapshots.glob("*.json")):
            snapshot = self._read_snapshot_record(snapshot_file)
            if snapshot is not None and self._snapshot_manager.get(snapshot.id) is None:
                self._snapshot_manager.add(snapshot)
        if loaded_revision_files == 0 and _has_objects(self.paths.objects):
            self._rebuild_from_objects(tick=0, write_manifest=False, write_journal=False)

    def _read_snapshot_record(self, path: Path) -> Snapshot | None:
        try:
            payload = read_json(path)
        except (AtomicError, OSError):
            return None
        if not isinstance(payload, dict):
            return None
        snapshot_raw = payload.get("snapshot", payload)
        if not isinstance(snapshot_raw, dict):
            return None
        try:
            return Snapshot.from_dict(snapshot_raw)
        except (TypeError, ValueError):
            return None

    def _snapshot_payloads(self, snapshot_id: str) -> dict[str, str]:
        path = self._snapshot_path(snapshot_id)
        try:
            payload = read_json(path)
        except (AtomicError, OSError) as exc:
            raise VaultNotFoundError(f"snapshot not found: {snapshot_id}") from exc
        if not isinstance(payload, dict):
            raise VaultStoreError(f"snapshot record is not an object: {snapshot_id}")
        raw_payloads = payload.get("payloads", {})
        if not isinstance(raw_payloads, dict):
            raise VaultStoreError(f"snapshot payloads are not an object: {snapshot_id}")
        result: dict[str, str] = {}
        for key, value in raw_payloads.items():
            if isinstance(key, str) and isinstance(value, str):
                result[key] = value
        return result

    def _doc_dir(self, doc_id: DocumentId) -> Path:
        return self.paths.objects / doc_id.kind.value / doc_id.value

    def _doc_path(self, doc_id: DocumentId, revision: int) -> Path:
        return self._doc_dir(doc_id) / f"{revision}.json"

    def _revision_meta_path(self, doc_id: DocumentId) -> Path:
        return self.paths.revisions / f"{doc_id.kind.value}__{quote(doc_id.value, safe='')}.json"

    def _snapshot_path(self, snapshot_id: str) -> Path:
        return self.paths.snapshots / f"{quote(validate_snapshot_id(snapshot_id), safe='')}.json"

    def _relative(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def _journal_locked(self, action: str, path: str, checksum: str, tick: int) -> None:
        sequence = next_journal_sequence(self.paths.journal / "events.log")
        entry = JournalEntry(
            sequence=sequence,
            action=action,
            path=path,
            checksum=checksum,
            tick=ensure_tick(tick, "tick"),
        )
        append_journal(self.paths.journal / "events.log", entry)

    def _write_revision_meta_locked(self, doc_id: DocumentId) -> None:
        chain = self._revision_store.chain(doc_id)
        write_json_atomic(self._revision_meta_path(doc_id), chain.as_dict())

    def _read_manifest(self) -> VaultManifest:
        if not self.paths.manifest.exists():
            return VaultManifest.empty()
        try:
            payload = read_json(self.paths.manifest)
        except (AtomicError, OSError):
            return VaultManifest.empty()
        if not isinstance(payload, dict):
            return VaultManifest.empty()
        try:
            return VaultManifest.from_dict(payload)
        except (TypeError, ValueError):
            return VaultManifest.empty()

    def manifest(self) -> VaultManifest:
        """Return the persisted vault manifest."""

        return self._read_manifest()

    def _update_manifest_locked(self, tick: int) -> VaultManifest:
        heads = self._all_heads()
        total_bytes = sum(doc.size for doc in heads)
        revisions = self._revision_store.count()
        head_revision = max((doc.revision for doc in heads), default=0)
        current = self._read_manifest()
        created = current.created_tick
        if created == 0 and heads:
            created = ensure_tick(tick, "tick")
        manifest = VaultManifest(
            schema=SCHEMA_VERSION,
            document_count=len(heads),
            revision_count=revisions,
            total_bytes=total_bytes,
            head_revision=head_revision if head_revision > 0 else None,
            created_tick=created,
        )
        write_json_atomic(self.paths.manifest, manifest.as_dict())
        return manifest

    def _head_unlocked(self, doc_id: DocumentId) -> Document | None:
        head = self._revision_store.head(doc_id)
        if head is None:
            return self._scan_latest_unlocked(doc_id)
        path = self._doc_path(doc_id, head.number)
        if not path.exists():
            return self._scan_latest_unlocked(doc_id)
        try:
            return decode_document(path.read_bytes())
        except (OSError, CodecError) as exc:
            raise VaultStoreError(f"failed to decode document {doc_id.text}: {exc}") from exc

    def _scan_latest_unlocked(self, doc_id: DocumentId) -> Document | None:
        doc_dir = self._doc_dir(doc_id)
        if not doc_dir.exists():
            return None
        revisions: list[int] = []
        for child in doc_dir.glob("*.json"):
            try:
                revisions.append(int(child.stem))
            except ValueError:
                continue
        if not revisions:
            return None
        try:
            return decode_document(self._doc_path(doc_id, max(revisions)).read_bytes())
        except (OSError, CodecError):
            return None

    def _all_heads(self) -> list[Document]:
        documents: list[Document] = []
        for identifier in self._revision_store.document_ids():
            try:
                doc_id = DocumentId.parse(identifier)
            except (TypeError, ValueError):
                continue
            try:
                document = self._head_unlocked(doc_id)
            except VaultStoreError:
                continue
            if document is not None:
                documents.append(document)
        documents.sort(key=lambda item: (item.kind.sort_rank, item.id.value))
        return documents

    def _current_entries(self) -> list[SnapshotEntry]:
        entries = [
            SnapshotEntry(
                path=doc.id.path,
                checksum=doc.checksum,
                size=doc.size,
                revision=doc.revision,
            )
            for doc in self._all_heads()
        ]
        entries.sort(key=lambda item: item.path)
        return entries

    def _assert_quota_locked(self, incoming_size: int, replacing: Document | None) -> None:
        current = sum(doc.size for doc in self._all_heads())
        if replacing is not None:
            current -= replacing.size
        projected = current + incoming_size
        if projected > self.retention_policy.max_bytes:
            raise VaultStoreError(
                f"quota exceeded: projected {projected} > {self.retention_policy.max_bytes}"
            )

    def put(
        self,
        *,
        kind: DocumentKind | str,
        value: str,
        title: str,
        body: str,
        created_tick: int,
        updated_tick: int,
        tags: tuple[str, ...] | list[str] | None = None,
        note: str = "",
        expected_revision: int | None = None,
    ) -> Document:
        """Create or update a document and return the new head revision."""

        doc_kind = validate_kind(kind)
        doc_id = DocumentId(kind=doc_kind, value=value)
        created = ensure_tick(created_tick, "created_tick")
        updated = ensure_tick(updated_tick, "updated_tick")
        if not isinstance(body, str):
            raise TypeError("body must be a string")
        payload = body.encode("utf-8")
        if len(payload) > MAX_DOCUMENT_BYTES:
            raise VaultStoreError(f"document body exceeds {MAX_DOCUMENT_BYTES} bytes")
        with self._lock(owner="put"):
            existing = self._head_unlocked(doc_id)
            current_revision = existing.revision if existing is not None else 0
            if expected_revision is not None and current_revision != expected_revision:
                raise VaultConflictError(
                    f"revision conflict for {doc_id.text}: "
                    f"expected {expected_revision}, got {current_revision}"
                )
            revision_number = current_revision + 1
            checksum = digest_text(body)
            size = len(payload)
            self._assert_quota_locked(size, existing)
            created_value = created if existing is None else existing.created_tick
            if updated < created_value:
                raise VaultStoreError("updated_tick must be >= created_tick")
            document = Document(
                id=doc_id,
                kind=doc_kind,
                title=title,
                body=body,
                revision=revision_number,
                checksum=checksum,
                size=size,
                created_tick=created_value,
                updated_tick=updated,
                tags=tuple(tags) if tags is not None else (),
            )
            path = self._doc_path(doc_id, revision_number)
            path.parent.mkdir(parents=True, exist_ok=True)
            write_bytes_atomic(path, encode_document(document))
            self._revision_store.append(
                document,
                note=note,
                tick=updated,
                expected_parent=current_revision,
            )
            self._write_revision_meta_locked(doc_id)
            self._journal_locked("put", self._relative(path), checksum, updated)
            self._update_manifest_locked(updated)
            return document

    def get(self, doc_id: DocumentId | str, revision: int | None = None) -> Document | None:
        """Return a document by identifier and optional revision."""

        did = doc_id if isinstance(doc_id, DocumentId) else DocumentId.parse(doc_id)
        if revision is None:
            head = self._revision_store.head(did)
            if head is None:
                return self._scan_latest_unlocked(did)
            revision = head.number
        if revision < 1:
            raise VaultStoreError("revision must be >= 1")
        path = self._doc_path(did, revision)
        if not path.exists():
            return None
        try:
            return decode_document(path.read_bytes())
        except OSError as exc:
            raise VaultStoreError(f"failed to read document: {path}: {exc}") from exc
        except CodecError as exc:
            raise VaultStoreError(f"failed to decode document: {path}: {exc}") from exc

    def require(self, doc_id: DocumentId | str, revision: int | None = None) -> Document:
        """Return a document or raise :class:`VaultNotFoundError`."""

        document = self.get(doc_id, revision)
        if document is None:
            did = doc_id if isinstance(doc_id, DocumentId) else DocumentId.parse(doc_id)
            raise VaultNotFoundError(f"document not found: {did.text}")
        return document

    def exists(self, doc_id: DocumentId | str) -> bool:
        """Return whether a document exists."""

        did = doc_id if isinstance(doc_id, DocumentId) else DocumentId.parse(doc_id)
        if self._revision_store.has_document(did):
            return self.get(did) is not None
        return self._scan_latest_unlocked(did) is not None

    def head_revision(self, doc_id: DocumentId | str) -> int:
        """Return the head revision number for a document."""

        document = self.require(doc_id)
        return document.revision

    def _remove_document_files_locked(self, doc_id: DocumentId) -> bool:
        doc_dir = self._doc_dir(doc_id)
        existed = doc_dir.exists()
        if existed:
            shutil.rmtree(doc_dir)
        meta = self._revision_meta_path(doc_id)
        if meta.exists():
            meta.unlink()
            existed = True
        removed = self._revision_store.remove_document(doc_id)
        return existed or bool(removed)

    def delete(self, doc_id: DocumentId | str, *, tick: int) -> bool:
        """Delete a document and all of its revisions."""

        did = doc_id if isinstance(doc_id, DocumentId) else DocumentId.parse(doc_id)
        tick_value = ensure_tick(tick, "tick")
        with self._lock(owner="delete"):
            existed = self._remove_document_files_locked(did)
            if not existed:
                return False
            self._journal_locked(
                "delete",
                did.path,
                digest_text(did.text),
                tick_value,
            )
            self._update_manifest_locked(tick_value)
            return True

    def list(
        self,
        *,
        kind: DocumentKind | str | None = None,
        limit: int | None = None,
        offset: int = 0,
        tag: str | None = None,
        query: str | None = None,
    ) -> list[Document]:
        """List document heads with optional filtering and pagination."""

        if offset < 0:
            raise VaultStoreError("offset must be non-negative")
        if limit is not None and limit < 0:
            raise VaultStoreError("limit must be non-negative")
        kind_filter = validate_kind(kind) if kind is not None else None
        tag_filter = normalize_tag(tag) if tag is not None else None
        needle = query.strip().lower() if isinstance(query, str) and query.strip() else None
        documents: list[Document] = []
        for document in self._all_heads():
            if kind_filter is not None and document.kind is not kind_filter:
                continue
            if tag_filter is not None and tag_filter not in document.tag_set:
                continue
            if needle is not None:
                haystack = f"{document.title}\n{document.body}".lower()
                if needle not in haystack:
                    continue
            documents.append(document)
        sliced = documents[offset:]
        if limit is not None:
            sliced = sliced[:limit]
        return sliced

    def document_ids(self) -> builtins.list[str]:
        """Return the identifiers of all documents known to the store."""

        return self._revision_store.document_ids()

    def revisions(self, doc_id: DocumentId | str) -> builtins.list[dict[str, Any]]:
        """Return revision records for a document, newest first."""

        did = doc_id if isinstance(doc_id, DocumentId) else DocumentId.parse(doc_id)
        return [revision.as_dict() for revision in self._revision_store.history(did)]

    def revision_chain(self, doc_id: DocumentId | str) -> builtins.list[Revision]:
        """Return revision objects for a document, newest first."""

        did = doc_id if isinstance(doc_id, DocumentId) else DocumentId.parse(doc_id)
        return self._revision_store.history(did)

    def write_plan(self, doc_id: DocumentId | str, body: str) -> WritePlan:
        """Return the write that a subsequent update would perform."""

        did = doc_id if isinstance(doc_id, DocumentId) else DocumentId.parse(doc_id)
        if not isinstance(body, str):
            raise TypeError("body must be a string")
        existing = self.get(did)
        revision = 1 if existing is None else existing.revision + 1
        checksum = digest_text(body)
        size = len(body.encode("utf-8"))
        path = self._relative(self._doc_path(did, revision))
        return WritePlan(
            document_id=did,
            revision=revision,
            path=path,
            checksum=checksum,
            size=size,
        )

    def _unique_snapshot_id(self, base: str) -> str:
        candidate = validate_snapshot_id(base)
        if (
            self._snapshot_manager.get(candidate) is None
            and not self._snapshot_path(candidate).exists()
        ):
            return candidate
        index = 1
        while True:
            alternative = f"{candidate}-{index}"
            if (
                self._snapshot_manager.get(alternative) is None
                and not self._snapshot_path(alternative).exists()
            ):
                return alternative
            index += 1

    def _create_snapshot_locked(
        self,
        snapshot_id: str,
        *,
        kind: SnapshotKind | str,
        label: str,
        created_tick: int,
    ) -> Snapshot:
        if self._snapshot_manager.get(snapshot_id) is not None:
            raise SnapshotConflictError(f"snapshot already exists: {snapshot_id}")
        entries = self._current_entries()
        snapshot = self._snapshot_manager.create(
            snapshot_id,
            entries,
            kind=kind,
            label=label,
            created_tick=created_tick,
        )
        payloads: dict[str, str] = {}
        for document in self._all_heads():
            encoded = encode_document(document)
            payloads[document.id.path] = encode_blob(encoded, "zlib")
        record = {
            "version": 1,
            "snapshot": snapshot.as_dict(),
            "payloads": payloads,
        }
        write_json_atomic(self._snapshot_path(snapshot.id), record)
        self._journal_locked(
            "snapshot",
            self._relative(self._snapshot_path(snapshot.id)),
            snapshot.checksum,
            created_tick,
        )
        return snapshot

    def snapshot(
        self,
        snapshot_id: str,
        *,
        kind: SnapshotKind | str = SnapshotKind.MANUAL,
        label: str = "",
        created_tick: int,
    ) -> Snapshot:
        """Create a snapshot of the current document set."""

        tick = ensure_tick(created_tick, "created_tick")
        with self._lock(owner="snapshot"):
            return self._create_snapshot_locked(
                snapshot_id,
                kind=kind,
                label=label,
                created_tick=tick,
            )

    def snapshots(self) -> builtins.list[Snapshot]:
        """Return all snapshots ordered by creation tick."""

        return self._snapshot_manager.list()

    def get_snapshot(self, snapshot_id: str) -> Snapshot:
        """Return a snapshot or raise :class:`VaultNotFoundError`."""

        snapshot = self._snapshot_manager.get(snapshot_id)
        if snapshot is None:
            raise VaultNotFoundError(f"snapshot not found: {snapshot_id}")
        return snapshot

    def snapshot_record(self, snapshot_id: str) -> dict[str, Any]:
        """Return the raw snapshot record, including payload metadata."""

        path = self._snapshot_path(snapshot_id)
        try:
            payload = read_json(path)
        except (AtomicError, OSError) as exc:
            raise VaultNotFoundError(f"snapshot not found: {snapshot_id}") from exc
        if not isinstance(payload, dict):
            raise VaultStoreError("snapshot record must be an object")
        return payload

    def _payload_for_entry(self, entry: SnapshotEntry, payloads: dict[str, str]) -> bytes | None:
        blob = payloads.get(entry.path)
        if blob is not None:
            try:
                return decode_blob(blob)
            except CodecError:
                return None
        path = entry.path
        parts = path.split("/", 1)
        if len(parts) != 2:
            return None
        try:
            did = DocumentId(kind=validate_kind(parts[0]), value=parts[1])
        except (TypeError, ValueError):
            return None
        doc_dir = self._doc_dir(did)
        if not doc_dir.exists():
            return None
        for candidate in sorted(doc_dir.glob("*.json")):
            try:
                document = decode_document(candidate.read_bytes())
            except (OSError, CodecError):
                continue
            if document.checksum == entry.checksum and document.size == entry.size:
                return encode_document(document)
        return None

    def restore(
        self,
        snapshot_id: str,
        *,
        tick: int,
        pre_restore: bool = True,
    ) -> Snapshot:
        """Restore a snapshot as the current document set.

        A pre-restore snapshot is captured first by default so that an operator
        can roll back the rollback.
        """

        tick_value = ensure_tick(tick, "tick")
        with self._lock(owner="restore"):
            snapshot = self._snapshot_manager.get(snapshot_id)
            if snapshot is None:
                raise VaultNotFoundError(f"snapshot not found: {snapshot_id}")
            if pre_restore:
                base = self._unique_snapshot_id(f"pre-restore-{tick_value}")
                self._create_snapshot_locked(
                    base,
                    kind=SnapshotKind.PRE_RESTORE,
                    label=f"before restore of {snapshot_id}",
                    created_tick=tick_value,
                )
            payloads = self._snapshot_payloads(snapshot_id)
            for identifier in list(self._revision_store.document_ids()):
                try:
                    did = DocumentId.parse(identifier)
                except (TypeError, ValueError):
                    continue
                self._remove_document_files_locked(did)
            for entry in snapshot.entries:
                encoded = self._payload_for_entry(entry, payloads)
                if encoded is None:
                    raise VaultStoreError(f"missing snapshot payload: {entry.path}")
                try:
                    document = decode_document(encoded)
                except CodecError as exc:
                    raise VaultStoreError(f"invalid snapshot payload: {entry.path}") from exc
                if document.checksum != entry.checksum:
                    raise VaultStoreError(f"snapshot payload checksum mismatch: {entry.path}")
                path = self._doc_path(document.id, document.revision)
                path.parent.mkdir(parents=True, exist_ok=True)
                write_bytes_atomic(path, encode_document(document))
                revision = Revision(
                    document_id=document.id,
                    number=document.revision,
                    checksum=document.checksum,
                    size=document.size,
                    parent=None,
                    created_tick=tick_value,
                    note=f"restore:{snapshot_id}",
                )
                self._revision_store.add_revision(revision)
            for identifier in self._revision_store.document_ids():
                try:
                    did = DocumentId.parse(identifier)
                except (TypeError, ValueError):
                    continue
                self._write_revision_meta_locked(did)
            self._journal_locked(
                "restore",
                self._relative(self._snapshot_path(snapshot_id)),
                snapshot.checksum,
                tick_value,
            )
            self._update_manifest_locked(tick_value)
            return snapshot

    def diff(self, snapshot_id: str) -> SnapshotDiff:
        """Compare a snapshot against the current document set."""

        entries = self._current_entries()
        return self._snapshot_manager.diff(snapshot_id, entries)

    def verify(self, *, verify_snapshots: bool = True) -> IntegrityReport:
        """Verify object payloads, revision metadata, and snapshot records."""

        issues: list[IntegrityIssue] = []
        checked = 0
        for identifier in self._revision_store.document_ids():
            try:
                did = DocumentId.parse(identifier)
            except (TypeError, ValueError):
                continue
            for revision in self._revision_store.history(did, newest_first=False):
                checked += 1
                path = self._doc_path(did, revision.number)
                relative = self._relative(path)
                if not path.exists():
                    issues.append(
                        IntegrityIssue(
                            code="missing",
                            path=relative,
                            detail="file missing from vault",
                            severity="error",
                        )
                    )
                    continue
                if not path.is_file():
                    issues.append(
                        IntegrityIssue(
                            code="not_file",
                            path=relative,
                            detail="expected a regular file",
                            severity="error",
                        )
                    )
                    continue
                try:
                    document = decode_document(path.read_bytes())
                except OSError as exc:
                    issues.append(
                        IntegrityIssue(
                            code="read_error",
                            path=relative,
                            detail=str(exc),
                            severity="critical",
                        )
                    )
                    continue
                except (CodecError, TypeError) as exc:
                    issues.append(
                        IntegrityIssue(
                            code="corrupt_object",
                            path=relative,
                            detail=str(exc),
                            severity="critical",
                        )
                    )
                    continue
                if document.revision != revision.number:
                    issues.append(
                        IntegrityIssue(
                            code="revision_mismatch",
                            path=relative,
                            detail=(
                                f"expected revision {revision.number}, found {document.revision}"
                            ),
                            severity="critical",
                        )
                    )
                actual_size = len(document.body.encode("utf-8"))
                if actual_size != revision.size:
                    issues.append(
                        IntegrityIssue(
                            code="size_mismatch",
                            path=relative,
                            detail=f"expected {revision.size} bytes, got {actual_size}",
                            severity="error",
                        )
                    )
                actual_checksum = digest_text(document.body)
                if actual_checksum != revision.checksum:
                    issues.append(
                        IntegrityIssue(
                            code="checksum_mismatch",
                            path=relative,
                            detail=f"expected {revision.checksum}, got {actual_checksum}",
                            severity="critical",
                        )
                    )
        if not verify_snapshots:
            return IntegrityReport(
                checked=checked,
                issues=tuple(issues),
                healthy=False,
                repaired=(),
            )
        for snapshot in self._snapshot_manager.list():
            checked += 1
            if not self._snapshot_manager.verify(snapshot.id):
                issues.append(
                    IntegrityIssue(
                        code="snapshot_checksum",
                        path=self._relative(self._snapshot_path(snapshot.id)),
                        detail="snapshot metadata checksum does not match its entries",
                        severity="error",
                    )
                )
            try:
                payloads = self._snapshot_payloads(snapshot.id)
            except VaultStoreError:
                issues.append(
                    IntegrityIssue(
                        code="snapshot_record",
                        path=self._relative(self._snapshot_path(snapshot.id)),
                        detail="snapshot record cannot be read",
                        severity="critical",
                    )
                )
                continue
            for entry in snapshot.entries:
                blob = payloads.get(entry.path)
                if blob is None:
                    issues.append(
                        IntegrityIssue(
                            code="snapshot_payload_missing",
                            path=entry.path,
                            detail="snapshot payload is missing",
                            severity="error",
                        )
                    )
                    continue
                try:
                    document = decode_document(decode_blob(blob))
                except (CodecError, TypeError) as exc:
                    issues.append(
                        IntegrityIssue(
                            code="snapshot_payload_invalid",
                            path=entry.path,
                            detail=str(exc),
                            severity="critical",
                        )
                    )
                    continue
                if document.checksum != entry.checksum or document.size != entry.size:
                    issues.append(
                        IntegrityIssue(
                            code="snapshot_payload_mismatch",
                            path=entry.path,
                            detail="snapshot payload does not match the recorded entry",
                            severity="critical",
                        )
                    )
        return IntegrityReport(
            checked=checked,
            issues=tuple(issues),
            healthy=False,
            repaired=(),
        )

    def stats(self) -> StoreStats:
        """Return aggregate vault statistics."""

        heads = self._all_heads()
        total_bytes = sum(document.size for document in heads)
        usage = quota_report(
            used_bytes=total_bytes,
            max_bytes=self.retention_policy.max_bytes,
            document_count=len(heads),
        )
        return StoreStats(
            document_count=len(heads),
            revision_count=self._revision_store.count(),
            snapshot_count=self._snapshot_manager.count(),
            total_bytes=total_bytes,
            quota=usage,
        )

    def check_quota(self, incoming_size: int = 0) -> QuotaUsage:
        """Return quota usage, optionally projecting an incoming write."""

        if incoming_size < 0:
            raise VaultStoreError("incoming_size must be non-negative")
        heads = self._all_heads()
        total = sum(document.size for document in heads) + incoming_size
        return quota_report(
            used_bytes=total,
            max_bytes=self.retention_policy.max_bytes,
            document_count=len(heads),
        )

    def journal_entries(self) -> builtins.list[JournalEntry]:
        """Return all journal entries in append order."""

        return read_journal(self.paths.journal / "events.log", strict=False)

    def integrity_scan(self) -> IntegrityReport:
        """Alias for :meth:`verify`."""

        return self.verify()

    def export_bundle(self, dest: str | Path, *, tick: int) -> Path:
        """Export the current document set to a checksummed JSON bundle."""

        tick_value = ensure_tick(tick, "tick")
        documents = [document.as_dict() for document in self._all_heads()]
        revisions: dict[str, list[dict[str, Any]]] = {}
        for identifier in self._revision_store.document_ids():
            revisions[identifier] = [
                revision.as_dict()
                for revision in self._revision_store.history(identifier, newest_first=False)
            ]
        data = {
            "format": "redscribe-vault-bundle",
            "schema": SCHEMA_VERSION,
            "exported_tick": tick_value,
            "manifest": self._read_manifest().as_dict(),
            "documents": documents,
            "revisions": revisions,
            "snapshots": [snapshot.as_dict() for snapshot in self.snapshots()],
        }
        destination = Path(dest)
        destination.parent.mkdir(parents=True, exist_ok=True)
        write_bytes_atomic(destination, encode_bundle(data))
        return destination

    def _read_bundle_data(self, source: Path) -> dict[str, Any]:
        try:
            raw = source.read_bytes()
        except OSError as exc:
            raise VaultStoreError(f"failed to read bundle: {source}: {exc}") from exc
        try:
            return decode_bundle(raw)
        except CodecError:
            try:
                payload = read_json(source)
            except (AtomicError, OSError) as exc:
                raise VaultStoreError(f"invalid bundle: {source}: {exc}") from exc
            if not isinstance(payload, dict):
                raise VaultStoreError("bundle must be an object") from None
            return payload

    def import_bundle(self, src: str | Path, *, tick: int) -> int:
        """Import documents from a bundle and return the number imported."""

        tick_value = ensure_tick(tick, "tick")
        data = self._read_bundle_data(Path(src))
        documents = data.get("documents", [])
        if not isinstance(documents, list):
            raise VaultStoreError("bundle documents must be a list")
        imported = 0
        for item in documents:
            if not isinstance(item, dict):
                continue
            try:
                document = Document.from_dict(item)
            except (TypeError, ValueError) as exc:
                raise VaultStoreError(f"invalid bundle document: {exc}") from exc
            updated = max(tick_value, document.created_tick)
            self.put(
                kind=document.kind,
                value=document.id.value,
                title=document.title,
                body=document.body,
                created_tick=document.created_tick,
                updated_tick=updated,
                tags=document.tags,
                note="import",
            )
            imported += 1
        return imported

    def compact(self, *, tick: int) -> dict[str, int]:
        """Apply the retention policy and return removal counters."""

        tick_value = ensure_tick(tick, "tick")
        with self._lock(owner="compact"):
            removed_revisions = 0
            reclaimed = 0
            for identifier in list(self._revision_store.document_ids()):
                try:
                    did = DocumentId.parse(identifier)
                except (TypeError, ValueError):
                    continue
                chain = self._revision_store.history(did, newest_first=False)
                prune_numbers = set(document_decision(chain, self.retention_policy))
                if prune_numbers:
                    for revision in chain:
                        if revision.number not in prune_numbers:
                            continue
                        path = self._doc_path(did, revision.number)
                        if path.exists():
                            path.unlink()
                            removed_revisions += 1
                            reclaimed += revision.size
                    self._revision_store.prune_numbers(did, sorted(prune_numbers))
                    self._write_revision_meta_locked(did)
                doc_dir = self._doc_dir(did)
                if doc_dir.exists():
                    keep_numbers = set(self._revision_store.numbers(did))
                    for child in sorted(doc_dir.glob("*.json")):
                        try:
                            number = int(child.stem)
                        except ValueError:
                            continue
                        if number not in keep_numbers:
                            child.unlink()
            snapshot_ids = snapshot_decision(
                self.snapshots(),
                self.retention_policy,
                now_tick=tick_value,
            )
            removed_snapshots = 0
            for snapshot_id in snapshot_ids:
                path = self._snapshot_path(snapshot_id)
                if path.exists():
                    path.unlink()
                snapshot = self._snapshot_manager.get(snapshot_id)
                if snapshot is not None:
                    reclaimed += snapshot.size
                removed_snapshots += 1
            self._snapshot_manager.prune_ids(snapshot_ids)
            self._journal_locked(
                "compact",
                "manifest.json",
                digest_text(f"compact:{tick_value}"),
                tick_value,
            )
            self._update_manifest_locked(tick_value)
            return {
                "removed_revisions": removed_revisions,
                "removed_snapshots": removed_snapshots,
                "reclaimed_bytes": reclaimed,
            }

    def _rebuild_from_objects(
        self,
        *,
        tick: int,
        write_manifest: bool,
        write_journal: bool,
    ) -> int:
        objects_root = self.paths.objects
        if not objects_root.exists():
            return 0
        loaded: dict[str, list[Revision]] = {}
        for kind_dir in sorted(objects_root.iterdir()):
            if not kind_dir.is_dir() or kind_dir.is_symlink():
                continue
            try:
                kind = validate_kind(kind_dir.name)
            except (TypeError, ValueError):
                continue
            for value_dir in sorted(kind_dir.iterdir()):
                if not value_dir.is_dir() or value_dir.is_symlink():
                    continue
                try:
                    did = DocumentId(kind=kind, value=value_dir.name)
                except (TypeError, ValueError):
                    continue
                revisions: list[Revision] = []
                previous = 0
                candidates: list[tuple[int, Path]] = []
                for candidate in value_dir.glob("*.json"):
                    try:
                        candidates.append((int(candidate.stem), candidate))
                    except ValueError:
                        continue
                for number, candidate in sorted(candidates):
                    try:
                        document = decode_document(candidate.read_bytes())
                    except (OSError, CodecError):
                        continue
                    if document.revision != number:
                        continue
                    revision = Revision(
                        document_id=did,
                        number=document.revision,
                        checksum=document.checksum,
                        size=document.size,
                        parent=previous if previous > 0 else None,
                        created_tick=document.updated_tick,
                        note="rebuild",
                    )
                    revisions.append(revision)
                    previous = revision.number
                if revisions:
                    loaded[did.text] = revisions
        for identifier, revisions in loaded.items():
            try:
                did = DocumentId.parse(identifier)
            except (TypeError, ValueError):
                continue
            for revision in revisions:
                self._revision_store.add_revision(revision)
            self._write_revision_meta_locked(did)
        if write_manifest:
            self._update_manifest_locked(tick)
        if write_journal and loaded:
            self._journal_locked(
                "rebuild",
                "manifest.json",
                digest_text(f"rebuild:{len(loaded)}"),
                tick,
            )
        return sum(len(revisions) for revisions in loaded.values())

    def rebuild_index(self, *, tick: int = 0) -> int:
        """Rebuild revision metadata from the object payloads."""

        tick_value = ensure_tick(tick, "tick")
        with self._lock(owner="rebuild"):
            self._revision_store = RevisionStore()
            count = self._rebuild_from_objects(
                tick=tick_value,
                write_manifest=True,
                write_journal=True,
            )
            return count

    def rebuild_snapshots(self) -> int:
        """Reload snapshot records from disk and return how many loaded."""

        self._snapshot_manager = SnapshotManager()
        loaded = 0
        for snapshot_file in sorted(self.paths.snapshots.glob("*.json")):
            snapshot = self._read_snapshot_record(snapshot_file)
            if snapshot is not None:
                self._snapshot_manager.add(snapshot)
                loaded += 1
        return loaded

    def set_retention_policy(self, policy: RetentionPolicy) -> None:
        """Replace the in-memory retention policy."""

        if not isinstance(policy, RetentionPolicy):
            raise TypeError("policy must be a RetentionPolicy")
        self.retention_policy = policy

    def close(self) -> None:
        """Release in-memory state; the store has no open file handles."""

        self._revision_store.clear()
        self._snapshot_manager.clear()


def _has_objects(objects_root: Path) -> bool:
    if not objects_root.exists():
        return False
    return any(path.is_file() and path.suffix == ".json" for path in objects_root.rglob("*"))


def _chain_from_mapping(payload: dict[str, Any]) -> Any:
    from .types import RevisionChain

    return RevisionChain.from_dict(payload)


def open_store(root: str | Path, **options: Any) -> VaultStore:
    """Convenience constructor mirroring common application wiring."""

    return VaultStore(root, **options)


def store_policy_summary(store: VaultStore) -> dict[str, Any]:
    """Return a compact policy and usage summary for diagnostics."""

    stats = store.stats()
    return {
        "root": str(store.root),
        "policy": store.retention_policy.as_dict(),
        "stats": stats.as_dict(),
        "manifest": store.manifest().as_dict(),
    }


def canonical_store_state(store: VaultStore) -> str:
    """Return a canonical JSON description of the vault manifest and heads."""

    payload = {
        "manifest": store.manifest().as_dict(),
        "documents": [document.as_dict() for document in store.list()],
        "snapshots": [snapshot.as_dict() for snapshot in store.snapshots()],
    }
    return canonical_json(payload)


__all__ = [
    "VaultConflictError",
    "VaultNotFoundError",
    "VaultPaths",
    "VaultStore",
    "VaultStoreError",
    "canonical_store_state",
    "open_store",
    "store_policy_summary",
]
