"""Core value objects for the RedScribe v6 vault storage backend.

The vault package is deliberately self-contained: every type used by the storage
engine, the API envelope layer, and the command line front end is declared in
this module.  The objects are immutable, validated on construction, and expose
stable ``as_dict`` / ``from_dict`` helpers so that callers can persist them as
canonical JSON without re-implementing the validation rules.

Validation is intentionally strict at the boundary.  Document identifiers may
only contain a small alphabet, tags are lower-cased and de-duplicated, snapshot
paths must be safe relative paths, and numeric fields must be non-negative
integers.  Higher layers can therefore assume that a successfully constructed
value object is internally consistent.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, TypeVar

SCHEMA_VERSION = 1

MAX_DOCUMENT_BYTES = 5 * 1024 * 1024
MAX_TITLE_LENGTH = 240
MAX_TAG_LENGTH = 64
MAX_TAGS = 32
MAX_NOTE_LENGTH = 500
MAX_ID_VALUE_LENGTH = 128
MAX_PATH_LENGTH = 512
MAX_SNAPSHOT_LABEL_LENGTH = 200
MAX_SNAPSHOT_ID_LENGTH = 128
MAX_REASON_LENGTH = 240
MAX_DETAIL_LENGTH = 2000
MAX_CHECKSUM_LENGTH = 128

_ID_ALPHABET = frozenset("-_.")
_TAG_ALPHABET = frozenset("-_.")
_ACTION_ALPHABET = frozenset("-_.")
_SEVERITIES = ("info", "warning", "error", "critical")


class StorageTier(str, Enum):
    """Temperature tiers used when planning archival movement of objects."""

    HOT = "hot"
    WARM = "warm"
    COLD = "cold"
    ARCHIVE = "archive"

    @property
    def rank(self) -> int:
        """Return a stable ordering rank, hottest first."""

        return _TIER_RANK[self]

    @property
    def is_cold(self) -> bool:
        """Return ``True`` for tiers that should not be read eagerly."""

        return self in {StorageTier.COLD, StorageTier.ARCHIVE}

    def next_cooler(self) -> StorageTier:
        """Return the next colder tier, saturating at ``ARCHIVE``."""

        order = (
            StorageTier.HOT,
            StorageTier.WARM,
            StorageTier.COLD,
            StorageTier.ARCHIVE,
        )
        return order[min(order.index(self) + 1, len(order) - 1)]

    @classmethod
    def for_age(
        cls,
        age_ticks: int,
        *,
        warm_after: int = 10,
        cold_after: int = 100,
        archive_after: int = 1000,
    ) -> StorageTier:
        """Classify an object age into a storage tier.

        The thresholds are inclusive: an object whose age equals ``warm_after``
        is considered warm.  Negative ages are rejected because they almost
        always indicate a clock or bookkeeping error.
        """

        ensure_tick(age_ticks, "age_ticks")
        if age_ticks >= archive_after:
            return StorageTier.ARCHIVE
        if age_ticks >= cold_after:
            return StorageTier.COLD
        if age_ticks >= warm_after:
            return StorageTier.WARM
        return StorageTier.HOT


_TIER_RANK = {
    StorageTier.HOT: 0,
    StorageTier.WARM: 1,
    StorageTier.COLD: 2,
    StorageTier.ARCHIVE: 3,
}


class DocumentKind(str, Enum):
    """The kinds of records a RedScribe vault can contain."""

    NOTE = "note"
    FINDING = "finding"
    EVIDENCE = "evidence"
    ENGAGEMENT = "engagement"
    REPORT = "report"
    PLAYBOOK = "playbook"
    ARTIFACT = "artifact"

    @property
    def is_structured(self) -> bool:
        """Return whether the kind normally carries machine-readable fields."""

        return self in {
            DocumentKind.FINDING,
            DocumentKind.EVIDENCE,
            DocumentKind.ENGAGEMENT,
            DocumentKind.ARTIFACT,
        }

    @property
    def sort_rank(self) -> int:
        """Return the canonical list ordering for the kind."""

        return _KIND_RANK[self]

    @classmethod
    def all_values(cls) -> tuple[str, ...]:
        """Return every kind value in declaration order."""

        return tuple(item.value for item in cls)


_KIND_RANK = {
    DocumentKind.ENGAGEMENT: 0,
    DocumentKind.NOTE: 1,
    DocumentKind.FINDING: 2,
    DocumentKind.EVIDENCE: 3,
    DocumentKind.ARTIFACT: 4,
    DocumentKind.PLAYBOOK: 5,
    DocumentKind.REPORT: 6,
}


class ChecksumAlgorithm(str, Enum):
    """Supported content digest algorithms."""

    SHA256 = "sha256"
    SHA1 = "sha1"
    BLAKE2B = "blake2b"

    @property
    def digest_bytes(self) -> int:
        """Return the digest length in bytes."""

        return _DIGEST_SIZES[self]

    @property
    def digest_hex_length(self) -> int:
        """Return the hexadecimal digest length."""

        return self.digest_bytes * 2

    @property
    def is_secure(self) -> bool:
        """Return whether the algorithm is suitable for collision resistance."""

        return self is not ChecksumAlgorithm.SHA1

    @classmethod
    def default(cls) -> ChecksumAlgorithm:
        """Return the package default algorithm."""

        return cls.SHA256


_DIGEST_SIZES = {
    ChecksumAlgorithm.SHA256: 32,
    ChecksumAlgorithm.SHA1: 20,
    ChecksumAlgorithm.BLAKE2B: 64,
}


class CompressionCodec(str, Enum):
    """Compression codecs understood by the codec module."""

    NONE = "none"
    ZLIB = "zlib"

    @property
    def is_compressed(self) -> bool:
        """Return whether the codec actually transforms the payload."""

        return self is CompressionCodec.ZLIB


class SnapshotKind(str, Enum):
    """Provenance labels attached to snapshots."""

    MANUAL = "manual"
    AUTOMATIC = "automatic"
    PRE_RESTORE = "pre_restore"

    @property
    def is_system(self) -> bool:
        """Return whether the snapshot is created by the storage engine."""

        return self in {SnapshotKind.AUTOMATIC, SnapshotKind.PRE_RESTORE}

    @property
    def priority(self) -> int:
        """Return a retention priority; larger means more important."""

        return {
            SnapshotKind.MANUAL: 3,
            SnapshotKind.PRE_RESTORE: 2,
            SnapshotKind.AUTOMATIC: 1,
        }[self]


_KINDS = {item.value: item for item in DocumentKind}
_TIERS = {item.value: item for item in StorageTier}
_ALGORITHMS = {item.value: item for item in ChecksumAlgorithm}
_CODECS = {item.value: item for item in CompressionCodec}
_SNAPSHOT_KINDS = {item.value: item for item in SnapshotKind}


_E = TypeVar("_E", bound=Enum)


def _coerce_enum(value: str, mapping: dict[str, _E], label: str) -> _E:
    normalized = value.strip().lower()
    try:
        return mapping[normalized]
    except KeyError as exc:
        allowed = ", ".join(sorted(mapping))
        raise ValueError(f"unknown {label}: {value!r}; allowed: {allowed}") from exc


def validate_kind(value: str | DocumentKind) -> DocumentKind:
    """Return a :class:`DocumentKind` for ``value`` or raise ``ValueError``."""

    if isinstance(value, DocumentKind):
        return value
    if not isinstance(value, str):
        raise TypeError("document kind must be a string or DocumentKind")
    return _coerce_enum(value, _KINDS, "document kind")


def validate_tier(value: str | StorageTier) -> StorageTier:
    """Return a :class:`StorageTier` for ``value`` or raise ``ValueError``."""

    if isinstance(value, StorageTier):
        return value
    if not isinstance(value, str):
        raise TypeError("storage tier must be a string or StorageTier")
    return _coerce_enum(value, _TIERS, "storage tier")


def validate_checksum_algorithm(value: str | ChecksumAlgorithm) -> ChecksumAlgorithm:
    """Return a checksum algorithm for ``value`` or raise ``ValueError``."""

    if isinstance(value, ChecksumAlgorithm):
        return value
    if not isinstance(value, str):
        raise TypeError("checksum algorithm must be a string or ChecksumAlgorithm")
    return _coerce_enum(value, _ALGORITHMS, "checksum algorithm")


def validate_compression_codec(value: str | CompressionCodec) -> CompressionCodec:
    """Return a compression codec for ``value`` or raise ``ValueError``."""

    if isinstance(value, CompressionCodec):
        return value
    if not isinstance(value, str):
        raise TypeError("compression codec must be a string or CompressionCodec")
    return _coerce_enum(value, _CODECS, "compression codec")


def validate_snapshot_kind(value: str | SnapshotKind) -> SnapshotKind:
    """Return a snapshot kind for ``value`` or raise ``ValueError``."""

    if isinstance(value, SnapshotKind):
        return value
    if not isinstance(value, str):
        raise TypeError("snapshot kind must be a string or SnapshotKind")
    return _coerce_enum(value, _SNAPSHOT_KINDS, "snapshot kind")


def ensure_tick(value: int, name: str = "tick") -> int:
    """Validate a non-negative integer tick value."""

    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an int")
    if value < 0:
        raise ValueError(f"{name} must be non-negative")
    return value


def ensure_size(value: int, name: str = "size") -> int:
    """Validate a non-negative size value."""

    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an int")
    if value < 0:
        raise ValueError(f"{name} must be non-negative")
    return value


def ensure_positive(value: int, name: str = "value") -> int:
    """Validate a strictly positive integer."""

    ensure_size(value, name)
    if value < 1:
        raise ValueError(f"{name} must be >= 1")
    return value


def ensure_text(value: str, name: str, *, max_length: int | None = None) -> str:
    """Validate a string, optionally enforcing a maximum length."""

    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string")
    if max_length is not None and len(value) > max_length:
        raise ValueError(f"{name} exceeds {max_length} characters")
    return value


def normalize_path(path: str) -> str:
    """Normalize a vault-relative path and reject unsafe inputs.

    Backslashes are converted to forward slashes, empty and ``.`` segments are
    dropped, and resolvable ``..`` segments are collapsed.  A ``..`` segment
    that would escape the vault root is rejected.  The result never starts with
    a slash and never contains a drive prefix.  This is deliberately stricter
    than :func:`posixpath.normpath` because vault paths are used to join against
    a trusted root directory.
    """

    if not isinstance(path, str):
        raise TypeError("path must be a string")
    raw = path.strip().replace("\\", "/")
    if not raw:
        raise ValueError("path must not be empty")
    if raw.startswith("/"):
        raise ValueError(f"absolute paths are not allowed: {path!r}")
    if len(raw) > MAX_PATH_LENGTH:
        raise ValueError(f"path exceeds {MAX_PATH_LENGTH} characters")
    if "\x00" in raw:
        raise ValueError("path must not contain NUL bytes")
    if len(raw) >= 2 and raw[1] == ":" and raw[0].isalpha():
        raise ValueError(f"drive-qualified paths are not allowed: {path!r}")
    parts: list[str] = []
    for part in raw.split("/"):
        if part in {"", "."}:
            continue
        if part == "..":
            if not parts:
                raise ValueError(f"path traversal is not allowed: {path!r}")
            parts.pop()
            continue
        if part.strip() != part:
            raise ValueError(f"path segments must not contain padding: {part!r}")
        parts.append(part)
    if not parts:
        raise ValueError("path resolves to empty")
    normalized = "/".join(parts)
    if len(normalized) > MAX_PATH_LENGTH:
        raise ValueError(f"normalized path exceeds {MAX_PATH_LENGTH} characters")
    return normalized


def is_safe_relative_path(path: str) -> bool:
    """Return ``True`` when ``path`` is a safe vault-relative path."""

    try:
        normalize_path(path)
    except (TypeError, ValueError):
        return False
    return True


def is_truthy_tick(value: Any) -> bool:
    """Return ``True`` when ``value`` is a well-formed tick integer."""

    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def normalize_tag(tag: str) -> str:
    """Normalize and validate a single tag."""

    if not isinstance(tag, str):
        raise TypeError("tag must be a string")
    cleaned = tag.strip().lower()
    if not cleaned:
        raise ValueError("tag must not be empty")
    if len(cleaned) > MAX_TAG_LENGTH:
        raise ValueError(f"tag exceeds {MAX_TAG_LENGTH} characters: {cleaned!r}")
    for char in cleaned:
        if not (char.isalnum() or char in _TAG_ALPHABET):
            raise ValueError(f"invalid tag character: {char!r}")
    return cleaned


def normalize_tags(
    tags: tuple[str, ...] | list[str] | str | None,
) -> tuple[str, ...]:
    """Normalize, validate, and de-duplicate a tag collection.

    Ordering is preserved by first occurrence.  Empty tags are skipped so that
    UI bindings can send partially filled forms without failing validation.
    """

    if tags is None:
        return ()
    if isinstance(tags, str):
        tags = (tags,)
    if not isinstance(tags, (list, tuple)):
        raise TypeError("tags must be a list or tuple of strings")
    seen: set[str] = set()
    result: list[str] = []
    for tag in tags:
        if not isinstance(tag, str):
            raise TypeError("each tag must be a string")
        if not tag.strip():
            continue
        cleaned = normalize_tag(tag)
        if cleaned in seen:
            continue
        seen.add(cleaned)
        result.append(cleaned)
    if len(result) > MAX_TAGS:
        raise ValueError(f"too many tags: {len(result)} > {MAX_TAGS}")
    return tuple(result)


def validate_id_value(value: str, *, name: str = "document id") -> str:
    """Validate the opaque value portion of a document identifier."""

    if not isinstance(value, str):
        raise TypeError(f"{name} value must be a string")
    normalized = value.strip()
    if not normalized:
        raise ValueError(f"{name} value must not be empty")
    if len(normalized) > MAX_ID_VALUE_LENGTH:
        raise ValueError(f"{name} exceeds {MAX_ID_VALUE_LENGTH} characters")
    for char in normalized:
        if not (char.isalnum() or char in _ID_ALPHABET or char == ":"):
            raise ValueError(f"invalid {name} character: {char!r}")
    return normalized


def id_text(kind: DocumentKind | str, value: str) -> str:
    """Render a document identifier as ``kind:value``."""

    resolved = validate_kind(kind)
    normalized = validate_id_value(value)
    return f"{resolved.value}:{normalized}"


def split_id_text(raw: str) -> tuple[DocumentKind, str]:
    """Split a textual identifier into a kind and value."""

    if not isinstance(raw, str):
        raise TypeError("document id must be a string")
    text = raw.strip()
    if ":" not in text:
        raise ValueError(f"invalid document id: {raw!r}")
    kind_raw, value_raw = text.split(":", 1)
    kind = validate_kind(kind_raw)
    value = validate_id_value(value_raw)
    return kind, value


def validate_snapshot_id(value: str) -> str:
    """Validate a snapshot identifier."""

    if not isinstance(value, str):
        raise TypeError("snapshot id must be a string")
    normalized = value.strip()
    if not normalized:
        raise ValueError("snapshot id must not be empty")
    if len(normalized) > MAX_SNAPSHOT_ID_LENGTH:
        raise ValueError(f"snapshot id exceeds {MAX_SNAPSHOT_ID_LENGTH} characters")
    for char in normalized:
        if not (char.isalnum() or char in _ID_ALPHABET or char == ":"):
            raise ValueError(f"invalid snapshot id character: {char!r}")
    return normalized


def validate_action(value: str) -> str:
    """Validate a journal action label."""

    if not isinstance(value, str):
        raise TypeError("journal action must be a string")
    normalized = value.strip().lower()
    if not normalized:
        raise ValueError("journal action must not be empty")
    if len(normalized) > 64:
        raise ValueError("journal action exceeds 64 characters")
    for char in normalized:
        if not (char.isalnum() or char in _ACTION_ALPHABET):
            raise ValueError(f"invalid journal action character: {char!r}")
    return normalized


def validate_checksum_text(value: str) -> str:
    """Validate and normalize an opaque checksum string."""

    if not isinstance(value, str):
        raise TypeError("checksum must be a string")
    normalized = value.strip().lower()
    if not normalized:
        raise ValueError("checksum must not be empty")
    if len(normalized) > MAX_CHECKSUM_LENGTH:
        raise ValueError(f"checksum exceeds {MAX_CHECKSUM_LENGTH} characters")
    for char in normalized:
        if not (char.isalnum() or char in "-_"):
            raise ValueError(f"invalid checksum character: {char!r}")
    return normalized


def validate_severity(value: str) -> str:
    """Validate an integrity issue severity label."""

    if not isinstance(value, str):
        raise TypeError("severity must be a string")
    normalized = value.strip().lower()
    if normalized not in _SEVERITIES:
        allowed = ", ".join(_SEVERITIES)
        raise ValueError(f"invalid severity: {value!r}; allowed: {allowed}")
    return normalized


@dataclass(frozen=True, slots=True)
class DocumentId:
    """A stable identifier composed of a document kind and opaque value."""

    kind: DocumentKind
    value: str

    def __post_init__(self) -> None:
        kind = validate_kind(self.kind)
        value = validate_id_value(self.value)
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "value", value)

    @property
    def text(self) -> str:
        """Return the canonical ``kind:value`` representation."""

        return f"{self.kind.value}:{self.value}"

    @property
    def path(self) -> str:
        """Return the kind-qualified relative path stem."""

        return f"{self.kind.value}/{self.value}"

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-serializable representation."""

        return {"kind": self.kind.value, "value": self.value, "text": self.text}

    @classmethod
    def parse(cls, raw: str) -> DocumentId:
        """Parse a ``kind:value`` identifier."""

        kind, value = split_id_text(raw)
        return cls(kind=kind, value=value)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> DocumentId:
        """Build an identifier from a serialized mapping."""

        kind = payload.get("kind")
        value = payload.get("value")
        if isinstance(kind, str) and isinstance(value, str):
            return cls(kind=validate_kind(kind), value=value)
        text = payload.get("text")
        if isinstance(text, str):
            return cls.parse(text)
        raise ValueError("document id mapping must contain kind/value or text")

    def matches(self, other: DocumentId | str) -> bool:
        """Return whether ``other`` identifies the same document."""

        if isinstance(other, DocumentId):
            return self == other
        try:
            return self == DocumentId.parse(other)
        except (TypeError, ValueError):
            return False


