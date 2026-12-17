"""Immutable contracts for the v6 capture inbox.

The inbox turns arbitrary pasted text into classified, de-duplicated items that
can be triaged and converted into note drafts. Every model in this module is a
frozen slotted dataclass, and every ordering is derived from monotonic integer
sequences, so snapshots and fingerprints are reproducible across processes.

Nothing here reads the clock or generates random identifiers: an item id is
``cap-<sequence:06d>`` for a monotonically increasing ingest sequence.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Generic, TypeVar

T = TypeVar("T")

MAX_TEXT_LENGTH = 65536
MAX_ITEM_TEXT = 8192
MAX_TITLE_LENGTH = 256
MAX_TAG_LENGTH = 64
MAX_TAGS = 24
MAX_REASON_LENGTH = 240
MAX_FLAG_LENGTH = 256
MAX_URL_LENGTH = 2048
MAX_BATCH = 200
MAX_METADATA_KEYS = 32
MAX_METADATA_VALUE = 512
DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200
MAX_AUDIT_PAGE = 500
API_VERSION = "6.0"
FINGERPRINT_LENGTH = 64

_TAG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._:-]*$")
_FINGERPRINT_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_ITEM_ID_PATTERN = re.compile(r"^[a-z]+-[0-9]{6}$")
_TEMPLATE_ID_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:[.-][a-z0-9]+)*$")


class CaptureKind(str, Enum):
    """Shape of one captured item."""

    URL = "url"
    FLAG = "flag"
    HASH = "hash"
    IP = "ip"
    CODE = "code"
    CREDENTIAL = "credential"
    NOTE = "note"

    @classmethod
    def parse(cls, value: CaptureKind | str) -> CaptureKind:
        """Parse a capture kind from an enum member or text."""
        if isinstance(value, cls):
            return value
        if not isinstance(value, str):
            raise ValueError(f"Unknown capture kind: {value!r}")
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown capture kind: {value}")

    @property
    def label(self) -> str:
        """Return a short human label."""
        return {
            CaptureKind.URL: "URL",
            CaptureKind.FLAG: "Flag",
            CaptureKind.HASH: "Hash",
            CaptureKind.IP: "IP address",
            CaptureKind.CODE: "Code",
            CaptureKind.CREDENTIAL: "Credential",
            CaptureKind.NOTE: "Note",
        }[self]

    @property
    def priority(self) -> int:
        """Return the tie-break rank; lower wins when scores are equal."""
        return {
            CaptureKind.FLAG: 10,
            CaptureKind.URL: 20,
            CaptureKind.HASH: 30,
            CaptureKind.IP: 40,
            CaptureKind.CODE: 50,
            CaptureKind.CREDENTIAL: 60,
            CaptureKind.NOTE: 90,
        }[self]

    @property
    def structured(self) -> bool:
        """Return whether the kind carries machine-readable structure."""
        return self is not CaptureKind.NOTE

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class HashAlgorithm(str, Enum):
    """Hex digest algorithms recognised by the hash parser."""

    MD5 = "md5"
    SHA1 = "sha1"
    SHA256 = "sha256"

    @classmethod
    def parse(cls, value: HashAlgorithm | str) -> HashAlgorithm:
        """Parse an algorithm from text."""
        if isinstance(value, cls):
            return value
        if not isinstance(value, str):
            raise ValueError(f"Unknown hash algorithm: {value!r}")
        normalized = value.strip().casefold().replace("-", "")
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown hash algorithm: {value}")

    @classmethod
    def for_length(cls, length: int) -> HashAlgorithm | None:
        """Return the algorithm with a digest length, if any."""
        for member in cls:
            if member.length == length:
                return member
        return None

    @property
    def length(self) -> int:
        """Return the hex digest length."""
        return {HashAlgorithm.MD5: 32, HashAlgorithm.SHA1: 40, HashAlgorithm.SHA256: 64}[self]

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class IpScope(str, Enum):
    """Coarse scope classification for a parsed address."""

    LOOPBACK = "loopback"
    PRIVATE = "private"
    LINK_LOCAL = "link-local"
    MULTICAST = "multicast"
    RESERVED = "reserved"
    PUBLIC = "public"

    @classmethod
    def parse(cls, value: IpScope | str) -> IpScope:
        """Parse a scope from text."""
        if isinstance(value, cls):
            return value
        if not isinstance(value, str):
            raise ValueError(f"Unknown IP scope: {value!r}")
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown IP scope: {value}")

    @property
    def label(self) -> str:
        """Return a short human label."""
        return {
            IpScope.LOOPBACK: "Loopback",
            IpScope.PRIVATE: "Private",
            IpScope.LINK_LOCAL: "Link local",
            IpScope.MULTICAST: "Multicast",
            IpScope.RESERVED: "Reserved",
            IpScope.PUBLIC: "Public",
        }[self]

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class TriageState(str, Enum):
    """Lifecycle state of an inbox item."""

    NEW = "new"
    ACCEPTED = "accepted"
    CONVERTED = "converted"
    REJECTED = "rejected"
    SNOOZED = "snoozed"

    @classmethod
    def parse(cls, value: TriageState | str) -> TriageState:
        """Parse a state from text."""
        if isinstance(value, cls):
            return value
        if not isinstance(value, str):
            raise ValueError(f"Unknown triage state: {value!r}")
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown triage state: {value}")

    @property
    def label(self) -> str:
        """Return a short human label."""
        return {
            TriageState.NEW: "New",
            TriageState.ACCEPTED: "Accepted",
            TriageState.CONVERTED: "Converted",
            TriageState.REJECTED: "Rejected",
            TriageState.SNOOZED: "Snoozed",
        }[self]

    @property
    def terminal(self) -> bool:
        """Return whether no further triage is possible."""
        return self is TriageState.CONVERTED

    @property
    def open(self) -> bool:
        """Return whether the item still needs attention."""
        return self in {TriageState.NEW, TriageState.ACCEPTED, TriageState.SNOOZED}

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class TriageAction(str, Enum):
    """An operation applied to an inbox item's triage state."""

    ACCEPT = "accept"
    REJECT = "reject"
    SNOOZE = "snooze"
    WAKE = "wake"
    CONVERT = "convert"
    REOPEN = "reopen"

    @classmethod
    def parse(cls, value: TriageAction | str) -> TriageAction:
        """Parse an action from text."""
        if isinstance(value, cls):
            return value
        if not isinstance(value, str):
            raise ValueError(f"Unknown triage action: {value!r}")
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown triage action: {value}")

    @property
    def label(self) -> str:
        """Return a short human label."""
        return {
            TriageAction.ACCEPT: "Accept",
            TriageAction.REJECT: "Reject",
            TriageAction.SNOOZE: "Snooze",
            TriageAction.WAKE: "Wake",
            TriageAction.CONVERT: "Convert",
            TriageAction.REOPEN: "Reopen",
        }[self]

    @property
    def shortcut(self) -> str:
        """Return the single-key shortcut used by the inbox UI."""
        return {
            TriageAction.ACCEPT: "a",
            TriageAction.REJECT: "r",
            TriageAction.SNOOZE: "s",
            TriageAction.WAKE: "w",
            TriageAction.CONVERT: "c",
            TriageAction.REOPEN: "o",
        }[self]

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class AuditAction(str, Enum):
    """Classification of one audit-trail entry."""

    CAPTURED = "captured"
    DUPLICATE = "duplicate"
    TRIAGED = "triaged"
    CONVERTED = "converted"
    BATCH = "batch"
    TEMPLATE_REGISTERED = "template_registered"
    RESTORED = "restored"
    CLEARED = "cleared"

    @classmethod
    def parse(cls, value: AuditAction | str) -> AuditAction:
        """Parse an audit action from text."""
        if isinstance(value, cls):
            return value
        if not isinstance(value, str):
            raise ValueError(f"Unknown audit action: {value!r}")
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown audit action: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


