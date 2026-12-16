"""Core typed models for the v6 evidence lab.

The evidence lab treats binary material as an immutable value: every model is a
frozen slotted dataclass, every derived field is computed deterministically and
every serialized form is canonical JSON. Raw bytes are never stored inside the
custody or bundle models -- only their SHA-256 digests -- so a manifest can be
shared without leaking the evidence itself.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, cast

API_VERSION = "v6"
SCHEMA_VERSION = 1

DEFAULT_ROW_WIDTH = 16
MIN_ROW_WIDTH = 1
MAX_ROW_WIDTH = 64
MAX_HEX_BYTES = 65_536

DEFAULT_STRING_MIN = 4
MIN_STRING_MIN = 2
MAX_STRING_MIN = 128
MAX_STRINGS = 4096

DEFAULT_ENTROPY_WINDOW = 256
MIN_ENTROPY_WINDOW = 16
MAX_ENTROPY_WINDOW = 65_536
MAX_ENTROPY_WINDOWS = 4096

DEFAULT_PREVIEW = 256
MAX_PREVIEW = 4096

MAX_ACTOR_LENGTH = 120
MAX_NOTE_LENGTH = 2000
MAX_BUNDLE_NAME = 120
MAX_BUNDLE_ITEMS = 1024
MAX_ITEM_NAME = 200

HEX_DIGEST_LENGTH = 64
GENESIS_CHAIN = "0" * HEX_DIGEST_LENGTH

_HEX_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_HEX40 = re.compile(r"^[0-9a-f]{40}$")
_HEX32 = re.compile(r"^[0-9a-f]{32}$")
_ITEM_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._/-]*$")


class EvidenceKind(str, Enum):
    """File-format families recognized by the signature table."""

    PNG = "png"
    JPEG = "jpeg"
    PDF = "pdf"
    ELF = "elf"
    PE = "pe"
    ZIP = "zip"
    GZIP = "gzip"
    SQLITE = "sqlite"
    TEXT = "text"
    UNKNOWN = "unknown"

    @classmethod
    def parse(cls, value: EvidenceKind | str) -> EvidenceKind:
        """Parse a kind from an enum member or its wire value."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown evidence kind: {value}")

    @property
    def label(self) -> str:
        """Return a human-readable label."""
        return KIND_LABELS[self]

    @property
    def mime(self) -> str:
        """Return the best-effort media type."""
        return KIND_MIME[self]

    @property
    def is_binary(self) -> bool:
        """Return whether the kind is a binary container format."""
        return self not in {EvidenceKind.TEXT, EvidenceKind.UNKNOWN}

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


KIND_LABELS: dict[EvidenceKind, str] = {
    EvidenceKind.PNG: "PNG image",
    EvidenceKind.JPEG: "JPEG image",
    EvidenceKind.PDF: "PDF document",
    EvidenceKind.ELF: "ELF executable",
    EvidenceKind.PE: "PE executable",
    EvidenceKind.ZIP: "ZIP archive",
    EvidenceKind.GZIP: "GZIP stream",
    EvidenceKind.SQLITE: "SQLite database",
    EvidenceKind.TEXT: "Plain text",
    EvidenceKind.UNKNOWN: "Unknown binary",
}

KIND_MIME: dict[EvidenceKind, str] = {
    EvidenceKind.PNG: "image/png",
    EvidenceKind.JPEG: "image/jpeg",
    EvidenceKind.PDF: "application/pdf",
    EvidenceKind.ELF: "application/x-elf",
    EvidenceKind.PE: "application/vnd.microsoft.portable-executable",
    EvidenceKind.ZIP: "application/zip",
    EvidenceKind.GZIP: "application/gzip",
    EvidenceKind.SQLITE: "application/vnd.sqlite3",
    EvidenceKind.TEXT: "text/plain",
    EvidenceKind.UNKNOWN: "application/octet-stream",
}


