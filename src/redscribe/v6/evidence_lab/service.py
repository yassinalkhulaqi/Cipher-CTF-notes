"""Domain service for evidence inspection, custody and bundle comparison.

The service is a pure function library wrapped in a small class: every method
is deterministic for the same input, never touches the clock or the filesystem,
and raises :class:`EvidenceError` carrying structured validation issues.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from redscribe.v6.evidence_lab.types import (
    DEFAULT_ENTROPY_WINDOW,
    DEFAULT_PREVIEW,
    DEFAULT_ROW_WIDTH,
    DEFAULT_SECRET_RULES,
    DEFAULT_STRING_MIN,
    MAX_ENTROPY_WINDOWS,
    MAX_HEX_BYTES,
    MAX_PREVIEW,
    MAX_STRINGS,
    BundleDiff,
    BundleItem,
    ByteRange,
    DigestSet,
    EntropyReport,
    EntropyWindow,
    EvidenceBundle,
    EvidenceInspection,
    EvidenceKind,
    HexDump,
    HexRow,
    ItemChange,
    MagicMatch,
    RedactionHit,
    SecretRule,
    StringHit,
    ValidationIssue,
    canonical_json,
    sha256_hex,
)
from redscribe.v6.evidence_lab.validation import (
    CODE_INVALID_VALUE,
    ValidationReport,
    validate_byte_range,
    validate_entropy_options,
    validate_preview_options,
    validate_row_width,
    validate_secret_rules,
    validate_strings_options,
)

MAX_VALUE_LENGTH = 16 * 1024 * 1024  # 16 MiB of in-memory evidence per call

SIGNATURES: tuple[tuple[EvidenceKind, bytes, int, str], ...] = (
    (EvidenceKind.PNG, b"\x89PNG\r\n\x1a\n", 0, "PNG image header"),
    (EvidenceKind.JPEG, b"\xff\xd8\xff", 0, "JPEG start of image"),
    (EvidenceKind.PDF, b"%PDF-", 0, "PDF document header"),
    (EvidenceKind.ELF, b"\x7fELF", 0, "ELF executable"),
    (EvidenceKind.ZIP, b"PK\x03\x04", 0, "ZIP local file header"),
    (EvidenceKind.ZIP, b"PK\x05\x06", 0, "ZIP end of central directory"),
    (EvidenceKind.ZIP, b"PK\x07\x08", 0, "ZIP spanned archive"),
    (EvidenceKind.GZIP, b"\x1f\x8b\x08", 0, "GZIP stream"),
    (EvidenceKind.SQLITE, b"SQLite format 3\x00", 0, "SQLite database"),
)

PE_MAGIC = b"MZ"
PE_HEADER = b"PE\x00\x00"
TEXT_PRINTABLE_MIN = 0.85


class EvidenceError(RuntimeError):
    """A structured evidence lab failure with validation issues."""

    def __init__(
        self,
        code: str,
        message: str,
        issues: Iterable[ValidationIssue] = (),
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.issues = tuple(issues)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe error body."""
        return {
            "code": self.code,
            "message": self.message,
            "issues": [issue.as_dict() for issue in self.issues],
        }


def _raise_for(report: ValidationReport, code: str = "invalid_request") -> None:
    """Raise an ``EvidenceError`` when a report contains errors."""
    errors = report.errors
    if errors:
        raise EvidenceError(code, errors[0].message, errors)


def _check_bytes(data: object, label: str = "data") -> bytes:
    """Coerce a bytes-like value and enforce the size ceiling."""
    if isinstance(data, bytes):
        payload = data
    elif isinstance(data, (bytearray, memoryview)):
        payload = bytes(data)
    elif isinstance(data, str):
        payload = data.encode("utf-8")
    else:
        raise EvidenceError(
            CODE_INVALID_VALUE,
            f"{label} must be bytes, bytearray, memoryview or text",
        )
    if len(payload) > MAX_VALUE_LENGTH:
        raise EvidenceError(
            CODE_INVALID_VALUE,
            f"{label} exceeds the {MAX_VALUE_LENGTH}-byte inspection limit",
        )
    return payload


def shannon_entropy(data: bytes) -> float:
    """Return Shannon entropy in bits per byte (0 for empty input)."""
    if not data:
        return 0.0
    counts = [0] * 256
    for value in data:
        counts[value] += 1
    total = len(data)
    result = 0.0
    for count in counts:
        if count:
            probability = count / total
            result -= probability * math.log2(probability)
    return result


def printable_ratio(data: bytes) -> float:
    """Return the fraction of bytes that are printable ASCII or whitespace."""
    if not data:
        return 0.0
    printable = sum(1 for value in data if 32 <= value <= 126 or value in (9, 10, 13))
    return printable / len(data)