def sha256_hex(text: str) -> str:
    """Return the lowercase SHA-256 hex digest of UTF-8 text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_json(value: object) -> str:
    """Serialize a value deterministically for checksums and fingerprints."""
    return json.dumps(
        render_value(value),
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def render_value(value: object) -> object:
    """Convert dataclasses, enums and mappings into JSON-native values."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): render_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        rendered = [render_value(item) for item in value]
        if isinstance(value, (set, frozenset)):
            rendered.sort(key=canonical_json)
        return rendered
    if hasattr(value, "as_dict"):
        return render_value(value.as_dict())
    return value


def checksum_value(value: object) -> str:
    """Return the canonical checksum of any supported value."""
    return sha256_hex(canonical_json(value))


def short_digest(digest: str, length: int = 12) -> str:
    """Return a shortened digest for display."""
    if length < 1:
        raise ValueError("Digest length must be positive")
    return digest[:length]


def mask_secret(secret: str) -> str:
    """Mask a secret while keeping a recognisable first and last character."""
    if not secret:
        return ""
    if len(secret) <= 4:
        return "*" * len(secret)
    keep = min(8, len(secret) - 2)
    return f"{secret[0]}{'*' * keep}{secret[-1]}"


def truncate_text(text: str, limit: int = 120, suffix: str = "...") -> str:
    """Truncate text to a maximum length, appending a suffix when cut."""
    if limit < 1:
        raise ValueError("Truncation limit must be positive")
    if len(text) <= limit:
        return text
    if limit <= len(suffix):
        return text[:limit]
    return text[: limit - len(suffix)] + suffix


def collapse_whitespace(text: str) -> str:
    """Collapse every whitespace run into a single space."""
    return " ".join(text.split())


