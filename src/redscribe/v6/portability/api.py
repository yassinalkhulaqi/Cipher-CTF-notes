"""Typed request/reply layer over the portability service.

Routes follow the v6 foundation convention: a name like ``archive.export``,
a mapping payload and a reply that is either a success envelope
(``{"data": ..., "meta": ...}``) or an error envelope
(``{"error": ..., "meta": ...}``). Request identifiers are monotonic, so two
runs of the same script produce identical replies.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.foundation.types import (
    API_VERSION,
    ApiEnvelope,
    ApiError,
    ApiMeta,
    canonical_json,
)
from redscribe.v6.portability.service import PortabilityService, create_service
from redscribe.v6.portability.storage import decode_archive_payload
from redscribe.v6.portability.types import (
    Archive,
    ArchiveIntegrityError,
    DuplicatePolicy,
    ExportOptions,
    ImportOptions,
    MergeStrategy,
    PortabilityError,
    RedactionOptions,
    ResolutionStrategy,
    RestorePolicy,
    RetentionPolicy,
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
ROUTE_VALIDATE = "validate"
ROUTE_ARCHIVE_EXPORT = "archive.export"
ROUTE_ARCHIVE_VERIFY = "archive.verify"
ROUTE_ARCHIVE_IMPORT = "archive.import"
ROUTE_ARCHIVE_MERGE = "archive.merge"
ROUTE_ARCHIVE_MIGRATE = "archive.migrate"
ROUTE_RESTORE_PLAN = "restore.plan"
ROUTE_RESTORE_APPLY = "restore.apply"
ROUTE_SNAPSHOT_CREATE = "snapshot.create"
ROUTE_SNAPSHOT_LIST = "snapshot.list"
ROUTE_SNAPSHOT_PRUNE = "snapshot.prune"
ROUTE_SNAPSHOT_VERIFY = "snapshot.verify"
ROUTE_DOCUMENTS_LIST = "documents.list"

ROUTE_SUMMARIES: dict[str, str] = {
    ROUTE_HEALTH: "Service health and counts",
    ROUTE_VALIDATE: "Validate vault, snapshots and audit log",
    ROUTE_ARCHIVE_EXPORT: "Export the vault as a deterministic archive",
    ROUTE_ARCHIVE_VERIFY: "Verify an archive's manifest and digests",
    ROUTE_ARCHIVE_IMPORT: "Import an archive with duplicate handling",
    ROUTE_ARCHIVE_MERGE: "Merge two archives with conflict records",
    ROUTE_ARCHIVE_MIGRATE: "Upgrade a legacy archive payload",
    ROUTE_RESTORE_PLAN: "Dry-run diff between an archive and the vault",
    ROUTE_RESTORE_APPLY: "Resolve and apply a restore plan",
    ROUTE_SNAPSHOT_CREATE: "Create a backup snapshot",
    ROUTE_SNAPSHOT_LIST: "List backup snapshots",
    ROUTE_SNAPSHOT_PRUNE: "Apply snapshot retention",
    ROUTE_SNAPSHOT_VERIFY: "Verify one snapshot",
    ROUTE_DOCUMENTS_LIST: "List working vault documents",
}


@dataclass(frozen=True, slots=True)
class PortabilityReply:
    """A status code paired with an envelope body."""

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
        """Return the request id carried by the envelope metadata."""
        meta = self.body.get("meta")
        return str(meta.get("request_id", "")) if isinstance(meta, Mapping) else ""

    @property
    def etag(self) -> str:
        """Return the entity tag carried by the envelope metadata."""
        meta = self.body.get("meta")
        return str(meta.get("etag", "")) if isinstance(meta, Mapping) else ""

    def data(self) -> Any:
        """Return the success payload, or ``None`` for an error reply."""
        return self.body.get("data") if self.ok else None

    def error(self) -> dict[str, Any]:
        """Return the error payload, or an empty mapping on success."""
        value = self.body.get("error")
        return dict(value) if isinstance(value, Mapping) else {}

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"status": self.status, "body": dict(self.body)}


class PortabilityApi:
    """A stateless router delegating every operation to a service."""

    def __init__(
        self,
        service: PortabilityService | None = None,
        *,
        version: str = API_VERSION,
    ) -> None:
        self.service = create_service() if service is None else service
        self.version = version
        self._counter = 0
        self._routes: dict[str, RouteHandler] = {
            ROUTE_HEALTH: self._route_health,
            ROUTE_VALIDATE: self._route_validate,
            ROUTE_ARCHIVE_EXPORT: self._route_archive_export,
            ROUTE_ARCHIVE_VERIFY: self._route_archive_verify,
            ROUTE_ARCHIVE_IMPORT: self._route_archive_import,
            ROUTE_ARCHIVE_MERGE: self._route_archive_merge,
            ROUTE_ARCHIVE_MIGRATE: self._route_archive_migrate,
            ROUTE_RESTORE_PLAN: self._route_restore_plan,
            ROUTE_RESTORE_APPLY: self._route_restore_apply,
            ROUTE_SNAPSHOT_CREATE: self._route_snapshot_create,
            ROUTE_SNAPSHOT_LIST: self._route_snapshot_list,
            ROUTE_SNAPSHOT_PRUNE: self._route_snapshot_prune,
            ROUTE_SNAPSHOT_VERIFY: self._route_snapshot_verify,
            ROUTE_DOCUMENTS_LIST: self._route_documents_list,
        }

    def routes(self) -> tuple[str, ...]:
        """Return every route name in stable order."""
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
        """Return the next monotonic request identifier."""
        self._counter += 1
        return f"req-{self._counter:06d}"

    def handle(
        self,
        route: str,
        payload: object | None = None,
        *,
        request_id: str = "",
    ) -> PortabilityReply:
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
        except ArchiveIntegrityError as error:
            return self.error_reply(
                code=error.code,
                message=str(error),
                status=STATUS_CONFLICT,
                request_id=identifier,
                details=error.details,
            )
        except PortabilityError as error:
            return self.error_reply(
                code=error.code,
                message=str(error),
                status=STATUS_CONFLICT,
                request_id=identifier,
                details=error.details,
            )
        except (ValueError, TypeError) as error:
            return self.error_reply(
                code="invalid_request",
                message=str(error),
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
            )
        status = STATUS_CREATED if route == ROUTE_SNAPSHOT_CREATE else STATUS_OK
        return self.success(data, request_id=identifier, status=status)

    def success(
        self,
        data: object,
        *,
        request_id: str = "",
        status: int = STATUS_OK,
    ) -> PortabilityReply:
        """Build a success reply with an ETag."""
        identifier = request_id or self.next_request_id()
        etag = _hash_tag(canonical_json(data))
        meta = ApiMeta(request_id=identifier, version=self.version).with_etag(etag)
        envelope = ApiEnvelope(data=data, meta=meta)
        body: dict[str, object] = envelope.as_dict()
        meta_payload: dict[str, object] = meta.as_dict()
        meta_payload["version"] = self.version
        body["meta"] = meta_payload
        return PortabilityReply(status=status, body=body)

    def error_reply(
        self,
        *,
        code: str,
        message: str,
        status: int,
        request_id: str = "",
        details: Mapping[str, Any] | None = None,
    ) -> PortabilityReply:
        """Build an error envelope."""
        identifier = request_id or self.next_request_id()
        error = ApiError(
            code=code,
            message=message,
            details={} if details is None else dict(details),
        )
        meta = ApiMeta(request_id=identifier, version=self.version)
        return PortabilityReply(
            status=status,
            body={"error": error.as_dict(), "meta": meta.as_dict()},
        )

    def health(self) -> PortabilityReply:
        """Return the health report."""
        return self.handle(ROUTE_HEALTH)

    def validate(self) -> PortabilityReply:
        """Validate the service state."""
        return self.handle(ROUTE_VALIDATE)

    def export_archive(
        self,
        *,
        collections: Iterable[str] = (),
        redact: bool = False,
        label: str = "",
        sequence: int = 0,
    ) -> PortabilityReply:
        """Export the working vault."""
        return self.handle(
            ROUTE_ARCHIVE_EXPORT,
            {
                "collections": list(collections),
                "redact": redact,
                "label": label,
                "sequence": sequence,
            },
        )

    def import_archive(
        self,
        archive: Archive | str | Mapping[str, Any],
        *,
        duplicates: DuplicatePolicy | str = DuplicatePolicy.RENAME,
    ) -> PortabilityReply:
        """Import an archive."""
        return self.handle(
            ROUTE_ARCHIVE_IMPORT,
            {
                "archive": _wire_archive(archive),
                "duplicates": DuplicatePolicy.parse(duplicates).value,
            },
        )

    def verify_archive(self, archive: Archive | str | Mapping[str, Any]) -> PortabilityReply:
        """Verify an archive."""
        return self.handle(ROUTE_ARCHIVE_VERIFY, {"archive": _wire_archive(archive)})

    def merge_archives(
        self,
        left: Archive | str | Mapping[str, Any],
        right: Archive | str | Mapping[str, Any],
        *,
        strategy: MergeStrategy | str = MergeStrategy.KEEP_BOTH,
    ) -> PortabilityReply:
        """Merge two archives."""
        return self.handle(
            ROUTE_ARCHIVE_MERGE,
            {
                "left": _wire_archive(left),
                "right": _wire_archive(right),
                "strategy": MergeStrategy.parse(strategy).value,
            },
        )

    def plan_restore(
        self,
        archive: Archive | str | Mapping[str, Any],
        *,
        strategy: ResolutionStrategy | str | None = None,
    ) -> PortabilityReply:
        """Plan a restore."""
        payload: dict[str, object] = {"archive": _wire_archive(archive)}
        if strategy is not None:
            payload["strategy"] = ResolutionStrategy.parse(strategy).value
        return self.handle(ROUTE_RESTORE_PLAN, payload)

    def apply_restore(
        self,
        archive: Archive | str | Mapping[str, Any],
        *,
        strategy: ResolutionStrategy | str = ResolutionStrategy.KEEP_LOCAL,
    ) -> PortabilityReply:
        """Apply a restore using a default conflict strategy."""
        return self.handle(
            ROUTE_RESTORE_APPLY,
            {
                "archive": _wire_archive(archive),
                "strategy": ResolutionStrategy.parse(strategy).value,
            },
        )

    def _route_health(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Health route implementation."""
        return self.service.health_report()

    def _route_validate(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Validation route implementation."""
        return self.service.validate().as_dict()

    def _route_archive_export(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Export route implementation."""
        redact = _bool_value(values.get("redact", False), "redact")
        keys = _string_tuple(values.get("redaction_keys"), "redaction_keys")
        redaction = (
            RedactionOptions(
                enabled=True,
                keys=keys or RedactionOptions().keys,
                replacement=str(values.get("replacement", "[REDACTED]")),
            )
            if redact
            else None
        )
        options = ExportOptions(
            collections=_string_tuple(values.get("collections"), "collections"),
            redaction=redaction,
            label=str(values.get("label", "")),
            sequence=_non_negative_int(values.get("sequence", 0), "sequence"),
        )
        archive = self.service.export(options)
        return {"archive": archive.as_dict(), "summary": archive.summary()}

    def _route_archive_verify(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Verify route implementation."""
        archive = _archive_from(values)
        report = self.service.verify(archive)
        return {
            "ok": not report.errors,
            "summary": archive.summary(),
            "report": report.as_dict(),
        }

    def _route_archive_import(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Import route implementation."""
        archive = _archive_from(values)
        options = ImportOptions(
            duplicates=DuplicatePolicy.parse(str(values.get("duplicates", "rename"))),
            allow_schema_upgrade=_bool_value(
                values.get("allow_schema_upgrade", True),
                "allow_schema_upgrade",
            ),
        )
        result = self.service.import_archive(archive, options)
        return {
            "result": result.as_dict(),
            "summary": self.service.summary(),
        }

    def _route_archive_merge(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Merge route implementation."""
        left = _archive_from(values, key="left")
        right = _archive_from(values, key="right")
        result = self.service.merge(
            left,
            right,
            strategy=MergeStrategy.parse(str(values.get("strategy", "keep-both"))),
            label=str(values.get("label", "")),
        )
        return result.as_dict()

    def _route_archive_migrate(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Migration route implementation."""
        payload = values.get("archive")
        if isinstance(payload, str):
            import json

            decoded: object = json.loads(payload)
        else:
            decoded = payload
        if not isinstance(decoded, Mapping):
            raise ValueError("Archive payload must be a mapping or JSON text")
        return self.service.migrate(decoded).as_dict()

    def _route_restore_plan(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Restore plan route implementation."""
        archive = _archive_from(values)
        strategy_value = values.get("strategy")
        policy = RestorePolicy(
            default_strategy=ResolutionStrategy.parse(
                "keep-local" if strategy_value is None else str(strategy_value)
            ),
            delete_extra=_bool_value(values.get("delete_extra", False), "delete_extra"),
        )
        return self.service.plan_restore(archive, policy).as_dict()

    def _route_restore_apply(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Restore apply route implementation."""
        archive = _archive_from(values)
        policy = RestorePolicy(
            default_strategy=ResolutionStrategy.parse(str(values.get("strategy", "keep-local"))),
            delete_extra=_bool_value(values.get("delete_extra", False), "delete_extra"),
        )
        plan = self.service.plan_restore(archive, policy).with_defaults()
        outcome = self.service.apply_restore(plan, archive)
        return {"outcome": outcome.as_dict(), "plan": plan.as_dict()}

    def _route_snapshot_create(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Snapshot creation route implementation."""
        raw_archive = values.get("archive")
        archive = None if raw_archive is None else _archive_from(values)
        tags = _string_tuple(values.get("tags"), "tags")
        record = self.service.create_snapshot(
            archive,
            label=str(values.get("label", "")),
            tags=tags,
        )
        return record.as_dict(include_entries=True)

    def _route_snapshot_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Snapshot list route implementation."""
        records = self.service.snapshots.list()
        return {
            "snapshots": [record.as_dict() for record in records],
            "count": len(records),
            "policy": self.service.snapshots.policy.as_dict(),
        }

    def _route_snapshot_prune(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Snapshot prune route implementation."""
        policy = RetentionPolicy(
            max_snapshots=_positive_int(values.get("max_snapshots", 5), "max_snapshots"),
            min_snapshots=_positive_int(values.get("min_snapshots", 1), "min_snapshots"),
            keep_labeled=_bool_value(values.get("keep_labeled", True), "keep_labeled"),
            keep_tagged=_bool_value(values.get("keep_tagged", True), "keep_tagged"),
        )
        removed = self.service.prune_snapshots(policy)
        return {"removed": list(removed), "remaining": len(self.service.snapshots)}

    def _route_snapshot_verify(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Snapshot verify route implementation."""
        snapshot_id = str(values.get("id", ""))
        record = self.service.snapshots.require(snapshot_id)
        report = self.service.snapshots.verify(snapshot_id)
        return {
            "snapshot": record.as_dict(),
            "ok": report.ok,
            "report": report.as_dict(),
        }

    def _route_documents_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Document list route implementation."""
        collection = values.get("collection")
        documents = self.service.vault.list()
        if collection is not None:
            documents = self.service.vault.by_collection(str(collection))
        return {
            "documents": [document.as_dict() for document in documents],
            "collections": list(self.service.vault.collections()),
            "total": len(documents),
        }


def _wire_archive(value: Archive | str | Mapping[str, Any]) -> object:
    """Render an archive input as JSON-safe wire data."""
    if isinstance(value, Archive):
        return value.as_dict()
    if isinstance(value, str):
        return value
    return dict(value)


def _archive_from(values: Mapping[str, Any], key: str = "archive") -> Archive:
    """Decode an archive supplied as text or a payload mapping."""
    raw = values.get(key)
    if isinstance(raw, Archive):
        return raw
    if isinstance(raw, str):
        from redscribe.v6.portability.storage import decode_archive

        return decode_archive(raw)
    if isinstance(raw, Mapping):
        return decode_archive_payload(raw)
    raise ValueError(f"{key} must be an archive, payload mapping or JSON text")


def _string_tuple(value: object, label: str) -> tuple[str, ...]:
    """Parse an optional sequence of strings."""
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    if isinstance(value, Iterable) and not isinstance(value, (bytes, Mapping)):
        result: list[str] = []
        for entry in value:
            if not isinstance(entry, str):
                raise ValueError(f"{label} must contain text values")
            result.append(entry)
        return tuple(result)
    raise ValueError(f"{label} must be a sequence of strings")


def _bool_value(value: object, label: str) -> bool:
    """Parse a boolean parameter."""
    if not isinstance(value, bool):
        raise ValueError(f"{label} must be a boolean")
    return value


def _positive_int(value: object, label: str) -> int:
    """Parse a positive integer parameter."""
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError(f"{label} must be a positive integer")
    return value


def _non_negative_int(value: object, label: str) -> int:
    """Parse a non-negative integer parameter."""
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{label} must be a non-negative integer")
    return value


def _request_number(request_id: str) -> int:
    """Return the numeric component of a request id."""
    tail = request_id.rsplit("-", 1)[-1]
    return int(tail) if tail.isdigit() else 0


def _hash_tag(text: str) -> str:
    """Build a short entity tag for a payload."""
    import hashlib

    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]
    return f'W/"{digest}"'


def create_api(
    documents: Iterable[Any] = (),
    *,
    service: PortabilityService | None = None,
) -> PortabilityApi:
    """Build an API over an initial document set or an explicit service."""
    if service is not None:
        return PortabilityApi(service)
    from redscribe.v6.portability.storage import DocumentVault

    return PortabilityApi(PortabilityService(vault=DocumentVault(documents)))