@dataclass(frozen=True, slots=True)
class Document:
    """A stored document head plus its content metadata."""

    id: DocumentId
    kind: DocumentKind
    title: str
    body: str
    revision: int
    checksum: str
    size: int
    created_tick: int
    updated_tick: int
    tags: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        kind = validate_kind(self.kind)
        if kind is not self.kind:
            object.__setattr__(self, "kind", kind)
        if self.id.kind != kind:
            raise ValueError("document id kind does not match document kind")
        title = ensure_text(self.title, "title", max_length=MAX_TITLE_LENGTH).strip()
        if not title:
            raise ValueError("document title must not be empty")
        if title != self.title:
            object.__setattr__(self, "title", title)
        if not isinstance(self.body, str):
            raise TypeError("document body must be a string")
        revision = ensure_positive(self.revision, "revision")
        checksum = validate_checksum_text(self.checksum)
        size = ensure_size(self.size, "size")
        created = ensure_tick(self.created_tick, "created_tick")
        updated = ensure_tick(self.updated_tick, "updated_tick")
        if updated < created:
            raise ValueError("updated_tick must be >= created_tick")
        tags = normalize_tags(self.tags)
        object.__setattr__(self, "revision", revision)
        object.__setattr__(self, "checksum", checksum)
        object.__setattr__(self, "size", size)
        object.__setattr__(self, "created_tick", created)
        object.__setattr__(self, "updated_tick", updated)
        object.__setattr__(self, "tags", tags)

    @property
    def summary(self) -> str:
        """Return a short single-line summary suitable for tables."""

        compact = " ".join(self.body.split())
        if len(compact) <= 80:
            return compact
        return compact[:77] + "..."

    @property
    def age_ticks(self) -> int:
        """Return the age implied by the stored timestamps."""

        return self.updated_tick - self.created_tick

    @property
    def tag_set(self) -> frozenset[str]:
        """Return the tags as an immutable set."""

        return frozenset(self.tags)

    def matches_kind(self, kind: DocumentKind | str) -> bool:
        """Return whether the document is of ``kind``."""

        return self.kind is validate_kind(kind)

    def has_tag(self, tag: str) -> bool:
        """Return whether the normalized tag is present."""

        return normalize_tag(tag) in self.tag_set

    def with_revision(
        self,
        *,
        revision: int,
        checksum: str,
        size: int,
        updated_tick: int,
        body: str | None = None,
        title: str | None = None,
        tags: tuple[str, ...] | list[str] | None = None,
    ) -> Document:
        """Return a copy updated for a new revision."""

        return Document(
            id=self.id,
            kind=self.kind,
            title=self.title if title is None else title,
            body=self.body if body is None else body,
            revision=revision,
            checksum=checksum,
            size=size,
            created_tick=self.created_tick,
            updated_tick=updated_tick,
            tags=self.tags if tags is None else normalize_tags(tags),
        )

    def with_body(self, body: str, *, checksum: str, size: int, updated_tick: int) -> Document:
        """Return a copy with a replaced body and matching metadata."""

        return self.with_revision(
            revision=self.revision + 1,
            checksum=checksum,
            size=size,
            updated_tick=updated_tick,
            body=body,
        )

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "id": self.id.as_dict(),
            "kind": self.kind.value,
            "title": self.title,
            "body": self.body,
            "revision": self.revision,
            "checksum": self.checksum,
            "size": self.size,
            "created_tick": self.created_tick,
            "updated_tick": self.updated_tick,
            "tags": list(self.tags),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> Document:
        """Build a document from a serialized mapping."""

        id_payload = payload.get("id")
        if isinstance(id_payload, dict):
            document_id = DocumentId.from_dict(id_payload)
        elif isinstance(id_payload, str):
            document_id = DocumentId.parse(id_payload)
        else:
            raise ValueError("document payload must contain an id")
        kind = payload.get("kind", document_id.kind.value)
        title = payload.get("title")
        body = payload.get("body")
        revision = payload.get("revision")
        checksum = payload.get("checksum")
        size = payload.get("size")
        created_tick = payload.get("created_tick")
        updated_tick = payload.get("updated_tick")
        tags = payload.get("tags", [])
        if not isinstance(kind, str):
            raise ValueError("document kind must be a string")
        if not isinstance(title, str):
            raise ValueError("document title must be a string")
        if not isinstance(body, str):
            raise ValueError("document body must be a string")
        if not isinstance(revision, int) or isinstance(revision, bool):
            raise ValueError("document revision must be an int")
        if not isinstance(checksum, str):
            raise ValueError("document checksum must be a string")
        if not isinstance(size, int) or isinstance(size, bool):
            raise ValueError("document size must be an int")
        if not isinstance(created_tick, int) or isinstance(created_tick, bool):
            raise ValueError("document created_tick must be an int")
        if not isinstance(updated_tick, int) or isinstance(updated_tick, bool):
            raise ValueError("document updated_tick must be an int")
        if not isinstance(tags, (list, tuple)) or not all(isinstance(tag, str) for tag in tags):
            raise ValueError("document tags must be a list of strings")
        return cls(
            id=document_id,
            kind=validate_kind(kind),
            title=title,
            body=body,
            revision=revision,
            checksum=checksum,
            size=size,
            created_tick=created_tick,
            updated_tick=updated_tick,
            tags=normalize_tags(tuple(tags)),
        )


