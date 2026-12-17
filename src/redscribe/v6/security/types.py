"""Immutable contracts for the v6 security and privacy layer.

The module owns the closed vocabularies (privacy modes, capabilities, secret
kinds, audit kinds, recovery status) and the frozen slotted value objects that
cross the service and API boundary. Two rules drive every model:

* No secret material is ever rendered by ``repr`` or ``as_dict``. Values that
  must be displayed are masked first (:func:`mask_secret`).
* Ordering is expressed with monotonic integer sequences allocated by the
  stores, never with wall-clock timestamps, so snapshots stay reproducible.

The sealing format itself is defined here as :class:`SealedEnvelope`; the
cryptographic composition that fills it lives in ``crypto.py`` and is a
teaching construction, not production cryptography.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import Enum

from redscribe.v6.foundation.types import (
    Severity,
    ValidationIssue,
    canonical_json,
)

API_VERSION = "6.0"

SEAL_VERSION = 1
KDF_NAME = "pbkdf2-hmac-sha256"
CIPHER_NAME = "hmac-sha256-ctr"
KEY_LENGTH = 32
SALT_LENGTH = 16
NONCE_LENGTH = 16
TAG_LENGTH = 32

DEFAULT_ITERATIONS = 120_000
MIN_ITERATIONS = 10_000
MAX_ITERATIONS = 2_000_000

MIN_PASSPHRASE_LENGTH = 12
MAX_PASSPHRASE_LENGTH = 256

RECOVERY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
RECOVERY_GROUP_SIZE = 4
RECOVERY_GROUPS = 4
RECOVERY_LENGTH = RECOVERY_GROUP_SIZE * RECOVERY_GROUPS

MAX_SECRET_NAME = 128
MAX_SECRET_VALUE = 65_536
MAX_SCAN_TEXT = 262_144
MAX_AUDIT_DETAILS = 16
MAX_AUDIT_VALUE = 256
MAX_PREVIEW = 160

MASK_CHAR = "*"
REDACTED_VALUE = "[redacted]"
DATA_KEY_PREFIX = "dk"
KEY_SLOT_PREFIX = "ks"
RECORD_PREFIX = "sec"
RECOVERY_PREFIX = "rc"

_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,95}$")
_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._/-]{0,127}$")
_HEX_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_B64URL = re.compile(r"^[A-Za-z0-9_-]*$")
_RECOVERY_GROUPS = re.compile(r"^[A-Z2-9]{4}(?:-[A-Z2-9]{4}){3}$")


class PrivacyMode(str, Enum):
    """The three operating modes of the privacy layer."""

    NORMAL = "normal"
    REDACTED = "redacted"
    LOCKED = "locked"

    @classmethod
    def parse(cls, value: PrivacyMode | str) -> PrivacyMode:
        """Parse a mode from an enum member or case-insensitive text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown privacy mode: {value}")

    @property
    def restricted(self) -> bool:
        """Return whether the mode hides plaintext secrets."""
        return self is not PrivacyMode.NORMAL

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class PrivacyCapability(str, Enum):
    """Permission tokens gated by the active privacy mode."""

    READ_SECRET = "secret.read"
    WRITE_SECRET = "secret.write"
    LIST_SECRET = "secret.list"
    SCAN = "scan"
    REDACT = "redact"
    ROTATE_KEY = "key.rotate"
    MANAGE_RECOVERY = "recovery.manage"
    CHANGE_MODE = "mode.change"
    VIEW_AUDIT = "audit.view"
    EXPORT = "export"

    @classmethod
    def parse(cls, value: PrivacyCapability | str) -> PrivacyCapability:
        """Parse a capability from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown privacy capability: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class SecretKind(str, Enum):
    """Detector families produced by the secret scanner."""

    API_KEY = "api_key"
    PRIVATE_KEY = "private_key"
    JWT = "jwt"
    PASSWORD = "password"
    TOKEN = "token"
    RECOVERY_CODE = "recovery_code"
    HIGH_ENTROPY = "high_entropy"
    GENERIC = "generic"

    @classmethod
    def parse(cls, value: SecretKind | str) -> SecretKind:
        """Parse a secret kind from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown secret kind: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class Confidence(str, Enum):
    """Ordered detector confidence used to rank scan findings."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

    @classmethod
    def parse(cls, value: Confidence | str) -> Confidence:
        """Parse a confidence from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown confidence: {value}")

    @property
    def rank(self) -> int:
        """Return the comparison rank, where high dominates low."""
        return {Confidence.LOW: 0, Confidence.MEDIUM: 1, Confidence.HIGH: 2}[self]

    def dominates(self, other: Confidence | str) -> bool:
        """Return whether this confidence is at least as strong as another."""
        return self.rank >= Confidence.parse(other).rank

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class AuditKind(str, Enum):
    """Classifications for entries in the tamper-evident audit log."""

    KEYRING_CREATED = "keyring.created"
    KEY_ROTATED = "keyring.rotated"
    SECRET_SEALED = "secret.sealed"
    SECRET_OPENED = "secret.opened"
    SECRET_OPEN_DENIED = "secret.denied"
    RECOVERY_ISSUED = "recovery.issued"
    RECOVERY_CONSUMED = "recovery.consumed"
    RECOVERY_REJECTED = "recovery.rejected"
    MODE_CHANGED = "mode.changed"
    SCAN_RUN = "scan.run"
    TEXT_REDACTED = "text.redacted"
    SNAPSHOT_EXPORTED = "snapshot.exported"
    SNAPSHOT_IMPORTED = "snapshot.imported"
    INTEGRITY_CHECKED = "integrity.checked"

    @classmethod
    def parse(cls, value: AuditKind | str) -> AuditKind:
        """Parse an audit kind from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown audit kind: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class RecoveryStatus(str, Enum):
    """Outcome of attempting to consume a recovery code."""

    CONSUMED = "consumed"
    UNKNOWN = "unknown"
    ALREADY_USED = "already_used"

    @classmethod
    def parse(cls, value: RecoveryStatus | str) -> RecoveryStatus:
        """Parse a recovery status from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown recovery status: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