def normalize_newlines(text: str) -> str:
    """Normalize CRLF and CR line endings to LF."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def count_by(values: Iterable[str]) -> dict[str, int]:
    """Count occurrences and return a key-sorted mapping."""
    counts: dict[str, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return {key: counts[key] for key in sorted(counts)}


def dedupe_preserving_order(values: Iterable[str]) -> tuple[str, ...]:
    """Remove duplicates while preserving first-seen order."""
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return tuple(result)


def normalize_tag(raw: str) -> str:
    """Normalize a tag to its canonical lowercase form."""
    tag = raw.strip().casefold()
    if not tag:
        raise ValueError("Tag cannot be blank")
    if len(tag) > MAX_TAG_LENGTH:
        raise ValueError(f"Tag exceeds {MAX_TAG_LENGTH} characters")
    if not _TAG_PATTERN.match(tag):
        raise ValueError(f"Invalid tag: {raw}")
    return tag


def normalize_tags(values: Iterable[str]) -> tuple[str, ...]:
    """Normalize and de-duplicate tags, preserving order."""
    tags = dedupe_preserving_order(normalize_tag(value) for value in values)
    if len(tags) > MAX_TAGS:
        raise ValueError(f"At most {MAX_TAGS} tags are supported")
    return tags


@dataclass(frozen=True, slots=True)
class Span:
    """A half-open character range inside captured text."""

    start: int
    end: int

    def __post_init__(self) -> None:
        for name, value in (("start", self.start), ("end", self.end)):
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"Span {name} must be a non-negative integer")
        if self.end < self.start:
            raise ValueError("Span end cannot precede start")

    @property
    def length(self) -> int:
        """Return the number of characters covered."""
        return self.end - self.start

    def contains(self, other: Span) -> bool:
        """Return whether another span lies fully inside this one."""
        return self.start <= other.start and other.end <= self.end

    def overlaps(self, other: Span) -> bool:
        """Return whether two non-empty spans intersect."""
        return self.start < other.end and other.start < self.end

    def slice(self, text: str) -> str:
        """Return the covered slice of text."""
        return text[self.start : self.end]

    def shift(self, delta: int) -> Span:
        """Return the span moved by a delta."""
        return Span(start=self.start + delta, end=self.end + delta)

    def as_dict(self) -> dict[str, int]:
        """Return a JSON-safe representation."""
        return {"start": self.start, "end": self.end}


@dataclass(frozen=True, slots=True)
class UrlParts:
    """The decomposed parts of one captured URL."""

    raw: str
    scheme: str
    host: str
    port: int | None = None
    path: str = ""
    query: str = ""
    fragment: str = ""

    def __post_init__(self) -> None:
        if not self.raw.strip():
            raise ValueError("URL cannot be blank")
        if len(self.raw) > MAX_URL_LENGTH:
            raise ValueError(f"URL exceeds {MAX_URL_LENGTH} characters")
        object.__setattr__(self, "scheme", self.scheme.strip().casefold())
        object.__setattr__(self, "host", self.host.strip().casefold())
        if not self.scheme or not self.host:
            raise ValueError("URL requires a scheme and host")
        if self.port is not None and not 0 < self.port < 65536:
            raise ValueError("URL port must be between 1 and 65535")

    @property
    def authority(self) -> str:
        """Return the host with an optional port."""
        return self.host if self.port is None else f"{self.host}:{self.port}"

    @property
    def is_secure(self) -> bool:
        """Return whether the URL uses a secure scheme."""
        return self.scheme in {"https", "ftps", "sftp"}

    @property
    def has_query(self) -> bool:
        """Return whether the URL carries a query string."""
        return bool(self.query)

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {
            "raw": self.raw,
            "url": self.raw,
            "scheme": self.scheme,
            "host": self.host,
            "port": "" if self.port is None else str(self.port),
            "path": self.path,
            "query": self.query,
            "fragment": self.fragment,
        }


@dataclass(frozen=True, slots=True)
class FlagToken:
    """A CTF-style ``prefix{body}`` flag token with validation outcome."""

    raw: str
    prefix: str
    body: str
    valid: bool = True
    issue: str = ""

    def __post_init__(self) -> None:
        if not self.raw.strip():
            raise ValueError("Flag token cannot be blank")
        if not re.match(r"^[A-Za-z][A-Za-z0-9_]*$", self.prefix):
            raise ValueError(f"Invalid flag prefix: {self.prefix}")
        if len(self.body) > MAX_FLAG_LENGTH:
            raise ValueError(f"Flag body exceeds {MAX_FLAG_LENGTH} characters")
        if not self.valid and not self.issue:
            raise ValueError("Invalid flag tokens must carry an issue")

    @property
    def canonical(self) -> str:
        """Return the case-insensitive-prefix canonical form."""
        return f"{self.prefix.casefold()}{{{self.body}}}"

    @property
    def known_prefix(self) -> bool:
        """Return whether the prefix looks like a CTF platform name."""
        lowered = self.prefix.casefold()
        return lowered == "flag" or lowered.endswith("ctf")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "raw": self.raw,
            "flag": self.raw,
            "prefix": self.prefix,
            "body": self.body,
            "valid": self.valid,
            "issue": self.issue,
        }


@dataclass(frozen=True, slots=True)
class HashToken:
    """A hex digest with its inferred algorithm."""

    raw: str
    algorithm: HashAlgorithm
    value: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "algorithm", HashAlgorithm.parse(self.algorithm))
        normalized = self.value.strip().casefold()
        if len(normalized) != self.algorithm.length:
            raise ValueError(
                f"{self.algorithm.value} digests are {self.algorithm.length} characters"
            )
        if not re.match(r"^[0-9a-f]+$", normalized):
            raise ValueError("Hash value must be hexadecimal")
        object.__setattr__(self, "value", normalized)

    @property
    def short(self) -> str:
        """Return the first twelve hex characters."""
        return self.value[:12]

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {
            "raw": self.raw,
            "algorithm": self.algorithm.value,
            "value": self.value,
            "short": self.short,
        }


@dataclass(frozen=True, slots=True)
class IpToken:
    """A validated IPv4 or IPv6 address with a scope classification."""

    raw: str
    address: str
    version: int
    scope: IpScope

    def __post_init__(self) -> None:
        try:
            parsed = ipaddress.ip_address(self.address)
        except ValueError as error:
            raise ValueError(f"Invalid IP address: {self.address}") from error
        if parsed.version != self.version:
            raise ValueError("IP version does not match the address")
        object.__setattr__(self, "address", str(parsed))
        object.__setattr__(self, "scope", IpScope.parse(self.scope))

    @property
    def is_private(self) -> bool:
        """Return whether the address is not globally routable."""
        return self.scope not in {IpScope.PUBLIC}

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "raw": self.raw,
            "address": self.address,
            "version": self.version,
            "scope": self.scope.value,
        }


@dataclass(frozen=True, slots=True)
class CodeSnippet:
    """A captured fenced or indented code block."""

    raw: str
    language: str = "text"
    fenced: bool = True
    closed: bool = True
    line_count: int = 0

    def __post_init__(self) -> None:
        language = self.language.strip().casefold() or "text"
        if not re.match(r"^[a-z0-9_+.-]*$", language):
            raise ValueError(f"Invalid code language: {self.language}")
        object.__setattr__(self, "language", language)
        if self.line_count < 0:
            raise ValueError("Line count cannot be negative")

    @property
    def first_line(self) -> str:
        """Return the first non-blank line."""
        for line in self.raw.splitlines():
            if line.strip():
                return line
        return ""

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "language": self.language,
            "fenced": self.fenced,
            "closed": self.closed,
            "lines": self.line_count,
        }


@dataclass(frozen=True, slots=True)
class CredentialPair:
    """A username/secret pair recovered from one line of text."""

    raw: str
    identity: str
    secret: str
    source: str = "pair"

    def __post_init__(self) -> None:
        if not self.raw.strip():
            raise ValueError("Credential text cannot be blank")
        if not self.secret:
            raise ValueError("Credential secret cannot be empty")
        if self.source not in {"pair", "key-value"}:
            raise ValueError(f"Unknown credential source: {self.source}")

    @property
    def masked(self) -> str:
        """Return the secret with most characters masked."""
        return mask_secret(self.secret)

    def reveal(self) -> str:
        """Return the raw secret for explicit, deliberate use."""
        return self.secret

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation that never contains the secret."""
        return {
            "identity": self.identity,
            "masked": self.masked,
            "source": self.source,
            "secret_length": str(len(self.secret)),
        }


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    """One deterministic validation finding with a stable code and path."""

    code: str
    message: str
    path: str = ""

    def __post_init__(self) -> None:
        if not self.code or not self.message:
            raise ValueError("Validation issue code and message cannot be blank")

    def at(self, path: str) -> ValidationIssue:
        """Return a copy anchored at another path."""
        return ValidationIssue(code=self.code, message=self.message, path=path)

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {"code": self.code, "message": self.message, "path": self.path}


