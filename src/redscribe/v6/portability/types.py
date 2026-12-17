"""Immutable contracts for the v6 portability train.

Portability moves a RedScribe vault between machines: it exports a
deterministic archive, validates and imports archives, plans restores against
the live vault, merges two archives, keeps retention-bounded backup snapshots
and upgrades legacy archive payloads.

Everything in this module is a frozen slotted dataclass or an enum. No value
carries a wall-clock timestamp or a random identifier: archives are ordered by
the monotonic ``sequence`` they were stamped with, snapshots use an integer
sequence rendered as ``snap-000001``, and checksums are SHA-256 over canonical
JSON. Two processes that perform the same operations therefore produce
byte-identical payloads.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue, canonical_json

FORMAT_NAME = "redscribe.archive"
FORMAT_VERSION = 3
MIN_FORMAT_VERSION = 1
VAULT_SCHEMA = "v8"
DEFAULT_COLLECTION = "documents"
MAX_ARCHIVE_ENTRIES = 1000
MAX_PATH_LENGTH = 256
MAX_LABEL_LENGTH = 120
MAX_COLLECTION_LENGTH = 64
MAX_SNAPSHOT_TAGS = 16
REDACTED_VALUE = "[REDACTED]"

DEFAULT_REDACTION_KEYS: tuple[str, ...] = (
    "access_key",
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "credential",
    "password",
    "passwd",
    "private_key",
    "refresh_token",
    "secret",
    "session",
    "token",
)

_PATH_SEGMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_COLLECTION = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_SCHEMA = re.compile(r"^v?(\d+)$")
_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class PortabilityError(RuntimeError):
    """Structured failure raised by portability operations.

    The API layer maps ``code`` onto an envelope error so callers can branch on
    a stable token instead of matching message text.
    """

    code: str
    details: dict[str, Any]

    def __init__(
        self,
        message: str,
        *,
        code: str = "portability_error",
        details: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.details = {} if details is None else dict(details)

    def with_detail(self, key: str, value: Any) -> PortabilityError:
        """Return this error with one extra detail attached."""
        merged = dict(self.details)
        merged[key] = value
        self.details = merged
        return self

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe error body."""
        return {"code": self.code, "message": str(self), "details": dict(self.details)}


class ArchiveIntegrityError(PortabilityError):
    """Raised when an archive fails structural or checksum verification."""

    def __init__(
        self,
        message: str,
        *,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message, code="archive_integrity", details=details)


class EntryKind(str, Enum):
    """The role a manifest entry plays inside an archive."""

    DOCUMENT = "document"
    METADATA = "metadata"
    COLLECTION = "collection"

    @classmethod
    def parse(cls, value: EntryKind | str) -> EntryKind:
        """Parse an entry kind from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown entry kind: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class ArchiveVersion(str, Enum):
    """Archive container generations understood by the migration adapters."""

    V1 = "v1"
    V2 = "v2"
    V3 = "v3"

    @classmethod
    def parse(cls, value: ArchiveVersion | str | int) -> ArchiveVersion:
        """Parse a generation from text or an integer."""
        if isinstance(value, cls):
            return value
        if isinstance(value, int) and not isinstance(value, bool):
            text = f"v{value}"
        elif isinstance(value, str):
            text = value.strip().casefold()
            if text.isdigit():
                text = f"v{text}"
        else:
            raise ValueError(f"Unsupported archive version: {value}")
        for member in cls:
            if member.value == text:
                return member
        raise ValueError(f"Unsupported archive version: {value}")

    @property
    def number(self) -> int:
        """Return the numeric generation."""
        return {"v1": 1, "v2": 2, "v3": 3}[self.value]

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class DiffKind(str, Enum):
    """How one path differs between an archive and the local vault."""

    ADDED = "added"
    REMOVED = "removed"
    CHANGED = "changed"
    UNCHANGED = "unchanged"
    CONFLICT = "conflict"

    @classmethod
    def parse(cls, value: DiffKind | str) -> DiffKind:
        """Parse a diff kind from text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown diff kind: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class ResolutionStrategy(str, Enum):
    """How a restore conflict is resolved."""

    KEEP_LOCAL = "keep-local"
    KEEP_ARCHIVE = "keep-archive"
    RENAME_BOTH = "rename-both"

    @classmethod
    def parse(cls, value: ResolutionStrategy | str) -> ResolutionStrategy:
        """Parse a strategy from text, accepting underscores as separators."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold().replace("_", "-")
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown resolution strategy: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class DuplicatePolicy(str, Enum):
    """What an import does when a path already exists locally."""

    ERROR = "error"
    SKIP = "skip"
    OVERWRITE = "overwrite"
    RENAME = "rename"

    @classmethod
    def parse(cls, value: DuplicatePolicy | str) -> DuplicatePolicy:
        """Parse a duplicate policy from text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown duplicate policy: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class MergeStrategy(str, Enum):
    """How two archives are combined when both own a path."""

    PREFER_LEFT = "prefer-left"
    PREFER_RIGHT = "prefer-right"
    KEEP_BOTH = "keep-both"

    @classmethod
    def parse(cls, value: MergeStrategy | str) -> MergeStrategy:
        """Parse a merge strategy from text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold().replace("_", "-")
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown merge strategy: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


def parse_schema_generation(raw: str) -> int:
    """Parse a vault schema label such as ``v8`` into its generation."""
    if not isinstance(raw, str):
        raise ValueError("Schema version must be text")
    match = _SCHEMA.match(raw.strip())
    if match is None:
        raise ValueError(f"Invalid schema version: {raw}")
    return int(match.group(1))


def render_schema(generation: int) -> str:
    """Render a schema generation back into the canonical ``vN`` label."""
    if not isinstance(generation, int) or isinstance(generation, bool) or generation < 1:
        raise ValueError("Schema generation must be a positive integer")
    return f"v{generation}"


def normalize_archive_path(raw: str) -> str:
    """Normalize and validate an archive path.

    Paths are forward-slash separated, relative, and made of segments that
    start with an alphanumeric character. Backslashes are folded, ``.``
    segments are dropped and ``..`` is rejected so an archive can never
    escape its own namespace.
    """
    if not isinstance(raw, str):
        raise ValueError("Archive path must be text")
    text = raw.strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    text = re.sub(r"/+", "/", text).strip("/")
    if not text:
        raise ValueError("Archive path cannot be blank")
    if len(text) > MAX_PATH_LENGTH:
        raise ValueError(f"Archive path exceeds {MAX_PATH_LENGTH} characters")
    segments = text.split("/")
    for segment in segments:
        if segment in {".", ".."}:
            raise ValueError(f"Archive path cannot contain traversal segments: {raw}")
        if not _PATH_SEGMENT.match(segment):
            raise ValueError(f"Invalid archive path segment: {segment}")
    return "/".join(segments)


def normalize_collection(raw: str) -> str:
    """Normalize and validate a collection name."""
    if not isinstance(raw, str):
        raise ValueError("Collection name must be text")
    text = raw.strip().casefold().replace(" ", "-")
    if not text or len(text) > MAX_COLLECTION_LENGTH:
        raise ValueError(f"Collection must be 1-{MAX_COLLECTION_LENGTH} characters")
    if not _COLLECTION.match(text):
        raise ValueError(f"Invalid collection name: {raw}")
    return text


def normalize_label(raw: str) -> str:
    """Normalize an archive or snapshot label."""
    if not isinstance(raw, str):
        raise ValueError("Label must be text")
    text = " ".join(raw.split())
    if len(text) > MAX_LABEL_LENGTH:
        raise ValueError(f"Label exceeds {MAX_LABEL_LENGTH} characters")
    return text


def sha256_text(text: str) -> str:
    """Return the lowercase SHA-256 hex digest of UTF-8 text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def body_digest(body: Mapping[str, Any]) -> str:
    """Return the canonical SHA-256 digest of a JSON document body."""
    return sha256_text(canonical_json(body))


