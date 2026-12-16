"""Streaming content digests and verification helpers.

All vault object payloads are content addressed.  This module centralizes the
hashing rules so that the storage engine, the codec layer, and the integrity
scanner agree on how a checksum is produced.  Digests are lower-case
hexadecimal strings; comparisons are performed in constant time where it
matters for tamper detection.
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Protocol

from .types import ChecksumAlgorithm, validate_checksum_algorithm

DEFAULT_CHUNK_SIZE = 65536
SUPPORTED_ALGORITHMS: tuple[str, ...] = tuple(item.value for item in ChecksumAlgorithm)


class ChecksumError(ValueError):
    """Raised when a digest cannot be produced or validated."""


class _Hasher(Protocol):
    def update(self, data: bytes) -> None: ...

    def hexdigest(self) -> str: ...

    def copy(self) -> _Hasher: ...


@dataclass(frozen=True, slots=True)
class ChecksumResult:
    """A digest together with the algorithm and payload size that produced it."""

    algorithm: ChecksumAlgorithm
    digest: str
    size: int

    def __post_init__(self) -> None:
        if self.size < 0:
            raise ValueError("size must be non-negative")
        normalized = self.digest.strip().lower()
        if not normalized:
            raise ValueError("digest must not be empty")
        if normalized != self.digest:
            object.__setattr__(self, "digest", normalized)

    @property
    def hex_length(self) -> int:
        """Return the digest length in hexadecimal characters."""

        return len(self.digest)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""

        return {
            "algorithm": self.algorithm.value,
            "digest": self.digest,
            "size": self.size,
            "hex_length": self.hex_length,
        }


def _new_hasher(algorithm: ChecksumAlgorithm | str) -> _Hasher:
    resolved = validate_checksum_algorithm(algorithm)
    if resolved is ChecksumAlgorithm.SHA256:
        return hashlib.sha256()
    if resolved is ChecksumAlgorithm.SHA1:
        return hashlib.sha1()
    if resolved is ChecksumAlgorithm.BLAKE2B:
        return hashlib.blake2b()
    raise ChecksumError(f"unsupported algorithm: {resolved}")


def digest_bytes(
    data: bytes,
    algorithm: ChecksumAlgorithm | str = ChecksumAlgorithm.SHA256,
) -> str:
    """Return the hexadecimal digest of a bytes-like payload."""

    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("data must be bytes-like")
    hasher = _new_hasher(algorithm)
    hasher.update(bytes(data))
    return hasher.hexdigest()


def digest_text(
    text: str,
    algorithm: ChecksumAlgorithm | str = ChecksumAlgorithm.SHA256,
    encoding: str = "utf-8",
) -> str:
    """Return the digest of ``text`` encoded with ``encoding``."""

    if not isinstance(text, str):
        raise TypeError("text must be a string")
    try:
        payload = text.encode(encoding)
    except (LookupError, UnicodeEncodeError) as exc:
        raise ChecksumError(f"failed to encode text with {encoding}: {exc}") from exc
    return digest_bytes(payload, algorithm=algorithm)


def digest_stream(
    stream: BinaryIO,
    algorithm: ChecksumAlgorithm | str = ChecksumAlgorithm.SHA256,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> str:
    """Consume a binary stream and return its hexadecimal digest."""

    if not hasattr(stream, "read"):
        raise TypeError("stream must provide a read method")
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    hasher = _new_hasher(algorithm)
    while True:
        chunk = stream.read(chunk_size)
        if not chunk:
            break
        if not isinstance(chunk, (bytes, bytearray, memoryview)):
            raise TypeError("stream must yield bytes")
        hasher.update(bytes(chunk))
    return hasher.hexdigest()


def digest_file(
    path: str | Path,
    algorithm: ChecksumAlgorithm | str = ChecksumAlgorithm.SHA256,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> str:
    """Return the digest of a file, streaming its contents in chunks."""

    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(str(file_path))
    if not file_path.is_file():
        raise IsADirectoryError(str(file_path))
    with file_path.open("rb") as handle:
        return digest_stream(handle, algorithm=algorithm, chunk_size=chunk_size)


def digest_chunks(
    chunks: Iterable[bytes],
    algorithm: ChecksumAlgorithm | str = ChecksumAlgorithm.SHA256,
) -> str:
    """Return the digest of an iterable of byte chunks."""

    hasher = _new_hasher(algorithm)
    for chunk in chunks:
        if not isinstance(chunk, (bytes, bytearray, memoryview)):
            raise TypeError("chunks must be bytes-like")
        hasher.update(bytes(chunk))
    return hasher.hexdigest()


def digest_tree(
    root: str | Path,
    algorithm: ChecksumAlgorithm | str = ChecksumAlgorithm.SHA256,
) -> dict[str, str]:
    """Return digests for every regular file under ``root``.

    Keys are POSIX relative paths.  Symbolic links are ignored so that a scan
    can never escape the supplied root.
    """

    base = Path(root)
    if not base.exists():
        raise FileNotFoundError(str(base))
    if not base.is_dir():
        raise NotADirectoryError(str(base))
    result: dict[str, str] = {}
    for path in sorted(base.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        rel = path.relative_to(base).as_posix()
        result[rel] = digest_file(path, algorithm=algorithm)
    return result


def verify_bytes(
    data: bytes,
    expected: str,
    algorithm: ChecksumAlgorithm | str = ChecksumAlgorithm.SHA256,
) -> bool:
    """Return whether ``data`` matches the expected digest."""

    actual = digest_bytes(data, algorithm=algorithm)
    return constant_time_compare(actual, expected)


def verify_text(
    text: str,
    expected: str,
    algorithm: ChecksumAlgorithm | str = ChecksumAlgorithm.SHA256,
    encoding: str = "utf-8",
) -> bool:
    """Return whether encoded ``text`` matches the expected digest."""

    actual = digest_text(text, algorithm=algorithm, encoding=encoding)
    return constant_time_compare(actual, expected)


def verify_stream(
    stream: BinaryIO,
    expected: str,
    algorithm: ChecksumAlgorithm | str = ChecksumAlgorithm.SHA256,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> bool:
    """Return whether a stream's contents match the expected digest."""

    actual = digest_stream(stream, algorithm=algorithm, chunk_size=chunk_size)
    return constant_time_compare(actual, expected)


