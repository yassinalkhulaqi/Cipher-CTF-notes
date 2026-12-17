"""Immutable contracts for the v6 search index.

The models in this module are shared by the analyzer, the query parser, the
ranking engine, the storage journal, the JSON API and the TypeScript console.
They carry no wall-clock values: document revisions and global sequences are
monotonic integers assigned by :mod:`redscribe.v6.search.storage`, so snapshots,
checksums and search results are reproducible across processes.

Every public value object is a frozen slotted dataclass that validates its
invariants in ``__post_init__`` and normalizes text into a canonical form.
"""

from __future__ import annotations

import itertools
import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import Enum
from typing import TypeAlias

from redscribe.v6.foundation.types import ValidationIssue, canonical_json

API_VERSION = "6.0"
SEARCH_SCHEMA = "search.v1"

MAX_ID_LENGTH = 128
MAX_TITLE_LENGTH = 256
MAX_BODY_LENGTH = 100_000
MAX_TAG_LENGTH = 48
MAX_TAGS = 32
MAX_FIELD_KEYS = 16
MAX_FIELD_NAME = 32
MAX_FIELD_VALUE = 8_192
MAX_TERM_LENGTH = 64
MAX_QUERY_LENGTH = 512
MAX_QUERY_CLAUSES = 64
MAX_LIMIT = 100
DEFAULT_LIMIT = 20
MAX_SNIPPET_LENGTH = 320
DEFAULT_SNIPPET_LENGTH = 160
MAX_SUGGESTIONS = 10
DEFAULT_MAX_DISTANCE = 2
MAX_PREFIX_EXPANSIONS = 64
MAX_FACET_VALUES = 24

_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_FIELD_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
_TAG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._:/+-]*$")

FIELD_TITLE = "title"
FIELD_BODY = "body"
FIELD_TAGS = "tags"
RESERVED_FIELDS: frozenset[str] = frozenset({FIELD_TITLE, FIELD_BODY, FIELD_TAGS})

DEFAULT_STOP_WORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "but",
        "by",
        "can",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "has",
        "have",
        "he",
        "her",
        "his",
        "how",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "just",
        "me",
        "my",
        "no",
        "not",
        "of",
        "on",
        "or",
        "our",
        "out",
        "she",
        "so",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "to",
        "too",
        "up",
        "us",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "you",
        "your",
    }
)


class FacetKind(str, Enum):
    """Dimensions a search result can be grouped by."""

    TAG = "tag"
    FIELD = "field"

    @classmethod
    def parse(cls, value: FacetKind | str) -> FacetKind:
        """Parse a facet kind from enum members or case-insensitive text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown facet kind: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class RankingMode(str, Enum):
    """Scoring formulas supported by the index."""

    BM25 = "bm25"
    TFIDF = "tfidf"

    @classmethod
    def parse(cls, value: RankingMode | str) -> RankingMode:
        """Parse a ranking mode from enum members or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown ranking mode: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


def _coerce_int(value: object, default: int) -> int:
    """Strict integer conversion for decoded payloads."""
    if value is None:
        return default
    if isinstance(value, bool):
        raise ValueError("Expected an integer, got a boolean")
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError as error:
            raise ValueError(f"Expected an integer: {value!r}") from error
    raise ValueError(f"Expected an integer: {value!r}")


def _coerce_float(value: object, default: float) -> float:
    """Strict float conversion for decoded payloads."""
    if value is None:
        return default
    if isinstance(value, bool):
        raise ValueError("Expected a number, got a boolean")
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError as error:
            raise ValueError(f"Expected a number: {value!r}") from error
    raise ValueError(f"Expected a number: {value!r}")


def normalize_tag(raw: str) -> str:
    """Normalize a tag into its lowercase, trimmed form."""
    if not isinstance(raw, str):
        raise ValueError("Tag must be a string")
    normalized = raw.strip().casefold()
    if not normalized or len(normalized) > MAX_TAG_LENGTH:
        raise ValueError(f"Tag must be 1-{MAX_TAG_LENGTH} characters: {raw!r}")
    if not _TAG_PATTERN.match(normalized):
        raise ValueError(f"Tag contains unsupported characters: {raw!r}")
    return normalized


def normalize_field_name(raw: str) -> str:
    """Normalize a custom field name into lowercase snake/kebab form."""
    if not isinstance(raw, str):
        raise ValueError("Field name must be a string")
    normalized = raw.strip().casefold().replace(" ", "_")
    if not normalized or len(normalized) > MAX_FIELD_NAME:
        raise ValueError(f"Field name must be 1-{MAX_FIELD_NAME} characters: {raw!r}")
    if not _FIELD_PATTERN.match(normalized):
        raise ValueError(f"Field name contains unsupported characters: {raw!r}")
    if normalized in RESERVED_FIELDS:
        raise ValueError(f"Field name is reserved: {normalized}")
    return normalized


