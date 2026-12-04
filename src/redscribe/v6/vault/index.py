"""In-memory document index with filtering, faceting, and persistence.

The store already knows how to list document heads, but scans every object and
re-filters in Python.  This module provides a compact secondary index that can
answer the common UI queries quickly and can be persisted next to the manifest
so a cold start does not require a full directory walk.

The index stores lightweight references to immutable :class:`Document` values.
It never mutates documents and it never touches object payloads.  Callers are
responsible for inserting fresh heads after a write and removing heads after a
delete; :meth:`DocumentIndex.rebuild` performs a full replacement from a
document iterable.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .atomic import AtomicError, read_json, write_json_atomic
from .types import (
    SCHEMA_VERSION,
    Document,
    DocumentId,
    DocumentKind,
    ensure_size,
    normalize_tags,
    validate_kind,
)

_SORT_FIELDS = frozenset({"updated", "created", "revision", "size", "title", "id"})


class DocumentIndexError(ValueError):
    """Raised when an index operation is invalid."""


def _document_key(document_id: DocumentId | str) -> str:
    if isinstance(document_id, DocumentId):
        return document_id.text
    return DocumentId.parse(document_id).text


@dataclass(frozen=True, slots=True)
class IndexQuery:
    """A declarative filter and ordering for an index lookup."""

    kinds: tuple[DocumentKind, ...] = ()
    tags: tuple[str, ...] = ()
    match_all_tags: bool = False
    text: str | None = None
    title: str | None = None
    body: str | None = None
    min_revision: int | None = None
    max_revision: int | None = None
    min_size: int | None = None
    max_size: int | None = None
    min_created: int | None = None
    max_created: int | None = None
    min_updated: int | None = None
    max_updated: int | None = None
    sort_by: str = "updated"
    descending: bool = True
    offset: int = 0
    limit: int | None = None

    def __post_init__(self) -> None:
        kinds = tuple(validate_kind(kind) for kind in self.kinds)
        tags = normalize_tags(self.tags)
        sort_by = self.sort_by.strip().lower()
        if sort_by not in _SORT_FIELDS:
            allowed = ", ".join(sorted(_SORT_FIELDS))
            raise DocumentIndexError(f"unknown sort field: {self.sort_by!r}; allowed: {allowed}")
        ensure_size(self.offset, "offset")
        if self.limit is not None:
            ensure_size(self.limit, "limit")
        for name in (
            "min_revision",
            "max_revision",
            "min_size",
            "max_size",
            "min_created",
            "max_created",
            "min_updated",
            "max_updated",
        ):
            value = getattr(self, name)
            if value is not None:
                ensure_size(value, name)
        for lower_name, upper_name in (
            ("min_revision", "max_revision"),
            ("min_size", "max_size"),
            ("min_created", "max_created"),
            ("min_updated", "max_updated"),
        ):
            lower = getattr(self, lower_name)
            upper = getattr(self, upper_name)
            if lower is not None and upper is not None and lower > upper:
                raise DocumentIndexError(f"{lower_name} must not exceed {upper_name}")
        object.__setattr__(self, "kinds", kinds)
        object.__setattr__(self, "tags", tags)
        object.__setattr__(self, "sort_by", sort_by)
        object.__setattr__(self, "text", _clean_needle(self.text))
        object.__setattr__(self, "title", _clean_needle(self.title))
        object.__setattr__(self, "body", _clean_needle(self.body))

    @property
    def sort_field(self) -> str:
        """Return the canonical sort field name."""

        return self.sort_by

    def matches(self, document: Document) -> bool:
        """Return whether ``document`` satisfies every filter clause."""

        if self.kinds and document.kind not in self.kinds:
            return False
        if self.tags:
            if self.match_all_tags:
                if not set(self.tags).issubset(document.tag_set):
                    return False
            elif document.tag_set.isdisjoint(self.tags):
                return False
        if self.text is not None:
            haystack = f"{document.title}\n{document.body}".lower()
            if self.text not in haystack:
                return False
        if self.title is not None and self.title not in document.title.lower():
            return False
        if self.body is not None and self.body not in document.body.lower():
            return False
        if self.min_revision is not None and document.revision < self.min_revision:
            return False
        if self.max_revision is not None and document.revision > self.max_revision:
            return False
        if self.min_size is not None and document.size < self.min_size:
            return False
        if self.max_size is not None and document.size > self.max_size:
            return False
        if self.min_created is not None and document.created_tick < self.min_created:
            return False
        if self.max_created is not None and document.created_tick > self.max_created:
            return False
        if self.min_updated is not None and document.updated_tick < self.min_updated:
            return False
        return self.max_updated is None or document.updated_tick <= self.max_updated

    def with_pagination(self, *, offset: int, limit: int | None) -> IndexQuery:
        """Return a copy of the query with new pagination values."""

        return IndexQuery(
            kinds=self.kinds,
            tags=self.tags,
            match_all_tags=self.match_all_tags,
            text=self.text,
            title=self.title,
            body=self.body,
            min_revision=self.min_revision,
            max_revision=self.max_revision,
            min_size=self.min_size,
            max_size=self.max_size,
            min_created=self.min_created,
            max_created=self.max_created,
            min_updated=self.min_updated,
            max_updated=self.max_updated,
            sort_by=self.sort_by,
            descending=self.descending,
            offset=offset,
            limit=limit,
        )

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "kinds": [kind.value for kind in self.kinds],
            "tags": list(self.tags),
            "match_all_tags": self.match_all_tags,
            "text": self.text,
            "title": self.title,
            "body": self.body,
            "min_revision": self.min_revision,
            "max_revision": self.max_revision,
            "min_size": self.min_size,
            "max_size": self.max_size,
            "min_created": self.min_created,
            "max_created": self.max_created,
            "min_updated": self.min_updated,
            "max_updated": self.max_updated,
            "sort_by": self.sort_by,
            "descending": self.descending,
            "offset": self.offset,
            "limit": self.limit,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> IndexQuery:
        """Build a query from a serialized mapping."""

        kinds_raw = payload.get("kinds") or []
        tags_raw = payload.get("tags") or []
        if not isinstance(kinds_raw, (list, tuple)) or not all(
            isinstance(item, str) for item in kinds_raw
        ):
            raise DocumentIndexError("kinds must be a list of strings")
        if not isinstance(tags_raw, (list, tuple)) or not all(
            isinstance(item, str) for item in tags_raw
        ):
            raise DocumentIndexError("tags must be a list of strings")
        return cls(
            kinds=tuple(validate_kind(item) for item in kinds_raw),
            tags=normalize_tags(tuple(tags_raw)),
            match_all_tags=bool(payload.get("match_all_tags", False)),
            text=_optional_text(payload.get("text"), "text"),
            title=_optional_text(payload.get("title"), "title"),
            body=_optional_text(payload.get("body"), "body"),
            min_revision=_optional_int(payload.get("min_revision"), "min_revision"),
            max_revision=_optional_int(payload.get("max_revision"), "max_revision"),
            min_size=_optional_int(payload.get("min_size"), "min_size"),
            max_size=_optional_int(payload.get("max_size"), "max_size"),
            min_created=_optional_int(payload.get("min_created"), "min_created"),
            max_created=_optional_int(payload.get("max_created"), "max_created"),
            min_updated=_optional_int(payload.get("min_updated"), "min_updated"),
            max_updated=_optional_int(payload.get("max_updated"), "max_updated"),
            sort_by=str(payload.get("sort_by", "updated")),
            descending=bool(payload.get("descending", True)),
            offset=int(payload.get("offset", 0)),
            limit=_optional_int(payload.get("limit"), "limit"),
        )


def _clean_needle(value: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise DocumentIndexError("needle must be a string")
    cleaned = value.strip().lower()
    return cleaned or None


def _optional_text(value: Any, name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise DocumentIndexError(f"{name} must be a string")
    return value


def _optional_int(value: Any, name: str) -> int | None:
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool):
        raise DocumentIndexError(f"{name} must be an int")
    return value


@dataclass(frozen=True, slots=True)
class IndexPage:
    """One page of index results plus pagination metadata."""

    documents: tuple[Document, ...]
    total: int
    offset: int
    limit: int | None

    def __post_init__(self) -> None:
        ensure_size(self.total, "total")
        ensure_size(self.offset, "offset")
        if self.limit is not None:
            ensure_size(self.limit, "limit")
        if self.offset > self.total:
            raise DocumentIndexError("offset must not exceed total")

    @property
    def count(self) -> int:
        """Return the number of documents on this page."""

        return len(self.documents)

    @property
    def has_more(self) -> bool:
        """Return whether another page follows this one."""

        return self.offset + self.count < self.total

    @property
    def next_offset(self) -> int | None:
        """Return the offset of the next page, if one exists."""

        if not self.has_more:
            return None
        return self.offset + self.count

    @property
    def ids(self) -> tuple[str, ...]:
        """Return the identifiers of the documents on this page."""

        return tuple(document.id.text for document in self.documents)

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "documents": [document.as_dict() for document in self.documents],
            "total": self.total,
            "offset": self.offset,
            "limit": self.limit,
            "count": self.count,
            "has_more": self.has_more,
            "next_offset": self.next_offset,
        }


@dataclass(frozen=True, slots=True)
class Facet:
    """A single facet value and its occurrence count."""

    value: str
    count: int

    def __post_init__(self) -> None:
        value = self.value.strip()
        if not value:
            raise DocumentIndexError("facet value must not be empty")
        ensure_size(self.count, "count")
        object.__setattr__(self, "value", value)

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {"value": self.value, "count": self.count}


@dataclass(frozen=True, slots=True)
class IndexFacets:
    """Kind and tag facets for the indexed document set."""

    kinds: tuple[Facet, ...]
    tags: tuple[Facet, ...]

    @property
    def kind_counts(self) -> dict[str, int]:
        """Return kind counts keyed by enum value."""

        return {facet.value: facet.count for facet in self.kinds}

    @property
    def tag_counts(self) -> dict[str, int]:
        """Return tag counts keyed by normalized tag."""

        return {facet.value: facet.count for facet in self.tags}

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "kinds": [facet.as_dict() for facet in self.kinds],
            "tags": [facet.as_dict() for facet in self.tags],
        }


@dataclass(frozen=True, slots=True)
class IndexStats:
    """Coarse counters describing the contents of an index."""

    documents: int
    kinds: int
    tags: int
    total_bytes: int

    def __post_init__(self) -> None:
        for name in ("documents", "kinds", "tags", "total_bytes"):
            ensure_size(getattr(self, name), name)

    @property
    def average_bytes(self) -> float:
        """Return the average document body size in the index."""

        if self.documents == 0:
            return 0.0
        return self.total_bytes / self.documents

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return {
            "documents": self.documents,
            "kinds": self.kinds,
            "tags": self.tags,
            "total_bytes": self.total_bytes,
            "average_bytes": self.average_bytes,
        }


class DocumentIndex:
    """A mutable secondary index over immutable document heads."""

    def __init__(self, documents: Iterable[Document] = ()) -> None:
        self._documents: dict[str, Document] = {}
        self._by_kind: dict[DocumentKind, set[str]] = {}
        self._by_tag: dict[str, set[str]] = {}
        self.build(documents)

    def __len__(self) -> int:
        return len(self._documents)

    def __contains__(self, document_id: object) -> bool:
        if isinstance(document_id, (DocumentId, str)):
            try:
                return _document_key(document_id) in self._documents
            except (TypeError, ValueError):
                return False
        return False

    def __iter__(self) -> Iterable[Document]:
        return iter(self._documents.values())

    def build(self, documents: Iterable[Document]) -> DocumentIndex:
        """Replace the index contents with ``documents``."""

        self.clear()
        for document in documents:
            self.add(document)
        return self

    rebuild = build

    def clear(self) -> None:
        """Remove every document from the index."""

        self._documents.clear()
        self._by_kind.clear()
        self._by_tag.clear()

    def add(self, document: Document) -> None:
        """Insert or replace ``document`` in the index."""

        key = document.id.text
        previous = self._documents.get(key)
        if previous is not None:
            self._detach(previous)
        self._documents[key] = document
        self._by_kind.setdefault(document.kind, set()).add(key)
        for tag in document.tags:
            self._by_tag.setdefault(tag, set()).add(key)

    def add_many(self, documents: Iterable[Document]) -> int:
        """Insert many documents and return the number processed."""

        count = 0
        for document in documents:
            self.add(document)
            count += 1
        return count

    def remove(self, document_id: DocumentId | str) -> Document | None:
        """Remove and return a document, or ``None`` when it is absent."""

        key = _document_key(document_id)
        document = self._documents.pop(key, None)
        if document is not None:
            self._detach(document)
        return document

    def _detach(self, document: Document) -> None:
        key = document.id.text
        kind_keys = self._by_kind.get(document.kind)
        if kind_keys is not None:
            kind_keys.discard(key)
            if not kind_keys:
                del self._by_kind[document.kind]
        for tag in document.tags:
            tag_keys = self._by_tag.get(tag)
            if tag_keys is not None:
                tag_keys.discard(key)
                if not tag_keys:
                    del self._by_tag[tag]

    def get(self, document_id: DocumentId | str) -> Document | None:
        """Return the indexed document for ``document_id`` or ``None``."""

        return self._documents.get(_document_key(document_id))

    def require(self, document_id: DocumentId | str) -> Document:
        """Return the indexed document or raise :class:`DocumentIndexError`."""

        key = _document_key(document_id)
        try:
            return self._documents[key]
        except KeyError as exc:
            raise DocumentIndexError(f"document not indexed: {key}") from exc

    def documents(self) -> list[Document]:
        """Return every indexed document sorted by identifier."""

        return [self._documents[key] for key in sorted(self._documents)]

    def document_ids(self) -> list[str]:
        """Return every indexed identifier in sorted order."""

        return sorted(self._documents)

    def kinds(self) -> tuple[DocumentKind, ...]:
        """Return the kinds currently present in the index."""

        return tuple(sorted(self._by_kind, key=lambda kind: kind.value))

    def tags(self) -> tuple[str, ...]:
        """Return the tags currently present in the index."""

        return tuple(sorted(self._by_tag))

    def ids_for_kind(self, kind: DocumentKind | str) -> tuple[str, ...]:
        """Return the identifiers indexed for ``kind``."""

        wanted = validate_kind(kind)
        return tuple(sorted(self._by_kind.get(wanted, set())))

    def ids_for_tag(self, tag: str) -> tuple[str, ...]:
        """Return the identifiers carrying ``tag``."""

        wanted = normalize_tags((tag,))[0]
        return tuple(sorted(self._by_tag.get(wanted, set())))

    def query(self, query: IndexQuery | None = None) -> IndexPage:
        """Return the documents matching ``query`` in requested order."""

        active = query if query is not None else IndexQuery()
        matched = [document for document in self._documents.values() if active.matches(document)]
        ordered = _order_documents(matched, active.sort_by, active.descending)
        total = len(ordered)
        start = min(active.offset, total)
        stop = total if active.limit is None else start + active.limit
        selected = ordered[start:stop]
        return IndexPage(
            documents=tuple(selected),
            total=total,
            offset=start,
            limit=active.limit,
        )

    def facets(self, query: IndexQuery | None = None) -> IndexFacets:
        """Return kind and tag facets, optionally restricted by ``query``."""

        active = query if query is not None else IndexQuery()
        kind_counts: Counter[DocumentKind] = Counter()
        tag_counts: Counter[str] = Counter()
        for document in self._documents.values():
            if not active.matches(document):
                continue
            kind_counts[document.kind] += 1
            for tag in document.tags:
                tag_counts[tag] += 1
        kinds = tuple(
            Facet(value=kind.value, count=count)
            for kind, count in sorted(kind_counts.items(), key=lambda item: item[0].value)
        )
        tags = tuple(
            Facet(value=tag, count=count)
            for tag, count in sorted(tag_counts.items(), key=lambda item: (-item[1], item[0]))
        )
        return IndexFacets(kinds=kinds, tags=tags)

    def stats(self) -> IndexStats:
        """Return coarse counters for the index."""

        return IndexStats(
            documents=len(self._documents),
            kinds=len(self._by_kind),
            tags=len(self._by_tag),
            total_bytes=sum(document.size for document in self._documents.values()),
        )

    def validate(self) -> list[str]:
        """Return consistency problems detected in the index."""

        problems: list[str] = []
        for kind, identifiers in self._by_kind.items():
            for identifier in identifiers:
                document = self._documents.get(identifier)
                if document is None:
                    problems.append(f"kind bucket references missing document: {identifier}")
                elif document.kind is not kind:
                    problems.append(f"document {identifier} has mismatched kind bucket")
        for tag, identifiers in self._by_tag.items():
            for identifier in identifiers:
                document = self._documents.get(identifier)
                if document is None:
                    problems.append(f"tag bucket references missing document: {identifier}")
                elif tag not in document.tag_set:
                    problems.append(f"document {identifier} is missing tag bucket {tag!r}")
        return problems

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation of the index."""

        return {
            "schema_version": SCHEMA_VERSION,
            "documents": [document.as_dict() for document in self.documents()],
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> DocumentIndex:
        """Build an index from a serialized mapping."""

        version = payload.get("schema_version", SCHEMA_VERSION)
        if version != SCHEMA_VERSION:
            raise DocumentIndexError(f"unsupported index schema version: {version!r}")
        documents_raw = payload.get("documents")
        if not isinstance(documents_raw, list):
            raise DocumentIndexError("index documents must be a list")
        documents: list[Document] = []
        for entry in documents_raw:
            if not isinstance(entry, dict):
                raise DocumentIndexError("index document entries must be objects")
            documents.append(Document.from_dict(entry))
        return cls(documents)

    def save(self, path: str | Path) -> Path:
        """Persist the index to ``path`` using an atomic write."""

        return write_json_atomic(path, self.to_dict())

    @classmethod
    def load(cls, path: str | Path) -> DocumentIndex:
        """Load an index from ``path``."""

        try:
            payload = read_json(path)
        except (AtomicError, OSError) as exc:
            raise DocumentIndexError(f"failed to load index: {path}: {exc}") from exc
        if not isinstance(payload, dict):
            raise DocumentIndexError("index payload must be an object")
        return cls.from_dict(payload)


def _order_documents(documents: list[Document], sort_by: str, descending: bool) -> list[Document]:
    if sort_by == "size":
        return sorted(documents, key=lambda item: (item.size, item.id.text), reverse=descending)
    if sort_by == "revision":
        return sorted(documents, key=lambda item: (item.revision, item.id.text), reverse=descending)
    if sort_by == "created":
        return sorted(
            documents, key=lambda item: (item.created_tick, item.id.text), reverse=descending
        )
    if sort_by == "title":
        return sorted(
            documents, key=lambda item: (item.title.lower(), item.id.text), reverse=descending
        )
    if sort_by == "id":
        return sorted(documents, key=lambda item: item.id.text, reverse=descending)
    return sorted(documents, key=lambda item: (item.updated_tick, item.id.text), reverse=descending)


def build_index(documents: Iterable[Document]) -> DocumentIndex:
    """Return a new index populated with ``documents``."""

    return DocumentIndex(documents)


def index_page_ids(page: IndexPage) -> tuple[str, ...]:
    """Return the identifiers contained in ``page``."""

    return page.ids


def query_index(
    index: DocumentIndex,
    *,
    kinds: Iterable[DocumentKind | str] = (),
    tags: Iterable[str] = (),
    text: str | None = None,
    limit: int | None = None,
    offset: int = 0,
    sort_by: str = "updated",
    descending: bool = True,
) -> IndexPage:
    """Convenience wrapper that builds a query and executes it."""

    query = IndexQuery(
        kinds=tuple(validate_kind(kind) for kind in kinds),
        tags=normalize_tags(tuple(tags)),
        text=text,
        sort_by=sort_by,
        descending=descending,
        offset=offset,
        limit=limit,
    )
    return index.query(query)
