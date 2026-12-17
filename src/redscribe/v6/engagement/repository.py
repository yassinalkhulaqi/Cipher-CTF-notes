"""In-memory and file-backed repository for v6 engagements.

The repository is the single write boundary for engagement values. It keeps a
stable insertion order, offers explicit encode/decode helpers for JSON, and can
persist a whole collection to a directory with a checksum manifest. All paths
are handled through :mod:`pathlib`; there is no network access and no implicit
global state, so two repositories in the same process never interfere.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from .types import (
    ISSUE_ERROR,
    Engagement,
    EngagementKind,
    EngagementState,
    ValidationIssue,
    checksum_of,
    coerce_kind,
    coerce_state,
    format_tick,
    read_int,
    read_map,
    read_object_map,
    read_records,
    read_str,
    read_str_tuple,
)

__all__ = [
    "MANIFEST_NAME",
    "REPOSITORY_VERSION",
    "EngagementRepository",
    "RepositoryDecodeError",
    "RepositoryError",
    "StoredManifest",
    "decode_engagement",
    "encode_engagement",
    "safe_filename",
]

REPOSITORY_VERSION: Final[str] = "v6-engagement-1"
MANIFEST_NAME: Final[str] = "manifest.json"


class RepositoryError(RuntimeError):
    """Base class for repository failures."""

    def __init__(self, message: str, path: str = "") -> None:
        super().__init__(message)
        self.path = path

    @property
    def detail(self) -> str:
        """Return a message including the offending path when present."""
        return f"{self} [{self.path}]" if self.path else str(self)


class RepositoryDecodeError(RepositoryError):
    """Raised when stored data cannot be decoded into an engagement."""


def safe_filename(engagement_id: str) -> str:
    """Convert an engagement identifier to a safe file stem."""
    token = engagement_id.strip().lower() or "engagement"
    return "".join(char if char.isalnum() or char in "-_" else "_" for char in token)


def encode_engagement(engagement: Engagement) -> str:
    """Serialize one engagement to a deterministic JSON string."""
    return json.dumps(engagement.to_dict(), sort_keys=True, indent=2, ensure_ascii=True)


def decode_engagement(payload: str | bytes | Mapping[str, object]) -> Engagement:
    """Rebuild one engagement from JSON text or a decoded mapping."""
    if isinstance(payload, Mapping):
        raw = payload
    else:
        try:
            decoded = json.loads(payload)
        except (TypeError, ValueError, UnicodeDecodeError) as error:
            raise RepositoryDecodeError(f"invalid JSON: {error}") from error
        if not isinstance(decoded, Mapping):
            raise RepositoryDecodeError("engagement payload must be an object")
        raw = decoded
    engagement = Engagement.from_dict(raw)
    if not engagement.id:
        raise RepositoryDecodeError("engagement payload has no id")
    if not engagement.title:
        raise RepositoryDecodeError("engagement payload has no title")
    return engagement


@dataclass(frozen=True, slots=True)
class StoredManifest:
    """A checksum manifest describing a persisted repository."""

    version: str = REPOSITORY_VERSION
    ids: tuple[str, ...] = ()
    count: int = 0
    checksum: str = ""
    last_tick: int = 0
    generated_by: str = "redscribe-v6-engagement"

    def __post_init__(self) -> None:
        object.__setattr__(self, "ids", tuple(dict.fromkeys(self.ids)))
        object.__setattr__(self, "count", max(0, self.count))

    @property
    def is_empty(self) -> bool:
        """Return whether the manifest describes no engagements."""
        return not self.ids

    @property
    def label(self) -> str:
        """Return a compact manifest description."""
        return f"{self.version}: {self.count} engagements at {format_tick(self.last_tick)}"

    @classmethod
    def from_repository(cls, repository: EngagementRepository) -> StoredManifest:
        """Build a manifest from the current repository contents."""
        return cls(
            version=REPOSITORY_VERSION,
            ids=repository.ids(),
            count=repository.count,
            checksum=repository.checksum(),
            last_tick=repository.latest_tick(),
        )

    def to_dict(self) -> dict[str, object]:
        """Serialize this manifest to a dictionary."""
        return {
            "version": self.version,
            "ids": list(self.ids),
            "count": self.count,
            "checksum": self.checksum,
            "last_tick": self.last_tick,
            "generated_by": self.generated_by,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> StoredManifest:
        """Rebuild a manifest from a decoded dictionary."""
        return cls(
            version=read_str(raw.get("version"), REPOSITORY_VERSION),
            ids=read_str_tuple(raw.get("ids")),
            count=read_int(raw.get("count")),
            checksum=read_str(raw.get("checksum")),
            last_tick=read_int(raw.get("last_tick")),
            generated_by=read_str(raw.get("generated_by"), "redscribe-v6-engagement"),
        )


@dataclass(frozen=True, slots=True)
class EngagementRepository:
    """An immutable-by-convention, in-memory engagement repository."""

    _items: Mapping[str, Engagement] = field(default_factory=dict)
    _order: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        items = {key: value for key, value in self._items.items() if key == value.id}
        order = tuple(key for key in self._order if key in items)
        order = (*order, *(key for key in items if key not in order))
        object.__setattr__(self, "_items", items)
        object.__setattr__(self, "_order", order)

    @classmethod
    def empty(cls) -> EngagementRepository:
        """Return a new empty repository."""
        return cls()

    @classmethod
    def from_engagements(cls, engagements: Sequence[Engagement]) -> EngagementRepository:
        """Build a repository from a sequence of engagements."""
        items = {engagement.id: engagement for engagement in engagements}
        return cls(items, tuple(items))

    @property
    def count(self) -> int:
        """Return the number of stored engagements."""
        return len(self._items)

    @property
    def is_empty(self) -> bool:
        """Return whether the repository has no engagements."""
        return not self._items

    def ids(self) -> tuple[str, ...]:
        """Return engagement identifiers in insertion order."""
        return self._order

    def values(self) -> tuple[Engagement, ...]:
        """Return engagements in insertion order."""
        return tuple(self._items[key] for key in self._order)

    def list_all(self) -> tuple[Engagement, ...]:
        """Return all stored engagements."""
        return self.values()

    def get(self, engagement_id: str) -> Engagement | None:
        """Return an engagement by identifier."""
        return self._items.get(engagement_id.strip())

    def require(self, engagement_id: str) -> Engagement:
        """Return an engagement or raise a repository error."""
        found = self.get(engagement_id)
        if found is None:
            raise RepositoryError(f"unknown engagement: {engagement_id}", engagement_id)
        return found

    def contains(self, engagement_id: str) -> bool:
        """Return whether an identifier is stored."""
        return engagement_id.strip() in self._items

    def save(self, engagement: Engagement) -> EngagementRepository:
        """Return a repository with an engagement saved."""
        if not engagement.id:
            raise RepositoryError("cannot save engagement without an id")
        items = dict(self._items)
        items[engagement.id] = engagement
        order = (
            self._order
            if engagement.id in items and self.contains(engagement.id)
            else (
                *self._order,
                engagement.id,
            )
        )
        return EngagementRepository(items, order)

    def save_all(self, engagements: Sequence[Engagement]) -> EngagementRepository:
        """Return a repository with every supplied engagement saved."""
        repository = self
        for engagement in engagements:
            repository = repository.save(engagement)
        return repository

    def delete(self, engagement_id: str) -> EngagementRepository:
        """Return a repository with an engagement removed."""
        items = dict(self._items)
        items.pop(engagement_id.strip(), None)
        order = tuple(key for key in self._order if key != engagement_id.strip())
        return EngagementRepository(items, order)

    def clear(self) -> EngagementRepository:
        """Return an empty repository."""
        return EngagementRepository()

    def replace(self, engagement_id: str, engagement: Engagement) -> EngagementRepository:
        """Replace an existing engagement, preserving its insertion position."""
        if not self.contains(engagement_id):
            raise RepositoryError(f"unknown engagement: {engagement_id}", engagement_id)
        items = dict(self._items)
        items[engagement_id] = engagement
        return EngagementRepository(items, self._order)

    def clone(self) -> EngagementRepository:
        """Return an independent copy of the repository."""
        return EngagementRepository(dict(self._items), self._order)

    def merge(self, other: EngagementRepository) -> EngagementRepository:
        """Return a repository containing the union of two repositories."""
        repository = self
        for engagement in other.values():
            repository = repository.save(engagement)
        return repository

    def find_by_prefix(self, prefix: str) -> tuple[Engagement, ...]:
        """Return engagements whose identifiers start with a prefix."""
        token = prefix.strip().lower()
        return tuple(item for item in self.values() if item.id.lower().startswith(token))

    def find_by_state(self, state: EngagementState) -> tuple[Engagement, ...]:
        """Return engagements in a lifecycle state."""
        resolved = EngagementState.coerce(state)
        return tuple(item for item in self.values() if item.state == resolved)

    def find_by_kind(self, kind: EngagementKind) -> tuple[Engagement, ...]:
        """Return engagements of a kind."""
        resolved = EngagementKind.coerce(kind)
        return tuple(item for item in self.values() if item.kind == resolved)

    def find_by_owner(self, owner: str) -> tuple[Engagement, ...]:
        """Return engagements assigned to an owner."""
        token = owner.strip().lower()
        return tuple(item for item in self.values() if item.owner == token)

    def latest_tick(self) -> int:
        """Return the greatest updated tick in the repository."""
        return max((item.updated_tick for item in self.values()), default=0)

    def oldest_tick(self) -> int:
        """Return the smallest created tick in the repository."""
        return min((item.created_tick for item in self.values()), default=0)

    def checksum(self) -> str:
        """Return a checksum over all stored engagement documents."""
        return checksum_of([item.to_dict() for item in self.values()])

    def manifest(self) -> StoredManifest:
        """Return a manifest for the current repository."""
        return StoredManifest.from_repository(self)

    def validate(self) -> tuple[ValidationIssue, ...]:
        """Check stored engagements for structural problems."""
        issues: list[ValidationIssue] = []
        seen: set[str] = set()
        for engagement in self.values():
            if engagement.id in seen:
                issues.append(
                    ValidationIssue(
                        "repository_duplicate_id",
                        f"engagements[{engagement.id}]",
                        "duplicate engagement identifier",
                        ISSUE_ERROR,
                        engagement.updated_tick,
                    )
                )
            seen.add(engagement.id)
            if not engagement.title:
                issues.append(
                    ValidationIssue(
                        "repository_empty_title",
                        f"engagements[{engagement.id}].title",
                        "engagement title must not be empty",
                        ISSUE_ERROR,
                        engagement.updated_tick,
                    )
                )
            if engagement.updated_tick < engagement.created_tick:
                issues.append(
                    ValidationIssue(
                        "repository_tick_regression",
                        f"engagements[{engagement.id}].updated_tick",
                        "updated tick precedes created tick",
                        ISSUE_ERROR,
                        engagement.updated_tick,
                    )
                )
        return tuple(issues)

    def summary(self) -> Mapping[str, str]:
        """Return a compact repository summary."""
        return {
            "engagements": str(self.count),
            "states": ", ".join(sorted({item.state.value for item in self.values()})),
            "kinds": ", ".join(sorted({item.kind.value for item in self.values()})),
            "last_tick": format_tick(self.latest_tick()),
            "checksum": self.checksum()[:12],
        }

    def encode(self) -> str:
        """Serialize the repository to a deterministic JSON array."""
        return json.dumps([item.to_dict() for item in self.values()], sort_keys=True, indent=2)

    def decode(self, payload: str | bytes) -> EngagementRepository:
        """Return a new repository decoded from a JSON array."""
        try:
            decoded = json.loads(payload)
        except (TypeError, ValueError, UnicodeDecodeError) as error:
            raise RepositoryDecodeError(f"invalid JSON: {error}") from error
        if not isinstance(decoded, list):
            raise RepositoryDecodeError("repository payload must be an array")
        engagements = tuple(decode_engagement(item) for item in decoded)
        return EngagementRepository.from_engagements(engagements)

    def save_file(self, path: Path | str, engagement: Engagement) -> Path:
        """Write one engagement to a JSON file."""
        destination = Path(path)
        destination.write_text(encode_engagement(engagement), encoding="utf-8")
        return destination

    def load_file(self, path: Path | str) -> Engagement:
        """Read one engagement from a JSON file."""
        source = Path(path)
        if not source.is_file():
            raise RepositoryError("engagement file not found", str(source))
        try:
            text = source.read_text(encoding="utf-8")
        except OSError as error:
            raise RepositoryError(f"cannot read engagement file: {error}", str(source)) from error
        return decode_engagement(text)

    def path_for(self, directory: Path | str, engagement_id: str) -> Path:
        """Return the file path used for an engagement identifier."""
        return Path(directory) / f"{safe_filename(engagement_id)}.json"

    def save_directory(self, directory: Path | str) -> Path:
        """Persist the repository and its manifest to a directory."""
        target = Path(directory)
        target.mkdir(parents=True, exist_ok=True)
        for engagement in self.values():
            self.save_file(self.path_for(target, engagement.id), engagement)
        manifest_path = target / MANIFEST_NAME
        manifest_path.write_text(
            json.dumps(self.manifest().to_dict(), sort_keys=True, indent=2), encoding="utf-8"
        )
        return target

    def load_directory(self, directory: Path | str) -> EngagementRepository:
        """Load all engagement files from a directory."""
        source = Path(directory)
        if not source.is_dir():
            raise RepositoryError("repository directory not found", str(source))
        documents: list[Engagement] = []
        for path in sorted(source.glob("*.json")):
            if path.name == MANIFEST_NAME:
                continue
            documents.append(self.load_file(path))
        repository = EngagementRepository.from_engagements(documents)
        manifest_path = source / MANIFEST_NAME
        if manifest_path.is_file():
            stored = self.load_manifest(directory)
            order = tuple(key for key in stored.ids if repository.contains(key))
            order = (*order, *(key for key in repository.ids() if key not in order))
            repository = EngagementRepository(repository._items, order)
        return repository

    def save_manifest(self, directory: Path | str) -> Path:
        """Write just the manifest for a directory."""
        target = Path(directory)
        if not target.is_dir():
            raise RepositoryError("repository directory not found", str(target))
        path = target / MANIFEST_NAME
        path.write_text(
            json.dumps(self.manifest().to_dict(), sort_keys=True, indent=2), encoding="utf-8"
        )
        return path

    def load_manifest(self, directory: Path | str) -> StoredManifest:
        """Read and decode a directory manifest."""
        source = Path(directory) / MANIFEST_NAME
        if not source.is_file():
            raise RepositoryError("manifest not found", str(source))
        try:
            decoded = json.loads(source.read_text(encoding="utf-8"))
        except (TypeError, ValueError, UnicodeDecodeError) as error:
            raise RepositoryDecodeError(f"invalid manifest JSON: {error}", str(source)) from error
        if not isinstance(decoded, Mapping):
            raise RepositoryDecodeError("manifest must be an object", str(source))
        return StoredManifest.from_dict(decoded)

    def verify_manifest(self, directory: Path | str) -> bool:
        """Return whether the stored manifest matches current contents."""
        stored = self.load_manifest(directory)
        current = self.manifest()
        return stored.checksum == current.checksum and stored.ids == current.ids

    def export_bundle(self, directory: Path | str) -> StoredManifest:
        """Write engagements plus manifest and return the written manifest."""
        self.save_directory(directory)
        return self.load_manifest(directory)

    def import_bundle(self, directory: Path | str) -> EngagementRepository:
        """Load a directory and check its manifest when one is present."""
        repository = self.load_directory(directory)
        manifest_path = Path(directory) / MANIFEST_NAME
        if manifest_path.is_file():
            loaded = self.load_manifest(directory)
            if loaded.count != repository.count:
                raise RepositoryDecodeError(
                    f"manifest count {loaded.count} != loaded {repository.count}", str(directory)
                )
        return repository

    def to_dict(self) -> dict[str, object]:
        """Serialize the repository to a dictionary."""
        return {
            "version": REPOSITORY_VERSION,
            "engagements": [item.to_dict() for item in self.values()],
            "manifest": self.manifest().to_dict(),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> EngagementRepository:
        """Rebuild a repository from a decoded dictionary."""
        engagements = tuple(
            Engagement.from_dict(item) for item in read_records(raw.get("engagements"))
        )
        return cls.from_engagements(engagements)

    def decode_records(self, raw: Sequence[Mapping[str, object]]) -> EngagementRepository:
        """Return a new repository built from decoded records."""
        return EngagementRepository.from_engagements(
            tuple(Engagement.from_dict(item) for item in raw)
        )

    def reconcile(self, other: EngagementRepository) -> tuple[Engagement, ...]:
        """Return engagements present here but absent in another repository."""
        return tuple(item for item in self.values() if not other.contains(item.id))

    def state_counts(self) -> Mapping[EngagementState, int]:
        """Return a count of engagements per state."""
        counts = dict.fromkeys(EngagementState, 0)
        for engagement in self.values():
            counts[engagement.state] += 1
        return counts

    def kind_counts(self) -> Mapping[EngagementKind, int]:
        """Return a count of engagements per kind."""
        counts = dict.fromkeys(EngagementKind, 0)
        for engagement in self.values():
            counts[engagement.kind] += 1
        return counts

    def tap(self) -> tuple[EngagementRepository, StoredManifest]:
        """Return the repository together with a freshly computed manifest."""
        return self, self.manifest()

    def describe(self, engagement_id: str) -> str:
        """Return a one-line description of a stored engagement."""
        engagement = self.require(engagement_id)
        return (
            f"{engagement.id} [{engagement.kind.value}/{engagement.state.value}] "
            f"{engagement.title} @ {format_tick(engagement.updated_tick)}"
        )

    def sorted_by_tick(self, descending: bool = True) -> tuple[Engagement, ...]:
        """Return engagements sorted by update tick."""
        items = sorted(self.values(), key=lambda item: (item.updated_tick, item.id))
        if descending:
            items.reverse()
        return tuple(items)

    def sorted_by_title(self) -> tuple[Engagement, ...]:
        """Return engagements sorted by title."""
        return tuple(sorted(self.values(), key=lambda item: (item.title.lower(), item.id)))

    def prune_archived(self) -> EngagementRepository:
        """Return a repository without archived engagements."""
        return EngagementRepository.from_engagements(
            tuple(item for item in self.values() if not item.is_archived)
        )

    def lookup(self, engagement_id: str) -> Mapping[str, str]:
        """Return a compact field mapping for a stored engagement."""
        engagement = self.require(engagement_id)
        return {
            "id": engagement.id,
            "title": engagement.title,
            "state": engagement.state.value,
            "kind": engagement.kind.value,
            "owner": engagement.owner,
            "updated_tick": format_tick(engagement.updated_tick),
        }

    def validate_documents(
        self, documents: Sequence[Mapping[str, object]]
    ) -> tuple[ValidationIssue, ...]:
        """Validate raw engagement documents before they are constructed."""
        issues: list[ValidationIssue] = []
        seen: set[str] = set()
        for document in documents:
            engagement_id = read_str(document.get("id"))
            if engagement_id in seen:
                issues.append(
                    ValidationIssue(
                        "repository_duplicate_id",
                        f"engagements[{engagement_id}]",
                        "duplicate engagement identifier",
                        ISSUE_ERROR,
                    )
                )
            seen.add(engagement_id)
        return tuple(issues)

    def decode_checked(self, payload: str | bytes) -> EngagementRepository:
        """Decode a repository and validate every engagement."""
        try:
            decoded = json.loads(payload)
        except (TypeError, ValueError, UnicodeDecodeError) as error:
            raise RepositoryDecodeError(f"invalid JSON: {error}") from error
        if not isinstance(decoded, list):
            raise RepositoryDecodeError("repository payload must be an array")
        records = [read_object_map(item) for item in decoded]
        issues = (*self.validate_documents(records), *self.decode(payload).validate())
        if issues:
            raise RepositoryDecodeError(
                "decoded repository failed validation: "
                + "; ".join(item.message for item in issues)
            )
        return self.decode(payload)

    def fingerprint(self) -> Mapping[str, str]:
        """Return checksums for each stored engagement."""
        return {item.id: checksum_of(item.to_dict())[:12] for item in self.values()}

    def replay_ids(self, ids: Sequence[str]) -> tuple[Engagement, ...]:
        """Return engagements for a list of identifiers, preserving order."""
        return tuple(self.require(item) for item in ids)

    def coerce_states(self, raw: Sequence[Mapping[str, object]]) -> tuple[EngagementState, ...]:
        """Extract and coerce states from engagement records."""
        return tuple(coerce_state(item.get("state")) for item in raw)

    def coerce_kinds(self, raw: Sequence[Mapping[str, object]]) -> tuple[EngagementKind, ...]:
        """Extract and coerce kinds from engagement records."""
        return tuple(coerce_kind(item.get("kind")) for item in raw)

    def decode_map(self, raw: Mapping[str, object]) -> EngagementRepository:
        """Decode a repository from its serialized dictionary form."""
        return self.from_dict(raw)

    def encoding_size(self) -> int:
        """Return the byte size of the encoded repository."""
        return len(self.encode().encode("utf-8"))

    def manifest_matches(self, manifest: StoredManifest) -> bool:
        """Return whether a manifest matches this repository."""
        current = self.manifest()
        return (
            manifest.checksum == current.checksum
            and manifest.count == current.count
            and manifest.ids == current.ids
        )

    def rekey(self, new_id: str, old_id: str) -> EngagementRepository:
        """Return a repository with an engagement identifier changed."""
        engagement = self.require(old_id)
        updated = Engagement.from_dict({**engagement.to_dict(), "id": new_id})
        return self.delete(old_id).save(updated)

    def read_map_field(self, raw: Mapping[str, object], key: str) -> Mapping[str, str]:
        """Read a string mapping field from a decoded record."""
        return read_map(raw.get(key))