@dataclass(frozen=True, slots=True)
class HighlightSpan:
    """A half-open character range to emphasize inside snippet text."""

    start: int
    end: int
    term: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.start, int) or isinstance(self.start, bool):
            raise ValueError("Span start must be an integer")
        if not isinstance(self.end, int) or isinstance(self.end, bool):
            raise ValueError("Span end must be an integer")
        if self.start < 0 or self.end <= self.start:
            raise ValueError("Span must be a non-negative, non-empty range")
        if not isinstance(self.term, str):
            raise ValueError("Span term must be a string")

    @property
    def length(self) -> int:
        """Return the number of characters covered."""
        return self.end - self.start

    def overlaps(self, other: HighlightSpan) -> bool:
        """Return whether two spans share at least one character."""
        return self.start < other.end and other.start < self.end

    def merge(self, other: HighlightSpan) -> HighlightSpan:
        """Return the union of two overlapping or adjacent spans."""
        start = min(self.start, other.start)
        end = max(self.end, other.end)
        terms = [term for term in (self.term, other.term) if term]
        term = terms[0] if terms else ""
        return HighlightSpan(start=start, end=end, term=term)

    def clipped(self, lower: int, upper: int) -> HighlightSpan | None:
        """Return the span restricted to a window, or ``None`` when outside."""
        start = max(self.start, lower)
        end = min(self.end, upper)
        if end <= start:
            return None
        return HighlightSpan(start=start - lower, end=end - lower, term=self.term)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"start": self.start, "end": self.end, "term": self.term}


def merge_spans(spans: Iterable[HighlightSpan]) -> tuple[HighlightSpan, ...]:
    """Sort spans and merge every overlapping or adjacent range."""
    ordered = sorted(spans, key=lambda span: (span.start, span.end, span.term))
    merged: list[HighlightSpan] = []
    for span in ordered:
        if merged and (merged[-1].overlaps(span) or merged[-1].end == span.start):
            merged[-1] = merged[-1].merge(span)
        else:
            merged.append(span)
    return tuple(merged)


@dataclass(frozen=True, slots=True)
class Snippet:
    """A bounded excerpt with safe highlight ranges instead of markup."""

    text: str
    spans: tuple[HighlightSpan, ...] = ()
    truncated_start: bool = False
    truncated_end: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.text, str):
            raise ValueError("Snippet text must be a string")
        normalized = merge_spans(self.spans)
        for span in normalized:
            if span.end > len(self.text):
                raise ValueError("Snippet span exceeds text length")
        object.__setattr__(self, "spans", normalized)
        if not isinstance(self.truncated_start, bool) or not isinstance(self.truncated_end, bool):
            raise ValueError("Snippet truncation flags must be booleans")

    @property
    def highlighted_text(self) -> str:
        """Return the covered substrings in reading order."""
        return " ".join(self.text[span.start : span.end] for span in self.spans)

    @property
    def is_empty(self) -> bool:
        """Return whether the snippet has no text."""
        return not self.text

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "text": self.text,
            "spans": [span.as_dict() for span in self.spans],
            "truncated_start": self.truncated_start,
            "truncated_end": self.truncated_end,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> Snippet:
        """Rebuild a snippet from a decoded payload."""
        spans_raw = raw.get("spans", ())
        if isinstance(spans_raw, (str, bytes)) or not isinstance(spans_raw, Iterable):
            raise ValueError("Snippet spans must be a sequence")
        spans: list[HighlightSpan] = []
        for entry in spans_raw:
            if not isinstance(entry, Mapping):
                raise ValueError("Snippet span must be a mapping")
            spans.append(
                HighlightSpan(
                    start=int(entry.get("start", 0)),
                    end=int(entry.get("end", 0)),
                    term=str(entry.get("term", "")),
                )
            )
        return cls(
            text=str(raw.get("text", "")),
            spans=tuple(spans),
            truncated_start=bool(raw.get("truncated_start", False)),
            truncated_end=bool(raw.get("truncated_end", False)),
        )


@dataclass(frozen=True, slots=True)
class Posting:
    """One term occurrence summary for a document inside one field."""

    doc_id: str
    frequency: int
    positions: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.doc_id, str) or not _ID_PATTERN.match(self.doc_id):
            raise ValueError(f"Invalid posting document id: {self.doc_id!r}")
        if not isinstance(self.frequency, int) or isinstance(self.frequency, bool):
            raise ValueError("Posting frequency must be an integer")
        if self.frequency < 1:
            raise ValueError("Posting frequency must be positive")
        positions = tuple(self.positions)
        for position in positions:
            if not isinstance(position, int) or isinstance(position, bool) or position < 0:
                raise ValueError("Posting positions must be non-negative integers")
        if any(left >= right for left, right in itertools.pairwise(positions)):
            raise ValueError("Posting positions must be strictly increasing")
        object.__setattr__(self, "positions", positions)

    @property
    def term_frequency(self) -> int:
        """Alias used by ranking formulas."""
        return self.frequency

    def has_position(self, position: int) -> bool:
        """Return whether a token position is recorded."""
        return position in self.positions

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "doc_id": self.doc_id,
            "frequency": self.frequency,
            "positions": list(self.positions),
        }