def body_size(body: Mapping[str, Any]) -> int:
    """Return the canonical byte size of a JSON document body."""
    return len(canonical_json(body).encode("utf-8"))


def is_sha256(raw: object) -> bool:
    """Return whether a value looks like a lowercase SHA-256 digest."""
    return isinstance(raw, str) and _SHA256.match(raw) is not None


@dataclass(frozen=True, slots=True)
class ArchiveEntry:
    """One manifest row: the identity and integrity data of a document."""

    path: str
    sha256: str
    size: int
    kind: EntryKind = EntryKind.DOCUMENT
    collection: str = DEFAULT_COLLECTION
    revision: int = 1

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", normalize_archive_path(self.path))
        if not is_sha256(self.sha256):
            raise ValueError(f"Entry digest must be 64 lowercase hex characters: {self.sha256}")
        if not isinstance(self.size, int) or isinstance(self.size, bool) or self.size < 0:
            raise ValueError("Entry size must be a non-negative integer")
        object.__setattr__(self, "kind", EntryKind.parse(self.kind))
        object.__setattr__(self, "collection", normalize_collection(self.collection))
        if (
            not isinstance(self.revision, int)
            or isinstance(self.revision, bool)
            or self.revision < 1
        ):
            raise ValueError("Entry revision must be a positive integer")

    @classmethod
    def of(
        cls,
        path: str,
        body: Mapping[str, Any],
        *,
        kind: EntryKind | str = EntryKind.DOCUMENT,
        collection: str = DEFAULT_COLLECTION,
        revision: int = 1,
    ) -> ArchiveEntry:
        """Build an entry from a document body."""
        return cls(
            path=path,
            sha256=body_digest(body),
            size=body_size(body),
            kind=EntryKind.parse(kind),
            collection=collection,
            revision=revision,
        )

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> ArchiveEntry:
        """Build an entry from decoded JSON."""
        if not isinstance(raw, Mapping):
            raise ValueError("Entry payload must be a mapping")
        return cls(
            path=str(raw["path"]),
            sha256=str(raw["sha256"]),
            size=int(raw["size"]),
            kind=EntryKind.parse(str(raw.get("kind", EntryKind.DOCUMENT.value))),
            collection=str(raw.get("collection", DEFAULT_COLLECTION)),
            revision=int(raw.get("revision", 1)),
        )

    def matches_body(self, body: Mapping[str, Any]) -> bool:
        """Return whether a body matches this entry's digest and size."""
        return self.sha256 == body_digest(body) and self.size == body_size(body)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "path": self.path,
            "sha256": self.sha256,
            "size": self.size,
            "kind": self.kind.value,
            "collection": self.collection,
            "revision": self.revision,
        }


