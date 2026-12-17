"""Typed request/reply facade over the v6 search service.

Every route returns an :class:`ApiReply` carrying either a success envelope
(``data`` + ``meta``) or a structured error body (``error`` + ``meta``).
Request identifiers are monotonic integers rendered as ``req-000001`` and
ETags are content hashes, so identical requests produce identical replies.

Dispatch never raises: validation failures become ``422`` replies with the
full issue list, unknown documents become ``404``, integrity conflicts become
``409`` and malformed payloads become ``400``.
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
from redscribe.v6.search.query import QueryError
from redscribe.v6.search.service import (
    DocumentNotFoundError,
    SearchService,
    SearchServiceError,
)
from redscribe.v6.search.storage import SearchIntegrityError
from redscribe.v6.search.types import (
    DEFAULT_LIMIT,
    DEFAULT_SNIPPET_LENGTH,
    MAX_SUGGESTIONS,
    FacetKind,
    clamp_limit,
)
from redscribe.v6.search.validation import (
    SearchValidationError,
    parse_ranking_config,
    validate_analyzer_payload,
    validate_document,
    validate_document_payload,
    validate_query_text,
    validate_ranking_payload,
    validate_search_options,
    validate_snapshot_payload,
)

RouteHandler = Callable[[Mapping[str, Any]], object]

STATUS_OK = 200
STATUS_CREATED = 201
STATUS_BAD_REQUEST = 400
STATUS_FORBIDDEN = 403
STATUS_NOT_FOUND = 404
STATUS_CONFLICT = 409
STATUS_UNPROCESSABLE = 422
STATUS_INTERNAL = 500

ROUTE_HEALTH = "search.health"
ROUTE_DOCUMENT_ADD = "search.document.add"
ROUTE_DOCUMENT_UPDATE = "search.document.update"
ROUTE_DOCUMENT_DELETE = "search.document.delete"
ROUTE_DOCUMENT_GET = "search.document.get"
ROUTE_DOCUMENT_LIST = "search.document.list"
ROUTE_QUERY = "search.query"
ROUTE_SUGGEST = "search.suggest"
ROUTE_STATS = "search.stats"
ROUTE_FACETS = "search.facets"
ROUTE_SNAPSHOT = "search.snapshot"
ROUTE_RESTORE = "search.restore"
ROUTE_VALIDATE = "search.validate"

ROUTE_SUMMARIES: dict[str, str] = {
    ROUTE_HEALTH: "Index counters, checksum and analyzer",
    ROUTE_DOCUMENT_ADD: "Ingest or replace a document",
    ROUTE_DOCUMENT_UPDATE: "Patch an existing document",
    ROUTE_DOCUMENT_DELETE: "Delete a document",
    ROUTE_DOCUMENT_GET: "Read one stored document",
    ROUTE_DOCUMENT_LIST: "List stored documents with pagination",
    ROUTE_QUERY: "Parse, match and rank a query",
    ROUTE_SUGGEST: "Spell-check a term against the vocabulary",
    ROUTE_STATS: "Return index statistics",
    ROUTE_FACETS: "Return facet counts for a query",
    ROUTE_SNAPSHOT: "Export the document journal",
    ROUTE_RESTORE: "Restore the journal from a snapshot",
    ROUTE_VALIDATE: "Validate every stored document and configuration",
}


@dataclass(frozen=True, slots=True)
class ApiReply:
    """A status code paired with an envelope body."""

    status: int
    body: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.status, int) or isinstance(self.status, bool):
            raise ValueError("Reply status must be an integer")
        if not 100 <= self.status <= 599:
            raise ValueError(f"Invalid HTTP status: {self.status}")
        if not isinstance(self.body, Mapping):
            raise ValueError("Reply body must be a mapping")
        object.__setattr__(self, "body", dict(self.body))

    @property
    def ok(self) -> bool:
        """Return whether the reply indicates success."""
        return 200 <= self.status < 300

    def data(self) -> Any:
        """Return the success payload, or ``None`` for an error reply."""
        return self.body.get("data") if self.ok else None

    def error(self) -> dict[str, Any]:
        """Return the error payload, or an empty mapping on success."""
        value = self.body.get("error")
        return dict(value) if isinstance(value, Mapping) else {}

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

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"status": self.status, "body": dict(self.body)}


class SearchApi:
    """A stateless router delegating every operation to the service."""

    def __init__(self, service: SearchService, *, version: str = API_VERSION) -> None:
        if not isinstance(service, SearchService):
            raise ValueError("SearchApi requires a SearchService")
        self.service = service
        self.version = version
        self._counter = 0
        self._routes: dict[str, RouteHandler] = {
            ROUTE_HEALTH: self._route_health,
            ROUTE_DOCUMENT_ADD: self._route_document_add,
            ROUTE_DOCUMENT_UPDATE: self._route_document_update,
            ROUTE_DOCUMENT_DELETE: self._route_document_delete,
            ROUTE_DOCUMENT_GET: self._route_document_get,
            ROUTE_DOCUMENT_LIST: self._route_document_list,
            ROUTE_QUERY: self._route_query,
            ROUTE_SUGGEST: self._route_suggest,
            ROUTE_STATS: self._route_stats,
            ROUTE_FACETS: self._route_facets,
            ROUTE_SNAPSHOT: self._route_snapshot,
            ROUTE_RESTORE: self._route_restore,
            ROUTE_VALIDATE: self._route_validate,
        }

    def routes(self) -> tuple[str, ...]:
        """Return every route name in sorted order."""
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
    ) -> ApiReply:
        """Dispatch one route and always return an envelope."""
        identifier = request_id or self.next_request_id()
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
        normalized = {str(key): value for key, value in values.items()}
        try:
            data = handler(normalized)
        except KeyError as error:
            return self.error_reply(
                code="not_found",
                message=f"Missing resource: {error.args[0] if error.args else 'unknown'}",
                status=STATUS_NOT_FOUND,
                request_id=identifier,
            )
        except DocumentNotFoundError as error:
            return self.error_reply(
                code="not_found",
                message=str(error),
                status=STATUS_NOT_FOUND,
                request_id=identifier,
            )
        except SearchValidationError as error:
            return self.error_reply(
                code="validation_failed",
                message=str(error),
                status=STATUS_UNPROCESSABLE,
                request_id=identifier,
                details={"issues": error.as_issue_dicts()},
            )
        except QueryError as error:
            return self.error_reply(
                code="invalid_query",
                message=str(error),
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
                details={"position": error.position},
            )
        except SearchIntegrityError as error:
            return self.error_reply(
                code="integrity_error",
                message=str(error),
                status=STATUS_CONFLICT,
                request_id=identifier,
            )
        except SearchServiceError as error:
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
        status = STATUS_CREATED if route == ROUTE_DOCUMENT_ADD else STATUS_OK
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
        """Build a success reply with a content ETag."""
        identifier = request_id or self.next_request_id()
        etag = _hash_tag(canonical_json(data))
        meta = ApiMeta.for_page(identifier, page, per_page, total).with_etag(etag)
        envelope = ApiEnvelope(data=data, meta=meta)
        body: dict[str, object] = envelope.as_dict()
        meta_payload = meta.as_dict()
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
    ) -> ApiReply:
        """Build an error envelope."""
        identifier = request_id or self.next_request_id()
        error = ApiError(
            code=code,
            message=message,
            details={} if details is None else dict(details),
        )
        meta = ApiMeta(request_id=identifier, version=self.version)
        return ApiReply(status=status, body={"error": error.as_dict(), "meta": meta.as_dict()})

    def health(self) -> ApiReply:
        """Return the health report."""
        return self.handle(ROUTE_HEALTH)

    def add_document(self, payload: Mapping[str, Any]) -> ApiReply:
        """Ingest or replace a document."""
        return self.handle(ROUTE_DOCUMENT_ADD, payload)

    def update_document(self, doc_id: str, patch: Mapping[str, Any]) -> ApiReply:
        """Patch a document."""
        return self.handle(ROUTE_DOCUMENT_UPDATE, {"id": doc_id, "patch": patch})

    def delete_document(self, doc_id: str) -> ApiReply:
        """Delete a document."""
        return self.handle(ROUTE_DOCUMENT_DELETE, {"id": doc_id})

    def get_document(self, doc_id: str) -> ApiReply:
        """Read one document."""
        return self.handle(ROUTE_DOCUMENT_GET, {"id": doc_id})

    def list_documents(self, *, page: int = 1, per_page: int = 50) -> ApiReply:
        """List documents with pagination."""
        return self.handle(ROUTE_DOCUMENT_LIST, {"page": page, "per_page": per_page})

    def query(
        self,
        text: str,
        *,
        limit: int = DEFAULT_LIMIT,
        ranking: Mapping[str, Any] | None = None,
        facet_kinds: Sequence[str] = ("tag", "field"),
        snippet_length: int = DEFAULT_SNIPPET_LENGTH,
        snippet_field: str = "body",
    ) -> ApiReply:
        """Run a query with options."""
        payload: dict[str, Any] = {
            "query": text,
            "limit": limit,
            "facet_kinds": list(facet_kinds),
            "snippet_length": snippet_length,
            "snippet_field": snippet_field,
        }
        if ranking is not None:
            payload["ranking"] = dict(ranking)
        return self.handle(ROUTE_QUERY, payload)

    def suggest(
        self,
        term: str,
        *,
        max_distance: int = 2,
        limit: int = MAX_SUGGESTIONS,
    ) -> ApiReply:
        """Suggest vocabulary terms close to a term."""
        return self.handle(
            ROUTE_SUGGEST,
            {"term": term, "max_distance": max_distance, "limit": limit},
        )

    def stats(self) -> ApiReply:
        """Return index statistics."""
        return self.handle(ROUTE_STATS)

    def facets(self, text: str, *, kinds: Sequence[str] = ("tag", "field")) -> ApiReply:
        """Return facet counts for a query."""
        return self.handle(ROUTE_FACETS, {"query": text, "facet_kinds": list(kinds)})

    def snapshot(self) -> ApiReply:
        """Export the journal."""
        return self.handle(ROUTE_SNAPSHOT)

    def restore(self, payload: Mapping[str, Any]) -> ApiReply:
        """Restore the journal."""
        return self.handle(ROUTE_RESTORE, payload)

    def validate(self) -> ApiReply:
        """Validate stored documents and configuration."""
        return self.handle(ROUTE_VALIDATE)

    def _route_health(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Health route implementation."""
        return self.service.health_report()

    def _route_document_add(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Document ingestion route implementation."""
        report = validate_document_payload(values)
        if not report.ok:
            raise SearchValidationError(report.issues)
        return self.service.add_document(values).as_dict()

    def _route_document_update(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Document patch route implementation."""
        doc_id = _required_id(values, "id")
        patch = values.get("patch", {})
        if not isinstance(patch, Mapping):
            raise SearchServiceError("Patch must be a mapping")
        return self.service.update_document(doc_id, patch).as_dict()

    def _route_document_delete(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Document deletion route implementation."""
        doc_id = _required_id(values, "id")
        if not self.service.delete_document(doc_id):
            raise KeyError(doc_id)
        return {"id": doc_id, "deleted": True}

    def _route_document_get(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Document read route implementation."""
        doc_id = _required_id(values, "id")
        document = self.service.get_document(doc_id)
        if document is None:
            raise KeyError(doc_id)
        return document.as_dict()

    def _route_document_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Document list route implementation."""
        page = _positive_int(values.get("page", 1), "page")
        per_page = _positive_int(values.get("per_page", 50), "per_page")
        documents = self.service.documents()
        total = len(documents)
        start = (page - 1) * per_page
        window = documents[start : start + per_page]
        return _page_data(
            [document.as_dict() for document in window],
            page,
            per_page,
            total,
        )

    def _route_query(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Query route implementation."""
        text = values.get("query", values.get("q", ""))
        if not isinstance(text, str):
            raise SearchServiceError("Query must be text")
        report = validate_query_text(text)
        if not report.ok:
            raise QueryError(report.issues[0].message)
        options = {key: value for key, value in values.items() if key not in {"query", "q"}}
        options_report = validate_search_options(options)
        if not options_report.ok:
            raise SearchValidationError(options_report.issues)
        ranking_payload = options.get("ranking")
        ranking = parse_ranking_config(ranking_payload) if ranking_payload is not None else None
        facet_kinds = options.get("facet_kinds", ("tag", "field"))
        if isinstance(facet_kinds, (str, bytes)) or not isinstance(facet_kinds, Sequence):
            raise SearchServiceError("Facet kinds must be a sequence")
        result = self.service.search(
            text,
            limit=clamp_limit(int(options.get("limit", DEFAULT_LIMIT))),
            ranking=ranking,
            facet_kinds=tuple(FacetKind.parse(kind) for kind in facet_kinds),
            snippet_length=int(options.get("snippet_length", DEFAULT_SNIPPET_LENGTH)),
            snippet_field=str(options.get("snippet_field", "body")),
        )
        return result.as_dict()

    def _route_suggest(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Suggestion route implementation."""
        term = values.get("term", "")
        if not isinstance(term, str):
            raise SearchServiceError("Suggestion term must be text")
        max_distance = _non_negative_int(values.get("max_distance", 2), "max_distance")
        limit = _positive_int(values.get("limit", MAX_SUGGESTIONS), "limit")
        suggestions = self.service.suggest(term, max_distance=max_distance, limit=limit)
        return {
            "term": term,
            "suggestions": [suggestion.as_dict() for suggestion in suggestions],
        }

    def _route_stats(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Statistics route implementation."""
        return self.service.stats().as_dict()

    def _route_facets(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Facet route implementation."""
        text = values.get("query", values.get("q", ""))
        if not isinstance(text, str):
            raise SearchServiceError("Query must be text")
        kinds = values.get("facet_kinds", ("tag", "field"))
        if isinstance(kinds, (str, bytes)) or not isinstance(kinds, Sequence):
            raise SearchServiceError("Facet kinds must be a sequence")
        facets = self.service.facets(
            text,
            kinds=tuple(FacetKind.parse(kind) for kind in kinds),
        )
        return {"query": text, "facets": [facet.as_dict() for facet in facets]}

    def _route_snapshot(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Snapshot route implementation."""
        return self.service.snapshot().as_dict()

    def _route_restore(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Restore route implementation."""
        payload = {key: value for key, value in values.items() if key != "request_id"}
        report = validate_snapshot_payload(payload)
        if not report.ok:
            raise SearchValidationError(report.issues)
        restored = self.service.restore(payload)
        return {"restored": restored, "revision": self.service.revision}

    def _route_validate(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Validation route implementation."""
        issues: list[ValidationIssue] = []
        for document in self.service.documents():
            issues.extend(validate_document(document).issues)
        issues.extend(validate_analyzer_payload(self.service.analyzer.as_dict()).issues)
        issues.extend(validate_ranking_payload(self.service.ranking.as_dict()).issues)
        return {
            "ok": not issues,
            "document_count": self.service.store.document_count,
            "issues": [issue.as_dict() for issue in issues],
        }


def _required_id(values: Mapping[str, Any], key: str) -> str:
    """Return a required non-empty identifier parameter."""
    raw = values.get(key)
    if not isinstance(raw, str) or not raw.strip():
        raise SearchServiceError(f"{key} must be a non-empty string")
    return raw.strip()


def _positive_int(value: object, label: str) -> int:
    """Parse a positive integer parameter."""
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise SearchServiceError(f"{label} must be a positive integer")
    return value


def _non_negative_int(value: object, label: str) -> int:
    """Parse a non-negative integer parameter."""
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise SearchServiceError(f"{label} must be a non-negative integer")
    return value


def _is_page_data(value: object) -> TypeGuard[Mapping[str, Any]]:
    """Return whether route data carries pagination metadata."""
    return isinstance(value, Mapping) and {"items", "page", "per_page", "total"} <= set(value)


def _page_data(
    items: list[object],
    page: int,
    per_page: int,
    total: int,
) -> dict[str, object]:
    """Build paginated route data."""
    return {"items": items, "page": page, "per_page": per_page, "total": total}


def _hash_tag(text: str) -> str:
    """Build a short entity tag for a payload."""
    import hashlib

    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]
    return f'W/"{digest}"'


def api_error_from_report(
    api: SearchApi,
    issues: Sequence[ValidationIssue],
    *,
    status: int = STATUS_UNPROCESSABLE,
    request_id: str = "",
) -> ApiReply:
    """Convert validation issues into an error reply."""
    first = issues[0] if issues else None
    return api.error_reply(
        code=first.code if first is not None else "validation_failed",
        message=first.message if first is not None else "Validation failed",
        status=status,
        request_id=request_id,
        details={"issues": [issue.as_dict() for issue in issues]},
    )