@dataclass(frozen=True, slots=True)
class DocumentInput:
    """A validated document payload before the store assigns revisions."""

    id: str
    title: str
    body: str = ""
    tags: tuple[str, ...] = ()
    fields: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.id, str):
            raise ValueError("Document id must be a string")
        normalized_id = self.id.strip()
        if not normalized_id or len(normalized_id) > MAX_ID_LENGTH:
            raise ValueError(f"Document id must be 1-{MAX_ID_LENGTH} characters")
        if not _ID_PATTERN.match(normalized_id):
            raise ValueError(f"Document id contains unsupported characters: {self.id!r}")
        object.__setattr__(self, "id", normalized_id)
        if not isinstance(self.title, str):
            raise ValueError("Document title must be a string")
        title = self.title.strip()
        if not title:
            raise ValueError("Document title cannot be blank")
        if len(title) > MAX_TITLE_LENGTH:
            raise ValueError(f"Document title exceeds {MAX_TITLE_LENGTH} characters")
        object.__setattr__(self, "title", title)
        if not isinstance(self.body, str):
            raise ValueError("Document body must be a string")
        if len(self.body) > MAX_BODY_LENGTH:
            raise ValueError(f"Document body exceeds {MAX_BODY_LENGTH} characters")
        object.__setattr__(self, "tags", _normalize_tags(self.tags))
        object.__setattr__(self, "fields", _normalize_fields(self.fields))

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> DocumentInput:
        """Build an input from a decoded mapping, validating every field."""
        if not isinstance(raw, Mapping):
            raise ValueError("Document payload must be a mapping")
        identifier = raw.get("id", "")
        if not isinstance(identifier, str):
            raise ValueError("Document id must be a string")
        title = raw.get("title", "")
        if not isinstance(title, str):
            raise ValueError("Document title must be a string")
        body = raw.get("body", "")
        if not isinstance(body, str):
            raise ValueError("Document body must be a string")
        tags_raw = raw.get("tags", ())
        if isinstance(tags_raw, (str, bytes)) or not isinstance(tags_raw, Iterable):
            raise ValueError("Document tags must be a sequence")
        tags: list[str] = []
        for tag in tags_raw:
            if not isinstance(tag, str):
                raise ValueError("Document tags must be strings")
            tags.append(tag)
        fields_raw = raw.get("fields", {})
        if not isinstance(fields_raw, Mapping):
            raise ValueError("Document fields must be a mapping")
        fields: dict[str, str] = {}
        for key, value in fields_raw.items():
            if not isinstance(key, str) or not isinstance(value, str):
                raise ValueError("Document fields must map strings to strings")
            fields[key] = value
        return cls(id=identifier, title=title, body=body, tags=tuple(tags), fields=fields)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "title": self.title,
            "body": self.body,
            "tags": list(self.tags),
            "fields": dict(self.fields),
        }


def _normalize_tags(values: object) -> tuple[str, ...]:
    """Normalize, deduplicate and sort tags."""
    if isinstance(values, (str, bytes)) or not isinstance(values, Iterable):
        raise ValueError("Document tags must be a sequence")
    normalized: set[str] = set()
    for value in values:
        if not isinstance(value, str):
            raise ValueError("Document tags must be strings")
        normalized.add(normalize_tag(value))
    if len(normalized) > MAX_TAGS:
        raise ValueError(f"Document supports at most {MAX_TAGS} tags")
    return tuple(sorted(normalized))


def _normalize_fields(values: object) -> dict[str, str]:
    """Normalize a custom field mapping."""
    if not isinstance(values, Mapping):
        raise ValueError("Document fields must be a mapping")
    normalized: dict[str, str] = {}
    for key, value in values.items():
        if not isinstance(key, str):
            raise ValueError("Document field names must be strings")
        name = normalize_field_name(key)
        if not isinstance(value, str):
            raise ValueError(f"Document field {name!r} must hold text")
        if len(value) > MAX_FIELD_VALUE:
            raise ValueError(f"Document field {name!r} exceeds {MAX_FIELD_VALUE} characters")
        normalized[name] = value
    if len(normalized) > MAX_FIELD_KEYS:
        raise ValueError(f"Document supports at most {MAX_FIELD_KEYS} custom fields")
    return normalized