@dataclass(frozen=True, slots=True)
class ShapeScore:
    """How strongly one text shape matched, with supporting evidence."""

    kind: CaptureKind
    score: int
    evidence: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", CaptureKind.parse(self.kind))
        if not 0 <= self.score <= 100:
            raise ValueError("Shape score must be between 0 and 100")
        object.__setattr__(self, "evidence", tuple(str(entry) for entry in self.evidence))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind.value,
            "score": self.score,
            "confidence": self.confidence,
            "evidence": list(self.evidence),
        }

    @property
    def confidence(self) -> float:
        """Return the score as a 0-1 confidence rounded to two decimals."""
        return round(self.score / 100, 2)


@dataclass(frozen=True, slots=True)
class Classification:
    """The winning shape for a piece of text plus ranked alternatives."""

    kind: CaptureKind
    score: int
    evidence: tuple[str, ...] = ()
    alternatives: tuple[ShapeScore, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", CaptureKind.parse(self.kind))
        if not 0 <= self.score <= 100:
            raise ValueError("Classification score must be between 0 and 100")
        object.__setattr__(self, "evidence", tuple(str(entry) for entry in self.evidence))
        object.__setattr__(self, "alternatives", tuple(self.alternatives))

    @property
    def confidence(self) -> float:
        """Return the score as a 0-1 confidence rounded to two decimals."""
        return round(self.score / 100, 2)

    @property
    def ambiguous(self) -> bool:
        """Return whether an alternative scored as high as the winner."""
        return any(entry.score >= self.score for entry in self.alternatives)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind.value,
            "score": self.score,
            "confidence": self.confidence,
            "evidence": list(self.evidence),
            "alternatives": [entry.as_dict() for entry in self.alternatives],
            "ambiguous": self.ambiguous,
        }


@dataclass(frozen=True, slots=True)
class Candidate:
    """One classified span extracted from captured text."""

    span: Span
    text: str
    classification: Classification
    metadata: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.span, Span):
            raise ValueError("Candidate span must be a Span")
        if not self.text.strip():
            raise ValueError("Candidate text cannot be blank")
        if len(self.text) > MAX_ITEM_TEXT:
            raise ValueError(f"Candidate text exceeds {MAX_ITEM_TEXT} characters")
        if not isinstance(self.classification, Classification):
            raise ValueError("Candidate classification must be a Classification")
        if len(self.metadata) > MAX_METADATA_KEYS:
            raise ValueError(f"Candidate supports at most {MAX_METADATA_KEYS} metadata keys")
        rendered: dict[str, str] = {}
        for key, value in self.metadata.items():
            if not isinstance(key, str) or not key:
                raise ValueError("Metadata keys must be non-empty strings")
            text = str(value)
            if len(text) > MAX_METADATA_VALUE:
                text = text[:MAX_METADATA_VALUE]
            rendered[key] = text
        object.__setattr__(self, "metadata", rendered)

    @property
    def kind(self) -> CaptureKind:
        """Return the winning capture kind."""
        return self.classification.kind

    @property
    def score(self) -> int:
        """Return the winning score."""
        return self.classification.score

    @property
    def evidence(self) -> tuple[str, ...]:
        """Return the winning evidence strings."""
        return self.classification.evidence

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "span": self.span.as_dict(),
            "text": self.text,
            "kind": self.kind.value,
            "score": self.score,
            "classification": self.classification.as_dict(),
            "metadata": dict(self.metadata),
        }


@dataclass(frozen=True, slots=True)
class Fingerprint:
    """A canonical identity for one item, used for inbox de-duplication."""

    kind: CaptureKind
    normalized: str
    digest: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", CaptureKind.parse(self.kind))
        if not self.normalized:
            raise ValueError("Fingerprint normalized text cannot be blank")
        if len(self.digest) != FINGERPRINT_LENGTH or not _FINGERPRINT_PATTERN.match(self.digest):
            raise ValueError("Fingerprint digest must be 64 lowercase hex characters")

    @property
    def short(self) -> str:
        """Return the first twelve digest characters."""
        return self.digest[:12]

    def matches(self, other: Fingerprint) -> bool:
        """Return whether two fingerprints identify the same content."""
        return self.kind is other.kind and self.digest == other.digest

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind.value,
            "normalized": self.normalized,
            "digest": self.digest,
            "short": self.short,
        }


