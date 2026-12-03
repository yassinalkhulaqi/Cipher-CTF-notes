"""Schema migrations from v7 payloads to the v8 platform foundation format.

Migration steps are pure, ordered functions. Applying the same chain twice is
safe, and a downgrade is refused rather than silently guessed.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from redscribe.v6.foundation.types import (
    EventKind,
    Preference,
    SchemaVersion,
    Severity,
    canonical_json,
    canonical_topic,
    validate_entity_id,
)
from redscribe.v6.foundation.validation import (
    CODE_INVALID_TYPE,
    CODE_INVALID_VALUE,
    ValidationReport,
    compute_checksum,
    validate_payload,
    validate_version_value,
)

Transform = Callable[[dict[str, Any]], dict[str, Any]]


class MigrationError(RuntimeError):
    """Raised when a migration cannot be planned or applied."""


@dataclass(frozen=True, slots=True)
class Migration:
    """One ordered, pure schema transformation."""

    source: SchemaVersion
    target: SchemaVersion
    name: str
    transform: Transform

    def __post_init__(self) -> None:
        if not self.name or not self.name.strip():
            raise ValueError("Migration name cannot be blank")
        if not isinstance(self.source, SchemaVersion) or not isinstance(self.target, SchemaVersion):
            raise ValueError("Migration versions must be SchemaVersion values")

    def apply(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Apply the transformation to a copied payload."""
        try:
            result = self.transform(dict(payload))
        except (ValueError, TypeError, KeyError) as error:
            raise MigrationError(f"Migration {self.name} failed: {error}") from error
        if not isinstance(result, dict):
            raise MigrationError(f"Migration {self.name} did not return a mapping")
        return result

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe description."""
        return {"source": self.source.value, "target": self.target.value, "name": self.name}


@dataclass(frozen=True, slots=True)
class MigrationPlan:
    """An ordered sequence of migrations between two schema versions."""

    source: SchemaVersion
    target: SchemaVersion
    steps: tuple[Migration, ...] = ()

    @property
    def is_noop(self) -> bool:
        """Return whether the plan has no work to do."""
        return not self.steps

    def names(self) -> tuple[str, ...]:
        """Return the ordered step names."""
        return tuple(step.name for step in self.steps)

    def apply(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Apply every step in order."""
        current = _copy_payload(payload)
        for step in self.steps:
            current = step.apply(current)
        return current

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "source": self.source.value,
            "target": self.target.value,
            "steps": self.names(),
            "noop": self.is_noop,
        }


@dataclass(frozen=True, slots=True)
class MigrationReceipt:
    """A deterministic receipt describing a completed migration."""

    source: SchemaVersion
    target: SchemaVersion
    steps: tuple[str, ...]
    checksum: str

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "source": self.source.value,
            "target": self.target.value,
            "steps": list(self.steps),
            "checksum": self.checksum,
        }


def _copy_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Copy a payload through canonical JSON so nested values are detached."""
    decoded = json.loads(canonical_json(payload))
    if not isinstance(decoded, dict):
        raise MigrationError("Migration payload must be an object")
    return decoded


def _normalize_entities(payload: dict[str, Any]) -> dict[str, Any]:
    """Fold legacy note records into the v8 entity list."""
    result = dict(payload)
    legacy = result.pop("notes", ())
    if isinstance(legacy, (str, bytes)) or not isinstance(legacy, Sequence):
        if "notes" in payload:
            raise MigrationError("Legacy notes must be a sequence")
        legacy = ()
    entities_value = result.get("entities", ())
    if not isinstance(entities_value, (list, tuple)):
        raise MigrationError("Entities must be a sequence")
    entities = list(entities_value)
    seen: set[str] = set()
    for entry in list(entities) + list(legacy):
        if not isinstance(entry, Mapping):
            raise MigrationError("Entity entries must be mappings")
        record = _normalize_entity_entry(entry)
        if record["id"] in seen:
            raise MigrationError(f"Duplicate entity id: {record['id']}")
        seen.add(record["id"])
        entities.append(record)
    entities.sort(key=lambda item: str(item["id"]))
    result["entities"] = entities
    links_value = result.get("links", ())
    if not isinstance(links_value, (list, tuple)):
        raise MigrationError("Links must be a sequence")
    result["links"] = sorted(
        (_normalize_link_entry(entry) for entry in links_value),
        key=lambda item: (item["source"], item["target"], item["relation"]),
    )
    return result


def _normalize_entity_entry(entry: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize one legacy or current entity entry."""
    raw_id = entry.get("id") or entry.get("key") or entry.get("value")
    if raw_id is None:
        raise MigrationError("Entity entry is missing an id")
    raw_kind = str(entry.get("kind", "note"))
    candidate = f"{raw_kind}:{raw_id}" if ":" not in str(raw_id) else str(raw_id)
    entity_id = validate_entity_id(candidate)
    title = entry.get("title") or entry.get("name")
    if not isinstance(title, str) or not title.strip():
        raise MigrationError(f"Entity {entity_id} has no title")
    tags = entry.get("tags", ())
    if isinstance(tags, str):
        tags = [tags]
    normalized_tags = sorted({str(tag).strip().casefold() for tag in tags if str(tag).strip()})
    return {
        "id": str(entity_id),
        "kind": entity_id.kind.value,
        "title": title.strip(),
        "summary": str(entry.get("summary", "")),
        "tags": normalized_tags,
        "revision": int(entry.get("revision", 1)),
        "metadata": dict(entry.get("metadata", {})),
    }