class CustodyAction(str, Enum):
    """Append-only actions recorded on an evidence custody chain."""

    REGISTERED = "registered"
    INSPECTED = "inspected"
    HASHED = "hashed"
    REDACTED = "redacted"
    BUNDLED = "bundled"
    EXPORTED = "exported"
    VERIFIED = "verified"
    TRANSFERRED = "transferred"
    SEALED = "sealed"

    @classmethod
    def parse(cls, value: CustodyAction | str) -> CustodyAction:
        """Parse an action from an enum member or wire value."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold().replace(" ", "_").replace("-", "_")
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown custody action: {value}")

    @property
    def label(self) -> str:
        """Return a human-readable label."""
        return ACTION_LABELS[self]

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


ACTION_LABELS: dict[CustodyAction, str] = {
    CustodyAction.REGISTERED: "Evidence registered",
    CustodyAction.INSPECTED: "Inspected",
    CustodyAction.HASHED: "Digests computed",
    CustodyAction.REDACTED: "Preview redacted",
    CustodyAction.BUNDLED: "Added to bundle",
    CustodyAction.EXPORTED: "Exported",
    CustodyAction.VERIFIED: "Integrity verified",
    CustodyAction.TRANSFERRED: "Custody transferred",
    CustodyAction.SEALED: "Sealed",
}


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    """One deterministic validation finding with a stable code and path."""

    code: str
    message: str
    path: str = ""
    severity: str = "error"

    def __post_init__(self) -> None:
        if not self.code or not self.message:
            raise ValueError("Validation issue code and message cannot be blank")
        if self.severity not in {"error", "warning"}:
            raise ValueError(f"Unknown issue severity: {self.severity}")

    @property
    def is_error(self) -> bool:
        """Return whether the issue blocks the operation."""
        return self.severity == "error"

    def at(self, path: str) -> ValidationIssue:
        """Return a copy anchored at another path."""
        return replace(self, path=path)

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {
            "code": self.code,
            "message": self.message,
            "path": self.path,
            "severity": self.severity,
        }


def sha256_hex(data: bytes) -> str:
    """Return the lowercase SHA-256 hex digest of bytes."""
    return hashlib.sha256(data).hexdigest()


def canonical_json(value: object) -> str:
    """Serialize a supported value with sorted keys and compact separators."""
    return json.dumps(
        _render_json(value),
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _render_json(value: object) -> object:
    """Convert enums, mappings and ``as_dict`` models into JSON-native values."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): _render_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        rendered = [_render_json(item) for item in value]
        if isinstance(value, (set, frozenset)):
            rendered.sort(key=canonical_json)
        return rendered
    if hasattr(value, "as_dict"):
        return _render_json(cast("Any", value).as_dict())
    return value


def entropy_label(value: float) -> str:
    """Classify Shannon entropy in bits per byte."""
    if value < 1.0:
        return "very low"
    if value < 3.5:
        return "low"
    if value < 5.0:
        return "moderate"
    if value < 6.5:
        return "high"
    if value < 7.5:
        return "very high"
    return "near random"


def entropy_tone(value: float) -> str:
    """Return a coarse tone used by the interface."""
    if value < 3.5:
        return "low"
    if value < 6.5:
        return "medium"
    return "high"


@dataclass(frozen=True, slots=True)
class ByteRange:
    """An offset/length window over a byte sequence."""

    offset: int = 0
    length: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.offset, int) or isinstance(self.offset, bool) or self.offset < 0:
            raise ValueError("Byte range offset must be a non-negative integer")
        if self.length is not None and (
            not isinstance(self.length, int) or isinstance(self.length, bool) or self.length < 0
        ):
            raise ValueError("Byte range length must be a non-negative integer or None")

    @property
    def end(self) -> int | None:
        """Return the exclusive end offset when the length is known."""
        return None if self.length is None else self.offset + self.length

    @property
    def is_empty(self) -> bool:
        """Return whether the range provably selects nothing."""
        return self.length == 0

    def resolve(self, total: int) -> tuple[int, int]:
        """Return the clamped ``(start, end)`` pair for a sequence of size total."""
        if not isinstance(total, int) or isinstance(total, bool) or total < 0:
            raise ValueError("Total size must be a non-negative integer")
        start = min(self.offset, total)
        if self.length is None:
            return start, total
        return start, min(start + self.length, total)

    def clamped(self, total: int) -> ByteRange:
        """Return an equivalent range fully inside a sequence."""
        start, end = self.resolve(total)
        return ByteRange(offset=start, length=end - start)

    def contains(self, index: int) -> bool:
        """Return whether a byte index falls inside the range."""
        if index < self.offset:
            return False
        return self.length is None or index < self.offset + self.length

    def overlaps(self, other: ByteRange) -> bool:
        """Return whether two open-ended ranges could overlap."""
        left_end = self.end
        right_end = other.end
        if left_end is not None and other.offset >= left_end:
            return False
        return right_end is None or self.offset < right_end

    def slice(self, data: bytes) -> bytes:
        """Return the selected bytes from a buffer."""
        start, end = self.resolve(len(data))
        return data[start:end]

    def shifted(self, delta: int) -> ByteRange:
        """Return the range moved by a signed delta."""
        shifted = self.offset + delta
        if shifted < 0:
            raise ValueError("Shifted range would start before zero")
        return ByteRange(offset=shifted, length=self.length)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"offset": self.offset, "length": self.length}