def mask_secret(value: str, *, visible: int = 2, mask: str = MASK_CHAR) -> str:
    """Return a fixed-width preview that never contains the full secret.

    Short values are masked entirely; longer values keep a short prefix and
    suffix so an operator can still recognize which secret was meant.
    """
    if not isinstance(value, str):
        raise ValueError("Only text can be masked")
    if visible < 0:
        raise ValueError("Visible character count cannot be negative")
    length = len(value)
    if length == 0:
        return ""
    if length <= visible * 2 + 2:
        return mask * 4
    return f"{value[:visible]}{mask * 4}{value[-visible:]}"


def group_recovery_code(raw: str) -> str:
    """Group a normalized recovery code into dash-separated blocks."""
    if len(raw) != RECOVERY_LENGTH or any(char not in RECOVERY_ALPHABET for char in raw):
        raise ValueError("Recovery code has an invalid shape")
    groups = [
        raw[index : index + RECOVERY_GROUP_SIZE]
        for index in range(0, RECOVERY_LENGTH, RECOVERY_GROUP_SIZE)
    ]
    return "-".join(groups)


def normalize_recovery_code(raw: str) -> str:
    """Strip separators and case-fold a recovery code for comparison."""
    if not isinstance(raw, str):
        raise ValueError("Recovery code must be text")
    compact = re.sub(r"[\s-]+", "", raw).upper()
    if len(compact) != RECOVERY_LENGTH:
        raise ValueError(f"Recovery code must contain {RECOVERY_LENGTH} symbols")
    for char in compact:
        if char not in RECOVERY_ALPHABET:
            raise ValueError(f"Recovery code contains an invalid symbol: {char}")
    return compact


def is_recovery_code(raw: str) -> bool:
    """Return whether text is a well-formed grouped recovery code."""
    return isinstance(raw, str) and _RECOVERY_GROUPS.match(raw.strip().upper()) is not None


def redact_recovery_code(code: str) -> str:
    """Mask all but the first group of a recovery code for display."""
    normalized = normalize_recovery_code(code)
    grouped = group_recovery_code(normalized).split("-")
    return "-".join([grouped[0], *(["****"] * (len(grouped) - 1))])


def encode_bytes(data: bytes) -> str:
    """Encode bytes as unpadded base64url text."""
    if not isinstance(data, bytes):
        raise ValueError("Only bytes can be encoded")
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def decode_bytes(text: str) -> bytes:
    """Decode unpadded base64url text, rejecting non-canonical input."""
    if not isinstance(text, str):
        raise ValueError("Encoded bytes must be text")
    if not _B64URL.match(text):
        raise ValueError("Encoded bytes are not base64url")
    padding = "=" * (-len(text) % 4)
    try:
        decoded = base64.urlsafe_b64decode(text + padding)
    except (binascii.Error, ValueError) as error:
        raise ValueError(f"Invalid base64url payload: {error}") from error
    if encode_bytes(decoded) != text:
        raise ValueError("Encoded bytes are not canonical")
    return decoded


def fingerprint(data: bytes, *, length: int = 16) -> str:
    """Return a short SHA-256 fingerprint of binary material."""
    if length < 4 or length > 64:
        raise ValueError("Fingerprint length must be between 4 and 64")
    return hashlib.sha256(data).hexdigest()[:length]