def verify_file(
    path: str | Path,
    expected: str,
    algorithm: ChecksumAlgorithm | str = ChecksumAlgorithm.SHA256,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> bool:
    """Return whether a file's contents match the expected digest."""

    actual = digest_file(path, algorithm=algorithm, chunk_size=chunk_size)
    return constant_time_compare(actual, expected)


def digest_result(
    data: bytes,
    algorithm: ChecksumAlgorithm | str = ChecksumAlgorithm.SHA256,
) -> ChecksumResult:
    """Return a :class:`ChecksumResult` for ``data``."""

    resolved = validate_checksum_algorithm(algorithm)
    return ChecksumResult(
        algorithm=resolved,
        digest=digest_bytes(data, algorithm=resolved),
        size=len(data),
    )


def constant_time_compare(left: str, right: str) -> bool:
    """Compare two textual digests without leaking timing information."""

    if not isinstance(left, str) or not isinstance(right, str):
        raise TypeError("compare operands must be strings")
    left_norm = left.strip().lower().encode("utf-8")
    right_norm = right.strip().lower().encode("utf-8")
    return hmac.compare_digest(left_norm, right_norm)


def constant_time_compare_bytes(left: bytes, right: bytes) -> bool:
    """Compare two byte strings without leaking timing information."""

    if not isinstance(left, (bytes, bytearray, memoryview)):
        raise TypeError("left operand must be bytes-like")
    if not isinstance(right, (bytes, bytearray, memoryview)):
        raise TypeError("right operand must be bytes-like")
    return hmac.compare_digest(bytes(left), bytes(right))


def chunk_ranges(size: int, chunk_size: int = DEFAULT_CHUNK_SIZE) -> list[tuple[int, int]]:
    """Return half-open ``[start, end)`` ranges covering ``size`` bytes."""

    if isinstance(size, bool) or not isinstance(size, int):
        raise TypeError("size must be an int")
    if size < 0:
        raise ValueError("size must be non-negative")
    if isinstance(chunk_size, bool) or not isinstance(chunk_size, int):
        raise TypeError("chunk_size must be an int")
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    ranges: list[tuple[int, int]] = []
    offset = 0
    while offset < size:
        end = min(size, offset + chunk_size)
        ranges.append((offset, end))
        offset = end
    return ranges


def hex_digest(
    data: bytes | str,
    algorithm: ChecksumAlgorithm | str = ChecksumAlgorithm.SHA256,
) -> str:
    """Return a digest for either bytes or text input."""

    if isinstance(data, str):
        return digest_text(data, algorithm=algorithm)
    return digest_bytes(data, algorithm=algorithm)


def multi_digest(
    data: bytes,
    algorithms: tuple[ChecksumAlgorithm | str, ...] | None = None,
) -> dict[str, str]:
    """Return digests for several algorithms in one pass over ``data``."""

    selected = algorithms if algorithms is not None else SUPPORTED_ALGORITHMS
    return {
        validate_checksum_algorithm(algorithm).value: digest_bytes(data, algorithm)
        for algorithm in selected
    }


def algorithm_for_name(name: str) -> ChecksumAlgorithm:
    """Return the enum member for an algorithm name."""

    return validate_checksum_algorithm(name)


def is_supported_algorithm(name: str) -> bool:
    """Return whether ``name`` refers to a supported digest algorithm."""

    try:
        validate_checksum_algorithm(name)
    except (TypeError, ValueError):
        return False
    return True


def is_hex_digest(value: object) -> bool:
    """Return whether ``value`` is a plausible lower-case hexadecimal digest."""

    if not isinstance(value, str):
        return False
    text = value.strip().lower()
    if not text or len(text) % 2 != 0:
        return False
    return all(char in "0123456789abcdef" for char in text)


def normalize_hex(value: str) -> str:
    """Return a lower-case, whitespace-free hexadecimal string."""

    if not isinstance(value, str):
        raise TypeError("value must be a string")
    normalized = value.strip().lower()
    if normalized.startswith("0x"):
        normalized = normalized[2:]
    if not normalized:
        raise ChecksumError("hex value must not be empty")
    if not is_hex_digest(normalized):
        raise ChecksumError(f"invalid hexadecimal value: {value!r}")
    return normalized


def parse_digest(value: str) -> ChecksumResult:
    """Infer the digest algorithm from a hexadecimal digest length."""

    normalized = normalize_hex(value)
    length = len(normalized)
    for algorithm in ChecksumAlgorithm:
        if algorithm.digest_hex_length == length:
            return ChecksumResult(algorithm=algorithm, digest=normalized, size=0)
    raise ChecksumError(f"unrecognized digest length: {length}")


def truncate_digest(value: str, length: int = 16) -> str:
    """Return a shortened display form of a digest."""

    if length < 4:
        raise ValueError("length must be >= 4")
    normalized = value.strip().lower()
    if len(normalized) <= length:
        return normalized
    return normalized[:length]


def combine_digests(digests: Iterable[str], algorithm: ChecksumAlgorithm | str = "sha256") -> str:
    """Combine several digest strings into a single order-sensitive digest."""

    hasher = _new_hasher(algorithm)
    count = 0
    for digest in digests:
        hasher.update(digest.strip().lower().encode("utf-8"))
        hasher.update(b"\x00")
        count += 1
    if count == 0:
        hasher.update(b"\x00empty\x00")
    return hasher.hexdigest()


def digest_size_for(algorithm: ChecksumAlgorithm | str) -> int:
    """Return the digest length in bytes for ``algorithm``."""

    return validate_checksum_algorithm(algorithm).digest_bytes


def digest_hex_length_for(algorithm: ChecksumAlgorithm | str) -> int:
    """Return the hexadecimal digest length for ``algorithm``."""

    return validate_checksum_algorithm(algorithm).digest_hex_length


def copy_hasher(algorithm: ChecksumAlgorithm | str = ChecksumAlgorithm.SHA256) -> _Hasher:
    """Return a fresh hasher for callers that need incremental updates."""

    return _new_hasher(algorithm)