@dataclass(frozen=True, slots=True)
class Revision:
    """A single immutable revision entry in a document chain."""

    document_id: DocumentId
    number: int
    checksum: str
    size: int
    parent: int | None
    created_tick: int
    note: str = ""

    def __post_init__(self) -> None:
        number = ensure_positive(self.number, "number")
        checksum = validate_checksum_text(self.checksum)
        size = ensure_size(self.size, "size")
        parent = self.parent
        if parent is not None:
            parent = ensure_positive(parent, "parent")
            if parent >= number:
                raise ValueError("parent revision must be < revision number")
        created = ensure_tick(self.created_tick, "created_tick")
        note = ensure_text(self.note, "note", max_length=MAX_NOTE_LENGTH).strip()
        object.__setattr__(self, "number", number)
        object.__setattr__(self, "checksum", checksum)
        object.__setattr__(self, "size", size)
        object.__setattr__(self, "parent", parent)
        object.__setattr__(self, "created_tick", created)
        object.__setattr__(self, "note", note)

    @property
    def is_root(self) -> bool:
        """Return whether this revision has no parent."""

        return self.parent is None

    def next_number(self) -> int:
        """Return the natural successor revision number."""

        return self.number + 1

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "document_id": self.document_id.as_dict(),
            "number": self.number,
            "checksum": self.checksum,
            "size": self.size,
            "parent": self.parent,
            "created_tick": self.created_tick,
            "note": self.note,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> Revision:
        """Build a revision from a serialized mapping."""

        document_id = DocumentId.from_dict(_require_mapping(payload, "document_id"))
        number = _require_int(payload, "number")
        checksum = _require_str(payload, "checksum")
        size = _require_int(payload, "size")
        parent_raw = payload.get("parent")
        parent = None if parent_raw is None else _require_int(payload, "parent")
        created_tick = _require_int(payload, "created_tick")
        note = payload.get("note", "")
        if not isinstance(note, str):
            raise ValueError("revision note must be a string")
        return cls(
            document_id=document_id,
            number=number,
            checksum=checksum,
            size=size,
            parent=parent,
            created_tick=created_tick,
            note=note,
        )