@dataclass(frozen=True, slots=True)
class HexRow:
    """One rendered row of a hex dump."""

    offset: int
    data: bytes
    width: int = DEFAULT_ROW_WIDTH

    def __post_init__(self) -> None:
        if not isinstance(self.offset, int) or isinstance(self.offset, bool) or self.offset < 0:
            raise ValueError("Hex row offset must be a non-negative integer")
        if not isinstance(self.data, bytes):
            raise ValueError("Hex row data must be bytes")
        if not MIN_ROW_WIDTH <= self.width <= MAX_ROW_WIDTH:
            raise ValueError(f"Hex row width must be between {MIN_ROW_WIDTH} and {MAX_ROW_WIDTH}")
        if not self.data:
            raise ValueError("Hex row data cannot be empty")
        if len(self.data) > self.width:
            raise ValueError("Hex row data exceeds its width")

    @property
    def end(self) -> int:
        """Return the exclusive end offset."""
        return self.offset + len(self.data)

    @property
    def hex_pairs(self) -> tuple[str, ...]:
        """Return one two-character hex string per byte."""
        return tuple(f"{value:02x}" for value in self.data)

    @property
    def ascii(self) -> str:
        """Return the printable ASCII gutter for the row."""
        return "".join(chr(value) if 32 <= value <= 126 else "." for value in self.data)

    @property
    def padded_hex(self) -> str:
        """Return the hex column padded to a full row."""
        pairs = self.hex_pairs
        joined = " ".join(pairs)
        return joined.ljust(self.width * 3 - 1)

    @property
    def padded_ascii(self) -> str:
        """Return the ASCII column padded to a full row."""
        return self.ascii.ljust(self.width)

    def render(self) -> str:
        """Render the canonical ``offset  hex  |ascii|`` line."""
        return f"{self.offset:08x}  {self.padded_hex}  |{self.padded_ascii}|"

    def byte_at(self, index: int) -> int | None:
        """Return the byte at a row-relative index."""
        return self.data[index] if 0 <= index < len(self.data) else None

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "offset": self.offset,
            "hex": " ".join(self.hex_pairs),
            "ascii": self.ascii,
            "width": self.width,
        }


@dataclass(frozen=True, slots=True)
class HexDump:
    """A contiguous page of hex rows over a byte sequence."""

    rows: tuple[HexRow, ...] = ()
    total: int = 0
    width: int = DEFAULT_ROW_WIDTH
    base_offset: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.total, int) or isinstance(self.total, bool) or self.total < 0:
            raise ValueError("Hex dump total must be a non-negative integer")
        if not MIN_ROW_WIDTH <= self.width <= MAX_ROW_WIDTH:
            raise ValueError(f"Hex dump width must be between {MIN_ROW_WIDTH} and {MAX_ROW_WIDTH}")
        if (
            not isinstance(self.base_offset, int)
            or isinstance(self.base_offset, bool)
            or self.base_offset < 0
        ):
            raise ValueError("Hex dump base offset must be a non-negative integer")
        object.__setattr__(self, "rows", tuple(self.rows))
        expected = self.base_offset
        for position, row in enumerate(self.rows):
            if not isinstance(row, HexRow):
                raise ValueError("Hex dump rows must be HexRow values")
            if row.width != self.width:
                raise ValueError("Hex dump row width must match the dump width")
            if row.offset != expected:
                raise ValueError(f"Hex dump row {position} is not contiguous")
            expected = row.end
        if expected > self.total:
            raise ValueError("Hex dump rows exceed the total size")

    @property
    def start(self) -> int:
        """Return the first offset in the page."""
        return self.base_offset

    @property
    def end(self) -> int:
        """Return the exclusive end offset of the page."""
        return self.rows[-1].end if self.rows else self.base_offset

    @property
    def span(self) -> int:
        """Return the number of bytes covered by the page."""
        return self.end - self.start

    @property
    def is_empty(self) -> bool:
        """Return whether the page has no rows."""
        return not self.rows

    def render(self) -> str:
        """Render every row on its own line."""
        return "\n".join(row.render() for row in self.rows)

    def row_at(self, offset: int) -> HexRow | None:
        """Return the row containing an absolute byte offset."""
        for row in self.rows:
            if row.offset <= offset < row.end:
                return row
        return None

    def byte_at(self, offset: int) -> int | None:
        """Return the byte at an absolute offset."""
        row = self.row_at(offset)
        return None if row is None else row.data[offset - row.offset]

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "base_offset": self.base_offset,
            "width": self.width,
            "total": self.total,
            "rows": [row.as_dict() for row in self.rows],
        }


