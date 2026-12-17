"""Deterministic validation for sync payloads, changes and checkpoints.

Validators never raise for user input: they accumulate structured
:class:`~redscribe.v6.foundation.types.ValidationIssue` values inside a
:class:`~redscribe.v6.foundation.validation.ValidationReport` so an API call can
return every problem in one reply. Constructors in :mod:`redscribe.v6.sync.types`
still raise ``ValueError`` for broken invariants; the helpers here are the
non-raising front door used by the service and the JSON API.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.foundation.validation import (
    CODE_INVALID_TYPE,
    CODE_INVALID_VALUE,
    CODE_MISSING_FIELD,
    CODE_TOO_LONG,
    CODE_TOO_MANY,
    CODE_UNKNOWN_FIELD,
    ValidationReport,
)
from redscribe.v6.foundation.validation import (
    validate_payload as validate_json_payload,
)
from redscribe.v6.sync.types import (
    MAX_COUNTER,
    MAX_LABEL_LENGTH,
    MAX_LAMPORT,
    MAX_REPLICA_ID_LENGTH,
    MAX_VECTOR_REPLICAS,
    ChangeEntry,
    ChangeKind,
    Checkpoint,
    ConflictStatus,
    ReplicaId,
    ResolutionStrategy,
    VersionVector,
    content_digest,
    is_digest,
)

CODE_INVALID_REPLICA = "invalid_replica"
CODE_INVALID_ENTITY = "invalid_entity"
CODE_INVALID_KIND = "invalid_kind"
CODE_INVALID_VECTOR = "invalid_vector"
CODE_INVALID_COUNTER = "invalid_counter"
CODE_INVALID_SEQUENCE = "invalid_sequence"
CODE_INVALID_LAMPORT = "invalid_lamport"
CODE_INVALID_DIGEST = "invalid_digest"
CODE_INVALID_PAYLOAD = "invalid_payload"
CODE_INVALID_STRATEGY = "invalid_strategy"
CODE_INVALID_CHECKPOINT = "invalid_checkpoint"
CODE_INVALID_STATUS = "invalid_status"
CODE_DUPLICATE = "duplicate"
CODE_UNKNOWN_REPLICA = "unknown_replica"
CODE_UNKNOWN_CHECKPOINT = "unknown_checkpoint"
CODE_COMPACTED = "compacted"
CODE_NOT_FOUND = "not_found"

CHANGE_FIELDS: frozenset[str] = frozenset(
    {
        "replica",
        "sequence",
        "entity_id",
        "kind",
        "revision",
        "lamport",
        "payload",
        "digest",
    }
)
CHECKPOINT_FIELDS: frozenset[str] = frozenset(
    {
        "checkpoint_id",
        "sequence",
        "entry_count",
        "state_digest",
        "log_digest",
        "label",
        "vector",
    }
)


def issue(code: str, message: str, path: str = "") -> ValidationIssue:
    """Build one validation issue."""
    return ValidationIssue(code=code, message=message, path=path)


def validate_replica_id(raw: object, path: str = "replica") -> tuple[ValidationIssue, ...]:
    """Validate a replica identifier without raising."""
    if isinstance(raw, ReplicaId):
        return ()
    if not isinstance(raw, str):
        return (issue(CODE_INVALID_TYPE, "Replica id must be a string", path),)
    if not raw:
        return (issue(CODE_INVALID_REPLICA, "Replica id cannot be blank", path),)
    if len(raw) > MAX_REPLICA_ID_LENGTH:
        return (
            issue(
                CODE_TOO_LONG,
                f"Replica id exceeds {MAX_REPLICA_ID_LENGTH} characters",
                path,
            ),
        )
    try:
        ReplicaId.parse(raw)
    except ValueError:
        return (
            issue(
                CODE_INVALID_REPLICA,
                "Replica id must start alphanumeric and contain only "
                "letters, digits, '.', '_' or '-'",
                path,
            ),
        )
    return ()


def validate_entity_id(raw: object, path: str = "entity_id") -> tuple[ValidationIssue, ...]:
    """Validate a sync entity identifier without raising."""
    if not isinstance(raw, str):
        return (issue(CODE_INVALID_TYPE, "Entity id must be a string", path),)
    if not raw:
        return (issue(CODE_INVALID_ENTITY, "Entity id cannot be blank", path),)
    from redscribe.v6.sync.types import MAX_ENTITY_ID_LENGTH, is_entity_id

    if len(raw) > MAX_ENTITY_ID_LENGTH:
        return (issue(CODE_TOO_LONG, f"Entity id exceeds {MAX_ENTITY_ID_LENGTH} characters", path),)
    if not is_entity_id(raw):
        return (
            issue(
                CODE_INVALID_ENTITY,
                "Entity id must start alphanumeric and contain only "
                "letters, digits, '.', '_' or '-'",
                path,
            ),
        )
    return ()


def validate_kind(raw: object, path: str = "kind") -> tuple[ValidationIssue, ...]:
    """Validate a change kind."""
    if isinstance(raw, ChangeKind):
        return ()
    if not isinstance(raw, str):
        return (issue(CODE_INVALID_TYPE, "Change kind must be a string", path),)
    try:
        ChangeKind.parse(raw)
    except ValueError:
        return (issue(CODE_INVALID_KIND, f"Unknown change kind: {raw}", path),)
    return ()


def validate_strategy(raw: object, path: str = "strategy") -> tuple[ValidationIssue, ...]:
    """Validate a conflict resolution strategy."""
    if isinstance(raw, ResolutionStrategy):
        return ()
    if not isinstance(raw, str):
        return (issue(CODE_INVALID_TYPE, "Strategy must be a string", path),)
    try:
        ResolutionStrategy.parse(raw)
    except ValueError:
        return (issue(CODE_INVALID_STRATEGY, f"Unknown resolution strategy: {raw}", path),)
    return ()


def validate_conflict_status(raw: object, path: str = "status") -> tuple[ValidationIssue, ...]:
    """Validate a conflict status."""
    if isinstance(raw, ConflictStatus):
        return ()
    if not isinstance(raw, str):
        return (issue(CODE_INVALID_TYPE, "Conflict status must be a string", path),)
    try:
        ConflictStatus.parse(raw)
    except ValueError:
        return (issue(CODE_INVALID_STATUS, f"Unknown conflict status: {raw}", path),)
    return ()


def validate_sequence(raw: object, path: str = "sequence") -> tuple[ValidationIssue, ...]:
    """Validate a positive per-replica sequence number."""
    if not isinstance(raw, int) or isinstance(raw, bool):
        return (issue(CODE_INVALID_TYPE, "Sequence must be an integer", path),)
    if raw < 1:
        return (issue(CODE_INVALID_SEQUENCE, "Sequence must be positive", path),)
    return ()


def validate_lamport(raw: object, path: str = "lamport") -> tuple[ValidationIssue, ...]:
    """Validate a Lamport clock value."""
    if not isinstance(raw, int) or isinstance(raw, bool):
        return (issue(CODE_INVALID_TYPE, "Lamport clock must be an integer", path),)
    if raw < 0:
        return (issue(CODE_INVALID_LAMPORT, "Lamport clock cannot be negative", path),)
    if raw > MAX_LAMPORT:
        return (issue(CODE_INVALID_LAMPORT, f"Lamport clock exceeds {MAX_LAMPORT}", path),)
    return ()


def validate_counter(raw: object, path: str = "counter") -> tuple[ValidationIssue, ...]:
    """Validate one version-vector counter."""
    if not isinstance(raw, int) or isinstance(raw, bool):
        return (issue(CODE_INVALID_TYPE, "Counter must be an integer", path),)
    if raw < 0:
        return (issue(CODE_INVALID_COUNTER, "Counter cannot be negative", path),)
    if raw > MAX_COUNTER:
        return (issue(CODE_INVALID_COUNTER, f"Counter exceeds {MAX_COUNTER}", path),)
    return ()


def validate_vector(
    raw: object,
    path: str = "revision",
    *,
    require: ReplicaId | str = "",
    require_at_least: int = 0,
) -> tuple[ValidationIssue, ...]:
    """Validate a version vector mapping or value."""
    if isinstance(raw, VersionVector):
        vector = raw
        issues: list[ValidationIssue] = []
    elif isinstance(raw, Mapping):
        issues = []
        for key in raw:
            issues.extend(validate_replica_id(key, f"{path}.{key}"))
            issues.extend(validate_counter(raw[key], f"{path}.{key}"))
        if len(raw) > MAX_VECTOR_REPLICAS:
            issues.append(
                issue(
                    CODE_TOO_MANY,
                    f"Version vector exceeds {MAX_VECTOR_REPLICAS} replicas",
                    path,
                )
            )
        try:
            vector = VersionVector.of({str(key): int(value) for key, value in raw.items()})
        except (ValueError, TypeError) as error:
            issues.append(issue(CODE_INVALID_VECTOR, str(error), path))
            return tuple(issues)
    else:
        return (issue(CODE_INVALID_TYPE, "Version vector must be a mapping", path),)
    if require:
        key = str(require)
        value = vector.get(key)
        if value < max(1, require_at_least):
            issues.append(
                issue(
                    CODE_INVALID_VECTOR,
                    f"Version vector must include {key} at counter {max(1, require_at_least)}",
                    path,
                )
            )
    return tuple(issues)


def validate_digest(
    raw: object,
    path: str = "digest",
    *,
    expected: str = "",
) -> tuple[ValidationIssue, ...]:
    """Validate a sha256 digest, optionally against an expected value."""
    if not isinstance(raw, str):
        return (issue(CODE_INVALID_TYPE, "Digest must be a string", path),)
    if not is_digest(raw):
        return (issue(CODE_INVALID_DIGEST, "Digest must be 64 lowercase hex characters", path),)
    if expected and raw != expected:
        return (issue(CODE_INVALID_DIGEST, "Digest does not match content", path),)
    return ()


def validate_payload(
    raw: object,
    path: str = "payload",
    *,
    kind: ChangeKind | str = ChangeKind.PUT,
) -> ValidationReport:
    """Validate a change payload for JSON safety and kind compatibility."""
    report = ValidationReport()
    resolved = ChangeKind.parse(kind)
    if raw is None:
        return report
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Payload must be a mapping", path)
    if resolved.is_delete and raw:
        report.error(CODE_INVALID_PAYLOAD, "Delete changes cannot carry a payload", path)
    report.merge(validate_json_payload(dict(raw), path=path))
    return report


def validate_change_payload(raw: object, path: str = "change") -> ValidationReport:
    """Validate a change write request before it is built."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Change must be a mapping", path)
    for name in ("replica", "sequence", "entity_id"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}")
    for key in sorted(set(raw) - CHANGE_FIELDS):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown change field: {key}", f"{path}.{key}")
    if "replica" in raw:
        report.extend(validate_replica_id(raw["replica"], f"{path}.replica"))
    if "sequence" in raw:
        report.extend(validate_sequence(raw["sequence"], f"{path}.sequence"))
    if "entity_id" in raw:
        report.extend(validate_entity_id(raw["entity_id"], f"{path}.entity_id"))
    if "kind" in raw:
        report.extend(validate_kind(raw["kind"], f"{path}.kind"))
    if "lamport" in raw:
        report.extend(validate_lamport(raw["lamport"], f"{path}.lamport"))
    replica = raw.get("replica", "")
    if "revision" in raw:
        report.extend(
            validate_vector(
                raw["revision"],
                f"{path}.revision",
                require=replica if isinstance(replica, str) else "",
            )
        )
    kind_value: object = raw.get("kind", ChangeKind.PUT.value)
    try:
        kind = ChangeKind.parse(str(kind_value))
    except ValueError:
        kind = ChangeKind.PUT
    report.merge(validate_payload(raw.get("payload", {}), f"{path}.payload", kind=kind))
    return report


