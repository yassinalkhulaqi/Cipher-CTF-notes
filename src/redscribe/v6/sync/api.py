"""Typed request/reply layer over the v6 sync engine.

The API is a stateless router: every route reads its payload from a mapping,
calls one engine operation and renders the result inside the same success or
error envelope the foundation uses (``data``/``meta`` or ``error``/``meta``).
Transport concerns (HTTP, stdio, IPC) stay outside; :class:`SyncApi` only
produces :class:`ApiReply` values with a status code and a JSON-safe body.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, TypeGuard

from redscribe.v6.foundation.types import (
    API_VERSION,
    ApiEnvelope,
    ApiError,
    ApiMeta,
    ValidationIssue,
    canonical_json,
)
from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.sync.service import SyncEngine, SyncError
from redscribe.v6.sync.storage import BackupIntegrityError, ChangeLogError
from redscribe.v6.sync.types import (
    ChangeEntry,
    Checkpoint,
    ResolutionOutcome,
    ResolutionStrategy,
    clamp_limit,
    clamp_offset,
    content_digest,
    is_change_id,
)
from redscribe.v6.sync.validation import (
    validate_change_list,
    validate_change_payload,
    validate_entity_id,
    validate_replica_id,
    validate_resolution_request,
    validate_restore_request,
    validate_strategy,
    validate_sync_request,
)

RouteHandler = Callable[[Mapping[str, Any]], object]

STATUS_OK = 200
STATUS_CREATED = 201
STATUS_BAD_REQUEST = 400
STATUS_NOT_FOUND = 404
STATUS_CONFLICT = 409
STATUS_UNPROCESSABLE = 422
STATUS_INTERNAL = 500

ROUTE_HEALTH = "health"
ROUTE_REPLICA_LIST = "replica.list"
ROUTE_REPLICA_CREATE = "replica.create"
ROUTE_REPLICA_GET = "replica.get"
ROUTE_CHANGE_RECORD = "change.record"
ROUTE_CHANGE_APPEND = "change.append"
ROUTE_CHANGE_LIST = "change.list"
ROUTE_CHANGE_GET = "change.get"
ROUTE_SYNC_PLAN = "sync.plan"
ROUTE_SYNC_PULL = "sync.pull"
ROUTE_SYNC_PUSH = "sync.push"
ROUTE_SYNC_COMPARE = "sync.compare"
ROUTE_CONFLICT_LIST = "conflict.list"
ROUTE_CONFLICT_RESOLVE = "conflict.resolve"
ROUTE_CHECKPOINT_CREATE = "checkpoint.create"
ROUTE_CHECKPOINT_LIST = "checkpoint.list"
ROUTE_CHECKPOINT_RESTORE = "checkpoint.restore"
ROUTE_LOG_COMPACT = "log.compact"
ROUTE_STATE_GET = "state.get"
ROUTE_VALIDATE = "validate"

ROUTE_SUMMARIES: dict[str, str] = {
    ROUTE_HEALTH: "Engine counts, vectors and integrity",
    ROUTE_REPLICA_LIST: "List replicas with pending counts",
    ROUTE_REPLICA_CREATE: "Register a new replica",
    ROUTE_REPLICA_GET: "Read one replica summary",
    ROUTE_CHANGE_RECORD: "Record a local change on a replica",
    ROUTE_CHANGE_APPEND: "Ingest a change from a peer",
    ROUTE_CHANGE_LIST: "Page through the change log",
    ROUTE_CHANGE_GET: "Read one change by id",
    ROUTE_SYNC_PLAN: "Plan the catch-up for a replica",
    ROUTE_SYNC_PULL: "Apply every pending change to a replica",
    ROUTE_SYNC_PUSH: "Push peer changes into a replica",
    ROUTE_SYNC_COMPARE: "Compare two replica vectors",
    ROUTE_CONFLICT_LIST: "List conflict records for a replica",
    ROUTE_CONFLICT_RESOLVE: "Resolve a conflict with a strategy",
    ROUTE_CHECKPOINT_CREATE: "Create an integrity-checked backup",
    ROUTE_CHECKPOINT_LIST: "List stored backups",
    ROUTE_CHECKPOINT_RESTORE: "Restore a replica to a backup",
    ROUTE_LOG_COMPACT: "Compact the change log",
    ROUTE_STATE_GET: "Read materialized state",
    ROUTE_VALIDATE: "Validate the whole engine",
}


@dataclass(frozen=True, slots=True)
class ApiReply:
    """A status code paired with an error or success envelope body."""

    status: int
    body: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not 100 <= self.status <= 599:
            raise ValueError(f"Invalid HTTP status: {self.status}")
        if not isinstance(self.body, Mapping):
            raise ValueError("Reply body must be a mapping")
        object.__setattr__(self, "body", dict(self.body))

    @property
    def ok(self) -> bool:
        """Return whether the reply indicates success."""
        return 200 <= self.status < 300

    @property
    def request_id(self) -> str:
        """Return the request id from the envelope metadata."""
        meta = self.body.get("meta")
        if isinstance(meta, Mapping):
            return str(meta.get("request_id", ""))
        return ""

    @property
    def etag(self) -> str:
        """Return the entity tag from the envelope metadata."""
        meta = self.body.get("meta")
        if isinstance(meta, Mapping):
            return str(meta.get("etag", ""))
        return ""

    def data(self) -> Any:
        """Return the success payload, or ``None`` for an error reply."""
        return self.body.get("data") if self.ok else None

    def error(self) -> dict[str, Any]:
        """Return the error payload, or an empty mapping for a success reply."""
        value = self.body.get("error")
        return dict(value) if isinstance(value, Mapping) else {}

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"status": self.status, "body": dict(self.body)}


class SyncApi:
    """A stateless router that delegates all work to a :class:`SyncEngine`."""

    def __init__(self, engine: SyncEngine, *, version: str = API_VERSION) -> None:
        self.engine = engine
        self.version = version
        self._counter = 0
        self._routes: dict[str, RouteHandler] = {
            ROUTE_HEALTH: self._route_health,
            ROUTE_REPLICA_LIST: self._route_replica_list,
            ROUTE_REPLICA_CREATE: self._route_replica_create,
            ROUTE_REPLICA_GET: self._route_replica_get,
            ROUTE_CHANGE_RECORD: self._route_change_record,
            ROUTE_CHANGE_APPEND: self._route_change_append,
            ROUTE_CHANGE_LIST: self._route_change_list,
            ROUTE_CHANGE_GET: self._route_change_get,
            ROUTE_SYNC_PLAN: self._route_sync_plan,
            ROUTE_SYNC_PULL: self._route_sync_pull,
            ROUTE_SYNC_PUSH: self._route_sync_push,
            ROUTE_SYNC_COMPARE: self._route_sync_compare,
            ROUTE_CONFLICT_LIST: self._route_conflict_list,
            ROUTE_CONFLICT_RESOLVE: self._route_conflict_resolve,
            ROUTE_CHECKPOINT_CREATE: self._route_checkpoint_create,
            ROUTE_CHECKPOINT_LIST: self._route_checkpoint_list,
            ROUTE_CHECKPOINT_RESTORE: self._route_checkpoint_restore,
            ROUTE_LOG_COMPACT: self._route_log_compact,
            ROUTE_STATE_GET: self._route_state_get,
            ROUTE_VALIDATE: self._route_validate,
        }

    def routes(self) -> tuple[str, ...]:
        """Return all route names in stable order."""
        return tuple(sorted(self._routes))

    def describe(self) -> dict[str, object]:
        """Return a route manifest for clients."""
        return {
            "version": self.version,
            "routes": [
                {"name": name, "summary": ROUTE_SUMMARIES.get(name, "")} for name in self.routes()
            ],
        }

    def next_request_id(self) -> str:
        """Return a monotonic request identifier."""
        self._counter += 1
        return f"sync-{self._counter:06d}"

    def handle(
        self,
        route: str,
        payload: object | None = None,
        *,
        request_id: str = "",
    ) -> ApiReply:
        """Dispatch one route and always return an envelope."""
        identifier = request_id or self.next_request_id()
        if request_id:
            self._counter = max(self._counter, _request_number(request_id))
        handler = self._routes.get(route)
        if handler is None:
            return self.error_reply(
                code="unknown_route",
                message=f"Unknown route: {route}",
                status=STATUS_NOT_FOUND,
                request_id=identifier,
            )
        values: object = {} if payload is None else payload
        if not isinstance(values, Mapping):
            return self.error_reply(
                code="invalid_request",
                message="Payload must be a mapping",
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
            )
        try:
            data = handler(values)
        except KeyError as error:
            return self.error_reply(
                code="not_found",
                message=f"Missing resource: {error.args[0] if error.args else 'unknown'}",
                status=STATUS_NOT_FOUND,
                request_id=identifier,
            )
        except BackupIntegrityError as error:
            return self.error_reply(
                code="integrity_error",
                message=str(error),
                status=STATUS_CONFLICT,
                request_id=identifier,
            )
        except (SyncError, ChangeLogError) as error:
            return self.error_reply(
                code="conflict",
                message=str(error),
                status=STATUS_CONFLICT,
                request_id=identifier,
            )
        except (ValueError, TypeError) as error:
            return self.error_reply(
                code="invalid_request",
                message=str(error),
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
            )
        status = (
            STATUS_CREATED
            if route
            in {
                ROUTE_REPLICA_CREATE,
                ROUTE_CHANGE_RECORD,
                ROUTE_CHANGE_APPEND,
                ROUTE_CHECKPOINT_CREATE,
            }
            else STATUS_OK
        )
        page, per_page, total = 1, 50, 0
        if _is_page_data(data):
            page = int(data["page"])
            per_page = int(data["per_page"])
            total = int(data["total"])
            data = data["items"]
        return self.success(
            data,
            request_id=identifier,
            status=status,
            page=page,
            per_page=per_page,
            total=total,
        )

    def success(
        self,
        data: object,
        *,
        request_id: str = "",
        status: int = STATUS_OK,
        page: int = 1,
        per_page: int = 50,
        total: int = 0,
    ) -> ApiReply:
        """Build a success reply with an ETag."""
        identifier = request_id or self.next_request_id()
        rendered = canonical_json(data)
        meta = ApiMeta.for_page(identifier, page, per_page, total).with_etag(_hash_tag(rendered))
        envelope = ApiEnvelope(data=data, meta=meta)
        body: dict[str, object] = envelope.as_dict()
        meta_payload: dict[str, object] = meta.as_dict()
        meta_payload["version"] = self.version
        body["meta"] = meta_payload
        return ApiReply(status=status, body=body)

    def error_reply(
        self,
        *,
        code: str,
        message: str,
        status: int,
        request_id: str = "",
        details: Mapping[str, Any] | None = None,
        path: str = "",
    ) -> ApiReply:
        """Build an error envelope."""
        identifier = request_id or self.next_request_id()
        error = ApiError(
            code=code,
            message=message,
            details={} if details is None else dict(details),
        )
        if path:
            error = error.with_detail("path", path)
        meta = ApiMeta(request_id=identifier, version=self.version)
        return ApiReply(status=status, body={"error": error.as_dict(), "meta": meta.as_dict()})

    def health(self) -> ApiReply:
        """Return the engine health report."""
        return self.handle(ROUTE_HEALTH)

    def replica_list(self) -> ApiReply:
        """List replicas."""
        return self.handle(ROUTE_REPLICA_LIST)

    def replica_create(
        self,
        replica: str,
        *,
        strategy: str | None = None,
    ) -> ApiReply:
        """Register a replica."""
        payload: dict[str, object] = {"replica": replica}
        if strategy is not None:
            payload["strategy"] = strategy
        return self.handle(ROUTE_REPLICA_CREATE, payload)

    def replica_get(self, replica: str) -> ApiReply:
        """Read one replica summary."""
        return self.handle(ROUTE_REPLICA_GET, {"replica": replica})

    def change_record(
        self,
        replica: str,
        entity_id: str,
        payload: Mapping[str, Any] | None = None,
        *,
        kind: str = "put",
    ) -> ApiReply:
        """Record a local change."""
        return self.handle(
            ROUTE_CHANGE_RECORD,
            {
                "replica": replica,
                "entity_id": entity_id,
                "payload": {} if payload is None else dict(payload),
                "kind": kind,
            },
        )

    def change_append(self, change: Mapping[str, Any]) -> ApiReply:
        """Ingest a full change from a peer."""
        return self.handle(ROUTE_CHANGE_APPEND, change)

    def change_list(
        self,
        *,
        replica: str | None = None,
        entity_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> ApiReply:
        """Page through the change log."""
        query: dict[str, object] = {"limit": limit, "offset": offset}
        if replica is not None:
            query["replica"] = replica
        if entity_id is not None:
            query["entity_id"] = entity_id
        return self.handle(ROUTE_CHANGE_LIST, query)

    def change_get(self, change_id: str) -> ApiReply:
        """Read one change."""
        return self.handle(ROUTE_CHANGE_GET, {"change_id": change_id})

    def sync_plan(self, replica: str) -> ApiReply:
        """Plan a replica's catch-up."""
        return self.handle(ROUTE_SYNC_PLAN, {"replica": replica})

    def sync_pull(self, replica: str) -> ApiReply:
        """Apply pending changes to a replica."""
        return self.handle(ROUTE_SYNC_PULL, {"replica": replica})

    def sync_push(self, replica: str, entries: list[object]) -> ApiReply:
        """Push peer changes into a replica."""
        return self.handle(ROUTE_SYNC_PUSH, {"replica": replica, "entries": entries})

    def sync_compare(self, source: str, target: str) -> ApiReply:
        """Compare two replicas."""
        return self.handle(ROUTE_SYNC_COMPARE, {"source": source, "target": target})

    def conflict_list(self, replica: str, *, open_only: bool = False) -> ApiReply:
        """List conflicts for a replica."""
        return self.handle(
            ROUTE_CONFLICT_LIST,
            {"replica": replica, "open_only": open_only},
        )

    def conflict_resolve(
        self,
        replica: str,
        conflict_id: str,
        strategy: str,
    ) -> ApiReply:
        """Resolve a conflict."""
        return self.handle(
            ROUTE_CONFLICT_RESOLVE,
            {"replica": replica, "conflict_id": conflict_id, "strategy": strategy},
        )

    def checkpoint_create(self, replica: str, label: str = "") -> ApiReply:
        """Create a backup."""
        return self.handle(
            ROUTE_CHECKPOINT_CREATE,
            {"replica": replica, "label": label},
        )

    def checkpoint_list(self) -> ApiReply:
        """List backups."""
        return self.handle(ROUTE_CHECKPOINT_LIST)

    def checkpoint_restore(self, replica: str, checkpoint_id: str) -> ApiReply:
        """Restore a replica to a backup."""
        return self.handle(
            ROUTE_CHECKPOINT_RESTORE,
            {"replica": replica, "checkpoint_id": checkpoint_id},
        )

    def log_compact(self) -> ApiReply:
        """Compact the change log."""
        return self.handle(ROUTE_LOG_COMPACT)

    def state_get(self, replica: str, *, entity_id: str | None = None) -> ApiReply:
        """Read materialized state."""
        payload: dict[str, object] = {"replica": replica}
        if entity_id is not None:
            payload["entity_id"] = entity_id
        return self.handle(ROUTE_STATE_GET, payload)

    def validate(self) -> ApiReply:
        """Validate the whole engine."""
        return self.handle(ROUTE_VALIDATE)

    def _route_health(self, values: Mapping[str, Any]) -> dict[str, object]:
        return self.engine.health_report()

    def _route_replica_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        ids = self.engine.replica_ids()
        items = [self.engine.summary(key).as_dict() for key in ids]
        return self._page_data(items, 1, clamp_limit(len(items) or 1), len(items))

    def _route_replica_create(self, values: Mapping[str, Any]) -> dict[str, object]:
        replica = values.get("replica")
        _require(validate_replica_id(replica, "replica"))
        strategy = values.get("strategy")
        if strategy is not None:
            _require(validate_strategy(strategy, "strategy"))
        created = self.engine.add_replica(
            str(replica),
            strategy=ResolutionStrategy.parse(str(strategy))
            if strategy is not None
            else ResolutionStrategy.LAMPORT_LAST_WRITER,
        )
        return self.engine.summary(created.id).as_dict()

    def _route_replica_get(self, values: Mapping[str, Any]) -> dict[str, object]:
        replica = values.get("replica")
        _require(validate_replica_id(replica, "replica"))
        return self.engine.summary(str(replica)).as_dict()

    def _route_change_record(self, values: Mapping[str, Any]) -> dict[str, object]:
        replica = values.get("replica")
        _require(validate_replica_id(replica, "replica"))
        entity_id = values.get("entity_id")
        _require(validate_entity_id(entity_id, "entity_id"))
        payload = values.get("payload", {})
        if not isinstance(entity_id, str):
            raise ValueError("entity_id must be a string")
        if payload is None:
            payload = {}
        if not isinstance(payload, Mapping):
            raise ValueError("payload must be a mapping")
        kind = values.get("kind", "put")
        entry = self.engine.record(
            str(replica),
            entity_id,
            payload,
            kind=str(kind),
        )
        return entry.as_dict()

    def _route_change_append(self, values: Mapping[str, Any]) -> dict[str, object]:
        apply_to = values.get("apply_to")
        change_payload = {
            key: value for key, value in values.items() if key not in {"apply_to", "change_id"}
        }
        _require_report(validate_change_payload(change_payload))
        entry = self.engine.append(change_payload)
        if apply_to is not None:
            self.engine.replica(str(apply_to)).apply(entry)
        return entry.as_dict()

    def _route_change_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        _require_report(validate_change_list(values, "query"))
        offset = clamp_offset(values.get("offset", 0))
        limit = clamp_limit(values.get("limit", 50))
        replica_value = values.get("replica")
        entity_value = values.get("entity_id")
        entries = self.engine.changes(
            replica_id=None if replica_value is None else str(replica_value),
            entity_id=None if entity_value is None else str(entity_value),
            offset=offset,
            limit=limit,
        )
        total_entries = self.engine.changes(
            replica_id=None if replica_value is None else str(replica_value),
            entity_id=None if entity_value is None else str(entity_value),
        )
        page = offset // limit + 1
        return self._page_data(
            [entry.as_dict() for entry in entries],
            page,
            limit,
            len(total_entries),
        )

    def _route_change_get(self, values: Mapping[str, Any]) -> dict[str, object]:
        change_id = values.get("change_id")
        if not is_change_id(change_id):
            raise ValueError("change_id must look like replica@sequence")
        return self.engine.change(str(change_id)).as_dict()

    def _route_sync_plan(self, values: Mapping[str, Any]) -> dict[str, object]:
        replica = values.get("replica")
        _require(validate_replica_id(replica, "replica"))
        return self.engine.plan_catch_up(str(replica)).as_dict()

    def _route_sync_pull(self, values: Mapping[str, Any]) -> list[object]:
        replica = values.get("replica")
        _require(validate_replica_id(replica, "replica"))
        return [result.as_dict() for result in self.engine.pull(str(replica))]

    def _route_sync_push(self, values: Mapping[str, Any]) -> list[object]:
        replica = values.get("replica")
        _require(validate_replica_id(replica, "replica"))
        raw_entries = values.get("entries", [])
        if isinstance(raw_entries, (str, bytes)) or not isinstance(raw_entries, (list, tuple)):
            raise ValueError("entries must be a sequence of changes")
        return [result.as_dict() for result in self.engine.push(str(replica), raw_entries)]

    def _route_sync_compare(self, values: Mapping[str, Any]) -> dict[str, object]:
        _require_report(validate_sync_request(values, "sync"))
        source = values.get("source")
        target = values.get("target")
        left = self.engine.replica(str(source))
        right = self.engine.replica(str(target))
        relation = left.vector.compare(right.vector)
        return {
            "relation": relation.value,
            "source": left.id.value,
            "target": right.id.value,
            "source_vector": left.vector.as_dict(),
            "target_vector": right.vector.as_dict(),
        }

    def _route_conflict_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        replica = values.get("replica")
        _require(validate_replica_id(replica, "replica"))
        open_only = bool(values.get("open_only", False))
        records = self.engine.conflicts(str(replica), open_only=open_only)
        items = [record.as_dict() for record in records]
        return self._page_data(items, 1, clamp_limit(len(items) or 1), len(items))

    def _route_conflict_resolve(self, values: Mapping[str, Any]) -> dict[str, object]:
        _require_report(validate_resolution_request(values))
        outcome: ResolutionOutcome = self.engine.resolve_conflict(
            str(values["replica"]),
            str(values["conflict_id"]),
            str(values["strategy"]),
        )
        return outcome.as_dict()

    def _route_checkpoint_create(self, values: Mapping[str, Any]) -> dict[str, object]:
        replica = values.get("replica")
        _require(validate_replica_id(replica, "replica"))
        label = values.get("label", "")
        if not isinstance(label, str):
            raise ValueError("label must be a string")
        checkpoint: Checkpoint = self.engine.checkpoint(str(replica), label)
        return checkpoint.as_dict()

    def _route_checkpoint_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        records = self.engine.checkpoints()
        items = [record.as_dict() for record in records]
        return self._page_data(items, 1, clamp_limit(len(items) or 1), len(items))

    def _route_checkpoint_restore(self, values: Mapping[str, Any]) -> dict[str, object]:
        _require_report(validate_restore_request(values))
        checkpoint = self.engine.restore_checkpoint(
            str(values["replica"]),
            str(values["checkpoint_id"]),
        )
        return checkpoint.as_dict()

    def _route_log_compact(self, values: Mapping[str, Any]) -> dict[str, object]:
        return self.engine.compact().as_dict()

    def _route_state_get(self, values: Mapping[str, Any]) -> dict[str, object]:
        replica = values.get("replica")
        _require(validate_replica_id(replica, "replica"))
        entity_id = values.get("entity_id")
        if entity_id is not None:
            entity = self.engine.entity(str(replica), str(entity_id))
            if entity is None:
                raise KeyError(str(entity_id))
            return entity.as_dict()
        entities = self.engine.materialize(str(replica))
        return {
            "replica": str(replica),
            "vector": self.engine.replica(str(replica)).vector.as_dict(),
            "digest": self.engine.convergence_digest(str(replica)),
            "entities": [entity.as_dict() for entity in entities],
        }

    def _route_validate(self, values: Mapping[str, Any]) -> dict[str, object]:
        return self.engine.validate().as_dict()

    def _page_data(
        self,
        items: Sequence[object],
        page: int,
        per_page: int,
        total: int,
    ) -> dict[str, object]:
        """Build paginated route data carried in a reserved shape."""
        return {
            "items": list(items),
            "page": page,
            "per_page": per_page,
            "total": total,
        }


