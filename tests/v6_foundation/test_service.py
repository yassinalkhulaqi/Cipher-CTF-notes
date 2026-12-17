"""Tests for the v6 foundation service orchestration."""

from __future__ import annotations

import pytest

from redscribe.v6.foundation.entities import EntityRecord
from redscribe.v6.foundation.events import EventBus
from redscribe.v6.foundation.registry import CapabilityRegistry, CommandRegistry, CommandSpec
from redscribe.v6.foundation.service import (
    DEFAULT_COMMANDS,
    FoundationError,
    FoundationService,
    HistoryEntry,
    create_service,
    service_signature,
)
from redscribe.v6.foundation.storage import VaultStore
from redscribe.v6.foundation.types import (
    Capability,
    EntityId,
    EntityLink,
    EventCursor,
    Preference,
)


def entity_payload(value: str, title: str) -> dict[str, str]:
    return {"id": f"note:{value}", "title": title}


class TestServiceConstruction:
    def test_defaults(self) -> None:
        service = create_service()
        assert service.role == "viewer"
        assert len(service.commands) >= len(DEFAULT_COMMANDS)
        assert "reader" not in service.capabilities.roles()
        assert service.capabilities.has("viewer", Capability.READ)
        assert service.capabilities.has("editor", Capability.WRITE)
        assert service.capabilities.has("admin", Capability.ADMIN)
        assert service.preferences == Preference()
        assert service.bus.sequence == 0

    def test_custom_role(self) -> None:
        service = create_service("admin")
        assert service.role == "admin"
        with pytest.raises(FoundationError, match="Unknown role"):
            service.set_role("wizard")

    def test_default_commands_registered(self) -> None:
        service = create_service()
        for spec in DEFAULT_COMMANDS:
            assert service.commands.get(spec.id) is not None

    def test_injected_components(self) -> None:
        bus = EventBus()
        vault = VaultStore()
        service = FoundationService(bus=bus, vault=vault)
        assert service.bus is bus
        assert service.vault is vault

    def test_handler_registration(self) -> None:
        service = create_service("admin")

        def handler(params):
            return {"ok": True}

        assert service.register_handler("health", handler) is handler
        with pytest.raises(FoundationError, match="Unknown command"):
            service.register_handler("missing", handler)

    def test_service_signature_is_stable(self) -> None:
        assert service_signature(create_service()) == service_signature(create_service())


class TestEventsAndPreferences:
    def test_emit(self) -> None:
        service = create_service()
        record = service.emit("domain", "entity.created", fields={"id": "n1"})
        assert record.sequence == 1
        assert service.bus.last() is record

    def test_query_events(self) -> None:
        service = create_service()
        service.emit("domain", "a.b")
        service.emit("audit", "c.d", severity="warning")
        assert tuple(record.sequence for record in service.query_events()) == (1, 2)
        assert tuple(
            record.sequence for record in service.query_events(EventCursor(sequence=1))
        ) == (2,)

    def test_set_preferences(self) -> None:
        service = create_service()
        updated, changes = service.set_preferences({"theme": "light", "density": "compact"})
        assert updated.theme == "light"
        assert service.preferences.density == "compact"
        assert len(changes) == 2
        assert len(service.bus.by_topic("preferences.set")) == 1

    @pytest.mark.parametrize(
        "values",
        [{"theme": "neon"}, {"font": "serif"}, {"reduced_motion": "yes"}, []],
    )
    def test_invalid_preferences(self, values: object) -> None:
        service = create_service()
        with pytest.raises(FoundationError):
            service.set_preferences(values)

    def test_capability_grant_and_revoke(self) -> None:
        service = create_service("admin")
        service.grant_capability("viewer", "vault")
        assert service.capabilities.has("viewer", "vault")
        assert service.revoke_capability("viewer", "vault")
        assert not service.revoke_capability("viewer", "vault")
        assert len(service.bus.by_topic("capability.grant")) == 1
        assert len(service.bus.by_topic("capability.revoke")) == 1

    def test_set_role(self) -> None:
        service = create_service()
        service.set_role("editor")
        assert service.role == "editor"