def validate_change_entry(entry: object, path: str = "change") -> ValidationReport:
    """Validate an already built change entry, including its digest."""
    report = ValidationReport()
    if not isinstance(entry, ChangeEntry):
        return report.error(CODE_INVALID_TYPE, "Expected a ChangeEntry", path)
    report.extend(validate_replica_id(entry.replica, f"{path}.replica"))
    report.extend(validate_sequence(entry.sequence, f"{path}.sequence"))
    report.extend(validate_entity_id(entry.entity_id, f"{path}.entity_id"))
    report.extend(validate_lamport(entry.lamport, f"{path}.lamport"))
    report.extend(validate_vector(entry.revision, f"{path}.revision", require=entry.replica))
    report.extend(validate_digest(entry.digest, f"{path}.digest"))
    report.merge(validate_payload(entry.payload, f"{path}.payload", kind=entry.kind))
    return report


def validate_entity_payload(raw: object, path: str = "entity") -> ValidationReport:
    """Validate a local entity write request."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Entity request must be a mapping", path)
    if "entity_id" not in raw:
        report.error(CODE_MISSING_FIELD, "Missing field: entity_id", f"{path}.entity_id")
    else:
        report.extend(validate_entity_id(raw["entity_id"], f"{path}.entity_id"))
    if "kind" in raw:
        report.extend(validate_kind(raw["kind"], f"{path}.kind"))
    kind_value: object = raw.get("kind", ChangeKind.PUT.value)
    try:
        kind = ChangeKind.parse(str(kind_value))
    except ValueError:
        kind = ChangeKind.PUT
    report.merge(validate_payload(raw.get("payload", {}), f"{path}.payload", kind=kind))
    return report


def validate_checkpoint_payload(raw: object, path: str = "checkpoint") -> ValidationReport:
    """Validate a checkpoint record before it is built."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Checkpoint must be a mapping", path)
    for name in ("checkpoint_id", "sequence", "entry_count", "state_digest", "log_digest"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}")
    for key in sorted(set(raw) - CHECKPOINT_FIELDS):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown checkpoint field: {key}", f"{path}.{key}")
    checkpoint_id = raw.get("checkpoint_id")
    if checkpoint_id is not None and (
        not isinstance(checkpoint_id, str) or not checkpoint_id.startswith("ckpt-")
    ):
        report.error(
            CODE_INVALID_CHECKPOINT,
            "Checkpoint id must look like ckpt-000001",
            f"{path}.checkpoint_id",
        )
    for name in ("sequence", "entry_count"):
        value = raw.get(name)
        if value is not None and (
            not isinstance(value, int) or isinstance(value, bool) or value < 0
        ):
            report.error(
                CODE_INVALID_VALUE,
                f"Checkpoint {name} must be a non-negative integer",
                f"{path}.{name}",
            )
    for name in ("state_digest", "log_digest"):
        if name in raw:
            report.extend(validate_digest(raw[name], f"{path}.{name}"))
    label = raw.get("label")
    if label is not None and (not isinstance(label, str) or len(label) > MAX_LABEL_LENGTH):
        report.error(
            CODE_INVALID_VALUE,
            f"Checkpoint label must be at most {MAX_LABEL_LENGTH} characters",
            f"{path}.label",
        )
    if "vector" in raw:
        report.extend(validate_vector(raw["vector"], f"{path}.vector"))
    return report