@dataclass(frozen=True, slots=True)
class RevisionChain:
    """An ordered collection of revisions for a single document."""

    document_id: DocumentId
    revisions: tuple[Revision, ...]
    head: int | None

    def __post_init__(self) -> None:
        ordered = tuple(sorted(self.revisions, key=lambda item: item.number))
        for revision in ordered:
            if revision.document_id != self.document_id:
                raise ValueError("revision chain contains a foreign document revision")
        numbers = [revision.number for revision in ordered]
        if len(numbers) != len(set(numbers)):
            raise ValueError("revision chain contains duplicate numbers")
        expected_head = ordered[-1].number if ordered else None
        object.__setattr__(self, "revisions", ordered)
        object.__setattr__(self, "head", expected_head)

    @property
    def count(self) -> int:
        """Return the number of revisions in the chain."""

        return len(self.revisions)

    @property
    def numbers(self) -> tuple[int, ...]:
        """Return revision numbers in ascending order."""

        return tuple(revision.number for revision in self.revisions)

    @property
    def span(self) -> int:
        """Return the inclusive numeric span covered by the chain."""

        if not self.revisions:
            return 0
        return self.revisions[-1].number - self.revisions[0].number + 1

    def latest(self) -> Revision | None:
        """Return the newest revision, if any."""

        if not self.revisions:
            return None
        return self.revisions[-1]

    def oldest(self) -> Revision | None:
        """Return the oldest revision, if any."""

        if not self.revisions:
            return None
        return self.revisions[0]

    def get(self, number: int) -> Revision | None:
        """Return the revision with ``number`` or ``None``."""

        for revision in self.revisions:
            if revision.number == number:
                return revision
        return None

    def gaps(self) -> tuple[int, ...]:
        """Return missing revision numbers within the chain span."""

        if not self.revisions:
            return ()
        present = set(self.numbers)
        return tuple(
            number
            for number in range(self.revisions[0].number, self.revisions[-1].number + 1)
            if number not in present
        )

    def with_revision(self, revision: Revision) -> RevisionChain:
        """Return a new chain containing ``revision``."""

        if revision.document_id != self.document_id:
            raise ValueError("cannot append a foreign document revision")
        return RevisionChain(
            document_id=self.document_id,
            revisions=(*self.revisions, revision),
            head=None,
        )

    def truncate(self, keep: int) -> RevisionChain:
        """Return a chain containing only the newest ``keep`` revisions."""

        if keep < 0:
            raise ValueError("keep must be non-negative")
        return RevisionChain(
            document_id=self.document_id,
            revisions=self.revisions[-keep:] if keep else (),
            head=None,
        )

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "document_id": self.document_id.as_dict(),
            "head": self.head,
            "count": self.count,
            "revisions": [revision.as_dict() for revision in self.revisions],
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> RevisionChain:
        """Build a chain from a serialized mapping."""

        document_id = DocumentId.from_dict(_require_mapping(payload, "document_id"))
        raw_revisions = payload.get("revisions", [])
        if not isinstance(raw_revisions, list):
            raise ValueError("revision chain revisions must be a list")
        revisions: list[Revision] = []
        for item in raw_revisions:
            if not isinstance(item, dict):
                raise ValueError("revision entries must be mappings")
            revisions.append(Revision.from_dict(item))
        return cls(document_id=document_id, revisions=tuple(revisions), head=None)


