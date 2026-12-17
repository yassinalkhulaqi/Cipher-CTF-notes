"""Tests for the educational envelope cryptography."""

from __future__ import annotations

import pytest

from redscribe.v6.security.crypto import (
    DeterministicByteSource,
    SecretsSource,
    constant_time_equals,
    derive_key,
    digest_code,
    fresh_nonce,
    fresh_salt,
    generate_data_key,
    generate_recovery_code,
    keystream,
    open_sealed,
    passphrase_bytes,
    random_bytes,
    seal,
    uniform_symbols,
    xor_bytes,
)
from redscribe.v6.security.errors import EnvelopeIntegrityError, PassphraseError
from redscribe.v6.security.types import (
    KEY_LENGTH,
    NONCE_LENGTH,
    RECOVERY_ALPHABET,
    RECOVERY_LENGTH,
    SALT_LENGTH,
    SealedEnvelope,
    is_recovery_code,
    normalize_recovery_code,
)

SALT = b"0" * SALT_LENGTH
NONCE = b"1" * NONCE_LENGTH
SECRET = b"a strong passphrase with bytes"


class TestByteSources:
    def test_deterministic_source_repeats(self) -> None:
        first = DeterministicByteSource(seed=b"seed")
        second = DeterministicByteSource(seed=b"seed")
        assert first.read(40) == second.read(40)
        assert first.read(7) == second.read(7)

    def test_deterministic_source_reset(self) -> None:
        source = DeterministicByteSource(seed=b"seed")
        original = source.read(16)
        source.reset()
        assert source.read(16) == original

    def test_deterministic_source_differs_by_seed(self) -> None:
        assert DeterministicByteSource(seed=b"a").read(16) != DeterministicByteSource(
            seed=b"b"
        ).read(16)

    def test_deterministic_source_handles_unaligned_reads(self) -> None:
        source = DeterministicByteSource(seed=b"seed")
        combined = source.read(3) + source.read(5)
        source.reset()
        assert combined == source.read(8)

    def test_secrets_source_is_random(self) -> None:
        source = SecretsSource()
        first = source.read(32)
        second = source.read(32)
        assert len(first) == len(second) == 32
        assert first != second

    def test_sources_reject_negative_counts(self) -> None:
        for source in (SecretsSource(), DeterministicByteSource()):
            with pytest.raises(ValueError):
                source.read(-1)

    def test_random_bytes_validates_length(self) -> None:
        source = DeterministicByteSource()
        assert len(random_bytes(source, 9)) == 9
        with pytest.raises(ValueError):
            random_bytes(source, -1)

    def test_fresh_salt_and_nonce(self) -> None:
        source = DeterministicByteSource()
        assert len(fresh_salt(source)) == SALT_LENGTH
        assert len(fresh_nonce(source)) == NONCE_LENGTH


class TestKeyDerivation:
    def test_deterministic(self) -> None:
        assert derive_key(SECRET, SALT, 10) == derive_key(SECRET, SALT, 10)
        assert len(derive_key(SECRET, SALT, 10)) == KEY_LENGTH

    def test_salt_and_iterations_matter(self) -> None:
        base = derive_key(SECRET, SALT, 10)
        assert base != derive_key(SECRET, b"2" * SALT_LENGTH, 10)
        assert base != derive_key(SECRET, SALT, 11)
        assert base != derive_key(b"other secret material", SALT, 10)

    def test_rejects_bad_input(self) -> None:
        with pytest.raises(PassphraseError):
            derive_key(b"", SALT, 10)
        with pytest.raises(PassphraseError):
            derive_key(SECRET, b"short", 10)
        with pytest.raises(PassphraseError):
            derive_key(SECRET, SALT, 0)

    def test_passphrase_bytes_policy(self) -> None:
        assert passphrase_bytes("a" * 12) == b"a" * 12
        assert passphrase_bytes(b"b" * 12) == b"b" * 12
        with pytest.raises(PassphraseError):
            passphrase_bytes("short")
        with pytest.raises(PassphraseError):
            passphrase_bytes("x" * 300)
        with pytest.raises(PassphraseError):
            passphrase_bytes(4)  # type: ignore[arg-type]


class TestKeystream:
    def test_deterministic_and_sized(self) -> None:
        key = b"k" * KEY_LENGTH
        assert keystream(key, NONCE, 0) == b""
        stream = keystream(key, NONCE, 70)
        assert len(stream) == 70
        assert stream == keystream(key, NONCE, 70)
        assert stream[:32] == keystream(key, NONCE, 32)

    def test_nonce_changes_stream(self) -> None:
        key = b"k" * KEY_LENGTH
        assert keystream(key, NONCE, 32) != keystream(key, b"2" * NONCE_LENGTH, 32)

    def test_rejects_bad_input(self) -> None:
        with pytest.raises(ValueError):
            keystream(b"short", NONCE, 4)
        with pytest.raises(ValueError):
            keystream(b"k" * KEY_LENGTH, b"short", 4)
        with pytest.raises(ValueError):
            keystream(b"k" * KEY_LENGTH, NONCE, -1)

    def test_xor_roundtrip(self) -> None:
        data = b"hello world"
        stream = keystream(b"k" * KEY_LENGTH, NONCE, len(data))
        assert xor_bytes(xor_bytes(data, stream), stream) == data
        with pytest.raises(ValueError):
            xor_bytes(b"a", b"bb")