@dataclass(frozen=True, slots=True)
class SearchDocument:
    """A stored document with its monotonic revision and global sequence."""

    id: str
    title: str
    body: str = ""
    tags: tuple[str, ...] = ()
    fields: Mapping[str, str] = field(default_factory=dict)
    revision: int = 1
    sequence: int = 1

    def __post_init__(self) -> None:
        base = DocumentInput(
            id=self.id,
            title=self.title,
            body=self.body,
            tags=self.tags,
            fields=self.fields,
        )
        object.__setattr__(self, "id", base.id)
        object.__setattr__(self, "title", base.title)
        object.__setattr__(self, "body", base.body)
        object.__setattr__(self, "tags", base.tags)
        object.__setattr__(self, "fields", dict(base.fields))
        if not isinstance(self.revision, int) or isinstance(self.revision, bool):
            raise ValueError("Document revision must be an integer")
        if self.revision < 1:
            raise ValueError("Document revision must be positive")
        if not isinstance(self.sequence, int) or isinstance(self.sequence, bool):
            raise ValueError("Document sequence must be an integer")
        if self.sequence < 1:
            raise ValueError("Document sequence must be positive")

    @property
    def checksum(self) -> str:
        """Return a deterministic checksum of the document content."""
        return document_checksum(self)

    @property
    def field_names(self) -> tuple[str, ...]:
        """Return every searchable field name, reserved fields first."""
        return (FIELD_TITLE, FIELD_BODY, FIELD_TAGS, *sorted(self.fields))

    def field_text(self, name: str) -> str:
        """Return the text indexed for one field name."""
        if name == FIELD_TITLE:
            return self.title
        if name == FIELD_BODY:
            return self.body
        if name == FIELD_TAGS:
            return " ".join(self.tags)
        return self.fields.get(name, "")

    def has_field(self, name: str) -> bool:
        """Return whether a field carries text."""
        return bool(self.field_text(name))

    def with_content(
        self,
        payload: DocumentInput,
        *,
        revision: int | None = None,
        sequence: int | None = None,
    ) -> SearchDocument:
        """Return a document with replaced content and bumped counters."""
        return SearchDocument(
            id=self.id,
            title=payload.title,
            body=payload.body,
            tags=payload.tags,
            fields=payload.fields,
            revision=self.revision + 1 if revision is None else revision,
            sequence=self.sequence + 1 if sequence is None else sequence,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "title": self.title,
            "body": self.body,
            "tags": list(self.tags),
            "fields": dict(self.fields),
            "revision": self.revision,
            "sequence": self.sequence,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> SearchDocument:
        """Rebuild a document from a decoded payload."""
        if not isinstance(raw, Mapping):
            raise ValueError("Document payload must be a mapping")
        tags_raw = raw.get("tags", ())
        if isinstance(tags_raw, (str, bytes)) or not isinstance(tags_raw, Iterable):
            raise ValueError("Document tags must be a sequence")
        fields_raw = raw.get("fields", {})
        if not isinstance(fields_raw, Mapping):
            raise ValueError("Document fields must be a mapping")
        return cls(
            id=str(raw.get("id", "")),
            title=str(raw.get("title", "")),
            body=str(raw.get("body", "")),
            tags=tuple(str(tag) for tag in tags_raw),
            fields={str(key): str(value) for key, value in fields_raw.items()},
            revision=_coerce_int(raw.get("revision", 1), 1),
            sequence=_coerce_int(raw.get("sequence", 1), 1),
        )


def document_checksum(document: SearchDocument) -> str:
    """Return a deterministic content checksum for a document."""
    import hashlib

    payload = {
        "id": document.id,
        "title": document.title,
        "body": document.body,
        "tags": list(document.tags),
        "fields": dict(document.fields),
        "revision": document.revision,
    }
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class AnalyzerConfig:
    """Tunable text analysis policy shared by indexing and querying."""

    stop_words: frozenset[str] = DEFAULT_STOP_WORDS
    min_length: int = 1
    max_length: int = MAX_TERM_LENGTH
    stem: bool = True
    split_camel: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "stop_words", frozenset(self.stop_words))
        normalized: set[str] = set()
        for word in self.stop_words:
            if not isinstance(word, str):
                raise ValueError("Stop words must be strings")
            normalized.add(word.strip().casefold())
        object.__setattr__(self, "stop_words", frozenset(normalized))
        if not isinstance(self.min_length, int) or isinstance(self.min_length, bool):
            raise ValueError("Minimum term length must be an integer")
        if not isinstance(self.max_length, int) or isinstance(self.max_length, bool):
            raise ValueError("Maximum term length must be an integer")
        if self.min_length < 1 or self.max_length > MAX_TERM_LENGTH:
            raise ValueError(f"Term length must be within 1-{MAX_TERM_LENGTH}")
        if self.min_length > self.max_length:
            raise ValueError("Minimum term length cannot exceed the maximum")
        if not isinstance(self.stem, bool) or not isinstance(self.split_camel, bool):
            raise ValueError("Analyzer flags must be booleans")

    def accepts(self, term: str) -> bool:
        """Return whether a normalized term survives length and stop filters."""
        return (
            bool(term)
            and term not in self.stop_words
            and (self.min_length <= len(term) <= self.max_length)
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "stop_words": sorted(self.stop_words),
            "min_length": self.min_length,
            "max_length": self.max_length,
            "stem": self.stem,
            "split_camel": self.split_camel,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> AnalyzerConfig:
        """Build a configuration from a decoded mapping."""
        stop_raw = raw.get("stop_words", DEFAULT_STOP_WORDS)
        if isinstance(stop_raw, str):
            stop_words = frozenset(part.strip().casefold() for part in stop_raw.split(",") if part)
        elif isinstance(stop_raw, (list, tuple, set, frozenset)):
            stop_words = frozenset(str(word) for word in stop_raw)
        else:
            raise ValueError("Stop words must be a sequence or comma-separated string")
        stem_value = raw.get("stem", True)
        camel_value = raw.get("split_camel", True)
        if not isinstance(stem_value, bool) or not isinstance(camel_value, bool):
            raise ValueError("Analyzer flags must be booleans")
        return cls(
            stop_words=stop_words,
            min_length=_coerce_int(raw.get("min_length", 1), 1),
            max_length=_coerce_int(raw.get("max_length", MAX_TERM_LENGTH), MAX_TERM_LENGTH),
            stem=stem_value,
            split_camel=camel_value,
        )


DEFAULT_ANALYZER = AnalyzerConfig()


@dataclass(frozen=True, slots=True)
class AnalyzedToken:
    """One normalized term with its ordinal position and source offsets."""

    term: str
    position: int
    source: str = ""
    start: int = 0
    end: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.term, str) or not self.term:
            raise ValueError("Analyzed term cannot be blank")
        if not isinstance(self.position, int) or isinstance(self.position, bool):
            raise ValueError("Token position must be an integer")
        if self.position < 0:
            raise ValueError("Token position cannot be negative")
        if self.start < 0 or self.end < self.start:
            raise ValueError("Token offsets must be a valid range")
        if self.source and len(self.source) != self.end - self.start:
            raise ValueError("Token source length must match its offsets")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "term": self.term,
            "position": self.position,
            "source": self.source,
            "start": self.start,
            "end": self.end,
        }