def decode_preview(data: bytes, limit: int = DEFAULT_PREVIEW) -> str:
    """Render bytes as readable text with ``\\xNN`` escapes for binary data."""
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= MAX_PREVIEW:
        raise EvidenceError(
            CODE_INVALID_VALUE,
            f"Preview limit must be between 1 and {MAX_PREVIEW}",
        )
    chunk = data[:limit]
    parts: list[str] = []
    for value in chunk:
        if value == 9:
            parts.append("\\t")
        elif value == 10:
            parts.append("\\n")
        elif value == 13:
            parts.append("\\r")
        elif 32 <= value <= 126:
            parts.append(chr(value))
        else:
            parts.append(f"\\x{value:02x}")
    if len(data) > limit:
        parts.append("...")
    return "".join(parts)


@dataclass(frozen=True, slots=True)
class InspectionOptions:
    """The validated options accepted by :meth:`EvidenceService.inspect`."""

    name: str = "evidence"
    offset: int = 0
    length: int | None = None
    width: int = DEFAULT_ROW_WIDTH
    string_min: int = DEFAULT_STRING_MIN
    max_strings: int = MAX_STRINGS
    encoding: str = "ascii"
    entropy_window: int = DEFAULT_ENTROPY_WINDOW
    preview_limit: int = DEFAULT_PREVIEW
    rules: tuple[SecretRule, ...] = DEFAULT_SECRET_RULES

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Inspection name cannot be blank")
        if not isinstance(self.offset, int) or isinstance(self.offset, bool) or self.offset < 0:
            raise ValueError("Inspection offset must be a non-negative integer")
        if self.length is not None and (
            not isinstance(self.length, int) or isinstance(self.length, bool) or self.length < 0
        ):
            raise ValueError("Inspection length must be a non-negative integer or None")
        report = ValidationReport()
        report.merge(validate_row_width(self.width))
        report.merge(validate_strings_options(self.string_min, self.max_strings, self.encoding))
        report.merge(validate_entropy_options(self.entropy_window))
        report.merge(validate_preview_options(self.preview_limit))
        report.merge(validate_secret_rules([rule.as_dict() for rule in self.rules]))
        if not report.ok:
            first = report.first_error()
            raise ValueError(first.message if first is not None else "Invalid options")

    def with_range(self, offset: int, length: int | None) -> InspectionOptions:
        """Return a copy with a different byte range."""
        return InspectionOptions(
            name=self.name,
            offset=offset,
            length=length,
            width=self.width,
            string_min=self.string_min,
            max_strings=self.max_strings,
            encoding=self.encoding,
            entropy_window=self.entropy_window,
            preview_limit=self.preview_limit,
            rules=self.rules,
        )