def canonical_digest(value: object) -> str:
    """Return the SHA-256 of a value's canonical JSON form."""
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class SealedEnvelope:
    """A versioned sealed envelope: header, salt, nonce, ciphertext and tag.

    The wire form is a canonical JSON object with short keys::

        {"alg": "...", "ct": "...", "i": 120000, "kdf": "...",
         "nonce": "...", "salt": "...", "tag": "...", "v": 1}

    Binary members use unpadded base64url. Decoding is strict: unknown keys,
    wrong lengths, unsupported versions or algorithms are rejected instead of
    being silently tolerated.
    """

    version: int = SEAL_VERSION
    algorithm: str = CIPHER_NAME
    kdf: str = KDF_NAME
    iterations: int = DEFAULT_ITERATIONS
    salt: bytes = b""
    nonce: bytes = b""
    ciphertext: bytes = b""
    tag: bytes = b""

    def __post_init__(self) -> None:
        if not isinstance(self.version, int) or isinstance(self.version, bool):
            raise ValueError("Envelope version must be an integer")
        if self.version != SEAL_VERSION:
            raise ValueError(f"Unsupported envelope version: {self.version}")
        if self.algorithm != CIPHER_NAME:
            raise ValueError(f"Unsupported envelope algorithm: {self.algorithm}")
        if self.kdf != KDF_NAME:
            raise ValueError(f"Unsupported envelope KDF: {self.kdf}")
        if (
            not isinstance(self.iterations, int)
            or isinstance(self.iterations, bool)
            or not MIN_ITERATIONS <= self.iterations <= MAX_ITERATIONS
        ):
            raise ValueError(
                f"Envelope iterations must be between {MIN_ITERATIONS} and {MAX_ITERATIONS}"
            )
        for name, value, expected in (
            ("salt", self.salt, SALT_LENGTH),
            ("nonce", self.nonce, NONCE_LENGTH),
            ("tag", self.tag, TAG_LENGTH),
        ):
            if not isinstance(value, bytes) or len(value) != expected:
                raise ValueError(f"Envelope {name} must be exactly {expected} bytes")
        if not isinstance(self.ciphertext, bytes):
            raise ValueError("Envelope ciphertext must be bytes")

    @property
    def header(self) -> dict[str, object]:
        """Return the authenticated header fields (no ciphertext or tag)."""
        return {
            "v": self.version,
            "alg": self.algorithm,
            "kdf": self.kdf,
            "i": self.iterations,
        }

    @property
    def digest(self) -> str:
        """Return the SHA-256 of the canonical envelope encoding."""
        return hashlib.sha256(self.to_json().encode("utf-8")).hexdigest()

    @property
    def fingerprint(self) -> str:
        """Return a short display fingerprint."""
        return self.digest[:16]

    @property
    def size_bytes(self) -> int:
        """Return the serialized size in bytes."""
        return len(self.to_json().encode("utf-8"))

    @property
    def is_empty(self) -> bool:
        """Return whether the envelope carries no ciphertext."""
        return len(self.ciphertext) == 0

    def as_dict(self) -> dict[str, object]:
        """Return the canonical wire representation."""
        return {
            "v": self.version,
            "alg": self.algorithm,
            "kdf": self.kdf,
            "i": self.iterations,
            "salt": encode_bytes(self.salt),
            "nonce": encode_bytes(self.nonce),
            "ct": encode_bytes(self.ciphertext),
            "tag": encode_bytes(self.tag),
        }

    def to_json(self) -> str:
        """Return the canonical compact JSON text."""
        return canonical_json(self.as_dict())

    @classmethod
    def from_dict(cls, raw: object) -> SealedEnvelope:
        """Decode and validate a wire envelope mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Envelope payload must be a mapping")
        known = {"v", "alg", "kdf", "i", "salt", "nonce", "ct", "tag"}
        unknown = sorted(str(key) for key in raw if key not in known)
        if unknown:
            raise ValueError(f"Unknown envelope fields: {', '.join(unknown)}")
        missing = sorted(known - {str(key) for key in raw})
        if missing:
            raise ValueError(f"Missing envelope fields: {', '.join(missing)}")
        version = raw["v"]
        iterations = raw["i"]
        if not isinstance(version, int) or isinstance(version, bool):
            raise ValueError("Envelope version must be an integer")
        if not isinstance(iterations, int) or isinstance(iterations, bool):
            raise ValueError("Envelope iterations must be an integer")
        return cls(
            version=version,
            algorithm=str(raw["alg"]),
            kdf=str(raw["kdf"]),
            iterations=iterations,
            salt=decode_bytes(str(raw["salt"])),
            nonce=decode_bytes(str(raw["nonce"])),
            ciphertext=decode_bytes(str(raw["ct"])),
            tag=decode_bytes(str(raw["tag"])),
        )

    @classmethod
    def from_json(cls, text: str) -> SealedEnvelope:
        """Decode an envelope from canonical JSON text."""
        import json

        if not isinstance(text, str):
            raise ValueError("Envelope text must be a string")
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as error:
            raise ValueError(f"Invalid envelope JSON: {error.msg}") from error
        return cls.from_dict(raw)

    def compatible_with(self, other: SealedEnvelope) -> bool:
        """Return whether two envelopes share a version, cipher and KDF."""
        return (
            self.version == other.version
            and self.algorithm == other.algorithm
            and self.kdf == other.kdf
        )


@dataclass(frozen=True, slots=True)
class DataKey:
    """A symmetric data key whose material never appears in repr or dicts."""

    id: str
    material: bytes = field(repr=False)
    created_sequence: int = 1

    def __post_init__(self) -> None:
        if not _ID_PATTERN.match(self.id):
            raise ValueError(f"Invalid data key id: {self.id}")
        if not isinstance(self.material, bytes) or len(self.material) != KEY_LENGTH:
            raise ValueError(f"Data key material must be exactly {KEY_LENGTH} bytes")
        if self.created_sequence < 1:
            raise ValueError("Data key sequence must be positive")

    @property
    def fingerprint(self) -> str:
        """Return a short fingerprint of the key material."""
        return fingerprint(self.material)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe description that excludes the material."""
        return {
            "id": self.id,
            "fingerprint": self.fingerprint,
            "length": len(self.material),
            "created_sequence": self.created_sequence,
        }