@dataclass(frozen=True, slots=True)
class StringHit:
    """One printable run discovered by the strings extractor."""

    offset: int
    text: str
    encoding: str = "ascii"

    def __post_init__(self) -> None:
        if not isinstance(self.offset, int) or isinstance(self.offset, bool) or self.offset < 0:
            raise ValueError("String offset must be a non-negative integer")
        if not isinstance(self.text, str) or not self.text:
            raise ValueError("String text cannot be blank")
        if self.encoding not in {"ascii", "utf8"}:
            raise ValueError(f"Unsupported string encoding: {self.encoding}")

    @property
    def byte_length(self) -> int:
        """Return the encoded byte length of the run."""
        if self.encoding == "ascii":
            return len(self.text)
        return len(self.text.encode("utf-8", errors="replace"))

    @property
    def end(self) -> int:
        """Return the exclusive end offset."""
        return self.offset + self.byte_length

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "offset": self.offset,
            "text": self.text,
            "encoding": self.encoding,
            "length": self.byte_length,
        }


@dataclass(frozen=True, slots=True)
class EntropyWindow:
    """Shannon entropy measured over one window of bytes."""

    offset: int
    length: int
    entropy: float

    def __post_init__(self) -> None:
        if not isinstance(self.offset, int) or isinstance(self.offset, bool) or self.offset < 0:
            raise ValueError("Entropy window offset must be a non-negative integer")
        if not isinstance(self.length, int) or isinstance(self.length, bool) or self.length < 0:
            raise ValueError("Entropy window length must be a non-negative integer")
        if not isinstance(self.entropy, (int, float)) or isinstance(self.entropy, bool):
            raise ValueError("Entropy window value must be numeric")
        value = float(self.entropy)
        if not 0.0 <= value <= 8.0:
            raise ValueError("Entropy must be between 0 and 8 bits per byte")

    @property
    def end(self) -> int:
        """Return the exclusive end offset."""
        return self.offset + self.length

    @property
    def label(self) -> str:
        """Return the entropy classification."""
        return entropy_label(self.entropy)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"offset": self.offset, "length": self.length, "entropy": self.entropy}


@dataclass(frozen=True, slots=True)
class EntropyReport:
    """Overall and per-window entropy for a buffer."""

    size: int
    overall: float
    window_size: int = DEFAULT_ENTROPY_WINDOW
    windows: tuple[EntropyWindow, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.size, int) or isinstance(self.size, bool) or self.size < 0:
            raise ValueError("Entropy size must be a non-negative integer")
        for name, value in (("overall", self.overall),):
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise ValueError(f"Entropy {name} must be numeric")
            if not 0.0 <= float(value) <= 8.0:
                raise ValueError("Entropy must be between 0 and 8 bits per byte")
        if (
            not isinstance(self.window_size, int)
            or isinstance(self.window_size, bool)
            or self.window_size < 1
        ):
            raise ValueError("Entropy window size must be a positive integer")
        object.__setattr__(self, "windows", tuple(self.windows))

    @property
    def label(self) -> str:
        """Return the classification of the overall entropy."""
        return entropy_label(self.overall)

    @property
    def tone(self) -> str:
        """Return the coarse interface tone."""
        return entropy_tone(self.overall)

    @property
    def window_count(self) -> int:
        """Return the number of measured windows."""
        return len(self.windows)

    @property
    def mean_window(self) -> float:
        """Return the mean window entropy, or zero without windows."""
        if not self.windows:
            return 0.0
        return sum(window.entropy for window in self.windows) / len(self.windows)

    @property
    def peak_window(self) -> EntropyWindow | None:
        """Return the highest-entropy window."""
        if not self.windows:
            return None
        return max(self.windows, key=lambda window: (window.entropy, -window.offset))

    @property
    def floor_window(self) -> EntropyWindow | None:
        """Return the lowest-entropy window."""
        if not self.windows:
            return None
        return min(self.windows, key=lambda window: (window.entropy, window.offset))

    @property
    def uniform(self) -> bool:
        """Return whether every window reports the same entropy."""
        return len({round(window.entropy, 6) for window in self.windows}) <= 1

    def buckets(self) -> dict[str, int]:
        """Count windows by coarse tone."""
        counts = {"low": 0, "medium": 0, "high": 0}
        for window in self.windows:
            counts[entropy_tone(window.entropy)] += 1
        return counts

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "size": self.size,
            "overall": self.overall,
            "window_size": self.window_size,
            "windows": [window.as_dict() for window in self.windows],
            "label": self.label,
        }