@dataclass(frozen=True, slots=True)
class CaptureItem:
    """A stored inbox item with its triage state and provenance."""

    id: str
    kind: CaptureKind
    text: str
    sequence: int
    score: int = 0
    fingerprint: str = ""
    state: TriageState = TriageState.NEW
    source: str = ""
    tags: tuple[str, ...] = ()
    evidence: tuple[str, ...] = ()
    metadata: Mapping[str, str] = field(default_factory=dict)
    revision: int = 1
    snooze_count: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not _ITEM_ID_PATTERN.match(self.id):
            raise ValueError(f"Invalid item id: {self.id}")
        object.__setattr__(self, "kind", CaptureKind.parse(self.kind))
        object.__setattr__(self, "state", TriageState.parse(self.state))
        if not isinstance(self.text, str) or not self.text.strip():
            raise ValueError("Item text cannot be blank")
        if len(self.text) > MAX_ITEM_TEXT:
            raise ValueError(f"Item text exceeds {MAX_ITEM_TEXT} characters")
        if (
            not isinstance(self.sequence, int)
            or isinstance(self.sequence, bool)
            or self.sequence < 1
        ):
            raise ValueError("Item sequence must be a positive integer")
        if (
            not isinstance(self.score, int)
            or isinstance(self.score, bool)
            or not 0 <= self.score <= 100
        ):
            raise ValueError("Item score must be an integer between 0 and 100")
        if self.fingerprint and (
            len(self.fingerprint) != FINGERPRINT_LENGTH
            or not _FINGERPRINT_PATTERN.match(self.fingerprint)
        ):
            raise ValueError("Item fingerprint must be 64 lowercase hex characters")
        if len(self.source) > MAX_TITLE_LENGTH:
            raise ValueError("Item source is too long")
        object.__setattr__(self, "tags", normalize_tags(self.tags))
        object.__setattr__(self, "evidence", tuple(str(entry) for entry in self.evidence))
        if len(self.metadata) > MAX_METADATA_KEYS:
            raise ValueError(f"Item supports at most {MAX_METADATA_KEYS} metadata keys")
        object.__setattr__(
            self,
            "metadata",
            {str(key): str(value)[:MAX_METADATA_VALUE] for key, value in self.metadata.items()},
        )
        if (
            not isinstance(self.revision, int)
            or isinstance(self.revision, bool)
            or self.revision < 1
        ):
            raise ValueError("Item revision must be a positive integer")
        if (
            not isinstance(self.snooze_count, int)
            or isinstance(self.snooze_count, bool)
            or self.snooze_count < 0
        ):
            raise ValueError("Snooze count cannot be negative")

    @property
    def confidence(self) -> float:
        """Return the classifier confidence rounded to two decimals."""
        return round(self.score / 100, 2)

    @property
    def terminal(self) -> bool:
        """Return whether the item reached a terminal state."""
        return self.state.terminal

    @property
    def open(self) -> bool:
        """Return whether the item still needs attention."""
        return self.state.open

    def preview(self, limit: int = 120) -> str:
        """Return a single-line preview of the item text."""
        return truncate_text(collapse_whitespace(self.text), limit)

    def display_text(self) -> str:
        """Return text safe for display, masking credential secrets."""
        if self.kind is not CaptureKind.CREDENTIAL:
            return self.text
        identity = self.metadata.get("identity", "")
        masked = self.metadata.get("masked", "***")
        return f"{identity}:{masked}" if identity else masked

    def with_state(self, state: TriageState | str, *, snooze: bool = False) -> CaptureItem:
        """Return a copy in a new state with a bumped revision."""
        return CaptureItem(
            id=self.id,
            kind=self.kind,
            text=self.text,
            sequence=self.sequence,
            score=self.score,
            fingerprint=self.fingerprint,
            state=TriageState.parse(state),
            source=self.source,
            tags=self.tags,
            evidence=self.evidence,
            metadata=dict(self.metadata),
            revision=self.revision + 1,
            snooze_count=self.snooze_count + (1 if snooze else 0),
        )

    def with_tags(self, tags: Iterable[str]) -> CaptureItem:
        """Return a copy with replacement tags."""
        return CaptureItem(
            id=self.id,
            kind=self.kind,
            text=self.text,
            sequence=self.sequence,
            score=self.score,
            fingerprint=self.fingerprint,
            state=self.state,
            source=self.source,
            tags=tuple(tags),
            evidence=self.evidence,
            metadata=dict(self.metadata),
            revision=self.revision + 1,
            snooze_count=self.snooze_count,
        )

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> CaptureItem:
        """Build an item from a decoded snapshot entry."""
        if not isinstance(raw, Mapping):
            raise ValueError("Item payload must be a mapping")
        metadata = raw.get("metadata", {})
        if not isinstance(metadata, Mapping):
            raise ValueError("Item metadata must be a mapping")
        return cls(
            id=str(raw["id"]),
            kind=CaptureKind.parse(str(raw["kind"])),
            text=str(raw["text"]),
            sequence=int(raw["sequence"]),
            score=int(raw.get("score", 0)),
            fingerprint=str(raw.get("fingerprint", "")),
            state=TriageState.parse(str(raw.get("state", TriageState.NEW.value))),
            source=str(raw.get("source", "")),
            tags=tuple(str(entry) for entry in raw.get("tags", ())),
            evidence=tuple(str(entry) for entry in raw.get("evidence", ())),
            metadata={str(key): str(value) for key, value in metadata.items()},
            revision=int(raw.get("revision", 1)),
            snooze_count=int(raw.get("snooze_count", 0)),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "kind": self.kind.value,
            "text": self.text,
            "sequence": self.sequence,
            "score": self.score,
            "confidence": self.confidence,
            "fingerprint": self.fingerprint,
            "state": self.state.value,
            "source": self.source,
            "tags": list(self.tags),
            "evidence": list(self.evidence),
            "metadata": dict(self.metadata),
            "revision": self.revision,
            "snooze_count": self.snooze_count,
        }


@dataclass(frozen=True, slots=True)
class DuplicateRecord:
    """A capture that was skipped because its fingerprint was already known."""

    sequence: int
    fingerprint: str
    kind: CaptureKind
    text: str
    original_id: str
    source: str = ""

    def __post_init__(self) -> None:
        if (
            not isinstance(self.sequence, int)
            or isinstance(self.sequence, bool)
            or self.sequence < 1
        ):
            raise ValueError("Duplicate sequence must be a positive integer")
        if len(self.fingerprint) != FINGERPRINT_LENGTH or not _FINGERPRINT_PATTERN.match(
            self.fingerprint
        ):
            raise ValueError("Duplicate fingerprint must be 64 lowercase hex characters")
        object.__setattr__(self, "kind", CaptureKind.parse(self.kind))
        if not self.text.strip():
            raise ValueError("Duplicate text cannot be blank")
        if not _ITEM_ID_PATTERN.match(self.original_id):
            raise ValueError(f"Invalid original item id: {self.original_id}")

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> DuplicateRecord:
        """Build a duplicate record from a decoded snapshot entry."""
        return cls(
            sequence=int(raw["sequence"]),
            fingerprint=str(raw["fingerprint"]),
            kind=CaptureKind.parse(str(raw["kind"])),
            text=str(raw["text"]),
            original_id=str(raw["original_id"]),
            source=str(raw.get("source", "")),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "fingerprint": self.fingerprint,
            "kind": self.kind.value,
            "text": self.text,
            "original_id": self.original_id,
            "source": self.source,
        }