def manifest_checksum(
    version: ArchiveVersion,
    schema: str,
    entries: Sequence[ArchiveEntry],
) -> str:
    """Return the deterministic digest of a manifest header and its entries."""
    ordered = sorted(entries, key=lambda entry: entry.path)
    payload = {
        "format": FORMAT_NAME,
        "version": version.value,
        "schema": schema,
        "entries": [entry.as_dict() for entry in ordered],
    }
    return sha256_text(canonical_json(payload))


@dataclass(frozen=True, slots=True)
class ArchiveManifest:
    """The table of contents of an archive.

    Entries are sorted by path and unique. The checksum covers the format
    version, the vault schema and every entry, so a single flipped byte in the
    table of contents is detected on import.
    """

    entries: tuple[ArchiveEntry, ...]
    version: ArchiveVersion = ArchiveVersion.V3
    schema: str = VAULT_SCHEMA
    label: str = ""
    sequence: int = 0
    checksum: str = ""

    def __post_init__(self) -> None:
        entries = tuple(self.entries)
        if len(entries) > MAX_ARCHIVE_ENTRIES:
            raise ValueError(f"Archive supports at most {MAX_ARCHIVE_ENTRIES} entries")
        if any(not isinstance(entry, ArchiveEntry) for entry in entries):
            raise ValueError("Manifest entries must be ArchiveEntry values")
        ordered = tuple(sorted(entries, key=lambda entry: entry.path))
        seen: set[str] = set()
        for entry in ordered:
            if entry.path in seen:
                raise ValueError(f"Duplicate archive path: {entry.path}")
            seen.add(entry.path)
        object.__setattr__(self, "entries", ordered)
        object.__setattr__(self, "version", ArchiveVersion.parse(self.version))
        parse_schema_generation(self.schema)
        object.__setattr__(self, "label", normalize_label(self.label))
        if (
            not isinstance(self.sequence, int)
            or isinstance(self.sequence, bool)
            or self.sequence < 0
        ):
            raise ValueError("Manifest sequence must be a non-negative integer")
        expected = manifest_checksum(
            ArchiveVersion.parse(self.version),
            self.schema,
            ordered,
        )
        if self.checksum and self.checksum != expected:
            raise ArchiveIntegrityError("Manifest checksum does not match its entries")
        object.__setattr__(self, "checksum", self.checksum or expected)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> ArchiveManifest:
        """Build a manifest from decoded JSON."""
        if not isinstance(raw, Mapping):
            raise ValueError("Manifest payload must be a mapping")
        entries = raw.get("entries", ())
        if isinstance(entries, (str, bytes)) or not isinstance(entries, Sequence):
            raise ValueError("Manifest entries must be a sequence")
        return cls(
            entries=tuple(ArchiveEntry.from_dict(entry) for entry in entries),
            version=ArchiveVersion.parse(raw.get("version", FORMAT_VERSION)),
            schema=str(raw.get("schema", VAULT_SCHEMA)),
            label=str(raw.get("label", "")),
            sequence=int(raw.get("sequence", 0)),
            checksum=str(raw.get("checksum", "")),
        )

    @property
    def paths(self) -> tuple[str, ...]:
        """Return entry paths in sorted order."""
        return tuple(entry.path for entry in self.entries)

    @property
    def generation(self) -> int:
        """Return the numeric archive generation."""
        return self.version.number

    @property
    def schema_generation(self) -> int:
        """Return the numeric vault schema generation."""
        return parse_schema_generation(self.schema)

    @property
    def total_size(self) -> int:
        """Return the summed canonical size of every entry."""
        return sum(entry.size for entry in self.entries)

    def entry(self, path: str) -> ArchiveEntry | None:
        """Return the entry for a path, if present."""
        normalized = normalize_archive_path(path)
        for entry in self.entries:
            if entry.path == normalized:
                return entry
        return None

    def collections(self) -> tuple[str, ...]:
        """Return the sorted collection names referenced by entries."""
        return tuple(sorted({entry.collection for entry in self.entries}))

    def by_collection(self, collection: str) -> tuple[ArchiveEntry, ...]:
        """Return entries belonging to one collection."""
        name = normalize_collection(collection)
        return tuple(entry for entry in self.entries if entry.collection == name)

    def digest_map(self) -> dict[str, str]:
        """Return a path to digest mapping."""
        return {entry.path: entry.sha256 for entry in self.entries}

    def with_label(self, label: str) -> ArchiveManifest:
        """Return a copy carrying a different label."""
        return ArchiveManifest(
            entries=self.entries,
            version=self.version,
            schema=self.schema,
            label=label,
            sequence=self.sequence,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "format": FORMAT_NAME,
            "version": self.version.value,
            "schema": self.schema,
            "label": self.label,
            "sequence": self.sequence,
            "entries": [entry.as_dict() for entry in self.entries],
            "checksum": self.checksum,
        }


@dataclass(frozen=True, slots=True)
class ArchiveDocument:
    """One JSON document stored in an archive."""

    path: str
    body: Mapping[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", normalize_archive_path(self.path))
        if not isinstance(self.body, Mapping):
            raise ValueError("Archive document body must be a mapping")
        object.__setattr__(self, "body", dict(self.body))

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> ArchiveDocument:
        """Build a document from decoded JSON."""
        if not isinstance(raw, Mapping):
            raise ValueError("Archive document payload must be a mapping")
        body = raw.get("body")
        if not isinstance(body, Mapping):
            raise ValueError("Archive document body must be a mapping")
        return cls(path=str(raw["path"]), body=body)

    @property
    def sha256(self) -> str:
        """Return the canonical digest of the body."""
        return body_digest(self.body)

    @property
    def size(self) -> int:
        """Return the canonical size of the body."""
        return body_size(self.body)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"path": self.path, "body": dict(self.body)}