@dataclass(frozen=True, slots=True)
class RankingConfig:
    """BM25/TF-IDF parameters and field boosts."""

    mode: RankingMode = RankingMode.BM25
    k1: float = 1.2
    b: float = 0.75
    title_boost: float = 2.0
    tag_boost: float = 1.5
    field_boost: float = 1.2

    def __post_init__(self) -> None:
        object.__setattr__(self, "mode", RankingMode.parse(self.mode))
        for name in ("k1", "b", "title_boost", "tag_boost", "field_boost"):
            value = getattr(self, name)
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise ValueError(f"Ranking parameter {name} must be numeric")
            number = float(value)
            if not math.isfinite(number):
                raise ValueError(f"Ranking parameter {name} must be finite")
            if number < 0:
                raise ValueError(f"Ranking parameter {name} cannot be negative")
            object.__setattr__(self, name, number)
        if self.b > 1.0:
            raise ValueError("BM25 b must be between 0 and 1")

    def boost_for(self, field_name: str) -> float:
        """Return the multiplicative boost applied to one field."""
        if field_name == FIELD_TITLE:
            return self.title_boost
        if field_name == FIELD_TAGS:
            return self.tag_boost
        if field_name == FIELD_BODY:
            return 1.0
        return self.field_boost

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "mode": self.mode.value,
            "k1": self.k1,
            "b": self.b,
            "title_boost": self.title_boost,
            "tag_boost": self.tag_boost,
            "field_boost": self.field_boost,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> RankingConfig:
        """Build a ranking configuration from a decoded mapping."""
        return cls(
            mode=RankingMode.parse(str(raw.get("mode", RankingMode.BM25.value))),
            k1=_coerce_float(raw.get("k1", 1.2), 1.2),
            b=_coerce_float(raw.get("b", 0.75), 0.75),
            title_boost=_coerce_float(raw.get("title_boost", 2.0), 2.0),
            tag_boost=_coerce_float(raw.get("tag_boost", 1.5), 1.5),
            field_boost=_coerce_float(raw.get("field_boost", 1.2), 1.2),
        )


DEFAULT_RANKING = RankingConfig()


@dataclass(frozen=True, slots=True)
class TermQuery:
    """A single analyzed term."""

    term: str

    def __post_init__(self) -> None:
        if not isinstance(self.term, str) or not self.term.strip():
            raise ValueError("Term query cannot be blank")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"type": "term", "term": self.term}


@dataclass(frozen=True, slots=True)
class PhraseQuery:
    """An ordered sequence of adjacent terms."""

    terms: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "terms", tuple(self.terms))
        if not self.terms:
            raise ValueError("Phrase query requires at least one term")
        if any(not isinstance(term, str) or not term for term in self.terms):
            raise ValueError("Phrase terms cannot be blank")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"type": "phrase", "terms": list(self.terms)}


@dataclass(frozen=True, slots=True)
class PrefixQuery:
    """A term prefix expanded against the live vocabulary."""

    prefix: str

    def __post_init__(self) -> None:
        if not isinstance(self.prefix, str) or not self.prefix:
            raise ValueError("Prefix query cannot be blank")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"type": "prefix", "prefix": self.prefix}