@dataclass(frozen=True, slots=True)
class KeySlot:
    """One generation of a wrapped data key inside the keyring.

    Rotation creates a new slot with the same ``key_id`` but a higher
    ``generation``; the payload envelopes encrypted with that data key are never
    rewritten.
    """

    id: str
    generation: int
    key_id: str
    sealed_key: SealedEnvelope
    created_sequence: int
    retired: bool = False

    def __post_init__(self) -> None:
        if not _ID_PATTERN.match(self.id):
            raise ValueError(f"Invalid key slot id: {self.id}")
        if not _ID_PATTERN.match(self.key_id):
            raise ValueError(f"Invalid key id: {self.key_id}")
        if not isinstance(self.generation, int) or self.generation < 1:
            raise ValueError("Key slot generation must be a positive integer")
        if not isinstance(self.sealed_key, SealedEnvelope):
            raise ValueError("Key slot requires a sealed envelope")
        if len(self.sealed_key.ciphertext) != KEY_LENGTH:
            raise ValueError(f"Wrapped data keys must be exactly {KEY_LENGTH} bytes")
        if self.created_sequence < 1:
            raise ValueError("Key slot sequence must be positive")

    @property
    def iterations(self) -> int:
        """Return the KDF work factor of the wrapping envelope."""
        return self.sealed_key.iterations

    @property
    def salt_length(self) -> int:
        """Return the length of the wrapping salt."""
        return len(self.sealed_key.salt)

    def summary(self) -> KeySlotSummary:
        """Return a display-safe summary."""
        return KeySlotSummary(
            id=self.id,
            generation=self.generation,
            key_id=self.key_id,
            iterations=self.iterations,
            retired=self.retired,
            created_sequence=self.created_sequence,
            fingerprint=self.sealed_key.fingerprint,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation including the wrapped envelope."""
        return {
            "id": self.id,
            "generation": self.generation,
            "key_id": self.key_id,
            "sealed_key": self.sealed_key.as_dict(),
            "created_sequence": self.created_sequence,
            "retired": self.retired,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> KeySlot:
        """Rebuild a slot from a snapshot mapping."""
        return cls(
            id=str(raw["id"]),
            generation=int(str(raw["generation"])),
            key_id=str(raw["key_id"]),
            sealed_key=SealedEnvelope.from_dict(raw["sealed_key"]),
            created_sequence=int(str(raw["created_sequence"])),
            retired=bool(raw.get("retired", False)),
        )


@dataclass(frozen=True, slots=True)
class KeySlotSummary:
    """A display-safe view of a key slot."""

    id: str
    generation: int
    key_id: str
    iterations: int
    retired: bool
    created_sequence: int
    fingerprint: str

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "generation": self.generation,
            "key_id": self.key_id,
            "iterations": self.iterations,
            "retired": self.retired,
            "created_sequence": self.created_sequence,
            "fingerprint": self.fingerprint,
        }


@dataclass(frozen=True, slots=True)
class SealedRecord:
    """A named payload sealed with a data key and tracked by revision."""

    id: str
    name: str
    key_id: str
    envelope: SealedEnvelope
    created_sequence: int
    updated_sequence: int
    revision: int = 1

    def __post_init__(self) -> None:
        if not _ID_PATTERN.match(self.id):
            raise ValueError(f"Invalid record id: {self.id}")
        if not _NAME_PATTERN.match(self.name):
            raise ValueError(f"Invalid record name: {self.name}")
        if not _ID_PATTERN.match(self.key_id):
            raise ValueError(f"Invalid record key id: {self.key_id}")
        if not isinstance(self.envelope, SealedEnvelope):
            raise ValueError("Record requires a sealed envelope")
        if self.created_sequence < 1 or self.updated_sequence < self.created_sequence:
            raise ValueError("Record sequences must be monotonic")
        if self.revision < 1:
            raise ValueError("Record revision must be positive")

    @property
    def size_bytes(self) -> int:
        """Return the sealed payload size in bytes."""
        return len(self.envelope.ciphertext)

    def summary(self) -> SealedRecordSummary:
        """Return a display-safe summary."""
        return SealedRecordSummary(
            id=self.id,
            name=self.name,
            key_id=self.key_id,
            revision=self.revision,
            created_sequence=self.created_sequence,
            updated_sequence=self.updated_sequence,
            envelope_fingerprint=self.envelope.fingerprint,
            size_bytes=self.size_bytes,
        )

    def with_revision(self, envelope: SealedEnvelope, sequence: int) -> SealedRecord:
        """Return a new revision that keeps the identifier and name."""
        return SealedRecord(
            id=self.id,
            name=self.name,
            key_id=self.key_id,
            envelope=envelope,
            created_sequence=self.created_sequence,
            updated_sequence=sequence,
            revision=self.revision + 1,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "name": self.name,
            "key_id": self.key_id,
            "envelope": self.envelope.as_dict(),
            "created_sequence": self.created_sequence,
            "updated_sequence": self.updated_sequence,
            "revision": self.revision,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> SealedRecord:
        """Rebuild a record from a snapshot mapping."""
        return cls(
            id=str(raw["id"]),
            name=str(raw["name"]),
            key_id=str(raw["key_id"]),
            envelope=SealedEnvelope.from_dict(raw["envelope"]),
            created_sequence=int(str(raw["created_sequence"])),
            updated_sequence=int(str(raw["updated_sequence"])),
            revision=int(str(raw.get("revision", 1))),
        )


@dataclass(frozen=True, slots=True)
class SealedRecordSummary:
    """A display-safe view of a sealed record."""

    id: str
    name: str
    key_id: str
    revision: int
    created_sequence: int
    updated_sequence: int
    envelope_fingerprint: str
    size_bytes: int

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "name": self.name,
            "key_id": self.key_id,
            "revision": self.revision,
            "created_sequence": self.created_sequence,
            "updated_sequence": self.updated_sequence,
            "envelope_fingerprint": self.envelope_fingerprint,
            "size_bytes": self.size_bytes,
        }


@dataclass(frozen=True, slots=True)
class RecoveryRecord:
    """A stored, hashed recovery code; the plaintext exists only once."""

    id: str
    digest: str
    sequence: int
    consumed: bool = False
    consumed_sequence: int | None = None

    def __post_init__(self) -> None:
        if not _ID_PATTERN.match(self.id):
            raise ValueError(f"Invalid recovery record id: {self.id}")
        if not _HEX_DIGEST.match(self.digest):
            raise ValueError("Recovery digest must be 64 lowercase hex characters")
        if self.sequence < 1:
            raise ValueError("Recovery sequence must be positive")
        if self.consumed:
            if self.consumed_sequence is None or self.consumed_sequence <= self.sequence:
                raise ValueError("Consumed codes require a later sequence")
        elif self.consumed_sequence is not None:
            raise ValueError("Unconsumed codes cannot carry a consumption sequence")

    def consume(self, sequence: int) -> RecoveryRecord:
        """Return a consumed copy, refusing double use."""
        if self.consumed:
            raise ValueError("Recovery code was already consumed")
        if sequence <= self.sequence:
            raise ValueError("Consumption sequence must follow issuance")
        return RecoveryRecord(
            id=self.id,
            digest=self.digest,
            sequence=self.sequence,
            consumed=True,
            consumed_sequence=sequence,
        )

    def summary(self) -> RecoverySummary:
        """Return a display-safe summary that never includes the digest."""
        return RecoverySummary(
            id=self.id,
            sequence=self.sequence,
            consumed=self.consumed,
            consumed_sequence=self.consumed_sequence,
            digest_hint=self.digest[:12],
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation including the stored digest."""
        return {
            "id": self.id,
            "digest": self.digest,
            "sequence": self.sequence,
            "consumed": self.consumed,
            "consumed_sequence": self.consumed_sequence,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> RecoveryRecord:
        """Rebuild a recovery record from a snapshot mapping."""
        consumed_sequence = raw.get("consumed_sequence")
        return cls(
            id=str(raw["id"]),
            digest=str(raw["digest"]),
            sequence=int(str(raw["sequence"])),
            consumed=bool(raw.get("consumed", False)),
            consumed_sequence=(None if consumed_sequence is None else int(str(consumed_sequence))),
        )


@dataclass(frozen=True, slots=True)
class RecoverySummary:
    """A display-safe view of a stored recovery code."""

    id: str
    sequence: int
    consumed: bool
    consumed_sequence: int | None
    digest_hint: str

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "sequence": self.sequence,
            "consumed": self.consumed,
            "consumed_sequence": self.consumed_sequence,
            "digest_hint": self.digest_hint,
        }


@dataclass(frozen=True, slots=True)
class RecoveryIssue:
    """The one-time plaintext codes plus their stored summaries."""

    codes: tuple[str, ...]
    summaries: tuple[RecoverySummary, ...]
    first_sequence: int
    last_sequence: int

    def __post_init__(self) -> None:
        if not self.codes or len(self.codes) != len(self.summaries):
            raise ValueError("Recovery issue requires one summary per code")
        if self.first_sequence < 1 or self.last_sequence < self.first_sequence:
            raise ValueError("Recovery issue sequences are invalid")

    @property
    def count(self) -> int:
        """Return how many codes were issued."""
        return len(self.codes)

    def as_dict(self, *, include_codes: bool = True) -> dict[str, object]:
        """Return a JSON-safe representation; codes are shown once by default."""
        payload: dict[str, object] = {
            "count": self.count,
            "first_sequence": self.first_sequence,
            "last_sequence": self.last_sequence,
            "summaries": [summary.as_dict() for summary in self.summaries],
        }
        if include_codes:
            payload["codes"] = list(self.codes)
        return payload


@dataclass(frozen=True, slots=True)
class RecoveryOutcome:
    """Result of consuming one recovery code."""

    status: RecoveryStatus
    record_id: str = ""
    remaining: int = 0
    message: str = ""

    @property
    def accepted(self) -> bool:
        """Return whether the code was accepted exactly once."""
        return self.status is RecoveryStatus.CONSUMED

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "status": self.status.value,
            "record_id": self.record_id,
            "remaining": self.remaining,
            "message": self.message,
        }