@dataclass(frozen=True, slots=True)
class Archive:
    """A manifest plus the documents it describes.

    Construction is deliberately lenient about the manifest/document
    cross-check: corrupt archives must be representable so verification can
    report what is wrong. :func:`redscribe.v6.portability.validation.verify_archive`
    performs the strict check.
    """

    manifest: ArchiveManifest
    documents: tuple[ArchiveDocument, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.manifest, ArchiveManifest):
            raise ValueError("Archive manifest must be an ArchiveManifest")
        documents = tuple(self.documents)
        if any(not isinstance(document, ArchiveDocument) for document in documents):
            raise ValueError("Archive documents must be ArchiveDocument values")
        ordered = tuple(sorted(documents, key=lambda document: document.path))
        seen: set[str] = set()
        for document in ordered:
            if document.path in seen:
                raise ValueError(f"Duplicate archive document: {document.path}")
            seen.add(document.path)
        object.__setattr__(self, "documents", ordered)

    @classmethod
    def from_documents(
        cls,
        documents: Iterable[ArchiveDocument],
        *,
        collections: Mapping[str, str] | None = None,
        revisions: Mapping[str, int] | None = None,
        label: str = "",
        sequence: int = 0,
        schema: str = VAULT_SCHEMA,
        version: ArchiveVersion | str | int = ArchiveVersion.V3,
    ) -> Archive:
        """Build an archive, deriving the manifest from the documents."""
        ordered = tuple(sorted(documents, key=lambda document: document.path))
        collection_map = {} if collections is None else dict(collections)
        revision_map = {} if revisions is None else dict(revisions)
        entries = tuple(
            ArchiveEntry.of(
                document.path,
                document.body,
                collection=collection_map.get(document.path, DEFAULT_COLLECTION),
                revision=revision_map.get(document.path, 1),
            )
            for document in ordered
        )
        manifest = ArchiveManifest(
            entries=entries,
            version=ArchiveVersion.parse(version),
            schema=schema,
            label=label,
            sequence=sequence,
        )
        return cls(manifest=manifest, documents=ordered)

    def entry(self, path: str) -> ArchiveEntry | None:
        """Return the manifest entry for a path, if present."""
        return self.manifest.entry(path)

    def get(self, path: str) -> ArchiveDocument | None:
        """Return the document stored at a path, if present."""
        normalized = normalize_archive_path(path)
        for document in self.documents:
            if document.path == normalized:
                return document
        return None

    @property
    def paths(self) -> tuple[str, ...]:
        """Return document paths in sorted order."""
        return tuple(document.path for document in self.documents)

    def documents_by_path(self) -> dict[str, ArchiveDocument]:
        """Return a fresh path to document mapping."""
        return {document.path: document for document in self.documents}

    def entries_by_path(self) -> dict[str, ArchiveEntry]:
        """Return a fresh path to entry mapping."""
        return {entry.path: entry for entry in self.manifest.entries}

    def collections(self) -> tuple[str, ...]:
        """Return the sorted collections referenced by the manifest."""
        return self.manifest.collections()

    def collection_of(self, path: str) -> str:
        """Return the collection assigned to a path."""
        entry = self.manifest.entry(path)
        return DEFAULT_COLLECTION if entry is None else entry.collection

    def revision_of(self, path: str) -> int:
        """Return the archived revision of a path."""
        entry = self.manifest.entry(path)
        return 1 if entry is None else entry.revision

    @property
    def total_size(self) -> int:
        """Return the summed canonical size of archived documents."""
        return sum(document.size for document in self.documents)

    @property
    def checksum(self) -> str:
        """Return the manifest checksum."""
        return self.manifest.checksum

    def with_label(self, label: str) -> Archive:
        """Return a copy carrying a different manifest label."""
        return Archive(manifest=self.manifest.with_label(label), documents=self.documents)

    def with_sequence(self, sequence: int) -> Archive:
        """Return a copy stamped with another monotonic sequence."""
        manifest = ArchiveManifest(
            entries=self.manifest.entries,
            version=self.manifest.version,
            schema=self.manifest.schema,
            label=self.manifest.label,
            sequence=sequence,
        )
        return Archive(manifest=manifest, documents=self.documents)

    def summary(self) -> dict[str, object]:
        """Return a compact description used by API replies and the client."""
        return {
            "label": self.manifest.label,
            "sequence": self.manifest.sequence,
            "version": self.manifest.version.value,
            "schema": self.manifest.schema,
            "checksum": self.manifest.checksum,
            "documents": len(self.documents),
            "entries": len(self.manifest.entries),
            "collections": list(self.collections()),
            "size": self.total_size,
        }

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "format": FORMAT_NAME,
            "manifest": self.manifest.as_dict(),
            "documents": [document.as_dict() for document in self.documents],
        }


