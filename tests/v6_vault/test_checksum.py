from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pytest

from redscribe.v6.vault.checksum import (
    algorithm_for_name,
    chunk_ranges,
    constant_time_compare,
    digest_bytes,
    digest_file,
    digest_stream,
    digest_text,
    hex_digest,
    is_supported_algorithm,
    multi_digest,
    verify_bytes,
    verify_file,
)
from redscribe.v6.vault.types import ChecksumAlgorithm


def test_digest_bytes_text_and_hex() -> None:
    data = b"hello"
    assert digest_bytes(data) == digest_bytes(data)
    assert digest_text("hello") == digest_bytes(data)
    assert hex_digest("hello") == digest_text("hello")
    assert hex_digest(data, ChecksumAlgorithm.SHA1) == digest_bytes(data, "sha1")


def test_digest_stream_and_file(tmp_path: Path) -> None:
    p = tmp_path / "f.bin"
    p.write_bytes(b"abcdef")
    assert digest_stream(BytesIO(b"abcdef")) == digest_bytes(b"abcdef")
    assert digest_file(p) == digest_bytes(b"abcdef")
    assert digest_file(p, algorithm="blake2b") == digest_bytes(b"abcdef", "blake2b")


def test_verify_and_constant_time_compare(tmp_path: Path) -> None:
    p = tmp_path / "f.txt"
    p.write_text("payload", encoding="utf-8")
    expected = digest_file(p)
    assert verify_file(p, expected)
    assert verify_bytes(b"payload", digest_bytes(b"payload"))
    assert constant_time_compare("ABC", "abc")
    assert not constant_time_compare("abc", "abd")


def test_chunk_ranges_and_multi() -> None:
    assert chunk_ranges(10, 4) == [(0, 4), (4, 8), (8, 10)]
    assert chunk_ranges(0, 4) == []
    with pytest.raises(ValueError):
        chunk_ranges(1, 0)
    digests = multi_digest(b"x")
    assert set(digests) == {"sha256", "sha1", "blake2b"}


def test_algorithm_helpers() -> None:
    assert algorithm_for_name("sha256") is ChecksumAlgorithm.SHA256
    assert is_supported_algorithm("sha1")
    assert not is_supported_algorithm("md5")
    with pytest.raises(ValueError):
        algorithm_for_name("md5")