class TestSealAndOpen:
    def test_roundtrip(self) -> None:
        envelope = seal(SECRET, b"attack at dawn", salt=SALT, nonce=NONCE, iterations=10_000)
        assert open_sealed(SECRET, envelope) == b"attack at dawn"
        assert envelope.ciphertext != b"attack at dawn"

    def test_empty_plaintext(self) -> None:
        envelope = seal(SECRET, b"", salt=SALT, nonce=NONCE, iterations=10_000)
        assert envelope.is_empty
        assert open_sealed(SECRET, envelope) == b""

    def test_deterministic_with_fixed_parameters(self) -> None:
        first = seal(SECRET, b"payload", salt=SALT, nonce=NONCE, iterations=10_000)
        second = seal(SECRET, b"payload", salt=SALT, nonce=NONCE, iterations=10_000)
        assert first == second

    def test_wrong_secret_fails(self) -> None:
        envelope = seal(SECRET, b"payload", salt=SALT, nonce=NONCE, iterations=10_000)
        with pytest.raises(EnvelopeIntegrityError, match="authentication failed"):
            open_sealed(b"another secret entirely", envelope)

    @pytest.mark.parametrize(
        "field",
        ["ciphertext", "tag", "salt", "nonce", "iterations"],
    )
    def test_tampering_fails(self, field: str) -> None:
        envelope = seal(SECRET, b"payload", salt=SALT, nonce=NONCE, iterations=10_000)
        base: dict[str, object] = {
            "iterations": envelope.iterations,
            "salt": envelope.salt,
            "nonce": envelope.nonce,
            "ciphertext": envelope.ciphertext,
            "tag": envelope.tag,
        }
        if field == "iterations":
            base[field] = envelope.iterations + 1
        elif field == "tag":
            base[field] = bytes(32)
        elif field == "salt":
            base[field] = b"9" * SALT_LENGTH
        elif field == "nonce":
            base[field] = b"9" * NONCE_LENGTH
        else:
            base[field] = envelope.ciphertext[:-1] + bytes([envelope.ciphertext[-1] ^ 1])
        tampered = SealedEnvelope(**base)  # type: ignore[arg-type]
        assert tampered != envelope
        with pytest.raises(EnvelopeIntegrityError):
            open_sealed(SECRET, tampered)

    def test_rejects_non_envelope(self) -> None:
        with pytest.raises(EnvelopeIntegrityError):
            open_sealed(SECRET, "text")  # type: ignore[arg-type]


class TestRecoveryGeneration:
    def test_uniform_symbols(self) -> None:
        source = DeterministicByteSource(seed=b"symbols")
        rendered = uniform_symbols(source, "ABC", 20)
        assert len(rendered) == 20
        assert set(rendered) <= set("ABC")

    def test_uniform_symbols_rejects_bad_alphabet(self) -> None:
        source = DeterministicByteSource()
        with pytest.raises(ValueError):
            uniform_symbols(source, "", 4)
        with pytest.raises(ValueError):
            uniform_symbols(source, "AA", 4)
        with pytest.raises(ValueError):
            uniform_symbols(source, "AB", -1)

    def test_generate_recovery_code(self) -> None:
        source = DeterministicByteSource(seed=b"codes")
        code = generate_recovery_code(source)
        assert is_recovery_code(code)
        assert len(normalize_recovery_code(code)) == RECOVERY_LENGTH
        assert set(normalize_recovery_code(code)) <= set(RECOVERY_ALPHABET)
        source.reset()
        assert generate_recovery_code(source) == code

    def test_codes_differ(self) -> None:
        source = DeterministicByteSource(seed=b"codes")
        assert generate_recovery_code(source) != generate_recovery_code(source)

    def test_digest_code_is_stable_and_peppered(self) -> None:
        code = "ABCD-EFGH-JKLM-NPQR"
        assert digest_code(code) == digest_code("abcd efgh jklm npqr")
        assert digest_code(code) != digest_code(code, pepper=b"pepper")
        assert len(digest_code(code)) == 64

    def test_constant_time_equals(self) -> None:
        assert constant_time_equals("abc", "abc")
        assert not constant_time_equals("abc", "abd")

    def test_generate_data_key(self) -> None:
        source = DeterministicByteSource(seed=b"key")
        key = generate_data_key(source, "dk-000001", 3)
        assert key.id == "dk-000001"
        assert len(key.material) == KEY_LENGTH
        assert key.created_sequence == 3