@dataclass(frozen=True, slots=True)
class LocalDocument:
    """A document living in the working vault."""

    path: str
    body: Mapping[str, Any]
    collection: str = DEFAULT_COLLECTION
    revision: int = 1

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", normalize_archive_path(self.path))
        if not isinstance(self.body, Mapping):
            raise ValueError("Local document body must be a mapping")
        object.__setattr__(self, "body", dict(self.body))
        object.__setattr__(self, "collection", normalize_collection(self.collection))
        if (
            not isinstance(self.revision, int)
            or isinstance(self.revision, bool)
            or self.revision < 1
        ):
            raise ValueError("Local document revision must be a positive integer")

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> LocalDocument:
        """Build a local document from decoded JSON."""
        if not isinstance(raw, Mapping):
            raise ValueError("Local document payload must be a mapping")
        body = raw.get("body")
        if not isinstance(body, Mapping):
            raise ValueError("Local document body must be a mapping")
        return cls(
            path=str(raw["path"]),
            body=body,
            collection=str(raw.get("collection", DEFAULT_COLLECTION)),
            revision=int(raw.get("revision", 1)),
        )

    @property
    def sha256(self) -> str:
        """Return the canonical digest of the body."""
        return body_digest(self.body)

    @property
    def size(self) -> int:
        """Return the canonical size of the body."""
        return body_size(self.body)

    def with_body(self, body: Mapping[str, Any]) -> LocalDocument:
        """Return the next revision carrying a new body."""
        return LocalDocument(
            path=self.path,
            body=body,
            collection=self.collection,
            revision=self.revision + 1,
        )

    def as_archive_document(self) -> ArchiveDocument:
        """Return the archive projection of this document."""
        return ArchiveDocument(path=self.path, body=self.body)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "path": self.path,
            "body": dict(self.body),
            "collection": self.collection,
            "revision": self.revision,
            "sha256": self.sha256,
            "size": self.size,
        }


@dataclass(frozen=True, slots=True)
class RedactionOptions:
    """How sensitive values are masked before they leave the vault."""

    enabled: bool = True
    keys: tuple[str, ...] = DEFAULT_REDACTION_KEYS
    replacement: str = REDACTED_VALUE

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool):
            raise ValueError("Redaction enabled flag must be a boolean")
        keys = tuple(sorted({str(key).strip().casefold() for key in self.keys if str(key).strip()}))
        if not keys:
            raise ValueError("Redaction requires at least one key")
        object.__setattr__(self, "keys", keys)
        if not isinstance(self.replacement, str) or not self.replacement.strip():
            raise ValueError("Redaction replacement cannot be blank")
        if len(self.replacement) > 64:
            raise ValueError("Redaction replacement is too long")

    def matches(self, key: str) -> bool:
        """Return whether a field name is sensitive."""
        lowered = key.casefold()
        return any(token in lowered for token in self.keys)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "enabled": self.enabled,
            "keys": list(self.keys),
            "replacement": self.replacement,
        }


@dataclass(frozen=True, slots=True)
class ExportOptions:
    """Selection and redaction settings for one export."""

    collections: tuple[str, ...] = ()
    redaction: RedactionOptions | None = None
    label: str = ""
    sequence: int = 0

    def __post_init__(self) -> None:
        collections = tuple(sorted({normalize_collection(name) for name in self.collections}))
        object.__setattr__(self, "collections", collections)
        if self.redaction is not None and not isinstance(self.redaction, RedactionOptions):
            raise ValueError("Redaction must be RedactionOptions or None")
        object.__setattr__(self, "label", normalize_label(self.label))
        if (
            not isinstance(self.sequence, int)
            or isinstance(self.sequence, bool)
            or self.sequence < 0
        ):
            raise ValueError("Export sequence must be a non-negative integer")

    def selects(self, collection: str) -> bool:
        """Return whether a collection is included in this export."""
        return not self.collections or normalize_collection(collection) in self.collections

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "collections": list(self.collections),
            "redaction": None if self.redaction is None else self.redaction.as_dict(),
            "label": self.label,
            "sequence": self.sequence,
        }


@dataclass(frozen=True, slots=True)
class ImportOptions:
    """How an import behaves on duplicates and schema drift."""

    duplicates: DuplicatePolicy = DuplicatePolicy.RENAME
    allow_schema_upgrade: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "duplicates", DuplicatePolicy.parse(self.duplicates))
        if not isinstance(self.allow_schema_upgrade, bool):
            raise ValueError("allow_schema_upgrade must be a boolean")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "duplicates": self.duplicates.value,
            "allow_schema_upgrade": self.allow_schema_upgrade,
        }


@dataclass(frozen=True, slots=True)
class ImportResult:
    """The outcome of importing one archive into the working vault."""

    imported: tuple[str, ...] = ()
    skipped: tuple[str, ...] = ()
    overwritten: tuple[str, ...] = ()
    renamed: Mapping[str, str] = field(default_factory=dict)
    issues: tuple[ValidationIssue, ...] = ()
    checksum: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "imported", tuple(self.imported))
        object.__setattr__(self, "skipped", tuple(self.skipped))
        object.__setattr__(self, "overwritten", tuple(self.overwritten))
        object.__setattr__(self, "renamed", dict(self.renamed))
        object.__setattr__(self, "issues", tuple(self.issues))

    @property
    def touched(self) -> int:
        """Return how many documents were written."""
        return len(self.imported) + len(self.overwritten) + len(self.renamed)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "imported": list(self.imported),
            "skipped": list(self.skipped),
            "overwritten": list(self.overwritten),
            "renamed": dict(self.renamed),
            "issues": [issue.as_dict() for issue in self.issues],
            "checksum": self.checksum,
            "touched": self.touched,
        }