def validate_checkpoint(checkpoint: object, path: str = "checkpoint") -> ValidationReport:
    """Validate a built checkpoint value."""
    report = ValidationReport()
    if not isinstance(checkpoint, Checkpoint):
        return report.error(CODE_INVALID_TYPE, "Expected a Checkpoint", path)
    report.extend(validate_digest(checkpoint.state_digest, f"{path}.state_digest"))
    report.extend(validate_digest(checkpoint.log_digest, f"{path}.log_digest"))
    return report


def validate_sync_request(raw: object, path: str = "sync") -> ValidationReport:
    """Validate a replica-to-replica sync request."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Sync request must be a mapping", path)
    for name in ("source", "target"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}")
        else:
            report.extend(validate_replica_id(raw[name], f"{path}.{name}"))
    if "strategy" in raw:
        report.extend(validate_strategy(raw["strategy"], f"{path}.strategy"))
    return report


def validate_resolution_request(raw: object, path: str = "resolution") -> ValidationReport:
    """Validate a conflict resolution request."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Resolution request must be a mapping", path)
    for name in ("replica", "conflict_id"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}")
    if "replica" in raw:
        report.extend(validate_replica_id(raw["replica"], f"{path}.replica"))
    conflict_id = raw.get("conflict_id")
    if conflict_id is not None and (not isinstance(conflict_id, str) or not conflict_id):
        report.error(CODE_INVALID_VALUE, "Conflict id cannot be blank", f"{path}.conflict_id")
    if "strategy" not in raw:
        report.error(CODE_MISSING_FIELD, "Missing field: strategy", f"{path}.strategy")
    else:
        report.extend(validate_strategy(raw["strategy"], f"{path}.strategy"))
    return report