@dataclass(frozen=True, slots=True)
class EmptyQuery:
    """A query that intentionally matches nothing (all terms filtered)."""

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"type": "empty"}


@dataclass(frozen=True, slots=True)
class AndQuery:
    """A conjunction of two or more child queries."""

    children: tuple[QueryNode, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "children", tuple(self.children))
        if not self.children:
            raise ValueError("And query requires at least one child")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"type": "and", "children": [child.as_dict() for child in self.children]}


@dataclass(frozen=True, slots=True)
class OrQuery:
    """A disjunction of two or more child queries."""

    children: tuple[QueryNode, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "children", tuple(self.children))
        if not self.children:
            raise ValueError("Or query requires at least one child")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"type": "or", "children": [child.as_dict() for child in self.children]}


@dataclass(frozen=True, slots=True)
class NotQuery:
    """A complement applied to one child query."""

    child: QueryNode

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"type": "not", "child": self.child.as_dict()}


@dataclass(frozen=True, slots=True)
class FieldQuery:
    """A query restricted to one field (``title:foo``)."""

    field_name: str
    child: QueryNode

    def __post_init__(self) -> None:
        if not isinstance(self.field_name, str) or not self.field_name:
            raise ValueError("Field query requires a field name")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"type": "field", "field": self.field_name, "child": self.child.as_dict()}


QueryNode: TypeAlias = (
    TermQuery | PhraseQuery | PrefixQuery | EmptyQuery | AndQuery | OrQuery | NotQuery | FieldQuery
)


def is_query_node(value: object) -> bool:
    """Return whether a value is a query AST node."""
    return isinstance(
        value,
        (
            TermQuery,
            PhraseQuery,
            PrefixQuery,
            EmptyQuery,
            AndQuery,
            OrQuery,
            NotQuery,
            FieldQuery,
        ),
    )


def query_children(node: QueryNode) -> tuple[QueryNode, ...]:
    """Return the direct children of a query node."""
    if isinstance(node, (AndQuery, OrQuery)):
        return node.children
    if isinstance(node, (NotQuery, FieldQuery)):
        return (node.child,)
    return ()


def walk_query(node: QueryNode) -> tuple[QueryNode, ...]:
    """Return the query tree in deterministic pre-order."""
    collected: list[QueryNode] = [node]
    for child in query_children(node):
        collected.extend(walk_query(child))
    return tuple(collected)


def query_terms(node: QueryNode, *, include_negated: bool = False) -> tuple[str, ...]:
    """Return every term mentioned by a query, in first-seen order."""
    seen: list[str] = []

    def visit(current: QueryNode, negated: bool) -> None:
        if isinstance(current, TermQuery):
            if include_negated or not negated:
                seen.append(current.term)
        elif isinstance(current, PhraseQuery):
            if include_negated or not negated:
                seen.extend(current.terms)
        elif isinstance(current, PrefixQuery):
            if include_negated or not negated:
                seen.append(current.prefix)
        elif isinstance(current, NotQuery):
            visit(current.child, not negated)
        elif isinstance(current, FieldQuery):
            visit(current.child, negated)
        elif isinstance(current, (AndQuery, OrQuery)):
            for child in current.children:
                visit(child, negated)

    visit(node, False)
    return tuple(dict.fromkeys(seen))


def render_query(node: QueryNode) -> str:
    """Render a query tree back into canonical query text."""
    if isinstance(node, TermQuery):
        return node.term
    if isinstance(node, PhraseQuery):
        return '"' + " ".join(node.terms) + '"'
    if isinstance(node, PrefixQuery):
        return f"{node.prefix}*"
    if isinstance(node, EmptyQuery):
        return ""
    if isinstance(node, NotQuery):
        return f"NOT {_render_child(node.child, node)}"
    if isinstance(node, FieldQuery):
        return f"{node.field_name}:{_render_child(node.child, node)}"
    if isinstance(node, AndQuery):
        return " AND ".join(_render_child(child, node) for child in node.children)
    joined = " OR ".join(_render_child(child, node) for child in node.children)
    return joined


def _render_child(child: QueryNode, parent: QueryNode) -> str:
    """Render a child, wrapping it in parentheses when precedence demands it."""
    rendered = render_query(child)
    if isinstance(parent, NotQuery) and isinstance(child, (AndQuery, OrQuery)):
        return f"({rendered})"
    if isinstance(parent, FieldQuery) and isinstance(child, (AndQuery, OrQuery)):
        return f"({rendered})"
    if isinstance(parent, AndQuery) and isinstance(child, OrQuery):
        return f"({rendered})"
    return rendered


