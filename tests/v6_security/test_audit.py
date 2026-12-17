"""Tests for the tamper-evident audit log."""

from __future__ import annotations

import pytest

from redscribe.v6.foundation.types import Severity
from redscribe.v6.security.audit import (
    AuditEntry,
    AuditLog,
    audit_kind_names,
    is_audit_kind,
    kind_counts,
    normalize_details,
)
from redscribe.v6.security.types import AuditKind


class TestDetails:
    def test_normalizes_scalars(self) -> None:
        details = normalize_details({"count": 2, "flag": True, "name": "slot-1"})
        assert details == {"count": 2, "flag": True, "name": "slot-1"}

    def test_sorts_keys(self) -> None:
        assert list(normalize_details({"b": 1, "a": 2})) == ["a", "b"]

    @pytest.mark.parametrize(
        "details",
        [
            {"nested": {"a": 1}},
            {"items": [1, 2]},
            {"ratio": 1.5},
            {"missing": None},
            {"": "value"},
        ],
    )
    def test_rejects_non_scalars(self, details: dict[str, object]) -> None:
        with pytest.raises(ValueError):
            normalize_details(details)

    def test_rejects_secret_values(self) -> None:
        with pytest.raises(ValueError, match="secret material"):
            normalize_details({"note": "AKIAIOSFODNN7EXAMPLE"})
        with pytest.raises(ValueError, match="secret material"):
            normalize_details({"note": "ghp_" + "a1B2c3D4e5" * 4})

    def test_rejects_sensitive_keys(self) -> None:
        for key in ("password", "passphrase", "api_key", "recovery_code", "token"):
            with pytest.raises(ValueError):
                normalize_details({key: "value"})

    def test_rejects_oversized_values(self) -> None:
        with pytest.raises(ValueError):
            normalize_details({"note": "x" * 300})

    def test_rejects_too_many_details(self) -> None:
        with pytest.raises(ValueError):
            normalize_details({f"k{index}": index for index in range(20)})

    def test_rejects_non_mapping(self) -> None:
        with pytest.raises(ValueError):
            normalize_details(["a"])  # type: ignore[arg-type]


class TestAuditEntry:
    def test_checksum_is_content_addressed(self) -> None:
        entry = AuditEntry(sequence=1, kind=AuditKind.KEYRING_CREATED, subject="ks-000001")
        assert entry.verify()
        assert (
            entry.checksum
            == AuditEntry(
                sequence=1,
                kind="keyring.created",
                subject="ks-000001",
            ).checksum
        )
        assert entry.fingerprint == entry.checksum[:16]

    def test_previous_link_changes_checksum(self) -> None:
        base = AuditEntry(sequence=2, kind=AuditKind.MODE_CHANGED, previous="a" * 64)
        other = AuditEntry(sequence=2, kind=AuditKind.MODE_CHANGED, previous="b" * 64)
        assert base.checksum != other.checksum

    def test_rejects_forged_checksum(self) -> None:
        with pytest.raises(ValueError, match="checksum"):
            AuditEntry(sequence=1, kind=AuditKind.SCAN_RUN, checksum="f" * 64)

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"sequence": 0},
            {"sequence": 1, "kind": "unknown.kind"},
            {"sequence": 1, "subject": "bad subject!"},
            {"sequence": 1, "previous": "short"},
            {"sequence": 1, "severity": "shouty"},
        ],
    )
    def test_rejects_invalid(self, kwargs: dict[str, object]) -> None:
        values: dict[str, object] = {"sequence": 1, "kind": AuditKind.SCAN_RUN}
        values.update(kwargs)
        with pytest.raises(ValueError):
            AuditEntry(**values)  # type: ignore[arg-type]

    def test_wire_roundtrip(self) -> None:
        entry = AuditEntry(sequence=3, kind=AuditKind.SECRET_SEALED, subject="sec-000001")
        assert AuditEntry.from_dict(entry.as_dict()) == entry