class TestEntityOperations:
    def test_put_get(self) -> None:
        service = create_service()
        stored = service.put_entity(entity_payload("n1", "Note"))
        assert isinstance(stored, EntityRecord)
        assert service.get_entity("note:n1") == stored
        assert len(service.bus.by_topic("entity.put")) == 1

    def test_put_accepts_entity_record(self) -> None:
        service = create_service()
        record = EntityRecord(id=EntityId("n1"), title="Note")
        assert service.put_entity(record).id == record.id

    @pytest.mark.parametrize(
        "payload",
        [{}, {"id": "bad id", "title": "Note"}, {"id": "note:n1", "title": ""}],
    )
    def test_put_invalid(self, payload: dict[str, str]) -> None:
        service = create_service()
        with pytest.raises(FoundationError):
            service.put_entity(payload)

    def test_delete(self) -> None:
        service = create_service()
        service.put_entity(entity_payload("n1", "Note"))
        assert service.delete_entity("note:n1")
        assert service.get_entity("note:n1") is None
        assert not service.delete_entity("note:n1")
        assert len(service.bus.by_topic("entity.delete")) == 1

    def test_link(self) -> None:
        service = create_service()
        service.put_entity(entity_payload("n1", "Note"))
        service.put_entity({"id": "finding:f1", "title": "Finding"})
        link = service.link_entities("note:n1", "finding:f1", "contains")
        assert link.relation == "contains"
        assert service.graph().degree("note:n1") == 1

    def test_search(self) -> None:
        service = create_service()
        service.put_entity(entity_payload("n1", "Kickoff"))
        assert service.search_entities("kickoff")[0].id.value == "n1"

    def test_validate_entities(self) -> None:
        service = create_service()
        service.put_entity(entity_payload("n1", "Note"))
        assert service.validate().ok


class TestVaultOperations:
    def test_put_and_get(self) -> None:
        service = create_service()
        document = service.put_document("settings", {"theme": "dark"})
        assert service.get_document("settings") == document
        assert len(service.bus.by_topic("vault.put")) == 1

    def test_delete(self) -> None:
        service = create_service()
        service.put_document("settings", {"theme": "dark"})
        assert service.delete_document("settings")
        assert not service.delete_document("settings")

    def test_transaction(self) -> None:
        service = create_service()
        service.begin_transaction("batch")
        service.put_document("a", {"v": 1})
        assert service.vault.get("a") is None
        applied = service.commit_transaction()
        assert len(applied) == 1
        assert service.vault.get("a") is not None
        assert len(service.bus.by_topic("vault.commit")) == 1

    def test_rollback(self) -> None:
        service = create_service()
        service.begin_transaction("batch")
        service.put_document("a", {"v": 1})
        assert service.rollback_transaction() == 1
        assert service.vault.get("a") is None
        assert len(service.bus.by_topic("vault.rollback")) == 1

    def test_nested_transaction_error(self) -> None:
        service = create_service()
        service.begin_transaction()
        with pytest.raises(Exception, match="already open"):
            service.begin_transaction()
        service.rollback_transaction()

    def test_integrity(self) -> None:
        service = create_service()
        service.put_document("a", {"v": 1})
        assert service.vault.is_valid()
        assert service.health_report()["status"] == "ok"