@dataclass(frozen=True, slots=True)
class IngestEntry:
    """The outcome of ingesting one classified candidate."""

    kind: CaptureKind
    text: str
    fingerprint: str
    score: int = 0
    item_id: str = ""
    duplicate_of: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", CaptureKind.parse(self.kind))
        if not self.text.strip():
            raise ValueError("Ingest text cannot be blank")
        if len(self.fingerprint) != FINGERPRINT_LENGTH or not _FINGERPRINT_PATTERN.match(
            self.fingerprint
        ):
            raise ValueError("Ingest fingerprint must be 64 lowercase hex characters")
        if not 0 <= self.score <= 100:
            raise ValueError("Ingest score must be between 0 and 100")
        if bool(self.item_id) == bool(self.duplicate_of):
            raise ValueError("Ingest entries carry exactly one of item_id or duplicate_of")
        for name, value in (("item_id", self.item_id), ("duplicate_of", self.duplicate_of)):
            if value and not _ITEM_ID_PATTERN.match(value):
                raise ValueError(f"Invalid ingest {name}: {value}")

    @property
    def stored(self) -> bool:
        """Return whether a new item was stored."""
        return bool(self.item_id) and not self.duplicate_of

    @property
    def duplicate(self) -> bool:
        """Return whether the entry was skipped as a duplicate."""
        return bool(self.duplicate_of)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind.value,
            "text": self.text,
            "fingerprint": self.fingerprint,
            "score": self.score,
            "item_id": self.item_id,
            "duplicate_of": self.duplicate_of,
            "stored": self.stored,
        }


@dataclass(frozen=True, slots=True)
class CaptureResult:
    """The outcome of one capture request."""

    entries: tuple[IngestEntry, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "entries", tuple(self.entries))

    @property
    def stored(self) -> tuple[IngestEntry, ...]:
        """Return entries that created items."""
        return tuple(entry for entry in self.entries if entry.stored)

    @property
    def duplicates(self) -> tuple[IngestEntry, ...]:
        """Return entries skipped as duplicates."""
        return tuple(entry for entry in self.entries if entry.duplicate)

    @property
    def duplicate_count(self) -> int:
        """Return how many entries were duplicates."""
        return len(self.duplicates)

    @property
    def kind_counts(self) -> dict[str, int]:
        """Count stored entries per kind."""
        return count_by(entry.kind.value for entry in self.stored)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "entries": [entry.as_dict() for entry in self.entries],
            "stored": len(self.stored),
            "duplicates": self.duplicate_count,
            "kind_counts": self.kind_counts,
        }


@dataclass(frozen=True, slots=True)
class TransitionRule:
    """One allowed edge in the triage state machine."""

    state: TriageState
    action: TriageAction
    target: TriageState
    reason_required: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "state", TriageState.parse(self.state))
        object.__setattr__(self, "action", TriageAction.parse(self.action))
        object.__setattr__(self, "target", TriageState.parse(self.target))

    @property
    def key(self) -> tuple[TriageState, TriageAction]:
        """Return the (state, action) lookup key."""
        return (self.state, self.action)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "state": self.state.value,
            "action": self.action.value,
            "target": self.target.value,
            "reason_required": self.reason_required,
        }


@dataclass(frozen=True, slots=True)
class AuditEntry:
    """One immutable entry of the inbox audit trail."""

    sequence: int
    action: AuditAction
    item_id: str = ""
    from_state: TriageState | None = None
    to_state: TriageState | None = None
    reason: str = ""
    detail: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if (
            not isinstance(self.sequence, int)
            or isinstance(self.sequence, bool)
            or self.sequence < 1
        ):
            raise ValueError("Audit sequence must be a positive integer")
        object.__setattr__(self, "action", AuditAction.parse(self.action))
        if self.from_state is not None:
            object.__setattr__(self, "from_state", TriageState.parse(self.from_state))
        if self.to_state is not None:
            object.__setattr__(self, "to_state", TriageState.parse(self.to_state))
        if len(self.reason) > MAX_REASON_LENGTH:
            raise ValueError(f"Audit reason exceeds {MAX_REASON_LENGTH} characters")
        object.__setattr__(
            self, "detail", {str(key): str(value) for key, value in self.detail.items()}
        )

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> AuditEntry:
        """Build an audit entry from a decoded snapshot entry."""
        detail = raw.get("detail", {})
        if not isinstance(detail, Mapping):
            raise ValueError("Audit detail must be a mapping")
        from_state = raw.get("from_state")
        to_state = raw.get("to_state")
        return cls(
            sequence=int(raw["sequence"]),
            action=AuditAction.parse(str(raw["action"])),
            item_id=str(raw.get("item_id", "")),
            from_state=None if from_state is None else TriageState.parse(str(from_state)),
            to_state=None if to_state is None else TriageState.parse(str(to_state)),
            reason=str(raw.get("reason", "")),
            detail={str(key): str(value) for key, value in detail.items()},
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "action": self.action.value,
            "item_id": self.item_id,
            "from_state": None if self.from_state is None else self.from_state.value,
            "to_state": None if self.to_state is None else self.to_state.value,
            "reason": self.reason,
            "detail": dict(self.detail),
        }