class EvidenceService:
    """Deterministic binary inspection and manifest helpers."""

    def __init__(self, rules: Sequence[SecretRule] = DEFAULT_SECRET_RULES) -> None:
        self._rules: tuple[SecretRule, ...] = tuple(rules)
        report = validate_secret_rules([rule.as_dict() for rule in self._rules])
        _raise_for(report, "invalid_rules")

    @property
    def rules(self) -> tuple[SecretRule, ...]:
        """Return the active redaction rules."""
        return self._rules

    def hex_dump(
        self,
        data: bytes,
        offset: int = 0,
        length: int | None = None,
        width: int = DEFAULT_ROW_WIDTH,
    ) -> HexDump:
        """Render a 16-byte-row hex dump with offsets and an ASCII gutter."""
        payload = _check_bytes(data)
        report = ValidationReport()
        report.merge(validate_byte_range(offset, length, len(payload)))
        report.merge(validate_row_width(width))
        _raise_for(report, "invalid_range")
        window = ByteRange(offset=offset, length=length).clamped(len(payload))
        start, end = window.resolve(len(payload))
        end = min(end, start + MAX_HEX_BYTES)
        rows: list[HexRow] = []
        for row_start in range(start, end, width):
            chunk = payload[row_start : min(row_start + width, end)]
            if chunk:
                rows.append(HexRow(offset=row_start, data=chunk, width=width))
        return HexDump(rows=tuple(rows), total=len(payload), width=width, base_offset=start)

    def strings(
        self,
        data: bytes,
        min_length: int = DEFAULT_STRING_MIN,
        max_strings: int = MAX_STRINGS,
        encoding: str = "ascii",
    ) -> tuple[StringHit, ...]:
        """Extract printable runs with their byte offsets."""
        payload = _check_bytes(data)
        report = ValidationReport()
        report.merge(validate_strings_options(min_length, max_strings, encoding))
        _raise_for(report, "invalid_strings")
        hits: list[StringHit] = []
        run_start = -1
        run: list[int] = []

        def flush() -> None:
            nonlocal run_start, run
            if run_start >= 0 and len(run) >= min_length:
                raw = bytes(run)
                text = (
                    raw.decode("utf-8", errors="replace")
                    if encoding == "utf8"
                    else raw.decode("ascii")
                )
                hits.append(StringHit(offset=run_start, text=text, encoding=encoding))
            run_start = -1
            run = []

        for index, value in enumerate(payload):
            if 32 <= value <= 126 or (encoding == "utf8" and value >= 0x80):
                if run_start < 0:
                    run_start = index
                run.append(value)
            else:
                flush()
            if len(hits) >= max_strings:
                break
        if len(hits) < max_strings:
            flush()
        return tuple(hits[:max_strings])

    def entropy(
        self,
        data: bytes,
        window_size: int = DEFAULT_ENTROPY_WINDOW,
    ) -> EntropyReport:
        """Measure overall and per-window Shannon entropy."""
        payload = _check_bytes(data)
        report = validate_entropy_options(window_size)
        _raise_for(report, "invalid_entropy")
        windows: list[EntropyWindow] = []
        for start in range(0, len(payload), window_size):
            chunk = payload[start : start + window_size]
            windows.append(
                EntropyWindow(offset=start, length=len(chunk), entropy=shannon_entropy(chunk))
            )
            if len(windows) >= MAX_ENTROPY_WINDOWS:
                break
        return EntropyReport(
            size=len(payload),
            overall=shannon_entropy(payload),
            window_size=window_size,
            windows=tuple(windows),
        )

    def sniff(self, data: bytes, name: str = "") -> MagicMatch:
        """Match the buffer against the signature table."""
        payload = _check_bytes(data)
        for kind, magic, offset, description in SIGNATURES:
            if payload[offset : offset + len(magic)] == magic:
                return MagicMatch(
                    kind=kind,
                    signature=magic.hex(),
                    offset=offset,
                    description=description,
                )
        if payload.startswith(PE_MAGIC) and PE_HEADER in payload[:1024]:
            return MagicMatch(
                kind=EvidenceKind.PE,
                signature=PE_MAGIC.hex(),
                offset=0,
                description="PE executable",
            )
        if payload.startswith(PE_MAGIC):
            return MagicMatch(
                kind=EvidenceKind.PE,
                signature=PE_MAGIC.hex(),
                offset=0,
                description="DOS MZ stub",
            )
        if payload and printable_ratio(payload) >= TEXT_PRINTABLE_MIN:
            return MagicMatch(
                kind=EvidenceKind.TEXT,
                signature="text",
                offset=0,
                description=f"Printable text ({printable_ratio(payload):.0%} ASCII)",
            )
        suffix = f" ({name})" if name else ""
        return MagicMatch(
            kind=EvidenceKind.UNKNOWN,
            signature="unknown",
            offset=0,
            description=f"No known signature{suffix}",
        )

    def digest(self, data: bytes) -> DigestSet:
        """Compute MD5, SHA-1 and SHA-256 digests."""
        payload = _check_bytes(data)
        return DigestSet(
            sha256=hashlib.sha256(payload).hexdigest(),
            sha1=hashlib.sha1(payload).hexdigest(),
            md5=hashlib.md5(payload).hexdigest(),
            size=len(payload),
        )

    # -- redaction ------------------------------------------------------------

    def find_secrets(self, text: str) -> tuple[RedactionHit, ...]:
        """Locate secret-looking spans in a text preview."""
        if not isinstance(text, str):
            raise EvidenceError(CODE_INVALID_VALUE, "Preview must be a string")
        hits: list[RedactionHit] = []
        for rule in self._rules:
            for start, end in rule.matches(text):
                snippet = text[start:end]
                display = snippet if len(snippet) <= 48 else f"{snippet[:45]}..."
                hits.append(RedactionHit(rule=rule.name, start=start, end=end, preview=display))
        hits.sort(key=lambda hit: (hit.start, hit.end, hit.rule))
        return tuple(hits)

    def redact(self, text: str) -> str:
        """Apply every redaction rule to a text."""
        result = text
        for rule in self._rules:
            result = rule.redact(result)
        return result

    def preview(
        self,
        data: bytes,
        limit: int = DEFAULT_PREVIEW,
        redact: bool = True,
    ) -> tuple[str, tuple[RedactionHit, ...]]:
        """Render a preview and optionally redact secret-looking values."""
        payload = _check_bytes(data)
        report = validate_preview_options(limit)
        _raise_for(report, "invalid_preview")
        text = decode_preview(payload, limit)
        if not redact:
            return text, ()
        hits = self.find_secrets(text)
        return self.redact(text), hits

    # -- aggregates -----------------------------------------------------------

    def inspect(
        self,
        data: bytes,
        options: InspectionOptions | None = None,
    ) -> EvidenceInspection:
        """Run the full inspection pipeline over a buffer."""
        payload = _check_bytes(data)
        resolved = options or InspectionOptions()
        report = validate_byte_range(resolved.offset, resolved.length, len(payload), "range")
        _raise_for(report, "invalid_range")
        window = ByteRange(offset=resolved.offset, length=resolved.length).clamped(len(payload))
        selected = window.slice(payload)
        preview_text, redactions = self.preview(selected, resolved.preview_limit)
        return EvidenceInspection(
            name=resolved.name,
            size=len(payload),
            magic=self.sniff(payload, resolved.name),
            digests=self.digest(payload),
            entropy=self.entropy(payload, resolved.entropy_window),
            strings=self.strings(
                payload,
                min_length=resolved.string_min,
                max_strings=resolved.max_strings,
                encoding=resolved.encoding,
            ),
            hex_dump=self.hex_dump(
                payload,
                offset=window.offset,
                length=window.length,
                width=resolved.width,
            ),
            preview=preview_text,
            redactions=redactions,
        )

    # -- bundles --------------------------------------------------------------

    def make_item(
        self,
        name: str,
        data: bytes,
        kind: EvidenceKind | None = None,
    ) -> BundleItem:
        """Build a digest-backed bundle item from raw bytes."""
        payload = _check_bytes(data, name or "item")
        resolved = kind if kind is not None else self.sniff(payload, name).kind
        return BundleItem(
            name=name,
            digest=sha256_hex(payload),
            size=len(payload),
            kind=resolved,
        )

    def build_bundle(
        self,
        name: str,
        items: Mapping[str, bytes] | Sequence[BundleItem],
    ) -> EvidenceBundle:
        """Build a manifest from named buffers or prepared items."""
        if isinstance(items, Mapping):
            prepared = tuple(self.make_item(item_name, data) for item_name, data in items.items())
        else:
            prepared = tuple(items)
        try:
            return EvidenceBundle(name=name, items=prepared)
        except ValueError as error:
            raise EvidenceError(CODE_INVALID_VALUE, str(error)) from error

    def diff_bundles(self, before: EvidenceBundle, after: EvidenceBundle) -> BundleDiff:
        """Compare two bundles by item name."""
        before_map = {item.name: item for item in before.items}
        after_map = {item.name: item for item in after.items}
        added = tuple(after_map[name] for name in sorted(set(after_map) - set(before_map)))
        removed = tuple(before_map[name] for name in sorted(set(before_map) - set(after_map)))
        changed: list[ItemChange] = []
        for name in sorted(set(before_map) & set(after_map)):
            old = before_map[name]
            new = after_map[name]
            if old != new:
                changed.append(ItemChange(name=name, before=old, after=new))
        return BundleDiff(added=added, removed=removed, changed=tuple(changed))

    def custody_digest(self, data: bytes) -> str:
        """Return the SHA-256 digest recorded for an evidence buffer."""
        return sha256_hex(_check_bytes(data))