class TestAuditLog:
    def make_log(self) -> AuditLog:
        log = AuditLog()
        log.append(AuditKind.KEYRING_CREATED, subject="ks-000001", details={"generation": 1})
        log.append(AuditKind.SECRET_SEALED, subject="sec-000001", details={"size": 12})
        log.append(
            AuditKind.MODE_CHANGED,
            details={"from": "normal", "to": "locked"},
            severity=Severity.WARNING,
        )
        return log

    def test_chain_links_entries(self) -> None:
        log = self.make_log()
        entries = log.entries()
        assert [entry.sequence for entry in entries] == [1, 2, 3]
        assert entries[0].previous == ""
        assert entries[1].previous == entries[0].checksum
        assert entries[2].previous == entries[1].checksum
        assert log.head == entries[-1].checksum
        assert log.last_sequence == 3
        assert log.is_valid()
        assert len(log) == 3

    def test_digest(self) -> None:
        digest = self.make_log().digest()
        assert digest.count == 3
        assert digest.by_kind["secret.sealed"] == 1
        assert digest.by_severity["warning"] == 1
        assert digest.first_sequence == 1
        assert digest.last_sequence == 3
        assert digest.as_dict()["head"] == digest.head

    def test_query_and_filters(self) -> None:
        log = self.make_log()
        assert len(log.query()) == 3
        assert len(log.query(limit=2)) == 2
        assert log.query(limit=2)[-1].sequence == 3
        assert [entry.sequence for entry in log.by_kind("mode.changed")] == [3]
        assert [entry.sequence for entry in log.query(minimum="warning")] == [3]
        with pytest.raises(ValueError):
            log.query(limit=0)

    def test_get(self) -> None:
        log = self.make_log()
        assert log.get(2) is not None
        assert log.get(9) is None

    def test_append_validates_details(self) -> None:
        log = AuditLog()
        with pytest.raises(ValueError):
            log.append(AuditKind.SCAN_RUN, details={"password": "hunter2hunter2"})

    def test_append_entry_enforces_chain(self) -> None:
        log = self.make_log()
        forged = AuditEntry(sequence=4, kind=AuditKind.SCAN_RUN, previous="")
        with pytest.raises(ValueError, match="does not link"):
            log.append_entry(forged)
        valid = AuditEntry(sequence=4, kind=AuditKind.SCAN_RUN, previous=log.head)
        assert log.append_entry(valid).sequence == 4

    def test_sequence_gap_rejected(self) -> None:
        log = self.make_log()
        gap = AuditEntry(sequence=9, kind=AuditKind.SCAN_RUN, previous=log.head)
        with pytest.raises(ValueError, match="does not follow"):
            log.append_entry(gap)

    def test_snapshot_roundtrip(self) -> None:
        log = self.make_log()
        payload = log.snapshot()
        restored = AuditLog()
        restored.restore(payload)
        assert restored.entries() == log.entries()
        assert restored.head == log.head

    def test_restore_rejects_broken_chain(self) -> None:
        log = self.make_log()
        payload = log.snapshot()
        entries = payload["entries"]
        assert isinstance(entries, list)
        entries[1]["previous"] = "f" * 64
        with pytest.raises(ValueError):
            AuditLog().restore(payload)

    def test_restore_rejects_checksum_mismatch(self) -> None:
        log = self.make_log()
        payload = log.snapshot()
        entries = payload["entries"]
        assert isinstance(entries, list)
        entries[0]["details"] = {"tampered": True}
        with pytest.raises(ValueError, match="checksum"):
            AuditLog().restore(payload)

    def test_verify_detects_gaps(self) -> None:
        log = self.make_log()
        entries = list(log.entries())
        entries.pop(1)
        rebuilt = AuditLog()
        rebuilt._entries = entries
        codes = {issue.code for issue in rebuilt.verify_chain()}
        assert "invalid_audit_sequence" in codes
        assert "broken_audit_chain" in codes

    def test_clear(self) -> None:
        log = self.make_log()
        log.clear()
        assert len(log) == 0
        assert log.head == ""


class TestHelpers:
    def test_kind_helpers(self) -> None:
        assert is_audit_kind("scan.run")
        assert is_audit_kind(AuditKind.SCAN_RUN)
        assert not is_audit_kind("scan.explode")
        assert not is_audit_kind(5)
        assert audit_kind_names([AuditKind.SCAN_RUN, AuditKind.MODE_CHANGED]) == (
            "mode.changed",
            "scan.run",
        )

    def test_kind_counts(self) -> None:
        log = AuditLog()
        log.append(AuditKind.SCAN_RUN)
        log.append(AuditKind.SCAN_RUN)
        log.append(AuditKind.MODE_CHANGED)
        assert kind_counts(log.entries()) == {"mode.changed": 1, "scan.run": 2}