def _normalize_link_entry(entry: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize one entity link entry."""
    if not isinstance(entry, Mapping):
        raise MigrationError("Link entries must be mappings")
    source = validate_entity_id(str(entry.get("source", "")))
    target = validate_entity_id(str(entry.get("target", "")))
    relation = str(entry.get("relation", "relates")).strip().casefold() or "relates"
    weight = float(entry.get("weight", 1.0))
    if not 0.0 <= weight <= 1.0:
        raise MigrationError(f"Invalid link weight for {source} -> {target}")
    return {
        "source": str(source),
        "target": str(target),
        "relation": relation,
        "weight": weight,
    }


def _normalize_preferences(payload: dict[str, Any]) -> dict[str, Any]:
    """Fold legacy settings into the v8 preference block."""
    result = dict(payload)
    settings = result.pop("settings", {})
    if not isinstance(settings, Mapping):
        raise MigrationError("Legacy settings must be a mapping")
    existing = result.get("preferences", {})
    if not isinstance(existing, Mapping):
        raise MigrationError("Preferences must be a mapping")
    merged = {**dict(settings), **dict(existing)}
    allowed = {"theme", "density", "motion", "locale", "reduced_motion"}
    filtered = {key: value for key, value in merged.items() if key in allowed}
    try:
        preferences = Preference.from_dict(filtered)
    except (TypeError, ValueError) as error:
        raise MigrationError(f"Invalid preferences: {error}") from error
    result["preferences"] = preferences.as_dict()
    return result


def _normalize_events(payload: dict[str, Any]) -> dict[str, Any]:
    """Normalize legacy activity entries into sequenced events."""
    result = dict(payload)
    activity = result.pop("activity", ())
    if isinstance(activity, (str, bytes)) or not isinstance(activity, Sequence):
        if "activity" in payload:
            raise MigrationError("Legacy activity must be a sequence")
        activity = ()
    events_value = result.get("events", ())
    if not isinstance(events_value, (list, tuple)):
        raise MigrationError("Events must be a sequence")
    events = list(events_value)
    for entry in list(events) + list(activity):
        if not isinstance(entry, Mapping):
            raise MigrationError("Event entries must be mappings")
        events.append(_normalize_event_entry(entry))
    events.sort(key=lambda item: int(item["sequence"]))
    sequences = [int(item["sequence"]) for item in events]
    if len(set(sequences)) != len(sequences):
        raise MigrationError("Event sequences must be unique")
    result["events"] = events
    return result


def _normalize_event_entry(entry: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize one legacy event entry."""
    sequence = entry.get("sequence", entry.get("index"))
    if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 1:
        raise MigrationError("Event sequence must be a positive integer")
    try:
        kind = EventKind.parse(str(entry.get("kind", entry.get("type", "domain"))))
    except ValueError as error:
        raise MigrationError(f"Invalid event kind: {error}") from error
    raw_topic = entry.get("topic", entry.get("message", "migrated.event"))
    try:
        topic = canonical_topic(str(raw_topic))
    except ValueError as error:
        raise MigrationError(f"Invalid event topic: {error}") from error
    try:
        severity = Severity.parse(str(entry.get("severity", "info")))
    except ValueError as error:
        raise MigrationError(f"Invalid severity: {error}") from error
    fields = entry.get("fields", {})
    if not isinstance(fields, Mapping):
        raise MigrationError("Event fields must be a mapping")
    entity = entry.get("entity")
    if entity is not None and isinstance(entity, str):
        entity = str(validate_entity_id(entity))
    return {
        "sequence": sequence,
        "kind": kind.value,
        "topic": topic,
        "severity": severity.value,
        "entity": entity,
        "fields": dict(fields),
        "revision": int(entry.get("revision", 1)),
    }


def _normalize_documents(payload: dict[str, Any]) -> dict[str, Any]:
    """Ensure every vault document carries a deterministic checksum."""
    result = dict(payload)
    documents = result.get("documents", ())
    if isinstance(documents, (str, bytes)) or not isinstance(documents, (list, tuple)):
        raise MigrationError("Documents must be a sequence")
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in documents:
        if not isinstance(entry, Mapping):
            raise MigrationError("Document entries must be mappings")
        document_id = str(entry.get("id", ""))
        if not document_id or document_id in seen:
            raise MigrationError(f"Invalid or duplicate document id: {document_id}")
        seen.add(document_id)
        body = entry.get("body")
        if not isinstance(body, Mapping):
            raise MigrationError(f"Document {document_id} body must be a mapping")
        normalized.append(
            {
                "id": document_id,
                "version": int(entry.get("version", 1)),
                "body": dict(body),
                "checksum": compute_checksum(dict(body)),
            }
        )
    normalized.sort(key=lambda item: item["id"])
    result["documents"] = normalized
    return result


def _stamp_schema(payload: dict[str, Any]) -> dict[str, Any]:
    """Stamp the target schema and record the migration trail."""
    result = dict(payload)
    trail = list(result.get("migrations", ()))
    if "normalize_entities" not in trail:
        trail.extend(
            [
                "normalize_entities",
                "normalize_preferences",
                "normalize_events",
                "normalize_documents",
            ]
        )
    result["migrations"] = trail
    result["schema"] = SchemaVersion.V8.value
    result["version"] = SchemaVersion.V8.value
    return result


MIGRATIONS: tuple[Migration, ...] = (
    Migration(SchemaVersion.V7, SchemaVersion.V8, "normalize_entities", _normalize_entities),
    Migration(SchemaVersion.V7, SchemaVersion.V8, "normalize_preferences", _normalize_preferences),
    Migration(SchemaVersion.V7, SchemaVersion.V8, "normalize_events", _normalize_events),
    Migration(SchemaVersion.V7, SchemaVersion.V8, "normalize_documents", _normalize_documents),
    Migration(SchemaVersion.V7, SchemaVersion.V8, "stamp_schema", _stamp_schema),
)


def refuse_downgrade(source: SchemaVersion | str | int, target: SchemaVersion | str | int) -> None:
    """Refuse a migration whose target precedes its source."""
    start = SchemaVersion.parse(source)
    finish = SchemaVersion.parse(target)
    if finish.generation < start.generation:
        raise MigrationError(f"Refusing downgrade from {start.value} to {finish.value}")


def plan_for(
    source: SchemaVersion | str | int,
    target: SchemaVersion | str | int = SchemaVersion.V8,
) -> MigrationPlan:
    """Build an ordered plan between two schema versions."""
    start = SchemaVersion.parse(source)
    finish = SchemaVersion.parse(target)
    refuse_downgrade(start, finish)
    if start == finish:
        return MigrationPlan(source=start, target=finish, steps=())
    if start is not SchemaVersion.V7 or finish is not SchemaVersion.V8:
        raise MigrationError(f"No migration path from {start.value} to {finish.value}")
    return MigrationPlan(source=start, target=finish, steps=MIGRATIONS)


def migrate(
    payload: Mapping[str, Any],
    from_version: SchemaVersion | str | int,
    *,
    to_version: SchemaVersion | str | int = SchemaVersion.V8,
) -> dict[str, Any]:
    """Apply a validated migration plan to a payload copy."""
    report = validate_payload(payload, path="$")
    if not report.ok:
        first = report.first()
        raise MigrationError(first.message if first is not None else "Invalid payload")
    plan = plan_for(from_version, to_version)
    migrated = plan.apply(payload)
    if migrated.get("schema") != SchemaVersion.parse(to_version).value:
        raise MigrationError("Migration did not stamp the target schema")
    return migrated


def migrate_with_receipt(
    payload: Mapping[str, Any],
    from_version: SchemaVersion | str | int,
    *,
    to_version: SchemaVersion | str | int = SchemaVersion.V8,
) -> tuple[dict[str, Any], MigrationReceipt]:
    """Migrate a payload and return a deterministic receipt."""
    plan = plan_for(from_version, to_version)
    migrated = migrate(payload, from_version, to_version=to_version)
    receipt = MigrationReceipt(
        source=plan.source,
        target=plan.target,
        steps=plan.names(),
        checksum=compute_checksum(migrated),
    )
    return migrated, receipt


def validate_migration_result(
    payload: Mapping[str, Any],
    *,
    expected: SchemaVersion | str | int = SchemaVersion.V8,
) -> ValidationReport:
    """Validate the shape of a migrated payload."""
    report = ValidationReport()
    report.extend(validate_version_value(payload.get("schema"), "schema"))
    target = SchemaVersion.parse(expected)
    if payload.get("schema") != target.value:
        report.error(CODE_INVALID_VALUE, f"Schema must be {target.value}", "schema")
    if "entities" not in payload:
        report.error(CODE_INVALID_VALUE, "Migrated payload has no entities", "entities")
    if "events" not in payload:
        report.error(CODE_INVALID_VALUE, "Migrated payload has no events", "events")
    if "preferences" not in payload:
        report.error(CODE_INVALID_VALUE, "Migrated payload has no preferences", "preferences")
    if "documents" not in payload:
        report.error(CODE_INVALID_TYPE, "Migrated payload has no documents", "documents")
    return report


def migration_names(plan: MigrationPlan) -> tuple[str, ...]:
    """Return the names of a plan's steps."""
    return plan.names()


def is_current(payload: Mapping[str, Any]) -> bool:
    """Return whether a payload already uses the current schema."""
    return (
        payload.get("schema") == SchemaVersion.V8.value
        or payload.get("version") == SchemaVersion.V8.value
    )
