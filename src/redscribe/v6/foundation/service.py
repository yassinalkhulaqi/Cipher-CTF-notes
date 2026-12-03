"""The v6 foundation service that orchestrates every subsystem."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.foundation.entities import EntityGraph, EntityRecord, EntityStore
from redscribe.v6.foundation.events import EventBus
from redscribe.v6.foundation.migrations import migrate
from redscribe.v6.foundation.registry import (
    CapabilityRegistry,
    CommandRegistry,
    CommandResult,
    CommandSpec,
)
from redscribe.v6.foundation.storage import Document, IntegrityError, VaultStore
from redscribe.v6.foundation.types import (
    Capability,
    EntityId,
    EntityKind,
    EntityLink,
    EventCursor,
    EventKind,
    EventRecord,
    Preference,
    SchemaVersion,
    Severity,
    ValidationIssue,
    ValueChange,
    canonical_json,
    validate_entity_id,
)
from redscribe.v6.foundation.validation import (
    ValidationReport,
    validate_entity_payload,
    validate_preference_payload,
    validate_snapshot_payload,
)

Handler = Callable[[Mapping[str, Any]], object]

DEFAULT_COMMANDS: tuple[CommandSpec, ...] = (
    CommandSpec(
        id="entity.create",
        title="Create entity",
        category="entities",
        summary="Create a typed entity record",
        binding="ctrl+n",
        keywords=("new", "note", "finding"),
        requires=(Capability.WRITE,),
        priority=20,
    ),
    CommandSpec(
        id="entity.search",
        title="Search entities",
        category="entities",
        summary="Search entity titles and tags",
        binding="ctrl+shift+f",
        keywords=("find", "query", "filter"),
        requires=(Capability.READ,),
        priority=18,
    ),
    CommandSpec(
        id="event.query",
        title="Query events",
        category="activity",
        summary="Read a page from the event log",
        keywords=("log", "activity", "history"),
        requires=(Capability.READ,),
    ),
    CommandSpec(
        id="preferences.set",
        title="Update preferences",
        category="settings",
        summary="Apply a partial preference update",
        keywords=("theme", "density", "settings"),
        requires=(Capability.WRITE,),
    ),
    CommandSpec(
        id="vault.put",
        title="Store document",
        category="vault",
        summary="Write a checksummed document",
        keywords=("save", "secret", "store"),
        requires=(Capability.VAULT,),
        danger=True,
    ),
    CommandSpec(
        id="health",
        title="Health report",
        category="system",
        summary="Report subsystem counts and integrity",
        keywords=("status", "diagnostics"),
        requires=(Capability.READ,),
    ),
)


class FoundationError(RuntimeError):
    """Raised for invalid service-level operations."""


@dataclass(frozen=True, slots=True)
class HistoryEntry:
    """A named, restorable service state."""

    label: str
    state: Mapping[str, Any]

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe description."""
        return {"label": self.label, "checksum": canonical_json(self.state)}


@dataclass(slots=True)
class _ServiceState:
    """Mutable counters that are not part of the exported snapshot."""

    undo_stack: list[HistoryEntry] = field(default_factory=list)
    redo_stack: list[HistoryEntry] = field(default_factory=list)
    handlers: dict[str, Handler] = field(default_factory=dict)