@dataclass(frozen=True, slots=True)
class RestorePolicy:
    """Defaults applied when resolving a restore plan."""

    default_strategy: ResolutionStrategy = ResolutionStrategy.KEEP_LOCAL
    delete_extra: bool = False
    rename_suffix: str = ".archive"

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "default_strategy",
            ResolutionStrategy.parse(self.default_strategy),
        )
        if not isinstance(self.delete_extra, bool):
            raise ValueError("delete_extra must be a boolean")
        suffix = self.rename_suffix.strip()
        if not suffix or not _PATH_SEGMENT.match(f"x{suffix}"):
            raise ValueError(f"Invalid rename suffix: {self.rename_suffix}")
        object.__setattr__(self, "rename_suffix", suffix)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "default_strategy": self.default_strategy.value,
            "delete_extra": self.delete_extra,
            "rename_suffix": self.rename_suffix,
        }


@dataclass(frozen=True, slots=True)
class RestoreEntry:
    """One row of a restore plan."""

    path: str
    kind: DiffKind
    collection: str = DEFAULT_COLLECTION
    local_sha256: str = ""
    archive_sha256: str = ""
    local_revision: int = 0
    archive_revision: int = 0
    resolution: ResolutionStrategy | None = None
    target_path: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", normalize_archive_path(self.path))
        object.__setattr__(self, "kind", DiffKind.parse(self.kind))
        object.__setattr__(self, "collection", normalize_collection(self.collection))
        for name in ("local_sha256", "archive_sha256"):
            value = getattr(self, name)
            if value and not is_sha256(value):
                raise ValueError(f"{name} must be 64 lowercase hex characters or empty")
        for name in ("local_revision", "archive_revision"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        if self.resolution is not None:
            object.__setattr__(self, "resolution", ResolutionStrategy.parse(self.resolution))
        target = self.path if not self.target_path else normalize_archive_path(self.target_path)
        object.__setattr__(self, "target_path", target)

    @property
    def needs_resolution(self) -> bool:
        """Return whether this row is a conflict without a decision yet."""
        return self.kind is DiffKind.CONFLICT and self.resolution is None

    @property
    def has_local(self) -> bool:
        """Return whether the path exists locally."""
        return bool(self.local_sha256)

    @property
    def has_archive(self) -> bool:
        """Return whether the path exists in the archive."""
        return bool(self.archive_sha256)

    def with_resolution(
        self,
        strategy: ResolutionStrategy | str,
        *,
        target_path: str = "",
    ) -> RestoreEntry:
        """Return a copy resolved with a strategy and optional target path."""
        if self.kind is not DiffKind.CONFLICT:
            raise ValueError(f"Entry is not a conflict: {self.path}")
        return RestoreEntry(
            path=self.path,
            kind=self.kind,
            collection=self.collection,
            local_sha256=self.local_sha256,
            archive_sha256=self.archive_sha256,
            local_revision=self.local_revision,
            archive_revision=self.archive_revision,
            resolution=ResolutionStrategy.parse(strategy),
            target_path=target_path or self.path,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "path": self.path,
            "kind": self.kind.value,
            "collection": self.collection,
            "local_sha256": self.local_sha256,
            "archive_sha256": self.archive_sha256,
            "local_revision": self.local_revision,
            "archive_revision": self.archive_revision,
            "resolution": None if self.resolution is None else self.resolution.value,
            "target_path": self.target_path,
        }


@dataclass(frozen=True, slots=True)
class RestorePlan:
    """A dry-run diff between an archive and the local vault."""

    entries: tuple[RestoreEntry, ...] = ()
    policy: RestorePolicy = field(default_factory=RestorePolicy)
    schema: str = VAULT_SCHEMA
    checksum: str = ""

    def __post_init__(self) -> None:
        entries = tuple(sorted(self.entries, key=lambda entry: entry.path))
        if any(not isinstance(entry, RestoreEntry) for entry in entries):
            raise ValueError("Plan entries must be RestoreEntry values")
        seen: set[str] = set()
        for entry in entries:
            if entry.path in seen:
                raise ValueError(f"Duplicate plan path: {entry.path}")
            seen.add(entry.path)
        object.__setattr__(self, "entries", entries)
        if not isinstance(self.policy, RestorePolicy):
            raise ValueError("Plan policy must be a RestorePolicy")
        parse_schema_generation(self.schema)
        expected = sha256_text(canonical_json([entry.as_dict() for entry in entries]))
        if self.checksum and self.checksum != expected:
            raise ArchiveIntegrityError("Restore plan checksum does not match its entries")
        object.__setattr__(self, "checksum", self.checksum or expected)

    @property
    def total(self) -> int:
        """Return the number of plan rows."""
        return len(self.entries)

    def counts(self) -> dict[str, int]:
        """Return a tally per diff kind, including zeroed kinds."""
        tally = {kind.value: 0 for kind in DiffKind}
        for entry in self.entries:
            tally[entry.kind.value] += 1
        return tally

    def conflicts(self) -> tuple[RestoreEntry, ...]:
        """Return every conflicting row, resolved or not."""
        return tuple(entry for entry in self.entries if entry.kind is DiffKind.CONFLICT)

    def pending(self) -> tuple[RestoreEntry, ...]:
        """Return conflicting rows that still need a decision."""
        return tuple(entry for entry in self.entries if entry.needs_resolution)

    @property
    def is_ready(self) -> bool:
        """Return whether every conflict has been resolved."""
        return not self.pending()

    @property
    def has_changes(self) -> bool:
        """Return whether applying the plan would mutate the vault."""
        return any(
            entry.kind in {DiffKind.ADDED, DiffKind.CHANGED, DiffKind.CONFLICT}
            for entry in self.entries
        )

    def entry(self, path: str) -> RestoreEntry | None:
        """Return the row for a path, if present."""
        normalized = normalize_archive_path(path)
        for entry in self.entries:
            if entry.path == normalized:
                return entry
        return None

    def with_resolution(
        self,
        path: str,
        strategy: ResolutionStrategy | str,
        *,
        target_path: str = "",
    ) -> RestorePlan:
        """Return a copy with one conflict resolved."""
        normalized = normalize_archive_path(path)
        updated: list[RestoreEntry] = []
        found = False
        for entry in self.entries:
            if entry.path == normalized:
                found = True
                updated.append(entry.with_resolution(strategy, target_path=target_path))
            else:
                updated.append(entry)
        if not found:
            raise KeyError(f"Unknown plan path: {path}")
        return RestorePlan(
            entries=tuple(updated),
            policy=self.policy,
            schema=self.schema,
        )

    def with_defaults(
        self,
        strategy: ResolutionStrategy | str | None = None,
    ) -> RestorePlan:
        """Return a copy where every pending conflict uses a default strategy."""
        active = (
            self.policy.default_strategy if strategy is None else ResolutionStrategy.parse(strategy)
        )
        updated = tuple(
            entry.with_resolution(active) if entry.needs_resolution else entry
            for entry in self.entries
        )
        return RestorePlan(entries=updated, policy=self.policy, schema=self.schema)

    def summary(self) -> str:
        """Return a one-line human summary of the plan."""
        counts = self.counts()
        pending = len(self.pending())
        parts = [f"{counts[kind.value]} {kind.value}" for kind in DiffKind if counts[kind.value]]
        text = ", ".join(parts) if parts else "empty"
        return f"{text}; {pending} unresolved" if pending else text

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "entries": [entry.as_dict() for entry in self.entries],
            "counts": self.counts(),
            "total": self.total,
            "pending": len(self.pending()),
            "ready": self.is_ready,
            "has_changes": self.has_changes,
            "summary": self.summary(),
            "policy": self.policy.as_dict(),
            "schema": self.schema,
            "checksum": self.checksum,
        }