@dataclass(frozen=True, slots=True)
class NoteTemplate:
    """A declarative rule for expanding an item into a note draft."""

    id: str
    name: str
    kind: CaptureKind | None
    title: str
    tags: tuple[str, ...] = ()
    sections: tuple[TemplateSection, ...] = ()
    description: str = ""

    def __post_init__(self) -> None:
        if not _TEMPLATE_ID_PATTERN.match(self.id):
            raise ValueError(f"Invalid template id: {self.id}")
        if not self.name.strip():
            raise ValueError("Template name cannot be blank")
        if self.kind is not None:
            object.__setattr__(self, "kind", CaptureKind.parse(self.kind))
        if not self.title.strip():
            raise ValueError("Template title cannot be blank")
        if len(self.title) > MAX_TITLE_LENGTH + 64:
            raise ValueError("Template title pattern is too long")
        object.__setattr__(self, "tags", tuple(str(tag) for tag in self.tags))
        object.__setattr__(self, "sections", tuple(self.sections))
        if not self.sections:
            raise ValueError("Template requires at least one section")
        labels = [section.label for section in self.sections]
        if len(set(labels)) != len(labels):
            raise ValueError("Template section labels must be unique")

    def applies_to(self, kind: CaptureKind | str) -> bool:
        """Return whether the template can expand an item kind."""
        return self.kind is None or self.kind is CaptureKind.parse(kind)

    def placeholders(self) -> frozenset[str]:
        """Return every placeholder referenced by the title and tags."""
        pattern = re.compile(r"\{([a-z0-9_.]+)\}")
        found: set[str] = set()
        for text in (self.title, *self.tags):
            found.update(pattern.findall(text))
        return frozenset(found)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "name": self.name,
            "kind": None if self.kind is None else self.kind.value,
            "title": self.title,
            "tags": list(self.tags),
            "sections": [section.as_dict() for section in self.sections],
            "description": self.description,
            "placeholders": sorted(self.placeholders()),
        }


@dataclass(frozen=True, slots=True)
class TemplateSection:
    """One labelled value block rendered into a note body."""

    label: str
    field: str
    required: bool = False

    def __post_init__(self) -> None:
        if not self.label.strip():
            raise ValueError("Template section label cannot be blank")
        if not self.field.strip():
            raise ValueError("Template section field cannot be blank")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"label": self.label, "field": self.field, "required": self.required}


@dataclass(frozen=True, slots=True)
class NoteDraft:
    """A structured note produced by expanding a template."""

    title: str
    body: str
    tags: tuple[str, ...]
    kind: CaptureKind
    template_id: str
    checksum: str = ""

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise ValueError("Draft title cannot be blank")
        if len(self.title) > MAX_TITLE_LENGTH:
            raise ValueError(f"Draft title exceeds {MAX_TITLE_LENGTH} characters")
        if not self.body.strip():
            raise ValueError("Draft body cannot be blank")
        if len(self.body) > MAX_TEXT_LENGTH:
            raise ValueError(f"Draft body exceeds {MAX_TEXT_LENGTH} characters")
        object.__setattr__(self, "kind", CaptureKind.parse(self.kind))
        object.__setattr__(self, "tags", normalize_tags(self.tags))
        if not _TEMPLATE_ID_PATTERN.match(self.template_id):
            raise ValueError(f"Invalid draft template id: {self.template_id}")
        expected = checksum_value(self.payload())
        if self.checksum and self.checksum != expected:
            raise ValueError("Draft checksum does not match its content")
        object.__setattr__(self, "checksum", self.checksum or expected)

    def payload(self) -> dict[str, object]:
        """Return the checksummed content without the checksum itself."""
        return {
            "title": self.title,
            "body": self.body,
            "tags": list(self.tags),
            "kind": self.kind.value,
            "template_id": self.template_id,
        }

    def as_document(self) -> dict[str, object]:
        """Return a vault-ready document body."""
        return {
            **self.payload(),
            "source": "capture-inbox",
            "checksum": self.checksum,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> NoteDraft:
        """Build a draft from a decoded payload."""
        return cls(
            title=str(raw["title"]),
            body=str(raw["body"]),
            tags=tuple(str(entry) for entry in raw.get("tags", ())),
            kind=CaptureKind.parse(str(raw["kind"])),
            template_id=str(raw["template_id"]),
            checksum=str(raw.get("checksum", "")),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {**self.payload(), "checksum": self.checksum}


@dataclass(frozen=True, slots=True)
class ExpansionResult:
    """The outcome of expanding a template over an item."""

    draft: NoteDraft | None = None
    issues: tuple[ValidationIssue, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "issues", tuple(self.issues))

    @property
    def ok(self) -> bool:
        """Return whether expansion produced a draft."""
        return self.draft is not None and not self.issues

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "ok": self.ok,
            "draft": None if self.draft is None else self.draft.as_dict(),
            "issues": [issue.as_dict() for issue in self.issues],
        }


@dataclass(frozen=True, slots=True)
class TriageOutcome:
    """The result of applying one triage action to one item."""

    item_id: str
    action: TriageAction
    from_state: TriageState
    to_state: TriageState
    ok: bool = True
    code: str = "applied"
    message: str = ""
    reason: str = ""
    draft: NoteDraft | None = None
    audit: AuditEntry | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "action", TriageAction.parse(self.action))
        object.__setattr__(self, "from_state", TriageState.parse(self.from_state))
        object.__setattr__(self, "to_state", TriageState.parse(self.to_state))
        if not self.code:
            raise ValueError("Triage outcome requires a code")
        if len(self.reason) > MAX_REASON_LENGTH:
            raise ValueError(f"Triage reason exceeds {MAX_REASON_LENGTH} characters")

    def with_code(self, code: str, message: str = "", *, ok: bool = False) -> TriageOutcome:
        """Return a copy carrying a different outcome code."""
        return TriageOutcome(
            item_id=self.item_id,
            action=self.action,
            from_state=self.from_state,
            to_state=self.to_state,
            ok=ok,
            code=code,
            message=message,
            reason=self.reason,
            draft=self.draft,
            audit=self.audit,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "item_id": self.item_id,
            "action": self.action.value,
            "from_state": self.from_state.value,
            "to_state": self.to_state.value,
            "ok": self.ok,
            "code": self.code,
            "message": self.message,
            "reason": self.reason,
            "draft": None if self.draft is None else self.draft.as_dict(),
            "audit": None if self.audit is None else self.audit.as_dict(),
        }