def _is_page_data(value: object) -> TypeGuard[Mapping[str, Any]]:
    """Return whether a route result carries pagination metadata."""
    return isinstance(value, Mapping) and {
        "items",
        "page",
        "per_page",
        "total",
    } <= set(value)


def _require(issues: tuple[ValidationIssue, ...]) -> None:
    """Raise the first validation issue as a request error."""
    if issues:
        raise ValueError(issues[0].message)


def _require_report(report: ValidationReport) -> None:
    """Raise the first validation report issue as a request error."""
    if not report.ok:
        first = report.first()
        raise ValueError(first.message if first is not None else "Validation failed")


def _request_number(request_id: str) -> int:
    """Return the numeric component of a request id."""
    tail = request_id.rsplit("-", 1)[-1]
    return int(tail) if tail.isdigit() else 0


def _hash_tag(text: str) -> str:
    """Build a short entity tag for a payload."""
    return f'W/"{content_digest(text)[:24]}"'


def api_error_from_report(
    api: SyncApi,
    report: ValidationReport,
    *,
    status: int = STATUS_BAD_REQUEST,
    request_id: str = "",
) -> ApiReply:
    """Convert a validation report into an error reply."""
    issues = report.issues
    details = {"issues": [issue.as_dict() for issue in issues]}
    first = issues[0] if issues else None
    return api.error_reply(
        code=first.code if first is not None else "validation_failed",
        message=first.message if first is not None else "Validation failed",
        status=status,
        request_id=request_id,
        details=details,
    )


def change_ids_of(entries: tuple[ChangeEntry, ...]) -> tuple[str, ...]:
    """Return the ids of a sequence of changes."""
    return tuple(entry.change_id for entry in entries)