@dataclass(frozen=True, slots=True)
class RestoreOutcome:
    """The documents a restore produced, plus what happened to each row."""

    documents: tuple[LocalDocument, ...] = ()
    applied: tuple[str, ...] = ()
    kept: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()
    renamed: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "documents", tuple(sorted(self.documents, key=lambda item: item.path))
        )
        object.__setattr__(self, "applied", tuple(self.applied))
        object.__setattr__(self, "kept", tuple(self.kept))
        object.__setattr__(self, "removed", tuple(self.removed))
        object.__setattr__(self, "renamed", dict(self.renamed))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "applied": list(self.applied),
            "kept": list(self.kept),
            "removed": list(self.removed),
            "renamed": dict(self.renamed),
            "documents": len(self.documents),
            "paths": [document.path for document in self.documents],
        }


@dataclass(frozen=True, slots=True)
class MergeConflict:
    """A deterministic record of a path present in both merged archives."""

    path: str
    left_sha256: str
    right_sha256: str
    resolution: MergeStrategy = MergeStrategy.KEEP_BOTH
    left_path: str = ""
    right_path: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", normalize_archive_path(self.path))
        for name in ("left_sha256", "right_sha256"):
            if not is_sha256(getattr(self, name)):
                raise ValueError(f"{name} must be 64 lowercase hex characters")
        object.__setattr__(self, "resolution", MergeStrategy.parse(self.resolution))
        if self.left_path:
            object.__setattr__(self, "left_path", normalize_archive_path(self.left_path))
        if self.right_path:
            object.__setattr__(self, "right_path", normalize_archive_path(self.right_path))

    @property
    def kept_both(self) -> bool:
        """Return whether both sides survived under different paths."""
        return (
            bool(self.left_path) and bool(self.right_path) and (self.left_path != self.right_path)
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "path": self.path,
            "left_sha256": self.left_sha256,
            "right_sha256": self.right_sha256,
            "resolution": self.resolution.value,
            "left_path": self.left_path,
            "right_path": self.right_path,
            "kept_both": self.kept_both,
        }


@dataclass(frozen=True, slots=True)
class MergeResult:
    """A merged archive with the conflict records produced on the way."""

    archive: Archive
    conflicts: tuple[MergeConflict, ...] = ()
    merged: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.archive, Archive):
            raise ValueError("Merge result requires an archive")
        object.__setattr__(self, "conflicts", tuple(self.conflicts))
        if not isinstance(self.merged, int) or isinstance(self.merged, bool) or self.merged < 0:
            raise ValueError("Merged count must be a non-negative integer")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "manifest": self.archive.manifest.as_dict(),
            "summary": self.archive.summary(),
            "conflicts": [conflict.as_dict() for conflict in self.conflicts],
            "merged": self.merged,
        }