@dataclass(frozen=True, slots=True)
class MagicMatch:
    """The best signature match for a buffer."""

    kind: EvidenceKind
    signature: str
    offset: int = 0
    description: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", EvidenceKind.parse(self.kind))
        if not isinstance(self.offset, int) or isinstance(self.offset, bool) or self.offset < 0:
            raise ValueError("Magic offset must be a non-negative integer")
        if not self.signature:
            raise ValueError("Magic signature cannot be blank")

    @property
    def is_known(self) -> bool:
        """Return whether a concrete format was recognized."""
        return self.kind is not EvidenceKind.UNKNOWN

    @property
    def label(self) -> str:
        """Return the human-readable kind label."""
        return self.kind.label

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind.value,
            "signature": self.signature,
            "offset": self.offset,
            "description": self.description,
        }


@dataclass(frozen=True, slots=True)
class DigestSet:
    """The standard trio of content digests for one buffer."""

    sha256: str
    sha1: str
    md5: str
    size: int

    def __post_init__(self) -> None:
        if not _HEX_DIGEST.match(self.sha256):
            raise ValueError("SHA-256 digest must be 64 lowercase hex characters")
        if not _HEX40.match(self.sha1):
            raise ValueError("SHA-1 digest must be 40 lowercase hex characters")
        if not _HEX32.match(self.md5):
            raise ValueError("MD5 digest must be 32 lowercase hex characters")
        if not isinstance(self.size, int) or isinstance(self.size, bool) or self.size < 0:
            raise ValueError("Digest size must be a non-negative integer")

    def get(self, algorithm: str) -> str:
        """Return the digest for a named algorithm."""
        normalized = algorithm.strip().casefold().replace("-", "")
        values = {"sha256": self.sha256, "sha1": self.sha1, "md5": self.md5}
        if normalized not in values:
            raise ValueError(f"Unsupported digest algorithm: {algorithm}")
        return values[normalized]

    def short(self, length: int = 12) -> str:
        """Return a truncated SHA-256 for display."""
        if length < 1 or length > HEX_DIGEST_LENGTH:
            raise ValueError(f"Short digest length must be 1-{HEX_DIGEST_LENGTH}")
        return self.sha256[:length]

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "sha256": self.sha256,
            "sha1": self.sha1,
            "md5": self.md5,
            "size": self.size,
        }


@dataclass(frozen=True, slots=True)
class CustodyEvent:
    """One hash-chained, append-only custody record."""

    sequence: int
    actor: str
    action: CustodyAction
    digest: str
    note: str = ""
    previous: str = GENESIS_CHAIN
    chain: str = ""

    def __post_init__(self) -> None:
        if (
            not isinstance(self.sequence, int)
            or isinstance(self.sequence, bool)
            or self.sequence < 1
        ):
            raise ValueError("Custody sequence must be a positive integer")
        actor = self.actor.strip()
        if not actor or len(actor) > MAX_ACTOR_LENGTH:
            raise ValueError(f"Custody actor must be 1-{MAX_ACTOR_LENGTH} characters")
        if any(ord(char) < 32 for char in actor):
            raise ValueError("Custody actor cannot contain control characters")
        object.__setattr__(self, "actor", actor)
        object.__setattr__(self, "action", CustodyAction.parse(self.action))
        if not _HEX_DIGEST.match(self.digest):
            raise ValueError("Custody digest must be a 64-character SHA-256 hex digest")
        if len(self.note) > MAX_NOTE_LENGTH:
            raise ValueError(f"Custody note exceeds {MAX_NOTE_LENGTH} characters")
        if any(ord(char) < 32 and char not in "\n\t" for char in self.note):
            raise ValueError("Custody note contains unsupported control characters")
        if not _HEX_DIGEST.match(self.previous):
            raise ValueError("Custody previous link must be a 64-character hex digest")
        if self.chain and not _HEX_DIGEST.match(self.chain):
            raise ValueError("Custody chain must be a 64-character hex digest")

    @property
    def chained(self) -> bool:
        """Return whether the stored chain matches the event content."""
        return self.chain == self.expected_chain()

    def payload(self) -> dict[str, object]:
        """Return the fields that are covered by the chain digest."""
        return {
            "sequence": self.sequence,
            "actor": self.actor,
            "action": self.action.value,
            "digest": self.digest,
            "note": self.note,
            "previous": self.previous,
        }

    def expected_chain(self) -> str:
        """Compute the chain digest this event should carry."""
        return sha256_hex(canonical_json(self.payload()).encode("utf-8"))

    def with_chain(self, chain: str) -> CustodyEvent:
        """Return a copy carrying a chain digest."""
        return replace(self, chain=chain)

    def linked_to(self, previous: CustodyEvent | None) -> bool:
        """Return whether the previous link matches a preceding event."""
        expected = GENESIS_CHAIN if previous is None else previous.chain
        return self.previous == expected

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "actor": self.actor,
            "action": self.action.value,
            "digest": self.digest,
            "note": self.note,
            "previous": self.previous,
            "chain": self.chain,
        }