class TestCommandDispatch:
    def test_builtin_commands(self) -> None:
        service = create_service("admin")
        result = service.dispatch_command("health")
        assert result.ok
        assert result.data["status"] == "ok"
        assert len(service.bus.by_topic("command.executed")) == 1

    def test_entity_create_dispatch(self) -> None:
        service = create_service("admin")
        result = service.dispatch_command(
            "entity.create",
            params={"id": "note:n1", "title": "From command"},
        )
        assert result.ok
        assert service.get_entity("note:n1") is not None

    def test_entity_search_dispatch(self) -> None:
        service = create_service("admin")
        service.put_entity(entity_payload("n1", "Kickoff"))
        result = service.dispatch_command("find", params={"query": "kickoff"})
        assert result.ok
        assert len(result.data) == 1

    def test_event_query_dispatch(self) -> None:
        service = create_service("admin")
        service.emit("domain", "a.b")
        result = service.dispatch_command("event.query", params={"sequence": 0, "limit": 5})
        assert result.ok
        assert len(result.data) == 1

    def test_preferences_dispatch(self) -> None:
        service = create_service("admin")
        result = service.dispatch_command("preferences.set", params={"theme": "light"})
        assert result.ok
        assert service.preferences.theme == "light"

    def test_vault_dispatch(self) -> None:
        service = create_service("admin")
        result = service.dispatch_command(
            "vault.put",
            params={"id": "settings", "body": {"theme": "dark"}},
        )
        assert result.ok
        assert service.get_document("settings") is not None

    def test_denied_command(self) -> None:
        service = create_service("viewer")
        result = service.dispatch_command("vault.put", params={"id": "a", "body": {"v": 1}})
        assert result.status == "denied"
        assert len(service.bus.by_topic("command.denied")) == 1

    def test_missing_command(self) -> None:
        service = create_service()
        result = service.dispatch_command("teleport")
        assert result.status == "missing"
        assert len(service.bus.by_topic("command.missing")) == 1

    def test_failed_command(self) -> None:
        service = create_service("admin")
        result = service.dispatch_command("entity.create", params={"id": "bad id", "title": "X"})
        assert result.status == "failed"
        assert len(service.bus.by_topic("command.failed")) == 1

    def test_role_override(self) -> None:
        service = create_service("viewer")
        assert service.dispatch_command("health", role="admin").ok
        assert service.dispatch_command("vault.put", role="admin", params={}).status == "failed"

    def test_custom_command(self) -> None:
        service = create_service("admin")
        spec = CommandSpec("custom", "Custom", "test", "A custom command")
        service.commands.add(spec)
        service.register_handler("custom", lambda params: {"value": 42})
        result = service.dispatch_command("custom")
        assert result.ok
        assert result.data == {"value": 42}

    def test_custom_registries(self) -> None:
        commands = CommandRegistry()
        capabilities = CapabilityRegistry()
        service = FoundationService(commands=commands, capabilities=capabilities)
        assert service.commands is commands
        assert service.capabilities is capabilities


class TestHealthAndValidation:
    def test_health_report(self) -> None:
        service = create_service("admin")
        service.put_entity(entity_payload("n1", "Note"))
        service.put_document("settings", {"theme": "dark"})
        service.emit("domain", "entity.created")
        report = service.health_report()
        assert report["status"] == "ok"
        assert report["counts"] == {
            "entities": 1,
            "documents": 1,
            "events": service.bus.sequence,
            "commands": len(service.commands),
            "roles": 3,
        }
        assert report["sequence"] == service.bus.sequence
        assert report["digest"]["count"] == service.bus.sequence
        assert report["vault_valid"] is True

    def test_validation_report(self) -> None:
        service = create_service()
        report = service.validate()
        assert report.ok
        assert service.validate().as_dict()["issues"] == []

    def test_degraded_health(self) -> None:
        service = create_service()
        link = EntityLink(EntityId("n1"), EntityId("missing"))
        service.entities._links[link.key] = link
        report = service.health_report()
        assert report["status"] == "degraded"

    def test_capability_validation_surface(self) -> None:
        service = create_service()
        service.capabilities._grants["bad role"] = frozenset({Capability.READ})
        report = service.validate()
        assert any("capabilities" in issue.path for issue in report.issues)


