"""Tests for the immutable security-layer contracts."""

from __future__ import annotations

import dataclasses

import pytest

from redscribe.v6.foundation.types import Severity, ValidationIssue
from redscribe.v6.security.types import (
    KEY_LENGTH,
    NONCE_LENGTH,
    RECOVERY_ALPHABET,
    RECOVERY_LENGTH,
    SALT_LENGTH,
    TAG_LENGTH,
    AuditKind,
    Confidence,
    DataKey,
    KeySlot,
    KeySlotSummary,
    PrivacyCapability,
    PrivacyMode,
    PrivacyPolicy,
    PrivacyState,
    RecoveryRecord,
    RecoveryStatus,
    RedactionSpan,
    ScanFinding,
    SealedEnvelope,
    SealedRecord,
    SecretKind,
    canonical_digest,
    count_by,
    decode_bytes,
    encode_bytes,
    fingerprint,
    group_recovery_code,
    highest_confidence,
    is_recovery_code,
    issue,
    line_of,
    mask_secret,
    normalize_recovery_code,
    redact_recovery_code,
    severity_for_confidence,
)

VALID_SALT = b"s" * SALT_LENGTH
VALID_NONCE = b"n" * NONCE_LENGTH
VALID_TAG = b"t" * TAG_LENGTH


class TestEnums:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("normal", PrivacyMode.NORMAL),
            ("REDACTED", PrivacyMode.REDACTED),
            (" locked ", PrivacyMode.LOCKED),
        ],
    )
    def test_privacy_mode_parsing(self, raw: str, expected: PrivacyMode) -> None:
        assert PrivacyMode.parse(raw) is expected
        assert PrivacyMode.parse(expected) is expected
        assert expected.as_dict() == expected.value

    def test_privacy_mode_rejects_unknown(self) -> None:
        with pytest.raises(ValueError, match="Unknown privacy mode"):
            PrivacyMode.parse("open")

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("api_key", SecretKind.API_KEY),
            ("JWT", SecretKind.JWT),
            (" private_key ", SecretKind.PRIVATE_KEY),
        ],
    )
    def test_secret_kind_parsing(self, raw: str, expected: SecretKind) -> None:
        assert SecretKind.parse(raw) is expected

    def test_confidence_ordering(self) -> None:
        assert Confidence.HIGH.dominates(Confidence.LOW)
        assert not Confidence.LOW.dominates(Confidence.MEDIUM)
        assert Confidence.parse("HIGH") is Confidence.HIGH
        assert [item.rank for item in Confidence] == [0, 1, 2]

    def test_audit_kind_parsing(self) -> None:
        assert AuditKind.parse("mode.changed") is AuditKind.MODE_CHANGED
        assert AuditKind.parse(AuditKind.SCAN_RUN) is AuditKind.SCAN_RUN
        with pytest.raises(ValueError):
            AuditKind.parse("mode.exploded")

    def test_recovery_status_parsing(self) -> None:
        assert RecoveryStatus.parse("CONSUMED") is RecoveryStatus.CONSUMED
        with pytest.raises(ValueError):
            RecoveryStatus.parse("maybe")

    def test_capability_parsing(self) -> None:
        assert PrivacyCapability.parse("secret.read") is PrivacyCapability.READ_SECRET
        with pytest.raises(ValueError):
            PrivacyCapability.parse("root")


