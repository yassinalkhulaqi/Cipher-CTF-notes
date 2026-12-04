from __future__ import annotations

import pytest

from redscribe.v6.vault.codec import (
    CodecError,
    canonical_json,
    compress,
    decode_blob,
    decode_document,
    decompress,
    document_from_dict,
    encode_blob,
    encode_document,
    payload_size,
)
from redscribe.v6.vault.types import CompressionCodec, Document, DocumentId, DocumentKind


def sample_doc() -> Document:
    return Document(
        id=DocumentId(DocumentKind.NOTE, "n1"),
        kind=DocumentKind.NOTE,
        title="Title",
        body="hello",
        revision=1,
        checksum="abc123",
        size=5,
        created_tick=1,
        updated_tick=2,
        tags=("t1",),
    )


def test_canonical_json_is_stable() -> None:
    a = {"b": 1, "a": 2}
    b = {"a": 2, "b": 1}
    assert canonical_json(a) == canonical_json(b)
    assert canonical_json(a) == '{"a":2,"b":1}'


def test_document_roundtrip() -> None:
    doc = sample_doc()
    raw = encode_document(doc)
    decoded = decode_document(raw)
    assert decoded == doc
    assert decode_document(raw.decode("utf-8")) == doc


def test_document_from_dict_and_errors() -> None:
    payload = sample_doc().as_dict()
    assert document_from_dict(payload).id.value == "n1"
    with pytest.raises(CodecError):
        decode_document(b"not json")
    with pytest.raises(CodecError):
        decode_document('{"version":999,"document":{}}')
    bad = payload.copy()
    bad["title"] = 1
    with pytest.raises(CodecError):
        document_from_dict(bad)


def test_compress_decompress_and_blob() -> None:
    data = b"hello world" * 10
    compressed = compress(data, CompressionCodec.ZLIB)
    assert decompress(compressed, "zlib") == data
    assert decompress(compress(data, "none"), "none") == data
    blob = encode_blob(data, CompressionCodec.ZLIB)
    assert decode_blob(blob) == data
    with pytest.raises(CodecError):
        decode_blob("not json")
    with pytest.raises(CodecError):
        decompress(b"bad", "zlib")


def test_payload_size() -> None:
    assert payload_size("abc") == 3
    assert payload_size(b"abcd") == 4