@dataclass(frozen=True, slots=True)
class ScanFinding:
    """One detected secret span with a redacted preview.

    ``preview`` is always derived through :func:`mask_secret`; the original
    secret text is never stored on the finding, so serializing a finding cannot
    leak the match.
    """

    rule_id: str
    kind: SecretKind
    confidence: Confidence
    start: int
    end: int
    line: int
    preview: str

    def __post_init__(self) -> None:
        if not self.rule_id:
            raise ValueError("Scan finding requires a rule id")
        if self.start < 0 or self.end <= self.start:
            raise ValueError("Scan finding span is invalid")
        if self.line < 1:
            raise ValueError("Scan finding line must be positive")
        if not self.preview:
            raise ValueError("Scan finding requires a redacted preview")

    @property
    def length(self) -> int:
        """Return the span length in characters."""
        return self.end - self.start

    def overlaps(self, other: ScanFinding) -> bool:
        """Return whether two findings share at least one character."""
        return self.start < other.end and other.start < self.end

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "rule_id": self.rule_id,
            "kind": self.kind.value,
            "confidence": self.confidence.value,
            "start": self.start,
            "end": self.end,
            "line": self.line,
            "preview": self.preview,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ScanFinding:
        """Rebuild a finding from a wire mapping."""
        return cls(
            rule_id=str(raw["rule_id"]),
            kind=SecretKind.parse(str(raw["kind"])),
            confidence=Confidence.parse(str(raw["confidence"])),
            start=int(str(raw["start"])),
            end=int(str(raw["end"])),
            line=int(str(raw["line"])),
            preview=str(raw["preview"]),
        )