@dataclass(frozen=True, slots=True)
class CustodyVerification:
    """The outcome of walking an entire custody chain."""

    ok: bool
    checked: int
    broken_at: int | None = None
    reason: str = ""
    head: str = GENESIS_CHAIN

    def __post_init__(self) -> None:
        if not isinstance(self.checked, int) or isinstance(self.checked, bool) or self.checked < 0:
            raise ValueError("Verified count must be a non-negative integer")
        if self.broken_at is not None and self.broken_at < 1:
            raise ValueError("Broken sequence must be a positive integer")

    @property
    def is_broken(self) -> bool:
        """Return whether verification failed."""
        return not self.ok

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "ok": self.ok,
            "checked": self.checked,
            "broken_at": self.broken_at,
            "reason": self.reason,
            "head": self.head,
        }


@dataclass(frozen=True, slots=True)
class BundleItem:
    """One named digest entry inside an evidence bundle manifest."""

    name: str
    digest: str
    size: int
    kind: EvidenceKind = EvidenceKind.UNKNOWN

    def __post_init__(self) -> None:
        name = self.name.strip()
        if not name or len(name) > MAX_ITEM_NAME:
            raise ValueError(f"Bundle item name must be 1-{MAX_ITEM_NAME} characters")
        if not _ITEM_NAME.match(name):
            raise ValueError(f"Bundle item name contains unsupported characters: {name}")
        object.__setattr__(self, "name", name)
        digest = self.digest.strip().casefold()
        if not _HEX_DIGEST.match(digest):
            raise ValueError("Bundle item digest must be a 64-character SHA-256 hex digest")
        object.__setattr__(self, "digest", digest)
        if not isinstance(self.size, int) or isinstance(self.size, bool) or self.size < 0:
            raise ValueError("Bundle item size must be a non-negative integer")
        object.__setattr__(self, "kind", EvidenceKind.parse(self.kind))

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> BundleItem:
        """Build an item from a decoded manifest entry."""
        if not isinstance(raw, Mapping):
            raise ValueError("Bundle item must be a mapping")
        try:
            return cls(
                name=str(raw["name"]),
                digest=str(raw["digest"]),
                size=int(raw["size"]),
                kind=EvidenceKind.parse(str(raw.get("kind", EvidenceKind.UNKNOWN.value))),
            )
        except KeyError as error:
            raise ValueError(f"Bundle item is missing field: {error.args[0]}") from error

    @property
    def short_digest(self) -> str:
        """Return a display-friendly digest prefix."""
        return self.digest[:12]

    def same_content(self, other: BundleItem) -> bool:
        """Return whether two items describe the same bytes."""
        return self.digest == other.digest and self.size == other.size

    def changed_fields(self, other: BundleItem) -> tuple[str, ...]:
        """Return the field names that differ from another item."""
        differences: list[str] = []
        if self.digest != other.digest:
            differences.append("digest")
        if self.size != other.size:
            differences.append("size")
        if self.kind is not other.kind:
            differences.append("kind")
        return tuple(differences)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "digest": self.digest,
            "size": self.size,
            "kind": self.kind.value,
        }


