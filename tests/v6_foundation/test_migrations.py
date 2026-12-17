"""Tests for v7 to v8 schema migrations."""

from __future__ import annotations

from typing import Any

import pytest

from redscribe.v6.foundation.migrations import (
    MIGRATIONS,
    Migration,
    MigrationError,
    MigrationPlan,
    MigrationReceipt,
    is_current,
    migrate,
    migrate_with_receipt,
    migration_names,
    plan_for,
    refuse_downgrade,
    validate_migration_result,
)
from redscribe.v6.foundation.types import SchemaVersion
from redscribe.v6.foundation.validation import (
    CODE_INVALID_VALUE,
    CODE_INVALID_VERSION,
    compute_checksum,
)


def legacy_payload() -> dict[str, Any]:
    return {
        "notes": [
            {"id": "n1", "title": "Kickoff", "tags": [" CTF ", "ctf"]},
            {"key": "f1", "kind": "finding", "name": "SQL injection"},
        ],
        "settings": {"theme": "light", "density": "compact", "unknown": "drop"},
        "activity": [
            {"index": 2, "type": "command", "message": "Command/Executed", "fields": {"id": 1}},
            {"index": 1, "type": "domain", "message": "Note/Created"},
        ],
        "documents": [
            {"id": "settings", "version": 1, "body": {"theme": "light"}, "checksum": "old"},
        ],
        "links": [
            {"source": "note:n1", "target": "finding:f1", "relation": "Contains", "weight": 0.5},
        ],
    }


class TestMigrationTypes:
    def test_migration_apply(self) -> None:
        migration = Migration(SchemaVersion.V7, SchemaVersion.V8, "noop", lambda payload: payload)
        source = {"a": 1}
        assert migration.apply(source) == source
        assert migration.as_dict() == {"source": "v7", "target": "v8", "name": "noop"}

    def test_migration_rejects_bad_name(self) -> None:
        with pytest.raises(ValueError, match="name cannot be blank"):
            Migration(SchemaVersion.V7, SchemaVersion.V8, "  ", lambda payload: payload)

    def test_migration_rejects_bad_versions(self) -> None:
        with pytest.raises(ValueError, match="SchemaVersion"):
            Migration("v7", SchemaVersion.V8, "x", lambda payload: payload)

    def test_migration_transform_must_return_mapping(self) -> None:
        migration = Migration(SchemaVersion.V7, SchemaVersion.V8, "bad", lambda payload: [])
        with pytest.raises(MigrationError, match="did not return a mapping"):
            migration.apply({})

    def test_chain(self) -> None:
        assert len(MIGRATIONS) == 5
        assert migration_names(plan_for(SchemaVersion.V7, SchemaVersion.V8)) == (
            "normalize_entities",
            "normalize_preferences",
            "normalize_events",
            "normalize_documents",
            "stamp_schema",
        )
        assert all(step.source is SchemaVersion.V7 for step in MIGRATIONS)
        assert all(step.target is SchemaVersion.V8 for step in MIGRATIONS)

    def test_plan_noop(self) -> None:
        plan = plan_for("v8", "v8")
        assert isinstance(plan, MigrationPlan)
        assert plan.is_noop
        assert plan.names() == ()
        assert plan.apply({"a": 1}) == {"a": 1}
        assert plan.as_dict()["noop"] is True

    def test_plan_v7_v8(self) -> None:
        plan = plan_for(7, 8)
        assert not plan.is_noop
        assert len(plan.steps) == 5
        assert plan.as_dict()["source"] == "v7"

    def test_plan_unknown_path(self) -> None:
        with pytest.raises(MigrationError, match="Refusing downgrade"):
            plan_for(SchemaVersion.V8, SchemaVersion.V7)

    def test_refuse_downgrade(self) -> None:
        refuse_downgrade(SchemaVersion.V7, SchemaVersion.V8)
        refuse_downgrade(SchemaVersion.V7, SchemaVersion.V7)
        with pytest.raises(MigrationError, match="Refusing downgrade"):
            refuse_downgrade(SchemaVersion.V8, SchemaVersion.V7)
        with pytest.raises(MigrationError, match="Refusing downgrade"):
            plan_for("v8", "v7")

    def test_invalid_version(self) -> None:
        with pytest.raises(ValueError, match="Unknown schema version"):
            plan_for("v9", "v8")