class TestMasking:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("", ""),
            ("abc", "****"),
            ("short", "****"),
            ("AKIAABCDEFGHIJKLMNOP", "AK****OP"),
            ("ghp_1234567890abcdef", "gh****ef"),
        ],
    )
    def test_mask_secret(self, value: str, expected: str) -> None:
        assert mask_secret(value) == expected

    def test_mask_secret_never_returns_full_value(self) -> None:
        value = "super-secret-token-value"
        masked = mask_secret(value)
        assert value not in masked
        assert masked.startswith("su")
        assert masked.endswith("ue")

    def test_mask_secret_custom_visibility(self) -> None:
        assert mask_secret("abcdefghij", visible=3) == "abc****hij"

    def test_mask_secret_rejects_bad_input(self) -> None:
        with pytest.raises(ValueError):
            mask_secret(5)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            mask_secret("value", visible=-1)

    def test_fingerprint(self) -> None:
        assert fingerprint(b"data") == fingerprint(b"data")
        assert len(fingerprint(b"data")) == 16
        assert fingerprint(b"data", length=8) != fingerprint(b"other", length=8)
        with pytest.raises(ValueError):
            fingerprint(b"data", length=2)

    def test_canonical_digest_is_order_independent(self) -> None:
        assert canonical_digest({"a": 1, "b": 2}) == canonical_digest({"b": 2, "a": 1})
        assert canonical_digest({"a": 1}) != canonical_digest({"a": 2})


class TestRecoveryCodes:
    CODE = "ABCD-EFGH-JKLM-NPQR"

    def test_normalize(self) -> None:
        assert normalize_recovery_code(" abcd efgh jklm npqr ") == "ABCDEFGHJKLMNPQR"
        assert normalize_recovery_code(self.CODE) == "ABCDEFGHJKLMNPQR"

    @pytest.mark.parametrize("raw", ["", "ABCD", "ABCD-EFGH-JKLM-NPQI", "ABCD-EFGH-JKLM-NPQ1"])
    def test_normalize_rejects_bad_codes(self, raw: str) -> None:
        with pytest.raises(ValueError):
            normalize_recovery_code(raw)

    def test_group_roundtrip(self) -> None:
        compact = "".join(
            RECOVERY_ALPHABET[index % len(RECOVERY_ALPHABET)] for index in range(RECOVERY_LENGTH)
        )
        grouped = group_recovery_code(compact)
        assert grouped.count("-") == 3
        assert normalize_recovery_code(grouped) == compact
        assert is_recovery_code(grouped)
        assert not is_recovery_code(compact)

    def test_group_rejects_short_codes(self) -> None:
        with pytest.raises(ValueError):
            group_recovery_code("ABC")

    def test_redact_recovery_code(self) -> None:
        rendered = redact_recovery_code(self.CODE)
        assert rendered == "ABCD-****-****-****"
        assert "EFGH" not in rendered


class TestByteEncoding:
    @pytest.mark.parametrize("data", [b"", b"a", b"\x00\xff\x10", bytes(range(32))])
    def test_roundtrip(self, data: bytes) -> None:
        encoded = encode_bytes(data)
        assert "=" not in encoded
        assert decode_bytes(encoded) == data

    def test_decode_rejects_non_canonical(self) -> None:
        with pytest.raises(ValueError):
            decode_bytes("a+b/")
        with pytest.raises(ValueError):
            decode_bytes("AAAA==")
        with pytest.raises(ValueError):
            decode_bytes("AB")  # non-canonical padding bits

    def test_encode_rejects_text(self) -> None:
        with pytest.raises(ValueError):
            encode_bytes("text")  # type: ignore[arg-type]