@dataclass(frozen=True, slots=True)
class EvidenceBundle:
    """An immutable, content-addressed manifest of evidence items."""

    name: str
    items: tuple[BundleItem, ...] = ()

    def __post_init__(self) -> None:
        name = self.name.strip()
        if not name or len(name) > MAX_BUNDLE_NAME:
            raise ValueError(f"Bundle name must be 1-{MAX_BUNDLE_NAME} characters")
        if any(ord(char) < 32 for char in name):
            raise ValueError("Bundle name cannot contain control characters")
        object.__setattr__(self, "name", name)
        entries = tuple(self.items)
        if len(entries) > MAX_BUNDLE_ITEMS:
            raise ValueError(f"Bundle supports at most {MAX_BUNDLE_ITEMS} items")
        seen: set[str] = set()
        for item in entries:
            if not isinstance(item, BundleItem):
                raise ValueError("Bundle items must be BundleItem values")
            if item.name in seen:
                raise ValueError(f"Duplicate bundle item: {item.name}")
            seen.add(item.name)
        object.__setattr__(self, "items", tuple(sorted(entries, key=lambda item: item.name)))

    @property
    def names(self) -> tuple[str, ...]:
        """Return item names in canonical order."""
        return tuple(item.name for item in self.items)

    @property
    def count(self) -> int:
        """Return the number of items."""
        return len(self.items)

    @property
    def total_size(self) -> int:
        """Return the sum of item sizes."""
        return sum(item.size for item in self.items)

    @property
    def is_empty(self) -> bool:
        """Return whether the bundle has no items."""
        return not self.items

    def item(self, name: str) -> BundleItem | None:
        """Look up an item by name."""
        for entry in self.items:
            if entry.name == name:
                return entry
        return None

    def require(self, name: str) -> BundleItem:
        """Look up an item by name or raise ``KeyError``."""
        found = self.item(name)
        if found is None:
            raise KeyError(name)
        return found

    def kind_counts(self) -> dict[str, int]:
        """Count items by evidence kind."""
        counts: dict[str, int] = {}
        for entry in self.items:
            counts[entry.kind.value] = counts.get(entry.kind.value, 0) + 1
        return counts

    def manifest(self) -> dict[str, object]:
        """Return the deterministic manifest payload (without the bundle name)."""
        return {
            "schema": SCHEMA_VERSION,
            "items": [entry.as_dict() for entry in self.items],
        }

    @property
    def manifest_digest(self) -> str:
        """Return the SHA-256 of the canonical manifest payload."""
        return sha256_hex(canonical_json(self.manifest()).encode("utf-8"))

    def with_item(self, item: BundleItem) -> EvidenceBundle:
        """Return a bundle with one item added or replaced."""
        kept = tuple(entry for entry in self.items if entry.name != item.name)
        return EvidenceBundle(name=self.name, items=(*kept, item))

    def without(self, names: Sequence[str]) -> EvidenceBundle:
        """Return a bundle with the given item names removed."""
        dropped = set(names)
        return EvidenceBundle(
            name=self.name,
            items=tuple(entry for entry in self.items if entry.name not in dropped),
        )

    def renamed(self, name: str) -> EvidenceBundle:
        """Return a bundle with a different display name."""
        return EvidenceBundle(name=name, items=self.items)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "items": [entry.as_dict() for entry in self.items],
            "manifest_digest": self.manifest_digest,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> EvidenceBundle:
        """Build a bundle from a decoded manifest payload."""
        if not isinstance(raw, Mapping):
            raise ValueError("Bundle must be a mapping")
        raw_items = raw.get("items", [])
        if isinstance(raw_items, (str, bytes)) or not isinstance(raw_items, Sequence):
            raise ValueError("Bundle items must be a sequence")
        return cls(
            name=str(raw.get("name", "bundle")),
            items=tuple(BundleItem.from_dict(entry) for entry in raw_items),
        )


@dataclass(frozen=True, slots=True)
class ItemChange:
    """A bundle item whose content changed between two manifests."""

    name: str
    before: BundleItem
    after: BundleItem

    def __post_init__(self) -> None:
        if self.before.name != self.after.name:
            raise ValueError("Changed item names must agree")

    @property
    def changed_fields(self) -> tuple[str, ...]:
        """Return the differing field names."""
        return self.before.changed_fields(self.after)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "before": self.before.as_dict(),
            "after": self.after.as_dict(),
            "fields": list(self.changed_fields),
        }


@dataclass(frozen=True, slots=True)
class BundleDiff:
    """A deterministic comparison between two evidence bundles."""

    added: tuple[BundleItem, ...] = ()
    removed: tuple[BundleItem, ...] = ()
    changed: tuple[ItemChange, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "added", tuple(self.added))
        object.__setattr__(self, "removed", tuple(self.removed))
        object.__setattr__(self, "changed", tuple(self.changed))

    @property
    def is_empty(self) -> bool:
        """Return whether the bundles are identical."""
        return not self.added and not self.removed and not self.changed

    @property
    def total(self) -> int:
        """Return the number of differing entries."""
        return len(self.added) + len(self.removed) + len(self.changed)

    def counts(self) -> dict[str, int]:
        """Return the per-section counts."""
        return {
            "added": len(self.added),
            "removed": len(self.removed),
            "changed": len(self.changed),
        }

    def names(self) -> tuple[str, ...]:
        """Return every differing item name in a stable order."""
        collected = [entry.name for entry in self.added]
        collected.extend(entry.name for entry in self.removed)
        collected.extend(entry.name for entry in self.changed)
        return tuple(sorted(collected))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "added": [entry.as_dict() for entry in self.added],
            "removed": [entry.as_dict() for entry in self.removed],
            "changed": [entry.as_dict() for entry in self.changed],
            "counts": self.counts(),
        }