@dataclass(frozen=True, slots=True)
class ScanSummary:
    """Deterministic aggregate counts for a scan."""

    total: int = 0
    by_kind: Mapping[str, int] = field(default_factory=dict)
    by_confidence: Mapping[str, int] = field(default_factory=dict)
    highest: Confidence = Confidence.LOW

    def __post_init__(self) -> None:
        if self.total < 0:
            raise ValueError("Scan total cannot be negative")
        object.__setattr__(self, "by_kind", dict(self.by_kind))
        object.__setattr__(self, "by_confidence", dict(self.by_confidence))
        object.__setattr__(self, "highest", Confidence.parse(self.highest))

    @property
    def clean(self) -> bool:
        """Return whether nothing was detected."""
        return self.total == 0

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "total": self.total,
            "by_kind": dict(sorted(self.by_kind.items())),
            "by_confidence": dict(sorted(self.by_confidence.items())),
            "highest": self.highest.value,
        }


@dataclass(frozen=True, slots=True)
class ScanResult:
    """Findings plus their summary and a fully redacted preview."""

    findings: tuple[ScanFinding, ...]
    summary: ScanSummary
    redacted_preview: str
    text_length: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "findings", tuple(self.findings))
        if self.text_length < 0:
            raise ValueError("Scan text length cannot be negative")

    @property
    def clean(self) -> bool:
        """Return whether nothing was detected."""
        return self.summary.clean

    def by_kind(self, kind: SecretKind | str) -> tuple[ScanFinding, ...]:
        """Return findings of one kind."""
        resolved = SecretKind.parse(kind)
        return tuple(finding for finding in self.findings if finding.kind is resolved)

    def highest(self) -> Confidence:
        """Return the strongest confidence found."""
        return self.summary.highest

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "findings": [finding.as_dict() for finding in self.findings],
            "summary": self.summary.as_dict(),
            "redacted_preview": self.redacted_preview,
            "text_length": self.text_length,
        }


@dataclass(frozen=True, slots=True)
class RedactionSpan:
    """One replaced span inside a redacted text."""

    start: int
    end: int
    rule_id: str
    replacement: str
    original_length: int

    def __post_init__(self) -> None:
        if self.start < 0 or self.end <= self.start:
            raise ValueError("Redaction span is invalid")
        if self.original_length != self.end - self.start:
            raise ValueError("Redaction span length is inconsistent")
        if not self.rule_id or not self.replacement:
            raise ValueError("Redaction span requires a rule and replacement")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "start": self.start,
            "end": self.end,
            "rule_id": self.rule_id,
            "replacement": self.replacement,
            "original_length": self.original_length,
        }