def create_service(rules: Sequence[SecretRule] = DEFAULT_SECRET_RULES) -> EvidenceService:
    """Build a service with the given redaction rules."""
    return EvidenceService(rules=rules)


def encode_source(data: bytes) -> dict[str, str]:
    """Encode bytes for JSON transport as hex and base64."""
    payload = _check_bytes(data)
    return {
        "hex": payload.hex(),
        "base64": base64.b64encode(payload).decode("ascii"),
        "sha256": sha256_hex(payload),
    }


def decode_source(raw: Mapping[str, object]) -> bytes:
    """Decode a transport mapping back into bytes."""
    if not isinstance(raw, Mapping):
        raise EvidenceError(CODE_INVALID_VALUE, "Source must be a mapping")
    data_value = raw.get("data")
    if isinstance(data_value, (bytes, bytearray, memoryview, str)):
        return _check_bytes(data_value)
    hex_value = raw.get("hex")
    if isinstance(hex_value, str):
        cleaned = hex_value.strip().replace(" ", "").replace("\n", "")
        if cleaned.startswith("0x"):
            cleaned = cleaned[2:]
        try:
            return bytes.fromhex(cleaned)
        except ValueError as error:
            raise EvidenceError(CODE_INVALID_VALUE, f"Invalid hex: {error}") from error
    base64_value = raw.get("base64")
    if isinstance(base64_value, str):
        try:
            return base64.b64decode(base64_value, validate=True)
        except (binascii.Error, ValueError) as error:
            raise EvidenceError(CODE_INVALID_VALUE, f"Invalid base64: {error}") from error
    text_value = raw.get("text")
    if isinstance(text_value, str):
        return text_value.encode("utf-8")
    raise EvidenceError(CODE_INVALID_VALUE, "Source requires data, hex, base64 or text")


def digest_text(value: object) -> str:
    """Return the SHA-256 of the canonical JSON form of a value."""
    return sha256_hex(canonical_json(value).encode("utf-8"))
