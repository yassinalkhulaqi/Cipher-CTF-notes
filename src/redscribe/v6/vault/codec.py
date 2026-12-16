"""Canonical JSON, document envelopes, compression, and blob framing.

The vault stores two different kinds of payloads.  Document objects are
self-describing JSON envelopes with a version, the schema version, a content
checksum, and the document body.  Blobs are opaque bytes wrapped in a JSON
envelope that optionally compresses the payload with zlib and always encodes it
with base64.  Both formats are deterministic: encoding the same value twice
produces byte-identical output.
"""

from __future__ import annotations

import base64
import binascii
import json
import zlib
from typing import Any

from .checksum import digest_bytes
from .types import (
    SCHEMA_VERSION,
    CompressionCodec,
    Document,
    RevisionChain,
    Snapshot,
    normalize_tags,
    validate_compression_codec,
    validate_kind,
)

DOCUMENT_ENVELOPE_VERSION = 1
BLOB_ENVELOPE_VERSION = 1
SNAPSHOT_ENVELOPE_VERSION = 1
BUNDLE_ENVELOPE_VERSION = 1
MAX_DECOMPRESSED_BYTES = 64 * 1024 * 1024
MAX_BLOB_BYTES = 32 * 1024 * 1024


class CodecError(ValueError):
    """Raised when a payload cannot be encoded or decoded."""