@dataclass(frozen=True, slots=True)
class RedactionResult:
    """A redacted text, the spans that were replaced, and per-rule counts."""

    text: str
    spans: tuple[RedactionSpan, ...]
    counts: Mapping[str, int]

    def __post_init__(self) -> None:
        object.__setattr__(self, "spans", tuple(self.spans))
        object.__setattr__(self, "counts", dict(self.counts))
        if not isinstance(self.text, str):
            raise ValueError("Redacted text must be a string")

    @property
    def replacements(self) -> int:
        """Return the number of replaced spans."""
        return len(self.spans)

    @property
    def changed(self) -> bool:
        """Return whether anything was replaced."""
        return bool(self.spans)

    def as_dict(self, *, include_text: bool = True) -> dict[str, object]:
        """Return a JSON-safe representation."""
        payload: dict[str, object] = {
            "spans": [span.as_dict() for span in self.spans],
            "counts": dict(sorted(self.counts.items())),
            "replacements": self.replacements,
        }
        if include_text:
            payload["text"] = self.text
        return payload


@dataclass(frozen=True, slots=True)
class PrivacyPolicy:
    """Capability grants for each privacy mode."""

    normal: frozenset[PrivacyCapability] = field(
        default_factory=lambda: frozenset(PrivacyCapability)
    )
    redacted: frozenset[PrivacyCapability] = field(
        default_factory=lambda: frozenset(
            {
                PrivacyCapability.WRITE_SECRET,
                PrivacyCapability.LIST_SECRET,
                PrivacyCapability.SCAN,
                PrivacyCapability.REDACT,
                PrivacyCapability.ROTATE_KEY,
                PrivacyCapability.MANAGE_RECOVERY,
                PrivacyCapability.CHANGE_MODE,
                PrivacyCapability.VIEW_AUDIT,
                PrivacyCapability.EXPORT,
            }
        )
    )
    locked: frozenset[PrivacyCapability] = field(
        default_factory=lambda: frozenset(
            {
                PrivacyCapability.CHANGE_MODE,
                PrivacyCapability.VIEW_AUDIT,
            }
        )
    )

    def __post_init__(self) -> None:
        for name in ("normal", "redacted", "locked"):
            value = getattr(self, name)
            resolved = frozenset(PrivacyCapability.parse(item) for item in value)
            object.__setattr__(self, name, resolved)

    @classmethod
    def default(cls) -> PrivacyPolicy:
        """Return the built-in policy."""
        return cls()

    def capabilities_for(self, mode: PrivacyMode | str) -> frozenset[PrivacyCapability]:
        """Return the capability set granted in a mode."""
        resolved = PrivacyMode.parse(mode)
        if resolved is PrivacyMode.NORMAL:
            return self.normal
        if resolved is PrivacyMode.REDACTED:
            return self.redacted
        return self.locked

    def allows(self, mode: PrivacyMode | str, capability: PrivacyCapability | str) -> bool:
        """Return whether a mode grants a capability."""
        return PrivacyCapability.parse(capability) in self.capabilities_for(mode)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""

        def render(values: frozenset[PrivacyCapability]) -> list[str]:
            return sorted(item.value for item in values)

        return {
            "normal": render(self.normal),
            "redacted": render(self.redacted),
            "locked": render(self.locked),
        }


