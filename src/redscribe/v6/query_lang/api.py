"""Typed request/reply layer over the v6 query-language service.

The router is framework-agnostic: callers hand it a route name and a plain
mapping payload, and always receive an :class:`ApiReply` with a stable status
code and either a success envelope (``data`` + ``meta``) or an error envelope
(``error`` + ``meta``). Request identifiers are monotonic integers rendered as
``req-000001`` so replies are reproducible.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from redscribe.v6.query_lang.evaluator import QueryEvaluationError
from redscribe.v6.query_lang.service import QueryService
from redscribe.v6.query_lang.storage import QueryStoreError
from redscribe.v6.query_lang.types import (
    API_VERSION,
    MAX_CLUSTERS,
    MAX_FACET_VALUES,
    MAX_SUGGESTIONS,
    ApiEnvelope,
    ApiErrorBody,
    ApiMeta,
    ApiReply,
    QueryParseError,
    QueryValidationError,
    Record,
    checksum,
    is_field_name,
    paginate,
)
from redscribe.v6.query_lang.validation import (
    QueryValidation,
    coerce_fields,
    coerce_records,
    validate_limit,
    validate_saved_search_patch,
)

RouteHandler = Callable[[Mapping[str, Any]], object]

STATUS_OK = 200
STATUS_CREATED = 201
STATUS_BAD_REQUEST = 400
STATUS_NOT_FOUND = 404
STATUS_CONFLICT = 409
STATUS_UNPROCESSABLE = 422

ROUTE_PARSE = "query.parse"
ROUTE_EXECUTE = "query.execute"
ROUTE_FACETS = "query.facets"
ROUTE_CLUSTER = "query.cluster"
ROUTE_SUGGEST = "query.suggest"
ROUTE_SAVED_LIST = "query.saved.list"
ROUTE_SAVED_SAVE = "query.saved.save"
ROUTE_SAVED_UPDATE = "query.saved.update"
ROUTE_SAVED_DELETE = "query.saved.delete"
ROUTE_SAVED_PIN = "query.saved.pin"
ROUTE_SAVED_RUN = "query.saved.run"
ROUTE_VOCABULARY_LIST = "query.vocabulary.list"
ROUTE_VOCABULARY_SET = "query.vocabulary.set"
ROUTE_HISTORY = "query.history"
ROUTE_HEALTH = "query.health"
ROUTE_VALIDATE = "query.validate"

ROUTE_SUMMARIES: dict[str, str] = {
    ROUTE_PARSE: "Parse an expression into a typed AST",
    ROUTE_EXECUTE: "Evaluate an expression over records",
    ROUTE_FACETS: "Aggregate facet counts over matches",
    ROUTE_CLUSTER: "Cluster matches by one field",
    ROUTE_SUGGEST: "Suggest fields and values from the vocabulary",
    ROUTE_SAVED_LIST: "List saved searches",
    ROUTE_SAVED_SAVE: "Create a saved search",
    ROUTE_SAVED_UPDATE: "Patch a saved search",
    ROUTE_SAVED_DELETE: "Delete a saved search",
    ROUTE_SAVED_PIN: "Pin or unpin a saved search",
    ROUTE_SAVED_RUN: "Evaluate a saved search",
    ROUTE_VOCABULARY_LIST: "List the field vocabulary",
    ROUTE_VOCABULARY_SET: "Replace one field's vocabulary values",
    ROUTE_HISTORY: "Read the bounded query history",
    ROUTE_HEALTH: "Report saved-search and vocabulary health",
    ROUTE_VALIDATE: "Validate an expression with structured issues",
}


def _request_number(request_id: str) -> int:
    """Extract the numeric part of a request id, defaulting to zero."""
    _, _, tail = request_id.partition("-")
    return int(tail) if tail.isdigit() else 0


def _page_data(
    items: Sequence[object],
    page: int,
    per_page: int,
    total: int,
) -> dict[str, object]:
    """Wrap a page of items for envelope metadata extraction."""
    return {"items": list(items), "page": page, "per_page": per_page, "total": total}


def _is_page_data(value: object) -> bool:
    """Return whether a handler result carries pagination metadata."""
    if not isinstance(value, Mapping):
        return False
    return {"items", "page", "per_page", "total"} <= set(value)


class QueryApi:
    """A stateless router that delegates all work to a query service."""

    def __init__(self, service: QueryService, *, version: str = API_VERSION) -> None:
        self.service = service
        self.version = version
        self._counter = 0
        self._routes: dict[str, RouteHandler] = {
            ROUTE_PARSE: self._route_parse,
            ROUTE_EXECUTE: self._route_execute,
            ROUTE_FACETS: self._route_facets,
            ROUTE_CLUSTER: self._route_cluster,
            ROUTE_SUGGEST: self._route_suggest,
            ROUTE_SAVED_LIST: self._route_saved_list,
            ROUTE_SAVED_SAVE: self._route_saved_save,
            ROUTE_SAVED_UPDATE: self._route_saved_update,
            ROUTE_SAVED_DELETE: self._route_saved_delete,
            ROUTE_SAVED_PIN: self._route_saved_pin,
            ROUTE_SAVED_RUN: self._route_saved_run,
            ROUTE_VOCABULARY_LIST: self._route_vocabulary_list,
            ROUTE_VOCABULARY_SET: self._route_vocabulary_set,
            ROUTE_HISTORY: self._route_history,
            ROUTE_HEALTH: self._route_health,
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
        return f"req-{self._counter:06d}"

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
        except QueryParseError as error:
            return self.error_reply(
                code=error.code,
                message=error.error.message,
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
                details={"position": error.position, "length": error.error.length},
                path="query",
            )
        except QueryValidationError as error:
            return self.error_reply(
                code="validation_failed",
                message=str(error),
                status=STATUS_UNPROCESSABLE,
                request_id=identifier,
                details={"issues": [entry.as_dict() for entry in error.issues]},
            )
        except QueryStoreError as error:
            return self.error_reply(
                code="conflict",
                message=str(error),
                status=STATUS_CONFLICT,
                request_id=identifier,
            )
        except QueryEvaluationError as error:
            return self.error_reply(
                code="invalid_request",
                message=str(error),
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
            )
        except (ValueError, TypeError) as error:
            return self.error_reply(
                code="invalid_request",
                message=str(error),
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
            )
        status = STATUS_CREATED if route == ROUTE_SAVED_SAVE else STATUS_OK
        page, per_page, total = 1, 50, 0
        if isinstance(data, Mapping) and _is_page_data(data):
            page = int(str(data["page"]))
            per_page = int(str(data["per_page"]))
            total = int(str(data["total"]))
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
        """Build a success reply with a checksum ETag."""
        identifier = request_id or self.next_request_id()
        etag = checksum(data)
        meta = ApiMeta(
            request_id=identifier,
            version=self.version,
            page=page,
            per_page=per_page,
            total=total,
            etag=etag,
        )
        envelope = ApiEnvelope(data=data, meta=meta)
        return ApiReply(status=status, body=envelope.as_dict())

    def error_reply(
        self,
        *,
        code: str,
        message: str,
        status: int,
        request_id: str = "",
        details: Mapping[str, object] | None = None,
        path: str = "",
    ) -> ApiReply:
        """Build an error envelope."""
        identifier = request_id or self.next_request_id()
        merged: dict[str, object] = {} if details is None else dict(details)
        if path:
            merged["path"] = path
        error = ApiErrorBody(code=code, message=message, details=merged)
        meta = ApiMeta(request_id=identifier, version=self.version)
        return ApiReply(status=status, body={"error": error.as_dict(), "meta": meta.as_dict()})

    def parse(self, query: str) -> ApiReply:
        """Parse an expression."""
        return self.handle(ROUTE_PARSE, {"query": query})

    def execute(
        self,
        query: str,
        records: Sequence[Record],
        *,
        facet_fields: Sequence[str] | None = None,
        cluster_field: str | None = None,
    ) -> ApiReply:
        """Evaluate an expression over records."""
        payload: dict[str, object] = {"query": query, "records": list(records)}
        if facet_fields is not None:
            payload["facet_fields"] = list(facet_fields)
        if cluster_field is not None:
            payload["cluster_field"] = cluster_field
        return self.handle(ROUTE_EXECUTE, payload)

    def facets(
        self,
        query: str,
        records: Sequence[Record],
        fields: Sequence[str] = (),
    ) -> ApiReply:
        """Aggregate facets for an expression."""
        return self.handle(
            ROUTE_FACETS,
            {"query": query, "records": list(records), "fields": list(fields)},
        )

    def cluster(self, query: str, records: Sequence[Record], field_name: str) -> ApiReply:
        """Cluster matches of an expression."""
        return self.handle(
            ROUTE_CLUSTER,
            {"query": query, "records": list(records), "field": field_name},
        )

    def suggest(self, prefix: str, *, limit: int = 10) -> ApiReply:
        """Suggest fields and values for a prefix."""
        return self.handle(ROUTE_SUGGEST, {"prefix": prefix, "limit": limit})

    def saved_list(self, *, page: int = 1, per_page: int = 50) -> ApiReply:
        """List saved searches."""
        return self.handle(ROUTE_SAVED_LIST, {"page": page, "per_page": per_page})

    def saved_save(self, name: str, query: str, *, pinned: bool = False) -> ApiReply:
        """Create a saved search."""
        return self.handle(
            ROUTE_SAVED_SAVE,
            {"name": name, "query": query, "pinned": pinned},
        )

    def saved_update(self, saved_id: int, patch: Mapping[str, object]) -> ApiReply:
        """Patch a saved search."""
        return self.handle(ROUTE_SAVED_UPDATE, {"id": saved_id, "patch": dict(patch)})

    def saved_delete(self, saved_id: int) -> ApiReply:
        """Delete a saved search."""
        return self.handle(ROUTE_SAVED_DELETE, {"id": saved_id})

    def saved_pin(self, saved_id: int, pinned: bool | None = None) -> ApiReply:
        """Pin, unpin or toggle a saved search."""
        payload: dict[str, object] = {"id": saved_id}
        if pinned is not None:
            payload["pinned"] = pinned
        return self.handle(ROUTE_SAVED_PIN, payload)

    def saved_run(
        self,
        saved_id: int,
        records: Sequence[Record],
        *,
        facet_fields: Sequence[str] | None = None,
        cluster_field: str | None = None,
    ) -> ApiReply:
        """Execute a saved search."""
        payload: dict[str, object] = {"id": saved_id, "records": list(records)}
        if facet_fields is not None:
            payload["facet_fields"] = list(facet_fields)
        if cluster_field is not None:
            payload["cluster_field"] = cluster_field
        return self.handle(ROUTE_SAVED_RUN, payload)

    def vocabulary_list(self) -> ApiReply:
        """List the field vocabulary."""
        return self.handle(ROUTE_VOCABULARY_LIST)

    def vocabulary_set(self, field_name: str, values: Sequence[str]) -> ApiReply:
        """Replace one field's vocabulary values."""
        return self.handle(
            ROUTE_VOCABULARY_SET,
            {"field": field_name, "values": list(values)},
        )

    def history(self) -> ApiReply:
        """Read query history."""
        return self.handle(ROUTE_HISTORY)

    def health(self) -> ApiReply:
        """Return the health report."""
        return self.handle(ROUTE_HEALTH)

    def validate(self, query: object) -> ApiReply:
        """Validate an expression."""
        return self.handle(ROUTE_VALIDATE, {"query": query})

    def _route_parse(self, values: Mapping[str, Any]) -> object:
        """Parse route implementation."""
        return self.service.parse(str(values.get("query", ""))).as_dict()

    def _route_execute(self, values: Mapping[str, Any]) -> object:
        """Execute route implementation."""
        query = str(values.get("query", ""))
        execution = self.service.execute(
            query,
            coerce_records(values.get("records", [])),
            facet_fields=_optional_fields(values.get("facet_fields")),
            cluster_field=_optional_name(values.get("cluster_field"), "cluster_field"),
            facet_limit=_limit(values.get("facet_limit"), MAX_FACET_VALUES),
            cluster_limit=_limit(values.get("cluster_limit"), MAX_CLUSTERS),
        )
        self.service.record_query(query)
        return execution.as_dict()

    def _route_facets(self, values: Mapping[str, Any]) -> object:
        """Facets route implementation."""
        query = str(values.get("query", ""))
        facets = self.service.facets(
            query,
            coerce_records(values.get("records", [])),
            coerce_fields(values.get("fields", [])),
        )
        return {"expression": query, "facets": [facet.as_dict() for facet in facets]}

    def _route_cluster(self, values: Mapping[str, Any]) -> object:
        """Cluster route implementation."""
        query = str(values.get("query", ""))
        field_name = _required_name(values.get("field"), "field")
        report = self.service.clusters(
            query,
            coerce_records(values.get("records", [])),
            field_name,
        )
        return {"expression": query, "clusters": report.as_dict()}

    def _route_suggest(self, values: Mapping[str, Any]) -> object:
        """Suggest route implementation."""
        prefix = values.get("prefix", "")
        if not isinstance(prefix, str):
            raise ValueError("prefix must be a string")
        limit = _limit(values.get("limit", 10), MAX_SUGGESTIONS)
        suggestions = self.service.suggest(prefix, limit=limit)
        return {
            "prefix": prefix,
            "suggestions": [entry.as_dict() for entry in suggestions],
        }

    def _route_saved_list(self, values: Mapping[str, Any]) -> object:
        """Saved list route implementation."""
        page = _positive_int(values.get("page", 1), "page")
        per_page = _positive_int(values.get("per_page", 50), "per_page")
        entries = self.service.saved_searches()
        window, total = paginate(entries, page=page, per_page=per_page)
        return _page_data(
            [entry.as_dict() for entry in window],
            page,
            per_page,
            total,
        )

    def _route_saved_save(self, values: Mapping[str, Any]) -> object:
        """Saved save route implementation."""
        name = values.get("name", "")
        query = values.get("query", "")
        if not isinstance(name, str) or not isinstance(query, str):
            raise ValueError("name and query must be strings")
        pinned = values.get("pinned", False)
        if not isinstance(pinned, bool):
            raise ValueError("pinned must be a boolean")
        return self.service.save_search(name, query, pinned=pinned).as_dict()

    def _route_saved_update(self, values: Mapping[str, Any]) -> object:
        """Saved update route implementation."""
        saved_id = _positive_int(values.get("id"), "id")
        patch = values.get("patch", {})
        if not isinstance(patch, Mapping):
            raise ValueError("patch must be a mapping")
        report = validate_saved_search_patch(patch, "patch")
        if not report.ok:
            raise QueryValidationError(report.issues)
        return self.service.update_search(saved_id, patch).as_dict()

    def _route_saved_delete(self, values: Mapping[str, Any]) -> object:
        """Saved delete route implementation."""
        saved_id = _positive_int(values.get("id"), "id")
        deleted = self.service.delete_search(saved_id)
        if not deleted:
            raise KeyError(saved_id)
        return {"id": saved_id, "deleted": True}

    def _route_saved_pin(self, values: Mapping[str, Any]) -> object:
        """Saved pin route implementation."""
        saved_id = _positive_int(values.get("id"), "id")
        pinned = values.get("pinned")
        if pinned is not None and not isinstance(pinned, bool):
            raise ValueError("pinned must be a boolean")
        return self.service.pin_search(saved_id, pinned).as_dict()

    def _route_saved_run(self, values: Mapping[str, Any]) -> object:
        """Saved run route implementation."""
        saved_id = _positive_int(values.get("id"), "id")
        execution = self.service.run_saved(
            saved_id,
            coerce_records(values.get("records", [])),
            facet_fields=_optional_fields(values.get("facet_fields")),
            cluster_field=_optional_name(values.get("cluster_field"), "cluster_field"),
        )
        return execution.as_dict()

    def _route_vocabulary_list(self, values: Mapping[str, Any]) -> object:
        """Vocabulary list route implementation."""
        return self.service.vocabulary().as_dict()

    def _route_vocabulary_set(self, values: Mapping[str, Any]) -> object:
        """Vocabulary set route implementation."""
        field_name = _required_name(values.get("field"), "field")
        if not is_field_name(field_name):
            raise ValueError(f"Invalid field name: {field_name}")
        raw_values = values.get("values", [])
        if isinstance(raw_values, (str, bytes)) or not isinstance(raw_values, Sequence):
            raise ValueError("values must be a sequence of strings")
        if any(not isinstance(value, str) for value in raw_values):
            raise ValueError("values must be a sequence of strings")
        stored = self.service.set_vocabulary(field_name, [str(value) for value in raw_values])
        return {"field": field_name, "values": list(stored)}

    def _route_history(self, values: Mapping[str, Any]) -> object:
        """History route implementation."""
        limit = _limit(values.get("limit", 10), 50)
        return {
            "history": list(self.service.history()),
            "recent": list(self.service.recent(limit)),
        }

    def _route_health(self, values: Mapping[str, Any]) -> object:
        """Health route implementation."""
        return self.service.health()

    def _route_validate(self, values: Mapping[str, Any]) -> object:
        """Validate route implementation."""
        report: QueryValidation = self.service.validate_query(values.get("query"))
        return report.as_dict()


def _positive_int(value: object, label: str) -> int:
    """Validate a positive integer argument."""
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError(f"{label} must be a positive integer")
    return value


def _limit(value: object, maximum: int) -> int:
    """Validate an optional bounded limit, defaulting to the maximum."""
    if value is None:
        return maximum
    issues = validate_limit(value, maximum=maximum)
    if issues:
        raise QueryValidationError(issues)
    if not isinstance(value, int):
        raise ValueError("limit must be an integer")
    return value


def _required_name(value: object, label: str) -> str:
    """Validate a required non-blank string."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value.strip()


def _optional_name(value: object, label: str) -> str | None:
    """Validate an optional non-blank string."""
    if value is None:
        return None
    return _required_name(value, label)


def _optional_fields(value: object) -> tuple[str, ...] | None:
    """Validate optional facet fields, distinguishing absent from empty."""
    if value is None:
        return None
    return coerce_fields(value, "facet_fields")