@dataclass(frozen=True, slots=True)
class BatchTriageResult:
    """The aggregate outcome of triaging several items at once."""

    action: TriageAction
    outcomes: tuple[TriageOutcome, ...] = ()
    issues: tuple[ValidationIssue, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "action", TriageAction.parse(self.action))
        object.__setattr__(self, "outcomes", tuple(self.outcomes))
        object.__setattr__(self, "issues", tuple(self.issues))

    @property
    def applied(self) -> tuple[TriageOutcome, ...]:
        """Return the outcomes that changed state."""
        return tuple(outcome for outcome in self.outcomes if outcome.ok)

    @property
    def skipped(self) -> tuple[TriageOutcome, ...]:
        """Return the outcomes that were refused."""
        return tuple(outcome for outcome in self.outcomes if not outcome.ok)

    @property
    def ok(self) -> bool:
        """Return whether the batch had no issues and applied every outcome."""
        return not self.issues and all(outcome.ok for outcome in self.outcomes)

    @property
    def counts(self) -> dict[str, int]:
        """Count outcomes by their code."""
        return count_by(outcome.code for outcome in self.outcomes)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "action": self.action.value,
            "ok": self.ok,
            "requested": len(self.outcomes),
            "applied": len(self.applied),
            "skipped": len(self.skipped),
            "counts": self.counts,
            "outcomes": [outcome.as_dict() for outcome in self.outcomes],
            "issues": [issue.as_dict() for issue in self.issues],
        }


@dataclass(frozen=True, slots=True)
class ConversionResult:
    """A converted item paired with its draft and audit entry."""

    item: CaptureItem
    draft: NoteDraft
    audit: AuditEntry

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "item": self.item.as_dict(),
            "draft": self.draft.as_dict(),
            "audit": self.audit.as_dict(),
        }


@dataclass(frozen=True, slots=True)
class ItemPage:
    """A page of inbox items with pagination metadata."""

    items: tuple[CaptureItem, ...]
    page: int = 1
    per_page: int = DEFAULT_PAGE_SIZE
    total: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "items", tuple(self.items))
        if self.page < 1 or self.per_page < 1:
            raise ValueError("Page and per_page must be positive")
        if self.total < 0:
            raise ValueError("Total cannot be negative")

    @property
    def pages(self) -> int:
        """Return the total number of pages."""
        if self.total == 0:
            return 0
        return (self.total + self.per_page - 1) // self.per_page

    @property
    def has_next(self) -> bool:
        """Return whether another page exists."""
        return self.page < self.pages

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "items": [item.as_dict() for item in self.items],
            "page": self.page,
            "per_page": self.per_page,
            "total": self.total,
            "pages": self.pages,
        }


@dataclass(frozen=True, slots=True)
class InboxStats:
    """Deterministic counters describing the inbox."""

    total: int = 0
    by_state: Mapping[str, int] = field(default_factory=dict)
    by_kind: Mapping[str, int] = field(default_factory=dict)
    duplicates: int = 0
    audit_head: int = 0
    fingerprints: int = 0
    pending: int = 0
    converted: int = 0

    def __post_init__(self) -> None:
        for name in ("total", "duplicates", "audit_head", "fingerprints", "pending", "converted"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"Stat {name} must be a non-negative integer")
        object.__setattr__(self, "by_state", {str(k): int(v) for k, v in self.by_state.items()})
        object.__setattr__(self, "by_kind", {str(k): int(v) for k, v in self.by_kind.items()})

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "total": self.total,
            "by_state": {key: self.by_state[key] for key in sorted(self.by_state)},
            "by_kind": {key: self.by_kind[key] for key in sorted(self.by_kind)},
            "duplicates": self.duplicates,
            "audit_head": self.audit_head,
            "fingerprints": self.fingerprints,
            "pending": self.pending,
            "converted": self.converted,
        }


@dataclass(frozen=True, slots=True)
class ApiMeta:
    """Metadata attached to every inbox API envelope."""

    request_id: str = ""
    page: int = 1
    per_page: int = DEFAULT_PAGE_SIZE
    total: int = 0
    etag: str = ""
    version: str = API_VERSION

    def __post_init__(self) -> None:
        if self.page < 1 or self.per_page < 1:
            raise ValueError("Page and per_page must be positive")
        if self.total < 0:
            raise ValueError("Total cannot be negative")

    @classmethod
    def for_page(cls, request_id: str, page: int, per_page: int, total: int) -> ApiMeta:
        """Build metadata for a paginated response."""
        return cls(request_id=request_id, page=page, per_page=per_page, total=total)

    def with_etag(self, etag: str) -> ApiMeta:
        """Return a copy carrying an entity tag."""
        return ApiMeta(
            request_id=self.request_id,
            page=self.page,
            per_page=self.per_page,
            total=self.total,
            etag=etag,
            version=self.version,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "request_id": self.request_id,
            "page": self.page,
            "per_page": self.per_page,
            "total": self.total,
            "etag": self.etag,
            "version": self.version,
        }


@dataclass(frozen=True, slots=True)
class ApiEnvelope(Generic[T]):
    """A single success envelope used by every inbox route."""

    data: T
    meta: ApiMeta = field(default_factory=ApiMeta)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"data": render_value(self.data), "meta": self.meta.as_dict()}


@dataclass(frozen=True, slots=True)
class ApiError:
    """A structured error body returned by failed routes."""

    code: str
    message: str
    details: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.code or not self.message:
            raise ValueError("Error code and message cannot be blank")
        object.__setattr__(self, "details", dict(self.details))

    def with_detail(self, key: str, value: Any) -> ApiError:
        """Return a copy with one extra detail."""
        merged = dict(self.details)
        merged[key] = value
        return ApiError(code=self.code, message=self.message, details=merged)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"code": self.code, "message": self.message, "details": dict(self.details)}