@dataclass(frozen=True, slots=True)
class FacetValue:
    """One facet bucket with the number of matching documents."""

    value: str
    count: int

    def __post_init__(self) -> None:
        if not isinstance(self.value, str) or not self.value:
            raise ValueError("Facet value cannot be blank")
        if not isinstance(self.count, int) or isinstance(self.count, bool) or self.count < 0:
            raise ValueError("Facet count must be a non-negative integer")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"value": self.value, "count": self.count}


@dataclass(frozen=True, slots=True)
class Facet:
    """A named group of facet buckets for one dimension."""

    name: str
    kind: FacetKind
    values: tuple[FacetValue, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name:
            raise ValueError("Facet name cannot be blank")
        object.__setattr__(self, "kind", FacetKind.parse(self.kind))
        object.__setattr__(self, "values", tuple(self.values))

    @property
    def total(self) -> int:
        """Return the sum of every bucket count."""
        return sum(value.count for value in self.values)

    def get(self, value: str) -> FacetValue | None:
        """Return one bucket by value."""
        for entry in self.values:
            if entry.value == value:
                return entry
        return None

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "kind": self.kind.value,
            "values": [value.as_dict() for value in self.values],
        }


@dataclass(frozen=True, slots=True)
class ScoreBreakdown:
    """Per-source scoring components for one hit."""

    bm25: float = 0.0
    title: float = 0.0
    tag: float = 0.0
    field: float = 0.0

    def __post_init__(self) -> None:
        for name in ("bm25", "title", "tag", "field"):
            value = getattr(self, name)
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise ValueError(f"Score component {name} must be numeric")
            object.__setattr__(self, name, float(value))

    @property
    def total(self) -> float:
        """Return the summed score."""
        return self.bm25 + self.title + self.tag + self.field

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "bm25": self.bm25,
            "title": self.title,
            "tag": self.tag,
            "field": self.field,
            "total": self.total,
        }


@dataclass(frozen=True, slots=True)
class SearchHit:
    """One ranked result with its snippet and score evidence."""

    doc_id: str
    title: str
    score: float
    matched_terms: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    fields: tuple[str, ...] = ()
    snippet: Snippet = field(default_factory=lambda: Snippet(text=""))
    breakdown: ScoreBreakdown = field(default_factory=ScoreBreakdown)
    revision: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.doc_id, str) or not self.doc_id:
            raise ValueError("Hit document id cannot be blank")
        if not isinstance(self.title, str):
            raise ValueError("Hit title must be a string")
        if not isinstance(self.score, (int, float)) or isinstance(self.score, bool):
            raise ValueError("Hit score must be numeric")
        object.__setattr__(self, "score", float(self.score))
        object.__setattr__(self, "matched_terms", tuple(self.matched_terms))
        object.__setattr__(self, "tags", tuple(self.tags))
        object.__setattr__(self, "fields", tuple(self.fields))
        if not isinstance(self.snippet, Snippet):
            raise ValueError("Hit snippet must be a Snippet")
        if not isinstance(self.breakdown, ScoreBreakdown):
            raise ValueError("Hit breakdown must be a ScoreBreakdown")
        if (
            not isinstance(self.revision, int)
            or isinstance(self.revision, bool)
            or self.revision < 1
        ):
            raise ValueError("Hit revision must be a positive integer")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "doc_id": self.doc_id,
            "title": self.title,
            "score": self.score,
            "matched_terms": list(self.matched_terms),
            "tags": list(self.tags),
            "fields": list(self.fields),
            "snippet": self.snippet.as_dict(),
            "breakdown": self.breakdown.as_dict(),
            "revision": self.revision,
        }


@dataclass(frozen=True, slots=True)
class SearchResult:
    """The complete answer to one query, including facets and suggestions."""

    query: str
    hits: tuple[SearchHit, ...] = ()
    total: int = 0
    facets: tuple[Facet, ...] = ()
    suggestions: tuple[str, ...] = ()
    revision: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.query, str):
            raise ValueError("Result query must be a string")
        object.__setattr__(self, "hits", tuple(self.hits))
        if not isinstance(self.total, int) or isinstance(self.total, bool) or self.total < 0:
            raise ValueError("Result total must be a non-negative integer")
        if self.total < len(self.hits):
            raise ValueError("Result total cannot be smaller than the hit count")
        object.__setattr__(self, "facets", tuple(self.facets))
        object.__setattr__(self, "suggestions", tuple(self.suggestions))
        if (
            not isinstance(self.revision, int)
            or isinstance(self.revision, bool)
            or self.revision < 0
        ):
            raise ValueError("Result revision must be a non-negative integer")

    @property
    def doc_ids(self) -> tuple[str, ...]:
        """Return the ranked document identifiers."""
        return tuple(hit.doc_id for hit in self.hits)

    @property
    def is_empty(self) -> bool:
        """Return whether the query matched nothing."""
        return self.total == 0

    def facet(self, name: str) -> Facet | None:
        """Return one facet by name."""
        for entry in self.facets:
            if entry.name == name:
                return entry
        return None

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "query": self.query,
            "hits": [hit.as_dict() for hit in self.hits],
            "total": self.total,
            "facets": [facet.as_dict() for facet in self.facets],
            "suggestions": list(self.suggestions),
            "revision": self.revision,
        }