@dataclass(frozen=True, slots=True)
class VaultManifest:
    """A compact summary of the vault state stored at the root."""

    schema: int
    document_count: int
    revision_count: int
    total_bytes: int
    head_revision: int | None
    created_tick: int

    def __post_init__(self) -> None:
        schema = ensure_positive(self.schema, "schema")
        document_count = ensure_size(self.document_count, "document_count")
        revision_count = ensure_size(self.revision_count, "revision_count")
        total_bytes = ensure_size(self.total_bytes, "total_bytes")
        created_tick = ensure_tick(self.created_tick, "created_tick")
        head = self.head_revision
        if head is not None:
            head = ensure_positive(head, "head_revision")
        object.__setattr__(self, "schema", schema)
        object.__setattr__(self, "document_count", document_count)
        object.__setattr__(self, "revision_count", revision_count)
        object.__setattr__(self, "total_bytes", total_bytes)
        object.__setattr__(self, "head_revision", head)
        object.__setattr__(self, "created_tick", created_tick)

    @classmethod
    def empty(cls) -> VaultManifest:
        """Return the manifest used for a newly created vault."""

        return cls(
            schema=SCHEMA_VERSION,
            document_count=0,
            revision_count=0,
            total_bytes=0,
            head_revision=None,
            created_tick=0,
        )

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "schema": self.schema,
            "document_count": self.document_count,
            "revision_count": self.revision_count,
            "total_bytes": self.total_bytes,
            "head_revision": self.head_revision,
            "created_tick": self.created_tick,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> VaultManifest:
        """Build a manifest from a serialized mapping."""

        head_raw = payload.get("head_revision")
        head = None if head_raw is None else _require_int(payload, "head_revision")
        return cls(
            schema=_require_int(payload, "schema"),
            document_count=_require_int(payload, "document_count"),
            revision_count=_require_int(payload, "revision_count"),
            total_bytes=_require_int(payload, "total_bytes"),
            head_revision=head,
            created_tick=_require_int(payload, "created_tick"),
        )