class TestSealedEnvelope:
    def make(self, **overrides: object) -> SealedEnvelope:
        values: dict[str, object] = {
            "salt": VALID_SALT,
            "nonce": VALID_NONCE,
            "ciphertext": b"payload",
            "tag": VALID_TAG,
        }
        values.update(overrides)
        return SealedEnvelope(**values)  # type: ignore[arg-type]

    def test_wire_roundtrip(self) -> None:
        envelope = self.make()
        decoded = SealedEnvelope.from_dict(envelope.as_dict())
        assert decoded == envelope
        assert SealedEnvelope.from_json(envelope.to_json()) == envelope
        assert envelope.header == {
            "v": 1,
            "alg": "hmac-sha256-ctr",
            "kdf": "pbkdf2-hmac-sha256",
            "i": 120_000,
        }

    def test_digest_is_stable(self) -> None:
        assert self.make().digest == self.make().digest
        assert self.make().digest != self.make(ciphertext=b"other").digest
        assert self.make().fingerprint == self.make().digest[:16]

    def test_size_and_emptiness(self) -> None:
        assert self.make(ciphertext=b"").is_empty
        assert self.make().size_bytes > 0

    def test_compatible_with(self) -> None:
        assert self.make().compatible_with(self.make())

    @pytest.mark.parametrize(
        "overrides",
        [
            {"version": 2},
            {"algorithm": "rot13"},
            {"kdf": "md5"},
            {"iterations": 1},
            {"salt": b"short"},
            {"nonce": b"short"},
            {"tag": b"short"},
            {"ciphertext": "text"},
        ],
    )
    def test_rejects_invalid_fields(self, overrides: dict[str, object]) -> None:
        with pytest.raises(ValueError):
            self.make(**overrides)

    def test_from_dict_rejects_unknown_and_missing(self) -> None:
        with pytest.raises(ValueError, match="Unknown envelope fields"):
            SealedEnvelope.from_dict({**self.make().as_dict(), "extra": 1})
        with pytest.raises(ValueError, match="Missing envelope fields"):
            SealedEnvelope.from_dict({"v": 1})
        with pytest.raises(ValueError, match="mapping"):
            SealedEnvelope.from_dict("text")

    def test_from_json_rejects_garbage(self) -> None:
        with pytest.raises(ValueError):
            SealedEnvelope.from_json("{")
        with pytest.raises(ValueError):
            SealedEnvelope.from_json(4)  # type: ignore[arg-type]

    def test_frozen(self) -> None:
        envelope = self.make()
        with pytest.raises(dataclasses.FrozenInstanceError):
            envelope.tag = b"x" * TAG_LENGTH  # type: ignore[misc]


class TestDataKey:
    def test_repr_and_dict_hide_material(self) -> None:
        material = b"k" * KEY_LENGTH
        key = DataKey(id="dk-000001", material=material)
        assert material.hex() not in repr(key)
        assert "material" not in key.as_dict()
        assert key.as_dict()["fingerprint"] == fingerprint(material)
        assert key.as_dict()["length"] == KEY_LENGTH

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"id": "bad id!", "material": b"k" * KEY_LENGTH},
            {"id": "dk-1", "material": b"short"},
            {"id": "dk-1", "material": "text"},
        ],
    )
    def test_rejects_invalid(self, kwargs: dict[str, object]) -> None:
        with pytest.raises(ValueError):
            DataKey(**kwargs)  # type: ignore[arg-type]