@dataclass(frozen=True, slots=True)
class PrivacyState:
    """The active privacy mode plus its derived capability set."""

    mode: PrivacyMode = PrivacyMode.NORMAL
    capabilities: frozenset[PrivacyCapability] = field(
        default_factory=lambda: frozenset(PrivacyCapability)
    )
    revision: int = 0
    reason: str = ""
    since_sequence: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "mode", PrivacyMode.parse(self.mode))
        object.__setattr__(
            self,
            "capabilities",
            frozenset(PrivacyCapability.parse(item) for item in self.capabilities),
        )
        if self.revision < 0:
            raise ValueError("Privacy revision cannot be negative")
        if self.since_sequence < 0:
            raise ValueError("Privacy sequence cannot be negative")
        if len(self.reason) > MAX_AUDIT_VALUE:
            raise ValueError(f"Privacy reason exceeds {MAX_AUDIT_VALUE} characters")

    @classmethod
    def for_mode(
        cls,
        mode: PrivacyMode | str,
        policy: PrivacyPolicy,
        *,
        revision: int = 0,
        reason: str = "",
        since_sequence: int = 0,
    ) -> PrivacyState:
        """Build a state with capabilities derived from a policy."""
        resolved = PrivacyMode.parse(mode)
        return cls(
            mode=resolved,
            capabilities=policy.capabilities_for(resolved),
            revision=revision,
            reason=reason,
            since_sequence=since_sequence,
        )

    @property
    def locked(self) -> bool:
        """Return whether secrets are fully locked."""
        return self.mode is PrivacyMode.LOCKED

    @property
    def redacted(self) -> bool:
        """Return whether plaintext reads are masked."""
        return self.mode is PrivacyMode.REDACTED

    def allows(self, capability: PrivacyCapability | str) -> bool:
        """Return whether the state grants a capability."""
        return PrivacyCapability.parse(capability) in self.capabilities

    def require(self, capability: PrivacyCapability | str) -> None:
        """Raise when a capability is not granted."""
        resolved = PrivacyCapability.parse(capability)
        if resolved not in self.capabilities:
            from redscribe.v6.security.errors import CapabilityDeniedError

            raise CapabilityDeniedError(
                f"Privacy mode '{self.mode.value}' does not allow '{resolved.value}'",
                details={"mode": self.mode.value, "capability": resolved.value},
            )

    def transition(
        self,
        mode: PrivacyMode | str,
        policy: PrivacyPolicy,
        *,
        reason: str = "",
        sequence: int = 0,
    ) -> PrivacyState:
        """Return the next state with a bumped revision."""
        return PrivacyState.for_mode(
            mode,
            policy,
            revision=self.revision + 1,
            reason=reason,
            since_sequence=sequence,
        )

    def capability_names(self) -> tuple[str, ...]:
        """Return sorted capability wire values."""
        return tuple(sorted(item.value for item in self.capabilities))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "mode": self.mode.value,
            "capabilities": list(self.capability_names()),
            "revision": self.revision,
            "reason": self.reason,
            "since_sequence": self.since_sequence,
        }


@dataclass(frozen=True, slots=True)
class SecretAccess:
    """Outcome of opening a sealed record, possibly masked by policy."""

    record_id: str
    name: str
    value: str
    redacted: bool
    mode: PrivacyMode

    def __post_init__(self) -> None:
        object.__setattr__(self, "mode", PrivacyMode.parse(self.mode))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "record_id": self.record_id,
            "name": self.name,
            "value": self.value,
            "redacted": self.redacted,
            "mode": self.mode.value,
        }


@dataclass(frozen=True, slots=True)
class RotationResult:
    """Summary of a key rotation that re-wrapped data keys only."""

    key_id: str
    old_slot: str
    new_slot: str
    generation: int
    rewrapped_keys: int
    records_untouched: int
    audit_sequence: int

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "key_id": self.key_id,
            "old_slot": self.old_slot,
            "new_slot": self.new_slot,
            "generation": self.generation,
            "rewrapped_keys": self.rewrapped_keys,
            "records_untouched": self.records_untouched,
            "audit_sequence": self.audit_sequence,
        }


@dataclass(frozen=True, slots=True)
class PrivacyPosture:
    """A deterministic snapshot of the security layer's posture."""

    mode: PrivacyMode
    capabilities: tuple[str, ...]
    locked: bool
    slots: int
    active_generation: int
    records: int
    recovery_issued: int
    recovery_available: int
    audit_events: int
    audit_head: str
    checksum: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "mode", PrivacyMode.parse(self.mode))
        object.__setattr__(self, "capabilities", tuple(sorted(self.capabilities)))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "mode": self.mode.value,
            "capabilities": list(self.capabilities),
            "locked": self.locked,
            "slots": self.slots,
            "active_generation": self.active_generation,
            "records": self.records,
            "recovery_issued": self.recovery_issued,
            "recovery_available": self.recovery_available,
            "audit_events": self.audit_events,
            "audit_head": self.audit_head,
            "checksum": self.checksum,
        }


def severity_for_confidence(confidence: Confidence | str) -> Severity:
    """Map detector confidence onto the shared severity scale."""
    resolved = Confidence.parse(confidence)
    if resolved is Confidence.HIGH:
        return Severity.ERROR
    if resolved is Confidence.MEDIUM:
        return Severity.WARNING
    return Severity.INFO


def highest_confidence(values: Iterable[Confidence | str]) -> Confidence:
    """Return the strongest confidence in a collection."""
    best = Confidence.LOW
    for value in values:
        candidate = Confidence.parse(value)
        if candidate.rank > best.rank:
            best = candidate
    return best


def count_by(values: Iterable[str]) -> dict[str, int]:
    """Count occurrences of strings into a sorted mapping."""
    counts: dict[str, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items()))


def line_of(text: str, offset: int) -> int:
    """Return the one-based line number of a character offset."""
    if offset < 0 or offset > len(text):
        raise ValueError("Offset is outside the text")
    return text.count("\n", 0, offset) + 1


def issue(code: str, message: str, path: str = "") -> ValidationIssue:
    """Build one structured validation issue."""
    return ValidationIssue(code=code, message=message, path=path)


def require_text(value: object, label: str, *, maximum: int = MAX_AUDIT_VALUE) -> str:
    """Validate and return bounded text."""
    if not isinstance(value, str):
        raise ValueError(f"{label} must be text")
    if len(value) > maximum:
        raise ValueError(f"{label} exceeds {maximum} characters")
    return value