@dataclass(frozen=True, slots=True)
class SnapshotEntry:
    """One logical document captured inside a snapshot."""

    path: str
    checksum: str
    size: int
    revision: int | None

    def __post_init__(self) -> None:
        path = normalize_path(self.path)
        checksum = validate_checksum_text(self.checksum)
        size = ensure_size(self.size, "size")
        revision = self.revision
        if revision is not None:
            revision = ensure_positive(revision, "revision")
        object.__setattr__(self, "path", path)
        object.__setattr__(self, "checksum", checksum)
        object.__setattr__(self, "size", size)
        object.__setattr__(self, "revision", revision)

    @property
    def key(self) -> str:
        """Return a stable map key for the entry."""

        return self.path

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "path": self.path,
            "checksum": self.checksum,
            "size": self.size,
            "revision": self.revision,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> SnapshotEntry:
        """Build an entry from a serialized mapping."""

        revision_raw = payload.get("revision")
        revision = None if revision_raw is None else _require_int(payload, "revision")
        return cls(
            path=_require_str(payload, "path"),
            checksum=_require_str(payload, "checksum"),
            size=_require_int(payload, "size"),
            revision=revision,
        )


@dataclass(frozen=True, slots=True)
class Snapshot:
    """An immutable point-in-time view of the vault document set."""

    id: str
    kind: SnapshotKind
    label: str
    created_tick: int
    entries: tuple[SnapshotEntry, ...]
    checksum: str
    size: int

    def __post_init__(self) -> None:
        identifier = validate_snapshot_id(self.id)
        kind = validate_snapshot_kind(self.kind)
        label = ensure_text(self.label, "label", max_length=MAX_SNAPSHOT_LABEL_LENGTH).strip()
        created_tick = ensure_tick(self.created_tick, "created_tick")
        entries = tuple(sorted(self.entries, key=lambda item: item.path))
        paths = [entry.path for entry in entries]
        if len(paths) != len(set(paths)):
            raise ValueError("snapshot contains duplicate paths")
        checksum = validate_checksum_text(self.checksum)
        size = ensure_size(self.size, "size")
        object.__setattr__(self, "id", identifier)
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "label", label)
        object.__setattr__(self, "created_tick", created_tick)
        object.__setattr__(self, "entries", entries)
        object.__setattr__(self, "checksum", checksum)
        object.__setattr__(self, "size", size)

    @property
    def count(self) -> int:
        """Return the number of captured entries."""

        return len(self.entries)

    @property
    def paths(self) -> tuple[str, ...]:
        """Return captured paths in sorted order."""

        return tuple(entry.path for entry in self.entries)

    @property
    def total_size(self) -> int:
        """Return the sum of captured entry sizes."""

        return sum(entry.size for entry in self.entries)

    def get(self, path: str) -> SnapshotEntry | None:
        """Return the captured entry for ``path`` or ``None``."""

        normalized = normalize_path(path)
        for entry in self.entries:
            if entry.path == normalized:
                return entry
        return None

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "id": self.id,
            "kind": self.kind.value,
            "label": self.label,
            "created_tick": self.created_tick,
            "entries": [entry.as_dict() for entry in self.entries],
            "checksum": self.checksum,
            "size": self.size,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> Snapshot:
        """Build a snapshot from a serialized mapping."""

        raw_entries = payload.get("entries", [])
        if not isinstance(raw_entries, list):
            raise ValueError("snapshot entries must be a list")
        entries: list[SnapshotEntry] = []
        for item in raw_entries:
            if not isinstance(item, dict):
                raise ValueError("snapshot entries must be mappings")
            entries.append(SnapshotEntry.from_dict(item))
        return cls(
            id=_require_str(payload, "id"),
            kind=validate_snapshot_kind(_require_str(payload, "kind")),
            label=payload.get("label", "") if isinstance(payload.get("label", ""), str) else "",
            created_tick=_require_int(payload, "created_tick"),
            entries=tuple(entries),
            checksum=_require_str(payload, "checksum"),
            size=_require_int(payload, "size"),
        )


@dataclass(frozen=True, slots=True)
class DiffEntry:
    """A single logical path difference between two snapshot views."""

    path: str
    before: SnapshotEntry | None
    after: SnapshotEntry | None

    def __post_init__(self) -> None:
        path = normalize_path(self.path)
        if self.before is None and self.after is None:
            raise ValueError("diff entry must have a before or after entry")
        if self.before is not None and self.before.path != path:
            raise ValueError("diff before path mismatch")
        if self.after is not None and self.after.path != path:
            raise ValueError("diff after path mismatch")
        object.__setattr__(self, "path", path)

    @property
    def status(self) -> str:
        """Return ``added``, ``removed``, ``changed``, or ``unchanged``."""

        if self.before is None:
            return "added"
        if self.after is None:
            return "removed"
        if self.before.checksum != self.after.checksum or self.before.size != self.after.size:
            return "changed"
        if self.before.revision != self.after.revision:
            return "changed"
        return "unchanged"

    @property
    def size_delta(self) -> int:
        """Return the change in bytes from before to after."""

        before = self.before.size if self.before is not None else 0
        after = self.after.size if self.after is not None else 0
        return after - before

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "path": self.path,
            "status": self.status,
            "before": self.before.as_dict() if self.before is not None else None,
            "after": self.after.as_dict() if self.after is not None else None,
            "size_delta": self.size_delta,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> DiffEntry:
        """Build a diff entry from a serialized mapping."""

        before_raw = payload.get("before")
        after_raw = payload.get("after")
        before = SnapshotEntry.from_dict(before_raw) if isinstance(before_raw, dict) else None
        after = SnapshotEntry.from_dict(after_raw) if isinstance(after_raw, dict) else None
        return cls(path=_require_str(payload, "path"), before=before, after=after)


@dataclass(frozen=True, slots=True)
class SnapshotDiff:
    """Grouped differences between a snapshot and the current vault state."""

    snapshot_id: str
    added: tuple[DiffEntry, ...]
    removed: tuple[DiffEntry, ...]
    changed: tuple[DiffEntry, ...]
    unchanged: tuple[DiffEntry, ...]

    def __post_init__(self) -> None:
        identifier = validate_snapshot_id(self.snapshot_id)
        object.__setattr__(self, "snapshot_id", identifier)

    @property
    def counts(self) -> dict[str, int]:
        """Return difference counts keyed by status."""

        return {
            "added": len(self.added),
            "removed": len(self.removed),
            "changed": len(self.changed),
            "unchanged": len(self.unchanged),
        }

    @property
    def total(self) -> int:
        """Return the total number of compared paths."""

        return sum(self.counts.values())

    @property
    def has_changes(self) -> bool:
        """Return whether any path was added, removed, or changed."""

        return bool(self.added or self.removed or self.changed)

    def changed_paths(self) -> tuple[str, ...]:
        """Return the paths that differ, sorted lexicographically."""

        paths = [entry.path for entry in self.added]
        paths.extend(entry.path for entry in self.removed)
        paths.extend(entry.path for entry in self.changed)
        return tuple(sorted(paths))

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "snapshot_id": self.snapshot_id,
            "added": [entry.as_dict() for entry in self.added],
            "removed": [entry.as_dict() for entry in self.removed],
            "changed": [entry.as_dict() for entry in self.changed],
            "unchanged": [entry.as_dict() for entry in self.unchanged],
            "counts": self.counts,
            "has_changes": self.has_changes,
        }