class TestKeySlotAndRecord:
    def envelope(self) -> SealedEnvelope:
        return SealedEnvelope(
            salt=VALID_SALT,
            nonce=VALID_NONCE,
            ciphertext=b"w" * KEY_LENGTH,
            tag=VALID_TAG,
        )

    def slot(self, **overrides: object) -> KeySlot:
        values: dict[str, object] = {
            "id": "ks-000001",
            "generation": 1,
            "key_id": "dk-000001",
            "sealed_key": self.envelope(),
            "created_sequence": 1,
        }
        values.update(overrides)
        return KeySlot(**values)  # type: ignore[arg-type]

    def test_slot_summary(self) -> None:
        slot = self.slot()
        summary = slot.summary()
        assert isinstance(summary, KeySlotSummary)
        assert summary.iterations == 120_000
        assert slot.salt_length == SALT_LENGTH
        assert summary.fingerprint == self.envelope().fingerprint
        assert "sealed_key" not in summary.as_dict()

    def test_slot_wire_roundtrip(self) -> None:
        slot = self.slot()
        assert KeySlot.from_dict(slot.as_dict()) == slot

    @pytest.mark.parametrize(
        "overrides",
        [
            {"id": "bad id!"},
            {"generation": 0},
            {"key_id": ""},
            {"sealed_key": "text"},
            {
                "sealed_key": SealedEnvelope(
                    salt=VALID_SALT, nonce=VALID_NONCE, ciphertext=b"x", tag=VALID_TAG
                )
            },
            {"created_sequence": 0},
        ],
    )
    def test_slot_rejects_invalid(self, overrides: dict[str, object]) -> None:
        with pytest.raises(ValueError):
            self.slot(**overrides)

    def make_record(self, **overrides: object) -> SealedRecord:
        values: dict[str, object] = {
            "id": "sec-000001",
            "name": "api key",
            "key_id": "dk-000001",
            "envelope": self.envelope(),
            "created_sequence": 2,
            "updated_sequence": 2,
        }
        values.update(overrides)
        return SealedRecord(**values)  # type: ignore[arg-type]

    def test_record_summary_and_revision(self) -> None:
        record = self.make_record()
        summary = record.summary()
        assert summary.size_bytes == KEY_LENGTH
        assert summary.envelope_fingerprint == record.envelope.fingerprint
        revised = record.with_revision(self.envelope(), 9)
        assert revised.id == record.id
        assert revised.revision == 2
        assert revised.updated_sequence == 9

    def test_record_wire_roundtrip(self) -> None:
        record = self.make_record()
        assert SealedRecord.from_dict(record.as_dict()) == record

    @pytest.mark.parametrize(
        "overrides",
        [
            {"id": "bad id!"},
            {"name": "\n"},
            {"name": ""},
            {"key_id": ""},
            {"envelope": "text"},
            {"updated_sequence": 1},
            {"revision": 0},
        ],
    )
    def test_record_rejects_invalid(self, overrides: dict[str, object]) -> None:
        with pytest.raises(ValueError):
            self.make_record(**overrides)


class TestRecoveryRecord:
    DIGEST = "a" * 64

    def test_lifecycle(self) -> None:
        record = RecoveryRecord(id="rc-000001", digest=self.DIGEST, sequence=4)
        assert not record.consumed
        consumed = record.consume(9)
        assert consumed.consumed
        assert consumed.consumed_sequence == 9
        with pytest.raises(ValueError):
            consumed.consume(10)
        summary = consumed.summary()
        assert summary.digest_hint == "a" * 12
        assert self.DIGEST not in str(summary.as_dict())

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"id": "bad!", "digest": DIGEST, "sequence": 1},
            {"id": "rc-1", "digest": "short", "sequence": 1},
            {"id": "rc-1", "digest": DIGEST, "sequence": 0},
            {"id": "rc-1", "digest": DIGEST, "sequence": 1, "consumed": True},
            {
                "id": "rc-1",
                "digest": DIGEST,
                "sequence": 1,
                "consumed_sequence": 2,
            },
        ],
    )
    def test_rejects_invalid(self, kwargs: dict[str, object]) -> None:
        with pytest.raises(ValueError):
            RecoveryRecord(**kwargs)  # type: ignore[arg-type]


class TestScanFinding:
    def finding(self, **overrides: object) -> ScanFinding:
        values: dict[str, object] = {
            "rule_id": "aws.access_key",
            "kind": SecretKind.API_KEY,
            "confidence": Confidence.HIGH,
            "start": 4,
            "end": 12,
            "line": 2,
            "preview": "AK****OP",
        }
        values.update(overrides)
        return ScanFinding(**values)  # type: ignore[arg-type]

    def test_span_and_overlap(self) -> None:
        finding = self.finding()
        assert finding.length == 8
        assert finding.overlaps(self.finding(start=7, end=10))
        assert not finding.overlaps(self.finding(start=12, end=14))

    def test_wire_roundtrip(self) -> None:
        finding = self.finding()
        assert ScanFinding.from_dict(finding.as_dict()) == finding

    @pytest.mark.parametrize(
        "overrides",
        [
            {"rule_id": ""},
            {"start": -1},
            {"end": 4},
            {"line": 0},
            {"preview": ""},
        ],
    )
    def test_rejects_invalid(self, overrides: dict[str, object]) -> None:
        with pytest.raises(ValueError):
            self.finding(**overrides)