@dataclass(frozen=True, slots=True)
class RetentionPolicy:
    """How many backup snapshots survive a prune."""

    max_snapshots: int = 5
    min_snapshots: int = 1
    keep_labeled: bool = True
    keep_tagged: bool = True

    def __post_init__(self) -> None:
        for name in ("max_snapshots", "min_snapshots"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if self.min_snapshots > self.max_snapshots:
            raise ValueError("min_snapshots cannot exceed max_snapshots")
        if self.max_snapshots > 100:
            raise ValueError("max_snapshots cannot exceed 100")
        for name in ("keep_labeled", "keep_tagged"):
            if not isinstance(getattr(self, name), bool):
                raise ValueError(f"{name} must be a boolean")

    def should_keep(self, record: SnapshotRecord, position: int) -> bool:
        """Return whether a snapshot survives, given its 0-based age rank."""
        if not isinstance(position, int) or position < 0:
            raise ValueError("Position must be a non-negative integer")
        if position < self.min_snapshots:
            return True
        if position < self.max_snapshots:
            return True
        if self.keep_labeled and record.label:
            return True
        return bool(self.keep_tagged and record.tags)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "max_snapshots": self.max_snapshots,
            "min_snapshots": self.min_snapshots,
            "keep_labeled": self.keep_labeled,
            "keep_tagged": self.keep_tagged,
        }


@dataclass(frozen=True, slots=True)
class SnapshotRecord:
    """A named backup of one archive."""

    snapshot_id: str
    sequence: int
    archive: Archive
    label: str = ""
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.snapshot_id, str) or not _IDENTIFIER.match(self.snapshot_id):
            raise ValueError(f"Invalid snapshot id: {self.snapshot_id}")
        if (
            not isinstance(self.sequence, int)
            or isinstance(self.sequence, bool)
            or self.sequence < 1
        ):
            raise ValueError("Snapshot sequence must be a positive integer")
        if not isinstance(self.archive, Archive):
            raise ValueError("Snapshot archive must be an Archive")
        object.__setattr__(self, "label", normalize_label(self.label))
        tags = tuple(sorted({str(tag).strip().casefold() for tag in self.tags if str(tag).strip()}))
        if len(tags) > MAX_SNAPSHOT_TAGS:
            raise ValueError(f"Snapshot supports at most {MAX_SNAPSHOT_TAGS} tags")
        object.__setattr__(self, "tags", tags)

    @property
    def checksum(self) -> str:
        """Return the archived manifest checksum."""
        return self.archive.checksum

    @property
    def size(self) -> int:
        """Return the archived total size."""
        return self.archive.total_size

    def as_dict(self, *, include_entries: bool = False) -> dict[str, object]:
        """Return a JSON-safe representation."""
        payload: dict[str, object] = {
            "snapshot_id": self.snapshot_id,
            "sequence": self.sequence,
            "label": self.label,
            "tags": list(self.tags),
            "checksum": self.checksum,
            "documents": len(self.archive.documents),
            "size": self.size,
            "schema": self.archive.manifest.schema,
        }
        if include_entries:
            payload["manifest"] = self.archive.manifest.as_dict()
        return payload


@dataclass(frozen=True, slots=True)
class MigrationStep:
    """One adapter hop applied while upgrading an archive payload."""

    source: ArchiveVersion
    target: ArchiveVersion
    description: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "source", ArchiveVersion.parse(self.source))
        object.__setattr__(self, "target", ArchiveVersion.parse(self.target))
        if self.source.number >= self.target.number:
            raise ValueError("Migration steps must move forward")
        if not isinstance(self.description, str) or not self.description.strip():
            raise ValueError("Migration step description cannot be blank")

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {
            "source": self.source.value,
            "target": self.target.value,
            "description": self.description,
        }


@dataclass(frozen=True, slots=True)
class MigrationOutcome:
    """The upgraded archive and the adapters that produced it."""

    archive: Archive
    source: ArchiveVersion
    target: ArchiveVersion
    steps: tuple[MigrationStep, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.archive, Archive):
            raise ValueError("Migration outcome requires an archive")
        object.__setattr__(self, "source", ArchiveVersion.parse(self.source))
        object.__setattr__(self, "target", ArchiveVersion.parse(self.target))
        object.__setattr__(self, "steps", tuple(self.steps))

    @property
    def already_current(self) -> bool:
        """Return whether no adapter had to run."""
        return not self.steps

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "source": self.source.value,
            "target": self.target.value,
            "already_current": self.already_current,
            "steps": [step.as_dict() for step in self.steps],
            "manifest": self.archive.manifest.as_dict(),
        }


@dataclass(frozen=True, slots=True)
class PortabilityEvent:
    """One audit entry in the service's monotonic operation log."""

    sequence: int
    action: str
    subject: str = ""
    detail: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if (
            not isinstance(self.sequence, int)
            or isinstance(self.sequence, bool)
            or self.sequence < 1
        ):
            raise ValueError("Event sequence must be a positive integer")
        if not isinstance(self.action, str) or not self.action.strip():
            raise ValueError("Event action cannot be blank")
        object.__setattr__(self, "detail", dict(self.detail))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "action": self.action,
            "subject": self.subject,
            "detail": dict(self.detail),
        }
