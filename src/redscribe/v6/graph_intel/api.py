"""Typed request/reply facade over the graph intelligence service.

Every route returns an ``ApiReply`` carrying either a success envelope
(``data`` + ``meta``) or a structured error body (``error`` + ``meta``). Request
identifiers are monotonic, ETags are content hashes, and route handlers never
raise: dispatch maps failures onto stable error codes.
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
    canonical_json,
)
from redscribe.v6.graph_intel.service import (
    GraphIndex,
    GraphService,
    GraphServiceError,
)
from redscribe.v6.graph_intel.storage import GraphIntegrityError
from redscribe.v6.graph_intel.types import (
    GraphDocument,
    GraphFilter,
    LayoutOptions,
    canonical_graph_json,
)
from redscribe.v6.graph_intel.validation import (
    GraphValidationError,
    GraphValidationOptions,
    validate_filter_payload,
    validate_graph_payload,
    validate_layout_payload,
)

RouteHandler = Callable[[Mapping[str, Any]], object]

STATUS_OK = 200
STATUS_CREATED = 201
STATUS_BAD_REQUEST = 400
STATUS_NOT_FOUND = 404
STATUS_CONFLICT = 409
STATUS_UNPROCESSABLE = 422

ROUTE_HEALTH = "graph.health"
ROUTE_CREATE = "graph.create"
ROUTE_GET = "graph.get"
ROUTE_LIST = "graph.list"
ROUTE_DELETE = "graph.delete"
ROUTE_VALIDATE = "graph.validate"
ROUTE_ANALYZE = "graph.analyze"
ROUTE_PATH = "graph.path"
ROUTE_CYCLES = "graph.cycles"
ROUTE_COMPONENTS = "graph.components"
ROUTE_RANKING = "graph.ranking"
ROUTE_FILTER = "graph.filter"
ROUTE_SUBGRAPH = "graph.subgraph"
ROUTE_LAYOUT = "graph.layout"
ROUTE_NEIGHBORS = "graph.neighbors"
ROUTE_EXPORT = "graph.export"
ROUTE_IMPORT = "graph.import"

ROUTE_SUMMARIES: dict[str, str] = {
    ROUTE_HEALTH: "Store counters and revision sequence",
    ROUTE_CREATE: "Store a graph document",
    ROUTE_GET: "Read one graph document",
    ROUTE_LIST: "List stored graphs with pagination",
    ROUTE_DELETE: "Delete a graph document",
    ROUTE_VALIDATE: "Validate a graph under a policy",
    ROUTE_ANALYZE: "Stats, components, cycles and ranking",
    ROUTE_PATH: "Deterministic shortest path",
    ROUTE_CYCLES: "Enumerate elementary cycles",
    ROUTE_COMPONENTS: "Connected components",
    ROUTE_RANKING: "Degree and influence ranking",
    ROUTE_FILTER: "Filtered graph view",
    ROUTE_SUBGRAPH: "Induced subgraph at a radius",
    ROUTE_LAYOUT: "Deterministic layered layout",
    ROUTE_NEIGHBORS: "Neighbors of one node",
    ROUTE_EXPORT: "Export canonical JSON text",
    ROUTE_IMPORT: "Import canonical JSON text",
}


class GraphApiError(RuntimeError):
    """A route failure that already carries a stable code and status."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status: int = STATUS_BAD_REQUEST,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details: dict[str, Any] = {} if details is None else dict(details)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "code": self.code,
            "message": self.message,
            "status": self.status,
            "details": dict(self.details),
        }


@dataclass(frozen=True, slots=True)
class ApiReply:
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
        """Return the request id from the envelope metadata."""
        meta = self.body.get("meta")
        return str(meta.get("request_id", "")) if isinstance(meta, Mapping) else ""

    @property
    def etag(self) -> str:
        """Return the entity tag from the envelope metadata."""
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