class TestPrivacyPolicy:
    def test_default_grants(self) -> None:
        policy = PrivacyPolicy.default()
        assert policy.allows(PrivacyMode.NORMAL, PrivacyCapability.READ_SECRET)
        assert not policy.allows(PrivacyMode.REDACTED, PrivacyCapability.READ_SECRET)
        assert policy.allows(PrivacyMode.REDACTED, PrivacyCapability.LIST_SECRET)
        assert policy.allows(PrivacyMode.LOCKED, PrivacyCapability.VIEW_AUDIT)
        assert policy.allows(PrivacyMode.LOCKED, PrivacyCapability.CHANGE_MODE)
        assert not policy.allows(PrivacyMode.LOCKED, PrivacyCapability.SCAN)
        assert set(policy.as_dict()) == {"normal", "redacted", "locked"}

    def test_state_transition(self) -> None:
        policy = PrivacyPolicy.default()
        state = PrivacyState.for_mode(PrivacyMode.NORMAL, policy)
        assert state.revision == 0
        assert not state.locked
        assert not state.redacted
        next_state = state.transition(PrivacyMode.LOCKED, policy, reason="away", sequence=3)
        assert next_state.mode is PrivacyMode.LOCKED
        assert next_state.revision == 1
        assert next_state.since_sequence == 3
        assert next_state.locked
        assert "secret.read" not in next_state.capability_names()

    def test_require_raises_typed_error(self) -> None:
        from redscribe.v6.security.errors import CapabilityDeniedError

        state = PrivacyState.for_mode(PrivacyMode.LOCKED, PrivacyPolicy.default())
        with pytest.raises(CapabilityDeniedError) as caught:
            state.require(PrivacyCapability.SCAN)
        assert caught.value.details["capability"] == "scan"

    def test_state_rejects_invalid(self) -> None:
        with pytest.raises(ValueError):
            PrivacyState(mode="open")  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            PrivacyState(revision=-1)
        with pytest.raises(ValueError):
            PrivacyState(reason="x" * 500)


class TestRedactionSpan:
    def test_valid_span(self) -> None:
        span = RedactionSpan(
            start=2,
            end=8,
            rule_id="assignment",
            replacement="[redacted]",
            original_length=6,
        )
        assert span.as_dict()["original_length"] == 6

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"start": -1},
            {"end": 2},
            {"original_length": 99},
            {"rule_id": ""},
            {"replacement": ""},
        ],
    )
    def test_rejects_invalid(self, kwargs: dict[str, object]) -> None:
        values: dict[str, object] = {
            "start": 2,
            "end": 8,
            "rule_id": "assignment",
            "replacement": "[redacted]",
            "original_length": 6,
        }
        values.update(kwargs)
        with pytest.raises(ValueError):
            RedactionSpan(**values)  # type: ignore[arg-type]


class TestHelpers:
    def test_severity_mapping(self) -> None:
        assert severity_for_confidence(Confidence.HIGH) is Severity.ERROR
        assert severity_for_confidence("medium") is Severity.WARNING
        assert severity_for_confidence(Confidence.LOW) is Severity.INFO

    def test_highest_confidence(self) -> None:
        assert highest_confidence([]) is Confidence.LOW
        assert highest_confidence(["low", "high", "medium"]) is Confidence.HIGH

    def test_count_by(self) -> None:
        assert count_by(["b", "a", "b"]) == {"a": 1, "b": 2}
        assert list(count_by(["b", "a"])) == ["a", "b"]

    def test_line_of(self) -> None:
        text = "one\ntwo\nthree"
        assert line_of(text, 0) == 1
        assert line_of(text, 4) == 2
        assert line_of(text, 9) == 3
        with pytest.raises(ValueError):
            line_of(text, 99)

    def test_issue_helper(self) -> None:
        assert issue("code", "message", "path") == ValidationIssue(
            code="code", message="message", path="path"
        )