class TestSnapshotAndRestore:
    def test_snapshot_shape(self) -> None:
        service = create_service("admin")
        service.put_entity(entity_payload("n1", "Note"))
        snapshot = service.snapshot()
        assert snapshot["schema"] == "v8"
        assert snapshot["role"] == "admin"
        assert "entities" in snapshot
        assert "documents" in snapshot
        assert "events" in snapshot
        assert "capabilities" in snapshot

    def test_snapshot_roundtrip(self) -> None:
        service = create_service("admin")
        service.put_entity(entity_payload("n1", "Note"))
        service.put_document("settings", {"theme": "dark"})
        service.set_preferences({"theme": "light"})
        snapshot = service.snapshot()
        restored = create_service()
        restored.restore(snapshot)
        assert restored.get_entity("note:n1") == service.get_entity("note:n1")
        assert restored.get_document("settings") == service.get_document("settings")
        assert restored.preferences == service.preferences
        assert restored.role == "admin"
        assert restored.undo_depth == 0

    def test_restore_invalid(self) -> None:
        service = create_service()
        with pytest.raises(FoundationError):
            service.restore({"schema": "v8"})
        with pytest.raises(FoundationError):
            service.restore({"version": "v8", "entities": 1})

    def test_export_payload(self) -> None:
        service = create_service()
        service.put_entity(entity_payload("n1", "Note"))
        payload = service.export_payload()
        assert payload["schema"] == "v8"
        assert payload["entities"][0]["id"] == "note:n1"

    def test_import_legacy_payload(self) -> None:
        service = create_service()
        service.import_payload(
            {
                "notes": [{"id": "n1", "title": "Legacy"}],
                "settings": {"theme": "light"},
                "activity": [{"index": 1, "type": "domain", "message": "Legacy/Event"}],
                "documents": [],
            },
            "v7",
        )
        assert service.get_entity("note:n1") is not None
        assert service.preferences.theme == "light"
        assert len(service.bus.records()) >= 1


class TestUndoRedo:
    def test_undo_redo_entity(self) -> None:
        service = create_service("admin")
        service.put_entity(entity_payload("n1", "Original"))
        assert service.undo_depth == 1
        assert service.undo()
        assert service.get_entity("note:n1") is None
        assert service.redo_depth == 1
        assert service.redo()
        assert service.get_entity("note:n1").title == "Original"
        assert service.undo_depth == 1

    def test_undo_updated_entity(self) -> None:
        service = create_service("admin")
        service.put_entity(entity_payload("n1", "First"))
        service.put_entity(entity_payload("n1", "Second"))
        assert service.get_entity("note:n1").title == "Second"
        assert service.undo()
        assert service.get_entity("note:n1").title == "First"

    def test_undo_preferences(self) -> None:
        service = create_service()
        service.set_preferences({"theme": "light"})
        assert service.undo()
        assert service.preferences.theme == "dark"
        assert service.redo()
        assert service.preferences.theme == "light"

    def test_undo_empty(self) -> None:
        service = create_service()
        assert not service.undo()
        assert not service.redo()

    def test_new_mutation_clears_redo(self) -> None:
        service = create_service()
        service.set_preferences({"theme": "light"})
        service.undo()
        assert service.redo_depth == 1
        service.set_preferences({"density": "compact"})
        assert service.redo_depth == 0

    def test_history_labels(self) -> None:
        service = create_service()
        service.set_preferences({"theme": "light"})
        service.put_entity(entity_payload("n1", "Note"))
        assert service.history_labels() == ("preferences.set", "entity.put")
        assert all(isinstance(label, str) for label in service.history_labels())

    def test_clear_history(self) -> None:
        service = create_service()
        service.set_preferences({"theme": "light"})
        service.clear_history()
        assert service.undo_depth == 0
        assert service.redo_depth == 0

    def test_history_entry(self) -> None:
        entry = HistoryEntry("label", {"a": 1})
        assert entry.as_dict()["label"] == "label"
        assert "checksum" in entry.as_dict()

    def test_undo_limit(self) -> None:
        service = create_service()
        for index in range(60):
            service.emit("system", "tick", fields={"index": index})
            service._record("tick")
        assert len(service._state.undo_stack) == 50