@dataclass(frozen=True, slots=True)
class Suggestion:
    """A spelling correction candidate for one query term."""

    term: str
    distance: int
    document_frequency: int = 0
    score: float = 0.0

    def __post_init__(self) -> None:
        if not isinstance(self.term, str) or not self.term:
            raise ValueError("Suggestion term cannot be blank")
        if not isinstance(self.distance, int) or isinstance(self.distance, bool):
            raise ValueError("Suggestion distance must be an integer")
        if self.distance < 0:
            raise ValueError("Suggestion distance cannot be negative")
        if not isinstance(self.document_frequency, int) or self.document_frequency < 0:
            raise ValueError("Suggestion frequency must be a non-negative integer")
        object.__setattr__(self, "score", float(self.score))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "term": self.term,
            "distance": self.distance,
            "document_frequency": self.document_frequency,
            "score": self.score,
        }


@dataclass(frozen=True, slots=True)
class IndexStats:
    """Deterministic counters describing the current index state."""

    document_count: int = 0
    term_count: int = 0
    posting_count: int = 0
    total_tokens: int = 0
    average_length: float = 0.0
    max_length: int = 0
    revision: int = 0
    checksum: str = ""

    def __post_init__(self) -> None:
        for name in (
            "document_count",
            "term_count",
            "posting_count",
            "total_tokens",
            "max_length",
            "revision",
        ):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"Index stat {name} must be a non-negative integer")
        if not isinstance(self.average_length, (int, float)) or isinstance(
            self.average_length, bool
        ):
            raise ValueError("Average length must be numeric")
        object.__setattr__(self, "average_length", float(self.average_length))

    @property
    def terms_per_document(self) -> float:
        """Return the mean vocabulary size per document."""
        if self.document_count == 0:
            return 0.0
        return self.term_count / self.document_count

    @property
    def postings_per_term(self) -> float:
        """Return the mean number of postings per term."""
        if self.term_count == 0:
            return 0.0
        return self.posting_count / self.term_count

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "document_count": self.document_count,
            "term_count": self.term_count,
            "posting_count": self.posting_count,
            "total_tokens": self.total_tokens,
            "average_length": self.average_length,
            "max_length": self.max_length,
            "revision": self.revision,
            "checksum": self.checksum,
        }


@dataclass(frozen=True, slots=True)
class IndexSnapshot:
    """A serializable point-in-time image of the document journal."""

    revision: int
    documents: tuple[SearchDocument, ...] = ()
    checksum: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.revision, int) or isinstance(self.revision, bool):
            raise ValueError("Snapshot revision must be an integer")
        if self.revision < 0:
            raise ValueError("Snapshot revision cannot be negative")
        documents = tuple(self.documents)
        for document in documents:
            if not isinstance(document, SearchDocument):
                raise ValueError("Snapshot documents must be SearchDocument values")
        object.__setattr__(self, "documents", documents)
        if not isinstance(self.checksum, str):
            raise ValueError("Snapshot checksum must be a string")
        if any(document.sequence > self.revision for document in documents):
            raise ValueError("Snapshot revision precedes a document sequence")
        expected = snapshot_checksum(documents)
        if self.checksum and self.checksum != expected:
            raise ValueError("Snapshot checksum does not match its documents")
        object.__setattr__(self, "checksum", self.checksum or expected)

    @property
    def document_count(self) -> int:
        """Return the number of stored documents."""
        return len(self.documents)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "schema": SEARCH_SCHEMA,
            "revision": self.revision,
            "documents": [document.as_dict() for document in self.documents],
            "checksum": self.checksum,
        }


def snapshot_checksum(documents: Iterable[SearchDocument]) -> str:
    """Return a deterministic checksum for a document sequence."""
    import hashlib

    ordered = sorted(documents, key=lambda document: document.id)
    payload = [document.as_dict() for document in ordered]
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def summarize_issues(issues: Iterable[ValidationIssue]) -> str:
    """Return a compact human-readable summary of validation issues."""
    collected = list(issues)
    if not collected:
        return "No issues"
    first = collected[0]
    location = f" at {first.path}" if first.path else ""
    suffix = f" (+{len(collected) - 1} more)" if len(collected) > 1 else ""
    return f"{first.message}{location}{suffix}"


def clamp_limit(value: int, *, default: int = DEFAULT_LIMIT) -> int:
    """Clamp a result limit into the supported range."""
    if not isinstance(value, int) or isinstance(value, bool):
        return default
    return max(1, min(MAX_LIMIT, value))


def clamp_snippet_length(value: int, *, default: int = DEFAULT_SNIPPET_LENGTH) -> int:
    """Clamp a snippet length into the supported range."""
    if not isinstance(value, int) or isinstance(value, bool):
        return default
    return max(16, min(MAX_SNIPPET_LENGTH, value))