class FoundationService:
    """Facade coordinating events, registries, entities, vault and settings."""

    def __init__(
        self,
        *,
        bus: EventBus | None = None,
        commands: CommandRegistry | None = None,
        capabilities: CapabilityRegistry | None = None,
        entities: EntityStore | None = None,
        vault: VaultStore | None = None,
        preferences: Preference | None = None,
        role: str = "viewer",
    ) -> None:
        self.bus = EventBus() if bus is None else bus
        self.commands = CommandRegistry() if commands is None else commands
        self.capabilities = CapabilityRegistry() if capabilities is None else capabilities
        self.entities = EntityStore() if entities is None else entities
        self.vault = VaultStore() if vault is None else vault
        self.preferences = Preference() if preferences is None else preferences
        self.role = role
        self._state = _ServiceState()
        self.capabilities.register_role("viewer", (Capability.READ,))
        self.capabilities.register_role(
            "editor",
            (Capability.READ, Capability.WRITE, Capability.GRAPH),
        )
        self.capabilities.register_role(
            "admin",
            tuple(Capability),
        )
        for spec in DEFAULT_COMMANDS:
            if self.commands.get(spec.id) is None:
                self.commands.add(spec)
        self._install_handlers()

    def _install_handlers(self) -> None:
        """Install the built-in command executors."""
        self._state.handlers = {
            "entity.create": self._handle_entity_create,
            "entity.search": self._handle_entity_search,
            "event.query": self._handle_event_query,
            "preferences.set": self._handle_preferences,
            "vault.put": self._handle_vault_put,
            "health": self._handle_health,
        }

    def register_handler(self, command_id: str, handler: Handler) -> Handler:
        """Register or replace a command executor."""
        if self.commands.get(command_id) is None:
            raise FoundationError(f"Unknown command: {command_id}")
        self._state.handlers[command_id] = handler
        return handler

    def _handle_entity_create(self, params: Mapping[str, Any]) -> EntityRecord:
        """Create an entity from command parameters."""
        return self.put_entity(params)

    def _handle_entity_search(self, params: Mapping[str, Any]) -> tuple[EntityRecord, ...]:
        """Search entities from command parameters."""
        return self.search_entities(str(params.get("query", "")))

    def _handle_event_query(self, params: Mapping[str, Any]) -> tuple[EventRecord, ...]:
        """Query events from command parameters."""
        return self.query_events(
            EventCursor(
                sequence=int(params.get("sequence", 0)),
                limit=int(params.get("limit", 50)),
            )
        )

    def _handle_preferences(self, params: Mapping[str, Any]) -> dict[str, object]:
        """Apply preferences from command parameters."""
        updated, _ = self.set_preferences(params)
        return updated.as_dict()

    def _handle_vault_put(self, params: Mapping[str, Any]) -> Document:
        """Store a document from command parameters."""
        document_id = str(params.get("id", ""))
        body = params.get("body", {})
        if not isinstance(body, Mapping):
            raise FoundationError("Vault body must be a mapping")
        return self.put_document(document_id, body)

    def _handle_health(self, params: Mapping[str, Any]) -> dict[str, object]:
        """Return the health report."""
        return self.health_report()

    def emit(
        self,
        kind: EventKind | str,
        topic: str,
        *,
        severity: Severity | str = Severity.INFO,
        entity: EntityId | None = None,
        fields: Mapping[str, Any] | None = None,
    ) -> EventRecord:
        """Append one event to the bus."""
        return self.bus.append(kind, topic, severity=severity, entity=entity, fields=fields)

    def query_events(self, cursor: EventCursor | None = None) -> tuple[EventRecord, ...]:
        """Return a page of events."""
        return self.bus.query(cursor)

    def validate(self) -> ValidationReport:
        """Validate every subsystem and merge their issues."""
        report = ValidationReport()
        report.extend(self.entities.validate())
        report.extend(self.vault.integrity_check())
        for issue in self.capabilities.validate():
            report.add(
                ValidationIssue(
                    code=issue.code,
                    message=issue.message,
                    path=f"capabilities.{issue.path}".rstrip("."),
                )
            )
        report.extend(self.commands.validate())
        return report

    def put_entity(self, record: EntityRecord | Mapping[str, Any]) -> EntityRecord:
        """Insert or update an entity, recording undo state."""
        candidate = self._coerce_record(record)
        report = validate_entity_payload(candidate.as_dict())
        if not report.ok:
            raise FoundationError(report.as_error("invalid_entity").message)
        self._record("entity.put")
        stored = self.entities.put(candidate)
        self.emit(
            EventKind.DOMAIN,
            "entity.put",
            severity=Severity.SUCCESS,
            entity=stored.id,
            fields={"title": stored.title, "revision": stored.revision},
        )
        return stored

    def _coerce_record(self, record: EntityRecord | Mapping[str, Any]) -> EntityRecord:
        """Validate and normalize an entity input."""
        if isinstance(record, EntityRecord):
            return record
        if isinstance(record, Mapping):
            try:
                return EntityRecord.from_dict(record)
            except (ValueError, TypeError, KeyError) as error:
                raise FoundationError(str(error)) from error
        raise FoundationError("Entity input must be a record or mapping")

    def get_entity(self, entity_id: EntityId | str) -> EntityRecord | None:
        """Return an entity by identifier."""
        return self.entities.get(entity_id)

    def delete_entity(self, entity_id: EntityId | str) -> bool:
        """Delete an entity, recording undo state."""
        if self.entities.get(entity_id) is None:
            return False
        self._record("entity.delete")
        removed = self.entities.delete(entity_id)
        self.emit(
            EventKind.DOMAIN,
            "entity.delete",
            severity=Severity.WARNING,
            entity=validate_entity_id(entity_id),
        )
        return removed

    def link_entities(
        self,
        source: EntityId | str,
        target: EntityId | str,
        relation: str = "relates",
        weight: float = 1.0,
    ) -> EntityLink:
        """Create an entity link and audit it."""
        self._record("entity.link")
        link = self.entities.link_ids(source, target, relation, weight)
        self.emit(
            EventKind.DOMAIN,
            "entity.link",
            entity=link.source,
            fields={"target": str(link.target), "relation": link.relation},
        )
        return link

    def search_entities(
        self,
        query: str,
        *,
        kinds: Iterable[EntityKind | str] = (),
    ) -> tuple[EntityRecord, ...]:
        """Search the entity store."""
        return self.entities.search(query, kinds=kinds)

    def graph(self) -> EntityGraph:
        """Return a graph view of the entity store."""
        return self.entities.graph()

    def put_document(
        self,
        document_id: str,
        body: Mapping[str, Any],
        *,
        label: str = "",
    ) -> Document:
        """Store a checksummed document, recording undo state."""
        if not self.vault.in_transaction:
            self._record("vault.put")
        document = self.vault.put(document_id, body, label=label)
        self.emit(
            EventKind.STORAGE,
            "vault.put",
            severity=Severity.SUCCESS,
            fields={"document": document_id, "version": document.version},
        )
        return document

    def get_document(self, document_id: str) -> Document | None:
        """Return a document by identifier."""
        return self.vault.get(document_id)

    def delete_document(self, document_id: str) -> bool:
        """Delete a document, recording undo state."""
        if self.vault.get(document_id) is None:
            return False
        self._record("vault.delete")
        removed = self.vault.delete(document_id)
        self.emit(
            EventKind.STORAGE,
            "vault.delete",
            severity=Severity.WARNING,
            fields={"document": document_id},
        )
        return removed

    def begin_transaction(self, label: str = "") -> None:
        """Open a vault transaction."""
        self.vault.begin(label)

    def commit_transaction(self) -> tuple[Document, ...]:
        """Commit staged vault writes."""
        applied = self.vault.commit()
        self.emit(
            EventKind.STORAGE,
            "vault.commit",
            severity=Severity.SUCCESS,
            fields={"count": len(applied)},
        )
        return applied

    def rollback_transaction(self) -> int:
        """Discard staged vault writes."""
        count = self.vault.rollback()
        self.emit(EventKind.STORAGE, "vault.rollback", fields={"discarded": count})
        return count

    def set_preferences(
        self,
        values: Mapping[str, Any],
    ) -> tuple[Preference, tuple[ValueChange, ...]]:
        """Validate and apply a partial preference update."""
        report = validate_preference_payload(values)
        if not report.ok:
            raise FoundationError(report.as_error("invalid_preferences").message)
        self._record("preferences.set")
        updated, changes = self.preferences.overrides(values)
        self.preferences = updated
        self.emit(
            EventKind.PREFERENCE,
            "preferences.set",
            severity=Severity.SUCCESS,
            fields={
                "changes": [change.as_dict() for change in changes if change.changed],
            },
        )
        return updated, changes

    def grant_capability(self, role: str, capability: Capability | str) -> None:
        """Grant a capability and audit the security change."""
        self.capabilities.grant(role, capability)
        self.emit(
            EventKind.SECURITY,
            "capability.grant",
            severity=Severity.WARNING,
            fields={"role": role, "capability": Capability.parse(capability).value},
        )

    def revoke_capability(self, role: str, capability: Capability | str) -> bool:
        """Revoke a capability and audit the outcome."""
        revoked = self.capabilities.revoke(role, capability)
        if revoked:
            self.emit(
                EventKind.SECURITY,
                "capability.revoke",
                severity=Severity.WARNING,
                fields={"role": role, "capability": Capability.parse(capability).value},
            )
        return revoked

    def set_role(self, role: str) -> None:
        """Switch the active role used for command dispatch."""
        if role not in self.capabilities.roles():
            raise FoundationError(f"Unknown role: {role}")
        self.role = role

    def dispatch_command(
        self,
        query: str,
        *,
        params: Mapping[str, Any] | None = None,
        role: str | None = None,
    ) -> CommandResult:
        """Resolve, authorize and execute a command."""
        active_role = self.role if role is None else role
        granted = self.capabilities.capabilities(active_role)
        spec = self.commands.get(query.strip())
        if spec is None:
            spec = self.commands.resolve(query, capabilities=granted)
        if spec is None:
            self.emit(
                EventKind.COMMAND,
                "command.missing",
                severity=Severity.WARNING,
                fields={"query": query, "role": active_role},
            )
            return CommandResult(command_id=query, status="missing", reason="No matching command")
        missing = self.capabilities.require(active_role, spec.requires)
        if missing:
            self.emit(
                EventKind.SECURITY,
                "command.denied",
                severity=Severity.WARNING,
                fields={"command": spec.id, "role": active_role},
            )
            return CommandResult(
                command_id=spec.id,
                status="denied",
                reason=missing[0].message,
            )
        handler = self._state.handlers.get(spec.id)
        if handler is None:
            return CommandResult(
                command_id=spec.id,
                status="missing",
                reason=f"No handler for command: {spec.id}",
            )
        values = {} if params is None else dict(params)
        try:
            data = handler(values)
        except (FoundationError, KeyError, ValueError, IntegrityError) as error:
            self.emit(
                EventKind.COMMAND,
                "command.failed",
                severity=Severity.ERROR,
                fields={"command": spec.id, "error": str(error)},
            )
            return CommandResult(
                command_id=spec.id,
                status="failed",
                reason=f"{type(error).__name__}: {error}",
            )
        self.emit(
            EventKind.COMMAND,
            "command.executed",
            severity=Severity.SUCCESS,
            fields={"command": spec.id, "role": active_role},
        )
        return CommandResult(command_id=spec.id, status="ok", data=data)

    def health_report(self) -> dict[str, object]:
        """Return a deterministic health summary."""
        report = self.validate()
        digest = self.bus.digest()
        status = "ok" if report.ok and self.vault.is_valid() else "degraded"
        return {
            "status": status,
            "schema": SchemaVersion.V8.value,
            "role": self.role,
            "counts": {
                "entities": len(self.entities),
                "documents": len(self.vault),
                "events": len(self.bus),
                "commands": len(self.commands),
                "roles": len(self.capabilities),
            },
            "sequence": self.bus.sequence,
            "digest": digest.as_dict(),
            "issues": [issue.as_dict() for issue in report.issues],
            "vault_valid": self.vault.is_valid(),
            "undo_depth": len(self._state.undo_stack),
            "redo_depth": len(self._state.redo_stack),
        }

    def snapshot(self) -> dict[str, object]:
        """Return a complete, serializable service snapshot."""
        return {
            "version": SchemaVersion.V8.value,
            "schema": SchemaVersion.V8.value,
            "entities": self.entities.snapshot(),
            "documents": self.vault.snapshot(),
            "preferences": self.preferences.as_dict(),
            "events": self.bus.snapshot(),
            "capabilities": self.capabilities.snapshot(),
            "role": self.role,
        }

    def restore(self, snapshot: Mapping[str, Any]) -> None:
        """Validate and restore a service snapshot."""
        report = validate_snapshot_payload(snapshot)
        if not report.ok:
            raise FoundationError(report.as_error("invalid_snapshot").message)
        self._restore_entities(snapshot.get("entities", {}), snapshot.get("links", ()))
        self._restore_documents(snapshot.get("documents", {}))
        self._restore_events(snapshot.get("events", {}))
        self.preferences = Preference.from_dict(snapshot.get("preferences", {}))
        grants = snapshot.get("capabilities", {})
        if isinstance(grants, Mapping):
            self.capabilities.restore(grants)
        role = str(snapshot.get("role", self.role))
        if role in self.capabilities.roles():
            self.role = role
        self._state.undo_stack.clear()
        self._state.redo_stack.clear()
        self.emit(EventKind.SYSTEM, "service.restored", severity=Severity.WARNING)

    def _restore_entities(self, entities: object, links: object) -> None:
        """Restore entities from either a snapshot or a migrated payload."""
        if isinstance(entities, Mapping):
            self.entities.restore(entities)
            return
        if not isinstance(entities, (list, tuple)):
            raise FoundationError("Snapshot entities must be a mapping or sequence")
        link_values = tuple(links) if isinstance(links, (list, tuple)) else ()
        self.entities.restore({"entities": list(entities), "links": list(link_values)})

    def _restore_documents(self, documents: object) -> None:
        """Restore documents, synthesizing revision history for v8 payloads."""
        if isinstance(documents, Mapping):
            self.vault.restore(documents)
            return
        if not isinstance(documents, (list, tuple)):
            raise FoundationError("Snapshot documents must be a mapping or sequence")
        history = [
            {
                "document_id": entry["id"],
                "version": int(entry.get("version", 1)),
                "checksum": str(entry.get("checksum", "")),
                "label": "import",
            }
            for entry in documents
            if isinstance(entry, Mapping) and "id" in entry
        ]
        self.vault.restore({"documents": list(documents), "history": history})

    def _restore_events(self, events: object) -> None:
        """Restore events from a snapshot mapping or a migrated event list."""
        if isinstance(events, Mapping):
            self.bus.restore(events)
            return
        if isinstance(events, (list, tuple)):
            self.bus.restore({"records": list(events)})
            return
        raise FoundationError("Snapshot events must be a mapping or sequence")

    def export_payload(self) -> dict[str, object]:
        """Export a v8 payload suitable for migration testing."""
        return {
            "schema": SchemaVersion.V8.value,
            "version": SchemaVersion.V8.value,
            "entities": [record.as_dict() for record in self.entities.list()],
            "links": [link.as_dict() for link in self.entities.edges()],
            "events": [record.as_dict() for record in self.bus.records()],
            "documents": [document.as_dict() for document in self.vault.list()],
            "preferences": self.preferences.as_dict(),
            "migrations": [],
        }

    def import_payload(self, payload: Mapping[str, Any], from_version: str | int) -> None:
        """Migrate and import a legacy payload into the live service."""
        migrated = migrate(payload, from_version)
        self.restore(migrated)

    def _state_snapshot(self) -> dict[str, Any]:
        """Capture the in-memory state used by undo and redo."""
        decoded = json.loads(canonical_json(self.snapshot()))
        if not isinstance(decoded, dict):
            raise FoundationError("Service state is not serializable")
        return decoded

    def _record(self, label: str) -> None:
        """Push the current state onto the undo stack."""
        self._state.undo_stack.append(HistoryEntry(label=label, state=self._state_snapshot()))
        if len(self._state.undo_stack) > 50:
            self._state.undo_stack.pop(0)
        self._state.redo_stack.clear()

    def undo(self) -> bool:
        """Restore the state before the most recent recorded mutation."""
        if not self._state.undo_stack:
            return False
        entry = self._state.undo_stack.pop()
        self._state.redo_stack.append(HistoryEntry(label=entry.label, state=self._state_snapshot()))
        self._restore_silent(entry.state)
        self.emit(
            EventKind.SYSTEM,
            "service.undo",
            fields={"label": entry.label},
        )
        return True

    def redo(self) -> bool:
        """Reapply the most recently undone mutation."""
        if not self._state.redo_stack:
            return False
        entry = self._state.redo_stack.pop()
        self._state.undo_stack.append(HistoryEntry(label=entry.label, state=self._state_snapshot()))
        self._restore_silent(entry.state)
        self.emit(
            EventKind.SYSTEM,
            "service.redo",
            fields={"label": entry.label},
        )
        return True

    def _restore_silent(self, state: Mapping[str, Any]) -> None:
        """Restore state without emitting events or touching history."""
        entities = state.get("entities", {})
        documents = state.get("documents", {})
        events = state.get("events", {})
        if not isinstance(entities, Mapping) or not isinstance(documents, Mapping):
            raise FoundationError("Invalid undo state")
        if not isinstance(events, Mapping):
            raise FoundationError("Invalid undo event state")
        self.entities.restore(entities)
        self.vault.restore(documents)
        self.bus.restore(events)
        self.preferences = Preference.from_dict(state.get("preferences", {}))
        role = str(state.get("role", self.role))
        if role in self.capabilities.roles():
            self.role = role

    @property
    def undo_depth(self) -> int:
        """Return the number of available undo steps."""
        return len(self._state.undo_stack)

    @property
    def redo_depth(self) -> int:
        """Return the number of available redo steps."""
        return len(self._state.redo_stack)

    def history_labels(self) -> tuple[str, ...]:
        """Return recorded undo labels in chronological order."""
        return tuple(entry.label for entry in self._state.undo_stack)

    def clear_history(self) -> None:
        """Drop undo and redo stacks."""
        self._state.undo_stack.clear()
        self._state.redo_stack.clear()


def create_service(role: str = "viewer") -> FoundationService:
    """Build a service with sensible defaults."""
    return FoundationService(role=role)


def service_signature(service: FoundationService) -> str:
    """Return a deterministic checksum of a service snapshot."""
    return canonical_json(service.snapshot())