def canonical_json(data: Any) -> str:
    """Serialize ``data`` as deterministic compact JSON."""

    try:
        return json.dumps(
            data,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise CodecError(f"data is not canonical-json serializable: {exc}") from exc


def canonical_bytes(data: Any) -> bytes:
    """Serialize ``data`` as canonical UTF-8 JSON bytes."""

    return canonical_json(data).encode("utf-8")


def loads_json(raw: bytes | str) -> Any:
    """Parse JSON from bytes or text with a consistent error type."""

    try:
        text = raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw
    except UnicodeDecodeError as exc:
        raise CodecError(f"payload is not valid UTF-8: {exc}") from exc
    if not isinstance(text, str):
        raise TypeError("raw payload must be bytes or text")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise CodecError(f"invalid json payload: {exc}") from exc


def loads_json_object(raw: bytes | str, *, label: str = "payload") -> dict[str, Any]:
    """Parse JSON and require the top-level value to be an object."""

    value = loads_json(raw)
    if not isinstance(value, dict):
        raise CodecError(f"{label} must be a JSON object")
    return value


def document_payload(document: Document) -> dict[str, Any]:
    """Return the canonical document body used inside an envelope."""

    return {
        "version": DOCUMENT_ENVELOPE_VERSION,
        "schema": SCHEMA_VERSION,
        "document": document.as_dict(),
    }


def encode_document(document: Document) -> bytes:
    """Encode a document into a checksummed, versioned JSON envelope."""

    if not isinstance(document, Document):
        raise TypeError("document must be a Document")
    payload = document_payload(document)
    checksum = digest_bytes(canonical_bytes(payload))
    envelope = {
        "version": DOCUMENT_ENVELOPE_VERSION,
        "schema": SCHEMA_VERSION,
        "checksum": checksum,
        "document": document.as_dict(),
    }
    return canonical_bytes(envelope)


def decode_document(data: bytes | str) -> Document:
    """Decode and verify a document envelope."""

    payload = loads_json_object(data, label="document envelope")
    version = payload.get("version")
    if version != DOCUMENT_ENVELOPE_VERSION:
        raise CodecError(f"unsupported document envelope version: {version!r}")
    document_payload_raw = payload.get("document")
    if not isinstance(document_payload_raw, dict):
        raise CodecError("document envelope missing document object")
    checksum = payload.get("checksum")
    if not isinstance(checksum, str):
        raise CodecError("document envelope missing checksum")
    expected = digest_bytes(
        canonical_bytes(
            {
                "version": version,
                "schema": payload.get("schema", SCHEMA_VERSION),
                "document": document_payload_raw,
            }
        )
    )
    if checksum.strip().lower() != expected:
        raise CodecError("document envelope checksum mismatch")
    try:
        return document_from_dict(document_payload_raw)
    except (TypeError, ValueError) as exc:
        raise CodecError(str(exc)) from exc


def try_decode_document(data: bytes | str) -> Document | None:
    """Return a decoded document or ``None`` when decoding fails."""

    try:
        return decode_document(data)
    except (CodecError, TypeError, ValueError):
        return None


def document_from_dict(payload: dict[str, Any]) -> Document:
    """Build a :class:`Document` from a serialized mapping."""

    try:
        return Document.from_dict(payload)
    except (TypeError, ValueError) as exc:
        raise CodecError(str(exc)) from exc


def encode_document_dict(document: Document) -> dict[str, Any]:
    """Return a decoded document mapping without re-parsing JSON."""

    if not isinstance(document, Document):
        raise TypeError("document must be a Document")
    return document.as_dict()


def encode_revision_chain(chain: RevisionChain) -> bytes:
    """Encode a revision chain as a checksummed JSON envelope."""

    if not isinstance(chain, RevisionChain):
        raise TypeError("chain must be a RevisionChain")
    body = {
        "version": DOCUMENT_ENVELOPE_VERSION,
        "schema": SCHEMA_VERSION,
        "document_id": chain.document_id.as_dict(),
        "revisions": [revision.as_dict() for revision in chain.revisions],
    }
    checksum = digest_bytes(canonical_bytes(body))
    envelope = {
        "version": DOCUMENT_ENVELOPE_VERSION,
        "schema": SCHEMA_VERSION,
        "checksum": checksum,
        "chain": chain.as_dict(),
    }
    return canonical_bytes(envelope)


def decode_revision_chain(data: bytes | str) -> RevisionChain:
    """Decode and verify a revision chain envelope."""

    payload = loads_json_object(data, label="revision chain envelope")
    version = payload.get("version")
    if version != DOCUMENT_ENVELOPE_VERSION:
        raise CodecError(f"unsupported revision chain version: {version!r}")
    chain_raw = payload.get("chain")
    if not isinstance(chain_raw, dict):
        raise CodecError("revision chain envelope missing chain object")
    checksum = payload.get("checksum")
    if not isinstance(checksum, str):
        raise CodecError("revision chain envelope missing checksum")
    revisions_raw = chain_raw.get("revisions", [])
    expected_body = {
        "version": version,
        "schema": payload.get("schema", SCHEMA_VERSION),
        "document_id": chain_raw.get("document_id"),
        "revisions": revisions_raw,
    }
    if digest_bytes(canonical_bytes(expected_body)) != checksum.strip().lower():
        raise CodecError("revision chain envelope checksum mismatch")
    try:
        return RevisionChain.from_dict(chain_raw)
    except (TypeError, ValueError) as exc:
        raise CodecError(str(exc)) from exc


def snapshot_payload(snapshot: Snapshot) -> dict[str, Any]:
    """Return the canonical snapshot body used inside an envelope."""

    return {
        "version": SNAPSHOT_ENVELOPE_VERSION,
        "schema": SCHEMA_VERSION,
        "snapshot": snapshot.as_dict(),
    }


def encode_snapshot(snapshot: Snapshot) -> bytes:
    """Encode a snapshot into a checksummed JSON envelope."""

    if not isinstance(snapshot, Snapshot):
        raise TypeError("snapshot must be a Snapshot")
    payload = snapshot_payload(snapshot)
    checksum = digest_bytes(canonical_bytes(payload))
    envelope = {
        "version": SNAPSHOT_ENVELOPE_VERSION,
        "schema": SCHEMA_VERSION,
        "checksum": checksum,
        "snapshot": snapshot.as_dict(),
    }
    return canonical_bytes(envelope)


def decode_snapshot(data: bytes | str) -> Snapshot:
    """Decode and verify a snapshot envelope."""

    payload = loads_json_object(data, label="snapshot envelope")
    version = payload.get("version")
    if version != SNAPSHOT_ENVELOPE_VERSION:
        raise CodecError(f"unsupported snapshot envelope version: {version!r}")
    snapshot_raw = payload.get("snapshot")
    if not isinstance(snapshot_raw, dict):
        raise CodecError("snapshot envelope missing snapshot object")
    checksum = payload.get("checksum")
    if not isinstance(checksum, str):
        raise CodecError("snapshot envelope missing checksum")
    expected = digest_bytes(
        canonical_bytes(
            {
                "version": version,
                "schema": payload.get("schema", SCHEMA_VERSION),
                "snapshot": snapshot_raw,
            }
        )
    )
    if checksum.strip().lower() != expected:
        raise CodecError("snapshot envelope checksum mismatch")
    try:
        return Snapshot.from_dict(snapshot_raw)
    except (TypeError, ValueError) as exc:
        raise CodecError(str(exc)) from exc


def compress(
    data: bytes,
    codec: CompressionCodec | str = CompressionCodec.ZLIB,
    level: int = 6,
) -> bytes:
    """Compress ``data`` with the requested codec."""

    resolved = validate_compression_codec(codec)
    payload = bytes(data)
    if resolved is CompressionCodec.NONE:
        return payload
    if resolved is CompressionCodec.ZLIB:
        if isinstance(level, bool) or not isinstance(level, int):
            raise CodecError("zlib compression level must be an int")
        if not 0 <= level <= 9:
            raise CodecError("zlib compression level must be between 0 and 9")
        return zlib.compress(payload, level=level)
    raise CodecError(f"unsupported compression codec: {resolved}")


def decompress(
    data: bytes,
    codec: CompressionCodec | str = CompressionCodec.ZLIB,
    *,
    max_bytes: int | None = MAX_DECOMPRESSED_BYTES,
) -> bytes:
    """Decompress ``data`` with the requested codec and an optional size guard."""

    resolved = validate_compression_codec(codec)
    payload = bytes(data)
    if resolved is CompressionCodec.NONE:
        result = payload
    elif resolved is CompressionCodec.ZLIB:
        try:
            result = zlib.decompress(payload)
        except zlib.error as exc:
            raise CodecError(f"invalid zlib payload: {exc}") from exc
    else:
        raise CodecError(f"unsupported compression codec: {resolved}")
    if max_bytes is not None and len(result) > max_bytes:
        raise CodecError(f"decompressed payload exceeds {max_bytes} bytes")
    return result


def compression_ratio(original: int, compressed: int) -> float:
    """Return the compressed/original ratio, guarding against division by zero."""

    if original < 0 or compressed < 0:
        raise ValueError("sizes must be non-negative")
    if original == 0:
        return 1.0 if compressed == 0 else float("inf")
    return compressed / original


def encode_blob(
    data: bytes,
    codec: CompressionCodec | str = CompressionCodec.NONE,
    *,
    level: int = 6,
) -> str:
    """Encode opaque bytes as a checksummed base64 JSON blob."""

    raw = bytes(data)
    if len(raw) > MAX_BLOB_BYTES:
        raise CodecError(f"blob exceeds {MAX_BLOB_BYTES} bytes")
    resolved = validate_compression_codec(codec)
    compressed = compress(raw, codec=resolved, level=level)
    envelope = {
        "version": BLOB_ENVELOPE_VERSION,
        "codec": resolved.value,
        "checksum": digest_bytes(raw),
        "size": len(raw),
        "stored_size": len(compressed),
        "payload": base64.b64encode(compressed).decode("ascii"),
    }
    return canonical_json(envelope)


def decode_blob(payload: str) -> bytes:
    """Decode and verify a base64 JSON blob."""

    if not isinstance(payload, str):
        raise TypeError("blob payload must be a string")
    envelope = loads_json_object(payload, label="blob envelope")
    version = envelope.get("version")
    if version != BLOB_ENVELOPE_VERSION:
        raise CodecError(f"unsupported blob envelope version: {version!r}")
    codec_raw = envelope.get("codec", CompressionCodec.NONE.value)
    if not isinstance(codec_raw, str):
        raise CodecError("blob codec must be a string")
    codec = validate_compression_codec(codec_raw)
    payload_raw = envelope.get("payload")
    if not isinstance(payload_raw, str):
        raise CodecError("blob payload must be a string")
    try:
        compressed = base64.b64decode(payload_raw.encode("ascii"), validate=True)
    except (ValueError, binascii.Error) as exc:
        raise CodecError(f"invalid blob base64 payload: {exc}") from exc
    data = decompress(compressed, codec=codec)
    checksum = envelope.get("checksum")
    if not isinstance(checksum, str):
        raise CodecError("blob envelope missing checksum")
    if digest_bytes(data) != checksum.strip().lower():
        raise CodecError("blob checksum mismatch")
    size = envelope.get("size")
    if not isinstance(size, int) or isinstance(size, bool):
        raise CodecError("blob size must be an int")
    if size != len(data):
        raise CodecError("blob size mismatch")
    return data


def blob_metadata(payload: str) -> dict[str, Any]:
    """Return metadata from a blob envelope without materializing the payload."""

    envelope = loads_json_object(payload, label="blob envelope")
    version = envelope.get("version")
    if version != BLOB_ENVELOPE_VERSION:
        raise CodecError(f"unsupported blob envelope version: {version!r}")
    codec_raw = envelope.get("codec", CompressionCodec.NONE.value)
    if not isinstance(codec_raw, str):
        raise CodecError("blob codec must be a string")
    validate_compression_codec(codec_raw)
    checksum = envelope.get("checksum")
    size = envelope.get("size")
    if not isinstance(checksum, str):
        raise CodecError("blob envelope missing checksum")
    if not isinstance(size, int) or isinstance(size, bool):
        raise CodecError("blob size must be an int")
    return {
        "version": version,
        "codec": codec_raw,
        "checksum": checksum.strip().lower(),
        "size": size,
    }


def payload_size(data: bytes | str) -> int:
    """Return the UTF-8 payload size of bytes or text."""

    if isinstance(data, str):
        return len(data.encode("utf-8"))
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("data must be bytes or text")
    return len(bytes(data))


def encode_bundle(payload: dict[str, Any]) -> bytes:
    """Encode an export bundle with a version and checksum.

    Bundles are intentionally simple JSON documents so that they can be
    inspected with ordinary tools.  The checksum covers the canonicalized
    ``data`` member and allows importers to reject partially written bundles.
    """

    if not isinstance(payload, dict):
        raise TypeError("bundle payload must be a mapping")
    body = {
        "version": BUNDLE_ENVELOPE_VERSION,
        "schema": SCHEMA_VERSION,
        "data": payload,
    }
    checksum = digest_bytes(canonical_bytes(body))
    document = {
        "version": BUNDLE_ENVELOPE_VERSION,
        "schema": SCHEMA_VERSION,
        "checksum": checksum,
        "data": payload,
    }
    return canonical_bytes(document)


def decode_bundle(data: bytes | str) -> dict[str, Any]:
    """Decode and verify an export bundle."""

    envelope = loads_json_object(data, label="bundle envelope")
    version = envelope.get("version")
    if version != BUNDLE_ENVELOPE_VERSION:
        raise CodecError(f"unsupported bundle version: {version!r}")
    body = envelope.get("data")
    if not isinstance(body, dict):
        raise CodecError("bundle envelope missing data object")
    checksum = envelope.get("checksum")
    if not isinstance(checksum, str):
        raise CodecError("bundle envelope missing checksum")
    expected = digest_bytes(
        canonical_bytes(
            {
                "version": version,
                "schema": envelope.get("schema", SCHEMA_VERSION),
                "data": body,
            }
        )
    )
    if checksum.strip().lower() != expected:
        raise CodecError("bundle checksum mismatch")
    return body


def normalize_document_tags(tags: list[str] | tuple[str, ...] | None) -> tuple[str, ...]:
    """Normalize document tags using the shared type rules."""

    return normalize_tags(tags)


def ensure_document_kind(value: str) -> str:
    """Validate and return a document kind value."""

    return validate_kind(value).value