@dataclass(frozen=True, slots=True)
class SecretRule:
    """A named pattern that masks secret-looking values in previews."""

    name: str
    pattern: str
    replacement: str = "[redacted]"

    def __post_init__(self) -> None:
        if not re.match(r"^[a-z0-9][a-z0-9_-]*$", self.name):
            raise ValueError(f"Invalid secret rule name: {self.name}")
        if not self.pattern:
            raise ValueError("Secret rule pattern cannot be blank")
        if not self.replacement:
            raise ValueError("Secret rule replacement cannot be blank")
        try:
            re.compile(self.pattern)
        except re.error as error:
            raise ValueError(f"Invalid secret rule pattern: {self.pattern}") from error

    def compiled(self) -> re.Pattern[str]:
        """Return the compiled pattern."""
        return re.compile(self.pattern)

    def matches(self, text: str) -> tuple[tuple[int, int], ...]:
        """Return the spans matched in a text."""
        return tuple((match.start(), match.end()) for match in self.compiled().finditer(text))

    def redact(self, text: str) -> str:
        """Return the text with matches replaced."""
        return self.compiled().sub(self.replacement, text)

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "pattern": self.pattern,
            "replacement": self.replacement,
        }


DEFAULT_SECRET_RULES: tuple[SecretRule, ...] = (
    SecretRule(name="aws_access_key", pattern=r"\bAKIA[0-9A-Z]{16}\b"),
    SecretRule(name="bearer_token", pattern=r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"),
    SecretRule(
        name="jwt",
        pattern=r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b",
    ),
    SecretRule(
        name="private_key",
        pattern=r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
        replacement="-----BEGIN [redacted]-----",
    ),
    SecretRule(
        name="assigned_secret",
        pattern=r"(?i)(api[_-]?key|token|secret|password)\b\s*[:=]\s*[\"']?[A-Za-z0-9._/+-]{8,}",
        replacement=r"\1=[redacted]",
    ),
    SecretRule(name="long_hex_secret", pattern=r"\b[0-9a-fA-F]{32,}\b"),
)


@dataclass(frozen=True, slots=True)
class RedactionHit:
    """One secret-looking span found in a preview."""

    rule: str
    start: int
    end: int
    preview: str

    def __post_init__(self) -> None:
        if not self.rule:
            raise ValueError("Redaction rule name cannot be blank")
        if self.start < 0 or self.end < self.start:
            raise ValueError("Invalid redaction span")

    @property
    def length(self) -> int:
        """Return the span length."""
        return self.end - self.start

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "rule": self.rule,
            "start": self.start,
            "end": self.end,
            "preview": self.preview,
        }


@dataclass(frozen=True, slots=True)
class EvidenceInspection:
    """The aggregate result of inspecting one evidence buffer."""

    name: str
    size: int
    magic: MagicMatch
    digests: DigestSet
    entropy: EntropyReport
    strings: tuple[StringHit, ...] = ()
    hex_dump: HexDump = HexDump()
    preview: str = ""
    redactions: tuple[RedactionHit, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.size, int) or isinstance(self.size, bool) or self.size < 0:
            raise ValueError("Inspection size must be a non-negative integer")
        object.__setattr__(self, "strings", tuple(self.strings))
        object.__setattr__(self, "redactions", tuple(self.redactions))

    @property
    def kind(self) -> EvidenceKind:
        """Return the sniffed evidence kind."""
        return self.magic.kind

    @property
    def string_count(self) -> int:
        """Return the number of extracted strings."""
        return len(self.strings)

    @property
    def redaction_count(self) -> int:
        """Return the number of redacted spans."""
        return len(self.redactions)

    def summary(self) -> dict[str, object]:
        """Return a compact, UI-friendly summary."""
        return {
            "name": self.name,
            "size": self.size,
            "kind": self.kind.value,
            "sha256": self.digests.sha256,
            "entropy": self.entropy.overall,
            "entropy_label": self.entropy.label,
            "strings": self.string_count,
            "redactions": self.redaction_count,
        }

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "size": self.size,
            "magic": self.magic.as_dict(),
            "digests": self.digests.as_dict(),
            "entropy": self.entropy.as_dict(),
            "strings": [hit.as_dict() for hit in self.strings],
            "hex_dump": self.hex_dump.as_dict(),
            "preview": self.preview,
            "redactions": [hit.as_dict() for hit in self.redactions],
            "summary": self.summary(),
        }
