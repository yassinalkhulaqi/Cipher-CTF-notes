"""Educational envelope cryptography composed from the standard library.

This module deliberately does **not** implement any primitive of its own. It
composes published building blocks:

* ``hashlib.pbkdf2_hmac`` for PBKDF2-HMAC-SHA256 key derivation,
* ``hmac`` for HMAC-SHA256 authentication and for the XOR keystream,
* ``secrets`` for entropy, behind an injectable :class:`ByteSource`.

The construction (HMAC counter-mode keystream + encrypt-then-MAC) is a teaching
demo of how a sealed envelope fits together. It is **not** production
cryptography: PBKDF2 is not memory-hard, the construction is not an audited
AEAD, there is no key commitment, and Python cannot guarantee that plaintext or
key material is ever erased from memory. Use a vetted AEAD (for example
AES-GCM or ChaCha20-Poly1305 from a maintained library) for real systems.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from redscribe.v6.foundation.types import canonical_json
from redscribe.v6.security.errors import EnvelopeIntegrityError, PassphraseError
from redscribe.v6.security.types import (
    CIPHER_NAME,
    DEFAULT_ITERATIONS,
    KDF_NAME,
    KEY_LENGTH,
    MAX_PASSPHRASE_LENGTH,
    MIN_PASSPHRASE_LENGTH,
    NONCE_LENGTH,
    RECOVERY_ALPHABET,
    RECOVERY_LENGTH,
    SALT_LENGTH,
    SEAL_VERSION,
    DataKey,
    SealedEnvelope,
    encode_bytes,
    group_recovery_code,
    normalize_recovery_code,
)

_DOMAIN_SEAL = b"redscribe.seal.v1"
_DOMAIN_STREAM = b"redscribe.keystream.v1"
_BLOCK_SIZE = hashlib.sha256().digest_size


@runtime_checkable
class ByteSource(Protocol):
    """A source of bytes; injectable so tests and demos stay deterministic."""

    def read(self, count: int) -> bytes:
        """Return exactly ``count`` bytes."""


@dataclass(frozen=True, slots=True)
class SecretsSource:
    """The production source backed by :mod:`secrets`."""

    def read(self, count: int) -> bytes:
        """Return cryptographically strong random bytes."""
        if count < 0:
            raise ValueError("Byte count cannot be negative")
        return secrets.token_bytes(count)


@dataclass(slots=True)
class DeterministicByteSource:
    """A reproducible byte stream for tests and documentation examples.

    The stream is ``SHA-256(seed || counter)`` concatenated block by block. It
    is deterministic and *not* secret: never use it outside tests.
    """

    seed: bytes = b"redscribe-demo"
    _counter: int = field(default=0, repr=False)
    _buffer: bytearray = field(default_factory=bytearray, repr=False)

    def read(self, count: int) -> bytes:
        """Return the next ``count`` bytes of the deterministic stream."""
        if count < 0:
            raise ValueError("Byte count cannot be negative")
        while len(self._buffer) < count:
            block = hashlib.sha256(self.seed + self._counter.to_bytes(8, "big")).digest()
            self._counter += 1
            self._buffer.extend(block)
        result = bytes(self._buffer[:count])
        del self._buffer[:count]
        return result

    def reset(self) -> None:
        """Rewind the stream to its initial state."""
        self._counter = 0
        self._buffer.clear()


def passphrase_bytes(passphrase: str | bytes) -> bytes:
    """Normalize a passphrase into UTF-8 bytes with policy checks.

    Only length is enforced here; richer strength checks live in
    ``validation.py`` so that callers can decide between an error and a
    warning.
    """
    if isinstance(passphrase, bytes):
        data = passphrase
    elif isinstance(passphrase, str):
        data = passphrase.encode("utf-8")
    else:
        raise PassphraseError("Passphrase must be text or bytes")
    if len(data) < MIN_PASSPHRASE_LENGTH:
        raise PassphraseError(f"Passphrase must contain at least {MIN_PASSPHRASE_LENGTH} bytes")
    if len(data) > MAX_PASSPHRASE_LENGTH:
        raise PassphraseError(f"Passphrase must contain at most {MAX_PASSPHRASE_LENGTH} bytes")
    return data


def derive_key(secret: bytes, salt: bytes, iterations: int = DEFAULT_ITERATIONS) -> bytes:
    """Derive a 32-byte key with PBKDF2-HMAC-SHA256."""
    if not isinstance(secret, bytes) or not secret:
        raise PassphraseError("Key derivation requires non-empty secret bytes")
    if not isinstance(salt, bytes) or len(salt) != SALT_LENGTH:
        raise PassphraseError(f"Salt must be exactly {SALT_LENGTH} bytes")
    if iterations < 1:
        raise PassphraseError("Iterations must be positive")
    return hashlib.pbkdf2_hmac("sha256", secret, salt, iterations, dklen=KEY_LENGTH)


def keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    """Expand a key into ``length`` keystream bytes with HMAC-SHA256 CTR mode."""
    if not isinstance(key, bytes) or len(key) != KEY_LENGTH:
        raise ValueError(f"Keystream key must be exactly {KEY_LENGTH} bytes")
    if not isinstance(nonce, bytes) or len(nonce) != NONCE_LENGTH:
        raise ValueError(f"Keystream nonce must be exactly {NONCE_LENGTH} bytes")
    if length < 0:
        raise ValueError("Keystream length cannot be negative")
    blocks = bytearray()
    counter = 0
    while len(blocks) < length:
        block = hmac.new(
            key,
            _DOMAIN_STREAM + nonce + counter.to_bytes(8, "big"),
            hashlib.sha256,
        ).digest()
        blocks.extend(block)
        counter += 1
    return bytes(blocks[:length])


def xor_bytes(left: bytes, right: bytes) -> bytes:
    """Return the byte-wise XOR of two equal-length buffers."""
    if len(left) != len(right):
        raise ValueError("XOR operands must have equal length")
    return bytes(a ^ b for a, b in zip(left, right, strict=True))


def seal(
    secret: bytes,
    plaintext: bytes,
    *,
    salt: bytes,
    nonce: bytes,
    iterations: int = DEFAULT_ITERATIONS,
) -> SealedEnvelope:
    """Encrypt and authenticate a plaintext into a sealed envelope.

    Encrypt-then-MAC: the tag covers the versioned header, salt, nonce and
    ciphertext, so any tampering is detected before decryption.
    """
    if not isinstance(plaintext, bytes):
        raise ValueError("Plaintext must be bytes")
    key = derive_key(secret, salt, iterations)
    ciphertext = xor_bytes(plaintext, keystream(key, nonce, len(plaintext)))
    tag = hmac.new(
        key,
        _mac_input(
            version=SEAL_VERSION,
            algorithm=CIPHER_NAME,
            kdf=KDF_NAME,
            iterations=iterations,
            salt=salt,
            nonce=nonce,
            ciphertext=ciphertext,
        ),
        hashlib.sha256,
    ).digest()
    return SealedEnvelope(
        iterations=iterations,
        salt=salt,
        nonce=nonce,
        ciphertext=ciphertext,
        tag=tag,
    )


def open_sealed(secret: bytes, envelope: SealedEnvelope) -> bytes:
    """Verify and decrypt an envelope, raising on any tampering."""
    if not isinstance(envelope, SealedEnvelope):
        raise EnvelopeIntegrityError("Expected a sealed envelope")
    key = derive_key(secret, envelope.salt, envelope.iterations)
    expected = hmac.new(
        key,
        _mac_input(
            version=envelope.version,
            algorithm=envelope.algorithm,
            kdf=envelope.kdf,
            iterations=envelope.iterations,
            salt=envelope.salt,
            nonce=envelope.nonce,
            ciphertext=envelope.ciphertext,
        ),
        hashlib.sha256,
    ).digest()
    if not hmac.compare_digest(expected, envelope.tag):
        raise EnvelopeIntegrityError(
            "Envelope authentication failed",
            details={"fingerprint": envelope.fingerprint},
        )
    return xor_bytes(
        envelope.ciphertext,
        keystream(key, envelope.nonce, len(envelope.ciphertext)),
    )


def _mac_input(
    *,
    version: int,
    algorithm: str,
    kdf: str,
    iterations: int,
    salt: bytes,
    nonce: bytes,
    ciphertext: bytes,
) -> bytes:
    """Build the canonical MAC input: the header without the tag."""
    header = {
        "v": version,
        "alg": algorithm,
        "kdf": kdf,
        "i": iterations,
        "salt": encode_bytes(salt),
        "nonce": encode_bytes(nonce),
        "ct": encode_bytes(ciphertext),
    }
    return _DOMAIN_SEAL + canonical_json(header).encode("utf-8")


def random_bytes(source: ByteSource, count: int) -> bytes:
    """Read exactly ``count`` bytes from a source."""
    if count < 0:
        raise ValueError("Byte count cannot be negative")
    data = source.read(count)
    if not isinstance(data, bytes) or len(data) != count:
        raise ValueError("Byte source returned the wrong amount of data")
    return data


def fresh_salt(source: ByteSource) -> bytes:
    """Return a fresh KDF salt."""
    return random_bytes(source, SALT_LENGTH)


def fresh_nonce(source: ByteSource) -> bytes:
    """Return a fresh stream nonce."""
    return random_bytes(source, NONCE_LENGTH)


def generate_data_key(source: ByteSource, key_id: str, sequence: int = 1) -> DataKey:
    """Generate a 32-byte data key from the injected source."""
    return DataKey(
        id=key_id,
        material=random_bytes(source, KEY_LENGTH),
        created_sequence=sequence,
    )


def uniform_symbols(source: ByteSource, alphabet: str, count: int) -> str:
    """Draw uniform symbols from an alphabet without modulo bias.

    Bytes at or above the largest multiple of the alphabet size are rejected
    and redrawn, so every symbol is equally likely for any alphabet size.
    """
    if not alphabet or len(set(alphabet)) != len(alphabet):
        raise ValueError("Alphabet must be non-empty and unique")
    if count < 0:
        raise ValueError("Symbol count cannot be negative")
    limit = 256 - (256 % len(alphabet))
    symbols: list[str] = []
    while len(symbols) < count:
        for value in source.read(1):
            if value < limit:
                symbols.append(alphabet[value % len(alphabet)])
                if len(symbols) == count:
                    break
    return "".join(symbols)


def generate_recovery_code(source: ByteSource) -> str:
    """Return a grouped recovery code drawn from the injected source."""
    return group_recovery_code(uniform_symbols(source, RECOVERY_ALPHABET, RECOVERY_LENGTH))


def digest_code(code: str, *, pepper: bytes = b"") -> str:
    """Return the hex SHA-256 digest stored for a normalized recovery code."""
    normalized = normalize_recovery_code(code)
    return hashlib.sha256(pepper + normalized.encode("ascii")).hexdigest()


def constant_time_equals(left: str, right: str) -> bool:
    """Compare two strings without data-dependent early exit."""
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))