@dataclass(frozen=True, slots=True)
class IntegrityIssue:
    """A single problem discovered during an integrity scan."""

    code: str
    path: str
    detail: str
    severity: str

    def __post_init__(self) -> None:
        code = validate_action(self.code)
        path = self.path.strip()
        if not path:
            raise ValueError("issue path must not be empty")
        detail = ensure_text(self.detail, "detail", max_length=MAX_DETAIL_LENGTH).strip()
        if not detail:
            raise ValueError("issue detail must not be empty")
        severity = validate_severity(self.severity)
        object.__setattr__(self, "code", code)
        object.__setattr__(self, "path", path)
        object.__setattr__(self, "detail", detail)
        object.__setattr__(self, "severity", severity)

    @property
    def is_blocking(self) -> bool:
        """Return whether the issue should fail a health check."""

        return self.severity in {"error", "critical"}

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-serializable representation."""

        return {
            "code": self.code,
            "path": self.path,
            "detail": self.detail,
            "severity": self.severity,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> IntegrityIssue:
        """Build an issue from a serialized mapping."""

        return cls(
            code=_require_str(payload, "code"),
            path=_require_str(payload, "path"),
            detail=_require_str(payload, "detail"),
            severity=_require_str(payload, "severity"),
        )


@dataclass(frozen=True, slots=True)
class IntegrityReport:
    """The aggregate result of an integrity scan."""

    checked: int
    issues: tuple[IntegrityIssue, ...]
    healthy: bool
    repaired: tuple[str, ...]

    def __post_init__(self) -> None:
        checked = ensure_size(self.checked, "checked")
        repaired = tuple(sorted({item.strip() for item in self.repaired if item.strip()}))
        healthy = len(self.issues) == 0
        object.__setattr__(self, "checked", checked)
        object.__setattr__(self, "repaired", repaired)
        object.__setattr__(self, "healthy", healthy)

    @property
    def error_count(self) -> int:
        """Return the number of blocking issues."""

        return sum(1 for issue in self.issues if issue.is_blocking)

    @property
    def warning_count(self) -> int:
        """Return the number of non-blocking issues."""

        return sum(1 for issue in self.issues if issue.severity == "warning")

    def counts_by_severity(self) -> dict[str, int]:
        """Return issue counts keyed by severity."""

        counts = dict.fromkeys(_SEVERITIES, 0)
        for issue in self.issues:
            counts[issue.severity] += 1
        return counts

    def merge(self, other: IntegrityReport) -> IntegrityReport:
        """Return a report combining this scan with ``other``."""

        return IntegrityReport(
            checked=self.checked + other.checked,
            issues=self.issues + other.issues,
            healthy=False,
            repaired=self.repaired + other.repaired,
        )

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "checked": self.checked,
            "healthy": self.healthy,
            "error_count": self.error_count,
            "warning_count": self.warning_count,
            "severities": self.counts_by_severity(),
            "issues": [issue.as_dict() for issue in self.issues],
            "repaired": list(self.repaired),
        }


@dataclass(frozen=True, slots=True)
class RetentionPolicy:
    """Limits that drive revision and snapshot pruning plans."""

    max_revisions: int
    max_snapshot_age_ticks: int
    keep_snapshots: int
    max_bytes: int

    def __post_init__(self) -> None:
        max_revisions = ensure_positive(self.max_revisions, "max_revisions")
        max_age = ensure_size(self.max_snapshot_age_ticks, "max_snapshot_age_ticks")
        keep_snapshots = ensure_positive(self.keep_snapshots, "keep_snapshots")
        max_bytes = ensure_positive(self.max_bytes, "max_bytes")
        object.__setattr__(self, "max_revisions", max_revisions)
        object.__setattr__(self, "max_snapshot_age_ticks", max_age)
        object.__setattr__(self, "keep_snapshots", keep_snapshots)
        object.__setattr__(self, "max_bytes", max_bytes)

    @classmethod
    def default(cls) -> RetentionPolicy:
        """Return the default policy used by new vaults."""

        return cls(
            max_revisions=50,
            max_snapshot_age_ticks=0,
            keep_snapshots=20,
            max_bytes=10 * 1024 * 1024,
        )

    def with_overrides(self, **overrides: int) -> RetentionPolicy:
        """Return a copy with selected fields replaced."""

        payload = self.as_dict()
        for key, value in overrides.items():
            if key not in payload:
                raise ValueError(f"unknown retention policy field: {key}")
            payload[key] = value
        return RetentionPolicy(**payload)

    def as_dict(self) -> dict[str, int]:
        """Return a JSON-serializable representation."""

        return {
            "max_revisions": self.max_revisions,
            "max_snapshot_age_ticks": self.max_snapshot_age_ticks,
            "keep_snapshots": self.keep_snapshots,
            "max_bytes": self.max_bytes,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> RetentionPolicy:
        """Build a policy from a serialized mapping."""

        return cls(
            max_revisions=_require_int(payload, "max_revisions"),
            max_snapshot_age_ticks=_require_int(payload, "max_snapshot_age_ticks"),
            keep_snapshots=_require_int(payload, "keep_snapshots"),
            max_bytes=_require_int(payload, "max_bytes"),
        )


@dataclass(frozen=True, slots=True)
class QuotaUsage:
    """A point-in-time view of byte and document consumption."""

    used_bytes: int
    max_bytes: int
    document_count: int

    def __post_init__(self) -> None:
        used_bytes = ensure_size(self.used_bytes, "used_bytes")
        max_bytes = ensure_positive(self.max_bytes, "max_bytes")
        document_count = ensure_size(self.document_count, "document_count")
        object.__setattr__(self, "used_bytes", used_bytes)
        object.__setattr__(self, "max_bytes", max_bytes)
        object.__setattr__(self, "document_count", document_count)

    @property
    def remaining_bytes(self) -> int:
        """Return the bytes still available before hitting the quota."""

        return max(0, self.max_bytes - self.used_bytes)

    @property
    def over_limit(self) -> bool:
        """Return whether usage exceeds the configured quota."""

        return self.used_bytes > self.max_bytes

    @property
    def utilization(self) -> float:
        """Return usage as a fraction of the quota."""

        return self.used_bytes / self.max_bytes

    @property
    def at_limit(self) -> bool:
        """Return whether usage has reached or exceeded the quota."""

        return self.used_bytes >= self.max_bytes

    def projected(self, incoming_bytes: int) -> QuotaUsage:
        """Return usage after accounting for ``incoming_bytes``."""

        ensure_size(incoming_bytes, "incoming_bytes")
        return QuotaUsage(
            used_bytes=self.used_bytes + incoming_bytes,
            max_bytes=self.max_bytes,
            document_count=self.document_count,
        )

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "used_bytes": self.used_bytes,
            "max_bytes": self.max_bytes,
            "document_count": self.document_count,
            "remaining_bytes": self.remaining_bytes,
            "over_limit": self.over_limit,
            "at_limit": self.at_limit,
            "utilization": self.utilization,
        }


@dataclass(frozen=True, slots=True)
class StoreStats:
    """Aggregate counters returned by the store statistics endpoint."""

    document_count: int
    revision_count: int
    snapshot_count: int
    total_bytes: int
    quota: QuotaUsage

    def __post_init__(self) -> None:
        ensure_size(self.document_count, "document_count")
        ensure_size(self.revision_count, "revision_count")
        ensure_size(self.snapshot_count, "snapshot_count")
        ensure_size(self.total_bytes, "total_bytes")

    @property
    def average_revision_bytes(self) -> float:
        """Return the average stored bytes per revision."""

        if self.revision_count == 0:
            return 0.0
        return self.total_bytes / self.revision_count

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "document_count": self.document_count,
            "revision_count": self.revision_count,
            "snapshot_count": self.snapshot_count,
            "total_bytes": self.total_bytes,
            "average_revision_bytes": self.average_revision_bytes,
            "quota": self.quota.as_dict(),
        }


@dataclass(frozen=True, slots=True)
class WritePlan:
    """A description of the object write that would be performed by ``put``."""

    document_id: DocumentId
    revision: int
    path: str
    checksum: str
    size: int

    def __post_init__(self) -> None:
        revision = ensure_positive(self.revision, "revision")
        path = normalize_path(self.path)
        checksum = validate_checksum_text(self.checksum)
        size = ensure_size(self.size, "size")
        object.__setattr__(self, "revision", revision)
        object.__setattr__(self, "path", path)
        object.__setattr__(self, "checksum", checksum)
        object.__setattr__(self, "size", size)

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "document_id": self.document_id.as_dict(),
            "revision": self.revision,
            "path": self.path,
            "checksum": self.checksum,
            "size": self.size,
        }


@dataclass(frozen=True, slots=True)
class JournalEntry:
    """One durable record in the vault write-ahead journal."""

    sequence: int
    action: str
    path: str
    checksum: str
    tick: int

    def __post_init__(self) -> None:
        sequence = ensure_positive(self.sequence, "sequence")
        action = validate_action(self.action)
        path = normalize_path(self.path)
        checksum = validate_checksum_text(self.checksum)
        tick = ensure_tick(self.tick, "tick")
        object.__setattr__(self, "sequence", sequence)
        object.__setattr__(self, "action", action)
        object.__setattr__(self, "path", path)
        object.__setattr__(self, "checksum", checksum)
        object.__setattr__(self, "tick", tick)

    @property
    def is_write(self) -> bool:
        """Return whether the entry represents a content write."""

        return self.action in {"put", "restore", "import"}

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "sequence": self.sequence,
            "action": self.action,
            "path": self.path,
            "checksum": self.checksum,
            "tick": self.tick,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> JournalEntry:
        """Build a journal entry from a serialized mapping."""

        return cls(
            sequence=_require_int(payload, "sequence"),
            action=_require_str(payload, "action"),
            path=_require_str(payload, "path"),
            checksum=_require_str(payload, "checksum"),
            tick=_require_int(payload, "tick"),
        )


@dataclass(frozen=True, slots=True)
class RetentionDecision:
    """The keep/prune sets selected by the retention policy evaluator."""

    keep_revisions: tuple[int, ...]
    prune_revisions: tuple[int, ...]
    keep_snapshots: tuple[str, ...]
    prune_snapshots: tuple[str, ...]
    reason: str

    def __post_init__(self) -> None:
        reason = ensure_text(self.reason, "reason", max_length=MAX_REASON_LENGTH).strip()
        if not reason:
            raise ValueError("retention reason must not be empty")
        keep_revisions = tuple(sorted(set(self.keep_revisions)))
        prune_revisions = tuple(sorted(set(self.prune_revisions)))
        keep_snapshots = tuple(sorted(set(self.keep_snapshots)))
        prune_snapshots = tuple(sorted(set(self.prune_snapshots)))
        overlap = set(keep_revisions) & set(prune_revisions)
        if overlap:
            raise ValueError(f"revisions cannot be both kept and pruned: {sorted(overlap)}")
        snap_overlap = set(keep_snapshots) & set(prune_snapshots)
        if snap_overlap:
            raise ValueError(f"snapshots cannot be both kept and pruned: {sorted(snap_overlap)}")
        object.__setattr__(self, "keep_revisions", keep_revisions)
        object.__setattr__(self, "prune_revisions", prune_revisions)
        object.__setattr__(self, "keep_snapshots", keep_snapshots)
        object.__setattr__(self, "prune_snapshots", prune_snapshots)
        object.__setattr__(self, "reason", reason)

    @property
    def has_work(self) -> bool:
        """Return whether the decision proposes any deletions."""

        return bool(self.prune_revisions or self.prune_snapshots)

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "keep_revisions": list(self.keep_revisions),
            "prune_revisions": list(self.prune_revisions),
            "keep_snapshots": list(self.keep_snapshots),
            "prune_snapshots": list(self.prune_snapshots),
            "reason": self.reason,
            "has_work": self.has_work,
        }


def _require_mapping(payload: dict[str, Any], key: str) -> dict[str, Any]:
    value = payload.get(key)
    if not isinstance(value, dict):
        raise ValueError(f"{key} must be a mapping")
    return value


def _require_str(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string")
    return value


def _require_int(payload: dict[str, Any], key: str) -> int:
    value = payload.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{key} must be an int")
    return value