class TestMigrationNormalization:
    def test_entities_are_normalized(self) -> None:
        migrated = migrate(legacy_payload(), "v7")
        assert migrated["schema"] == "v8"
        entities = migrated["entities"]
        assert [item["id"] for item in entities] == ["finding:f1", "note:n1"]
        assert entities[0]["title"] == "SQL injection"
        assert entities[1]["tags"] == ["ctf"]
        assert "notes" not in migrated

    def test_links_are_normalized(self) -> None:
        migrated = migrate(legacy_payload(), "v7")
        assert migrated["links"] == [
            {
                "source": "note:n1",
                "target": "finding:f1",
                "relation": "contains",
                "weight": 0.5,
            }
        ]

    def test_preferences_are_normalized(self) -> None:
        migrated = migrate(legacy_payload(), "v7")
        assert migrated["preferences"] == {
            "theme": "light",
            "density": "compact",
            "motion": "normal",
            "locale": "en",
            "reduced_motion": False,
        }
        assert "settings" not in migrated

    def test_preferences_override_settings(self) -> None:
        payload = legacy_payload()
        payload["preferences"] = {"theme": "dark"}
        assert migrate(payload, "v7")["preferences"]["theme"] == "dark"

    def test_unknown_preferences_dropped(self) -> None:
        payload = legacy_payload()
        payload["settings"]["font"] = "serif"
        assert "font" not in migrate(payload, "v7")["preferences"]

    def test_events_are_sequenced(self) -> None:
        migrated = migrate(legacy_payload(), "v7")
        events = migrated["events"]
        assert [event["sequence"] for event in events] == [1, 2]
        assert events[0]["kind"] == "domain"
        assert events[0]["topic"] == "note.created"
        assert events[1]["kind"] == "command"
        assert events[1]["topic"] == "command.executed"
        assert events[1]["fields"] == {"id": 1}
        assert "activity" not in migrated

    def test_events_keep_known_severity(self) -> None:
        payload = legacy_payload()
        payload["activity"][0]["severity"] = "WARNING"
        assert migrate(payload, "v7")["events"][1]["severity"] == "warning"

    def test_event_entity_is_canonicalized(self) -> None:
        payload = legacy_payload()
        payload["activity"][0]["entity"] = "note:n1"
        assert migrate(payload, "v7")["events"][1]["entity"] == "note:n1"

    def test_documents_are_checksummed(self) -> None:
        migrated = migrate(legacy_payload(), "v7")
        document = migrated["documents"][0]
        assert document["checksum"] == compute_checksum({"theme": "light"})
        assert document["checksum"] != "old"

    def test_schema_is_stamped(self) -> None:
        migrated = migrate(legacy_payload(), "v7")
        assert migrated["schema"] == "v8"
        assert migrated["version"] == "v8"
        assert migrated["migrations"] == [
            "normalize_entities",
            "normalize_preferences",
            "normalize_events",
            "normalize_documents",
        ]

    def test_empty_payload_migrates(self) -> None:
        migrated = migrate({}, "v7")
        assert migrated["entities"] == []
        assert migrated["events"] == []
        assert migrated["preferences"]["theme"] == "dark"

    def test_source_payload_is_not_mutated(self) -> None:
        payload = legacy_payload()
        before = compute_checksum(payload)
        migrate(payload, "v7")
        assert compute_checksum(payload) == before

    def test_second_migration_is_idempotent(self) -> None:
        first = migrate(legacy_payload(), "v7")
        second = migrate(first, "v8")
        assert second["entities"] == first["entities"]
        assert second["migrations"] == first["migrations"]