class GraphApi:
    """A stateless router delegating to a ``GraphService``."""

    def __init__(self, service: GraphService, *, version: str = API_VERSION) -> None:
        self.service = service
        self.version = version
        self._counter = 0
        self._routes: dict[str, RouteHandler] = {
            ROUTE_HEALTH: self._route_health,
            ROUTE_CREATE: self._route_create,
            ROUTE_GET: self._route_get,
            ROUTE_LIST: self._route_list,
            ROUTE_DELETE: self._route_delete,
            ROUTE_VALIDATE: self._route_validate,
            ROUTE_ANALYZE: self._route_analyze,
            ROUTE_PATH: self._route_path,
            ROUTE_CYCLES: self._route_cycles,
            ROUTE_COMPONENTS: self._route_components,
            ROUTE_RANKING: self._route_ranking,
            ROUTE_FILTER: self._route_filter,
            ROUTE_SUBGRAPH: self._route_subgraph,
            ROUTE_LAYOUT: self._route_layout,
            ROUTE_NEIGHBORS: self._route_neighbors,
            ROUTE_EXPORT: self._route_export,
            ROUTE_IMPORT: self._route_import,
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
        except GraphApiError as error:
            return self.error_reply(
                code=error.code,
                message=error.message,
                status=error.status,
                request_id=identifier,
                details=error.details,
            )
        except GraphValidationError as error:
            return self.error_reply(
                code="validation_failed",
                message=str(error),
                status=STATUS_UNPROCESSABLE,
                request_id=identifier,
                details={"issues": [issue.as_dict() for issue in error.issues]},
            )
        except GraphIntegrityError as error:
            return self.error_reply(
                code="integrity_error",
                message=str(error),
                status=STATUS_CONFLICT,
                request_id=identifier,
            )
        except GraphServiceError as error:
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
        status = STATUS_CREATED if route in {ROUTE_CREATE, ROUTE_IMPORT} else STATUS_OK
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
        """Build a success reply carrying an ETag."""
        identifier = request_id or self.next_request_id()
        etag = _hash_tag(canonical_json(data))
        meta = ApiMeta.for_page(identifier, page, per_page, total).with_etag(etag)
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
        """Build an error reply."""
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
        """Return store counters."""
        return self.handle(ROUTE_HEALTH)

    def create(self, document: Mapping[str, Any]) -> ApiReply:
        """Store a graph document."""
        return self.handle(ROUTE_CREATE, {"graph": document})

    def get(self, graph_id: str) -> ApiReply:
        """Read one graph document."""
        return self.handle(ROUTE_GET, {"id": graph_id})

    def list_graphs(self, *, page: int = 1, per_page: int = 50) -> ApiReply:
        """List stored documents with pagination."""
        return self.handle(ROUTE_LIST, {"page": page, "per_page": per_page})

    def delete(self, graph_id: str) -> ApiReply:
        """Delete a graph document."""
        return self.handle(ROUTE_DELETE, {"id": graph_id})

    def validate(
        self,
        graph_id: str,
        options: Mapping[str, Any] | None = None,
    ) -> ApiReply:
        """Validate a stored graph."""
        return self.handle(ROUTE_VALIDATE, {"id": graph_id, "options": options or {}})

    def analyze(self, graph_id: str, *, cycle_limit: int = 100) -> ApiReply:
        """Return the bundled analysis."""
        return self.handle(ROUTE_ANALYZE, {"id": graph_id, "cycle_limit": cycle_limit})

    def path(self, graph_id: str, source: str, target: str) -> ApiReply:
        """Return the deterministic shortest path."""
        return self.handle(ROUTE_PATH, {"id": graph_id, "source": source, "target": target})

    def cycles(self, graph_id: str, *, limit: int = 100) -> ApiReply:
        """Enumerate elementary cycles."""
        return self.handle(ROUTE_CYCLES, {"id": graph_id, "limit": limit})

    def components(self, graph_id: str) -> ApiReply:
        """Return connected components."""
        return self.handle(ROUTE_COMPONENTS, {"id": graph_id})

    def ranking(self, graph_id: str, *, limit: int = 50) -> ApiReply:
        """Return the degree and influence ranking."""
        return self.handle(ROUTE_RANKING, {"id": graph_id, "limit": limit})

    def filter_graph(self, graph_id: str, criteria: Mapping[str, Any]) -> ApiReply:
        """Return a filtered graph view."""
        return self.handle(ROUTE_FILTER, {"id": graph_id, "filter": criteria})

    def subgraph(self, graph_id: str, nodes: Sequence[str], *, radius: int = 0) -> ApiReply:
        """Return an induced subgraph."""
        return self.handle(ROUTE_SUBGRAPH, {"id": graph_id, "nodes": nodes, "radius": radius})

    def layout(self, graph_id: str, options: Mapping[str, Any] | None = None) -> ApiReply:
        """Return the layered layout."""
        return self.handle(ROUTE_LAYOUT, {"id": graph_id, "options": options or {}})

    def neighbors(self, graph_id: str, node: str, *, direction: str = "out") -> ApiReply:
        """Return neighbors of one node."""
        return self.handle(
            ROUTE_NEIGHBORS,
            {"id": graph_id, "node": node, "direction": direction},
        )

    def export(self, graph_id: str) -> ApiReply:
        """Export a document as canonical JSON text."""
        return self.handle(ROUTE_EXPORT, {"id": graph_id})

    def import_text(self, text: str) -> ApiReply:
        """Import a document from canonical JSON text."""
        return self.handle(ROUTE_IMPORT, {"text": text})

    def _route_health(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Health route implementation."""
        return {
            "status": "ok",
            "graphs": len(self.service.store),
            "sequence": self.service.store.sequence,
            "routes": len(self._routes),
        }

    def _route_create(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Create route implementation."""
        raw = values.get("graph")
        if not isinstance(raw, Mapping):
            raise GraphApiError(
                "invalid_request",
                "graph must be a mapping",
                status=STATUS_BAD_REQUEST,
            )
        report = validate_graph_payload(raw)
        if not report.ok:
            raise GraphValidationError(graph_id=str(raw.get("id", "")), report=report)
        document = GraphDocument.from_dict(raw)
        stored = self.service.put(document)
        return stored.as_dict()

    def _route_get(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Get route implementation."""
        return self.service.get(_text(values, "id")).as_dict()

    def _route_list(self, values: Mapping[str, Any]) -> dict[str, object]:
        """List route implementation."""
        page = _positive_int(values.get("page", 1), "page")
        per_page = _positive_int(values.get("per_page", 50), "per_page")
        documents = self.service.list()
        start = (page - 1) * per_page
        window = documents[start : start + per_page]
        return _page_data(
            [document.as_dict() for document in window],
            page,
            per_page,
            len(documents),
        )

    def _route_delete(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Delete route implementation."""
        graph_id = _text(values, "id")
        if not self.service.delete(graph_id):
            raise KeyError(graph_id)
        return {"id": graph_id, "deleted": True}

    def _route_validate(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Validate route implementation."""
        graph_id = _text(values, "id")
        raw_options = values.get("options", {})
        if not isinstance(raw_options, Mapping):
            raise GraphApiError("invalid_request", "options must be a mapping")
        options = GraphValidationOptions.from_dict(raw_options) if raw_options else None
        return self.service.validate(graph_id, options).as_dict()

    def _route_analyze(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Analyze route implementation."""
        graph_id = _text(values, "id")
        cycle_limit = _positive_int(values.get("cycle_limit", 100), "cycle_limit")
        return self.service.analyze(graph_id, cycle_limit=cycle_limit).as_dict()

    def _route_path(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Path route implementation."""
        graph_id = _text(values, "id")
        result = self.service.shortest_path(
            graph_id,
            _text(values, "source"),
            _text(values, "target"),
        )
        return result.as_dict()

    def _route_cycles(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Cycles route implementation."""
        graph_id = _text(values, "id")
        limit = _positive_int(values.get("limit", 100), "limit")
        cycles = self.service.cycles(graph_id, limit=limit)
        return {"cycles": [cycle.as_dict() for cycle in cycles], "count": len(cycles)}

    def _route_components(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Components route implementation."""
        graph_id = _text(values, "id")
        components = self.service.components(graph_id)
        return {
            "components": [component.as_dict() for component in components],
            "count": len(components),
        }

    def _route_ranking(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Ranking route implementation."""
        graph_id = _text(values, "id")
        limit = _positive_int(values.get("limit", 50), "limit")
        ranking = self.service.ranking(graph_id)[:limit]
        return {"ranking": [entry.as_dict() for entry in ranking], "count": len(ranking)}

    def _route_filter(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Filter route implementation."""
        graph_id = _text(values, "id")
        raw = values.get("filter", {})
        if not isinstance(raw, Mapping):
            raise GraphApiError("invalid_request", "filter must be a mapping")
        report = validate_filter_payload(raw)
        if not report.ok:
            raise GraphApiError(
                "invalid_filter",
                report.summary(),
                details={"issues": [issue.as_dict() for issue in report.issues]},
            )
        return self.service.filter(graph_id, GraphFilter.from_dict(raw)).as_dict()

    def _route_subgraph(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Subgraph route implementation."""
        graph_id = _text(values, "id")
        raw_nodes = values.get("nodes", [])
        if isinstance(raw_nodes, (str, bytes)) or not isinstance(raw_nodes, (list, tuple)):
            raise GraphApiError("invalid_request", "nodes must be a sequence of ids")
        radius = _non_negative_int(values.get("radius", 0), "radius")
        return self.service.subgraph(
            graph_id,
            [str(node) for node in raw_nodes],
            radius=radius,
        ).as_dict()

    def _route_layout(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Layout route implementation."""
        graph_id = _text(values, "id")
        raw = values.get("options", {})
        if not isinstance(raw, Mapping):
            raise GraphApiError("invalid_request", "options must be a mapping")
        report = validate_layout_payload(raw)
        if not report.ok:
            raise GraphApiError(
                "invalid_layout",
                report.summary(),
                details={"issues": [issue.as_dict() for issue in report.issues]},
            )
        options = LayoutOptions.from_dict(raw) if raw else None
        return self.service.layout(graph_id, options).as_dict()

    def _route_neighbors(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Neighbors route implementation."""
        graph_id = _text(values, "id")
        node = _text(values, "node")
        direction = str(values.get("direction", "out"))
        return self.service.neighbors(graph_id, node, direction).as_dict()

    def _route_export(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Export route implementation."""
        graph_id = _text(values, "id")
        text = self.service.export_text(graph_id)
        return {"id": graph_id, "text": text, "checksum": self.service.store.checksum(graph_id)}

    def _route_import(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Import route implementation."""
        text = values.get("text")
        if not isinstance(text, str) or not text.strip():
            raise GraphApiError("invalid_request", "text must be non-empty JSON")
        return self.service.import_text(text).as_dict()

    def reply_for(
        self,
        data: object,
        *,
        request_id: str = "",
        status: int = STATUS_OK,
    ) -> ApiReply:
        """Build a reply using pagination hints carried in route data."""
        if _is_page_data(data):
            return self.success(
                data["items"],
                request_id=request_id,
                status=status,
                page=int(data["page"]),
                per_page=int(data["per_page"]),
                total=int(data["total"]),
            )
        return self.success(data, request_id=request_id, status=status)


def _is_page_data(value: object) -> TypeGuard[Mapping[str, Any]]:
    """Return whether a route result carries pagination metadata."""
    return isinstance(value, Mapping) and {"items", "page", "per_page", "total"} <= set(value)


def _page_data(items: list[object], page: int, per_page: int, total: int) -> dict[str, object]:
    """Build paginated route data consumed by the dispatcher."""
    return {"items": items, "page": page, "per_page": per_page, "total": total}


def _text(values: Mapping[str, Any], name: str) -> str:
    """Read a required non-empty text field."""
    raw = values.get(name)
    if not isinstance(raw, str) or not raw.strip():
        raise GraphApiError("invalid_request", f"{name} must be non-empty text")
    return raw.strip()


def _positive_int(value: object, label: str) -> int:
    """Parse a positive integer parameter."""
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise GraphApiError("invalid_request", f"{label} must be a positive integer")
    return value


def _non_negative_int(value: object, label: str) -> int:
    """Parse a non-negative integer parameter."""
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise GraphApiError("invalid_request", f"{label} must be a non-negative integer")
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


def graph_reply_json(reply: ApiReply) -> str:
    """Render a reply body as canonical JSON."""
    return canonical_graph_json(dict(reply.body))


def index_summary(index: GraphIndex) -> dict[str, object]:
    """Return a compact summary of an index for clients and the CLI."""
    stats = index.stats()
    return {
        "graph_id": index.graph_id,
        "nodes": stats.node_count,
        "edges": stats.edge_count,
        "components": stats.component_count,
        "cycles": len(index.cycles(limit=1)),
        "density": stats.density,
    }