def validate_restore_request(raw: object, path: str = "restore") -> ValidationReport:
    """Validate a checkpoint restore request."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Restore request must be a mapping", path)
    for name in ("replica", "checkpoint_id"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}")
    if "replica" in raw:
        report.extend(validate_replica_id(raw["replica"], f"{path}.replica"))
    checkpoint_id = raw.get("checkpoint_id")
    if checkpoint_id is not None and (
        not isinstance(checkpoint_id, str) or not checkpoint_id.startswith("ckpt-")
    ):
        report.error(
            CODE_INVALID_CHECKPOINT,
            "Checkpoint id must look like ckpt-000001",
            f"{path}.checkpoint_id",
        )
    return report


def validate_change_list(raw: object, path: str = "query") -> ValidationReport:
    """Validate a change listing query."""
    report = ValidationReport()
    if raw is None:
        return report
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Query must be a mapping", path)
    allowed = {"replica", "entity_id", "limit", "offset"}
    for key in sorted(set(raw) - allowed):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown query field: {key}", f"{path}.{key}")
    if "replica" in raw:
        report.extend(validate_replica_id(raw["replica"], f"{path}.replica"))
    if "entity_id" in raw:
        report.extend(validate_entity_id(raw["entity_id"], f"{path}.entity_id"))
    for name in ("limit", "offset"):
        value = raw.get(name)
        if value is not None and (
            not isinstance(value, int) or isinstance(value, bool) or value < 0
        ):
            report.error(
                CODE_INVALID_VALUE,
                f"{name} must be a non-negative integer",
                f"{path}.{name}",
            )
    return report


def validate_entries(
    entries: Sequence[object],
    path: str = "entries",
) -> ValidationReport:
    """Validate a sequence of decoded change entries."""
    report = ValidationReport()
    if isinstance(entries, (str, bytes)) or not isinstance(entries, Sequence):
        return report.error(CODE_INVALID_TYPE, "Entries must be a sequence", path)
    seen: set[str] = set()
    for position, entry in enumerate(entries):
        child = f"{path}[{position}]"
        if isinstance(entry, ChangeEntry):
            report.merge(validate_change_entry(entry, child))
            identity = entry.change_id
        elif isinstance(entry, Mapping):
            report.merge(validate_change_payload(entry, child))
            identity = f"{entry.get('replica', '')}@{entry.get('sequence', '')}"
        else:
            report.error(CODE_INVALID_TYPE, "Entry must be a change or mapping", child)
            continue
        if identity in seen:
            report.error(CODE_DUPLICATE, f"Duplicate change: {identity}", child)
        seen.add(identity)
    return report


def validate_state_digest(
    raw: object,
    expected: str,
    path: str = "state_digest",
) -> tuple[ValidationIssue, ...]:
    """Validate an entity-state digest against the expected value."""
    issues = validate_digest(raw, path)
    if issues:
        return issues
    if str(raw) != expected:
        return (issue(CODE_INVALID_DIGEST, "State digest does not match materialized state", path),)
    return ()


def digest_of_entries(entries: Sequence[ChangeEntry]) -> str:
    """Return a deterministic digest for a sequence of changes."""
    return content_digest([entry.as_dict() for entry in entries])


def first_issue_code(issues: Sequence[ValidationIssue]) -> str:
    """Return the code of the first issue, or an empty string."""
    return issues[0].code if issues else ""