class TestMigrationErrors:
    @pytest.mark.parametrize(
        "mutation",
        [
            lambda payload: payload.update({"notes": "bad"}),
            lambda payload: payload.update({"notes": [{"title": "No id"}]}),
            lambda payload: payload["notes"].append(payload["notes"][0]),
            lambda payload: payload.update({"settings": []}),
            lambda payload: payload.update({"settings": {"theme": "neon"}}),
            lambda payload: payload.update({"activity": "bad"}),
            lambda payload: payload["activity"].append(payload["activity"][0]),
            lambda payload: payload["activity"][0].update({"index": 0}),
            lambda payload: payload["activity"][0].update({"type": "telepathy"}),
            lambda payload: payload["activity"][0].update({"message": "bad topic!"}),
            lambda payload: payload["activity"][0].update({"severity": "loud"}),
            lambda payload: payload["activity"][0].update({"fields": []}),
            lambda payload: payload.update({"documents": "bad"}),
            lambda payload: payload["documents"].append(payload["documents"][0]),
            lambda payload: payload["documents"][0].update({"body": []}),
            lambda payload: payload["links"].append({"source": "bad", "target": "note:n1"}),
            lambda payload: payload["links"].append(
                {"source": "note:n1", "target": "note:n1", "weight": 2}
            ),
        ],
    )
    def test_bad_payloads_rejected(self, mutation: Any) -> None:
        payload = legacy_payload()
        mutation(payload)
        with pytest.raises(MigrationError):
            migrate(payload, "v7")

    def test_unserializable_payload_rejected(self) -> None:
        with pytest.raises(MigrationError):
            migrate({"bad": object()}, "v7")

    def test_invalid_nested_payload_rejected(self) -> None:
        with pytest.raises(MigrationError):
            migrate({"notes": [], "nested": {"a": float("nan")}}, "v7")

    def test_noop_to_v7_leaves_payload_untouched(self) -> None:
        assert migrate({"schema": "v7"}, "v7", to_version="v7") == {"schema": "v7"}


class TestMigrationReceipt:
    def test_receipt(self) -> None:
        migrated, receipt = migrate_with_receipt(legacy_payload(), "v7")
        assert isinstance(receipt, MigrationReceipt)
        assert receipt.source is SchemaVersion.V7
        assert receipt.target is SchemaVersion.V8
        assert receipt.steps == plan_for("v7", "v8").names()
        assert receipt.checksum == compute_checksum(migrated)
        assert receipt.as_dict()["checksum"] == receipt.checksum

    def test_receipt_is_deterministic(self) -> None:
        _, first = migrate_with_receipt(legacy_payload(), "v7")
        _, second = migrate_with_receipt(legacy_payload(), "v7")
        assert first == second

    def test_noop_receipt(self) -> None:
        _, receipt = migrate_with_receipt({"schema": "v8"}, "v8")
        assert receipt.steps == ()
        assert receipt.source is SchemaVersion.V8


class TestMigrationValidation:
    def test_valid_result(self) -> None:
        migrated = migrate(legacy_payload(), "v7")
        report = validate_migration_result(migrated)
        assert report.ok
        assert report.as_dict()["errors"] == 0

    def test_missing_sections(self) -> None:
        report = validate_migration_result({"schema": "v8"})
        codes = {issue.code for issue in report.issues}
        assert CODE_INVALID_VALUE in codes
        assert "entities" in [issue.path for issue in report.issues]

    def test_wrong_schema(self) -> None:
        report = validate_migration_result({"schema": "v7"})
        assert any(issue.code == CODE_INVALID_VALUE for issue in report.issues)
        bad = validate_migration_result({"schema": "nine"})
        assert any(issue.code == CODE_INVALID_VERSION for issue in bad.issues)

    @pytest.mark.parametrize(
        "payload",
        [
            {"schema": "v8"},
            {"version": "v8"},
            {"schema": "v8", "version": "v7"},
        ],
    )
    def test_is_current(self, payload: dict[str, str]) -> None:
        assert is_current(payload)

    def test_is_current_false(self) -> None:
        assert not is_current({})
        assert not is_current({"schema": "v6"})

    def test_plan_apply_is_detached(self) -> None:
        payload = legacy_payload()
        result = plan_for("v7", "v8").apply(payload)
        result["entities"][0]["title"] = "Changed"
        assert payload["notes"][0]["title"] == "Kickoff"
