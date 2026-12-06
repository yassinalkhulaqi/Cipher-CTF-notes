"""In-process typed API for the v6 engagement lifecycle.

There is no HTTP server here. Requests are plain dataclasses and replies are
typed envelopes: successful calls carry ``{data, meta}`` and rejected calls carry
``{error, meta}`` where the error is an :class:`EngagementFailure` with structured
validation issues. The same dispatcher serves the CLI, a future desktop bridge,
and tests, so routing rules are identical everywhere.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Final

from .milestones import MilestoneTracker
from .objectives import ObjectiveStore
from .query import EngagementQueryResult, QueryEngine
from .repository import RepositoryError
from .scope import ScopeRegistry
from .service import EngagementService
from .state import TransitionError, TransitionResult
from .types import (
    DEFAULT_PER_PAGE,
    Engagement,
    EngagementDigest,
    EngagementKind,
    EngagementQuery,
    EngagementSnapshot,
    EngagementState,
    Priority,
    ScopeKind,
    ValidationIssue,
    coerce_kind,
    coerce_priority,
    coerce_scope_kind,
    coerce_state,
    format_tick,
    normalize_token,
    read_bool,
    read_int,
    read_map,
    read_object_map,
    read_str,
    read_str_tuple,
)
from .validation import EngagementValidationError

__all__ = [
    "API_VERSION",
    "ROUTES",
    "ApiError",
    "ApiErrorCode",
    "ApiMeta",
    "ApiReply",
    "EngagementApi",
    "EngagementFailure",
    "Request",
    "RouteSpec",
    "error_envelope",
    "success_envelope",
]

API_VERSION: Final[str] = "v6-engagement"


class ApiErrorCode(Enum):
    """Machine-readable categories for API failures."""

    INVALID_REQUEST = "invalid_request"
    NOT_FOUND = "not_found"
    VALIDATION_FAILED = "validation_failed"
    TRANSITION_DENIED = "transition_denied"
    UNKNOWN_ROUTE = "unknown_route"
    INTERNAL = "internal"

    @property
    def label(self) -> str:
        """Return a display label for the error category."""
        return self.value.replace("_", " ").title()


@dataclass(frozen=True, slots=True)
class ApiError:
    """A compact API error body."""

    code: ApiErrorCode
    message: str
    details: tuple[str, ...] = ()

    @property
    def label(self) -> str:
        """Return a one-line error label."""
        return f"{self.code.value}: {self.message}"

    def to_dict(self) -> dict[str, object]:
        """Serialize this error to a dictionary."""
        return {
            "code": self.code.value,
            "message": self.message,
            "details": list(self.details),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ApiError:
        """Rebuild an error from a decoded dictionary."""
        code = read_str(raw.get("code"))
        resolved = next(
            (item for item in ApiErrorCode if item.value == code), ApiErrorCode.INTERNAL
        )
        return cls(resolved, read_str(raw.get("message")), read_str_tuple(raw.get("details")))


@dataclass(frozen=True, slots=True)
class ApiMeta:
    """Envelope metadata shared by success and error replies."""

    request_id: str
    route: str = ""
    tick: int = 0
    page: int = 1
    per_page: int = DEFAULT_PER_PAGE
    total: int = 0
    version: str = API_VERSION

    @property
    def label(self) -> str:
        """Return a compact metadata label."""
        return f"{self.request_id} {self.route} {format_tick(self.tick)}"

    def to_dict(self) -> dict[str, object]:
        """Serialize this metadata to a dictionary."""
        return {
            "request_id": self.request_id,
            "route": self.route,
            "tick": self.tick,
            "page": self.page,
            "per_page": self.per_page,
            "total": self.total,
            "version": self.version,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ApiMeta:
        """Rebuild metadata from a decoded dictionary."""
        return cls(
            request_id=read_str(raw.get("request_id")),
            route=read_str(raw.get("route")),
            tick=read_int(raw.get("tick")),
            page=read_int(raw.get("page"), 1),
            per_page=read_int(raw.get("per_page"), DEFAULT_PER_PAGE),
            total=read_int(raw.get("total")),
            version=read_str(raw.get("version"), API_VERSION),
        )


@dataclass(frozen=True, slots=True)
class EngagementFailure:
    """A typed failure carrying validation and transition detail."""

    code: ApiErrorCode
    message: str
    issues: tuple[ValidationIssue, ...] = ()
    request_id: str = ""
    route: str = ""
    tick: int = 0

    @property
    def ok(self) -> bool:
        """Failures are always unsuccessful."""
        return False

    @property
    def error(self) -> ApiError:
        """Return the compact error body for this failure."""
        details = tuple(item.message for item in self.issues)
        return ApiError(self.code, self.message, details)

    @property
    def codes(self) -> tuple[str, ...]:
        """Return all validation issue codes."""
        return tuple(item.code for item in self.issues)

    def has_code(self, code: str) -> bool:
        """Return whether a validation code is present."""
        return normalize_token(code) in self.codes

    def lines(self) -> tuple[str, ...]:
        """Return one line per validation issue."""
        return tuple(item.label for item in self.issues)

    def to_dict(self) -> dict[str, object]:
        """Serialize this failure to an error envelope."""
        return {
            "error": self.error.to_dict(),
            "meta": ApiMeta(self.request_id, self.route, self.tick).to_dict(),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> EngagementFailure:
        """Rebuild a failure from a decoded envelope."""
        error = ApiError.from_dict(read_map(raw.get("error")))
        meta = ApiMeta.from_dict(read_map(raw.get("meta")))
        return cls(
            error.code,
            error.message,
            request_id=meta.request_id,
            route=meta.route,
            tick=meta.tick,
        )

    @classmethod
    def from_validation(
        cls,
        error: EngagementValidationError,
        request_id: str = "",
        route: str = "",
        tick: int = 0,
    ) -> EngagementFailure:
        """Build a failure from a validation exception."""
        return cls(
            ApiErrorCode.VALIDATION_FAILED,
            str(error),
            error.report.errors,
            request_id,
            route,
            tick,
        )


@dataclass(frozen=True, slots=True)
class ApiReply:
    """A typed success or failure envelope."""

    ok: bool
    data: object = None
    error: ApiError | None = None
    meta: ApiMeta = field(default_factory=lambda: ApiMeta(""))

    @property
    def request_id(self) -> str:
        """Return the envelope's request id."""
        return self.meta.request_id

    @property
    def route(self) -> str:
        """Return the route that produced this reply."""
        return self.meta.route

    @property
    def failed(self) -> bool:
        """Return whether this reply is a failure."""
        return not self.ok

    def to_dict(self) -> dict[str, object]:
        """Serialize to the wire shape: data/error plus metadata."""
        if self.ok:
            return {"data": self.data, "meta": self.meta.to_dict()}
        return {
            "error": self.error.to_dict() if self.error is not None else {},
            "meta": self.meta.to_dict(),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ApiReply:
        """Rebuild a reply from a decoded envelope."""
        meta = ApiMeta.from_dict(read_map(raw.get("meta")))
        if raw.get("error") is not None:
            return cls(
                False,
                None,
                ApiError.from_dict(read_map(raw.get("error"))),
                meta,
            )
        return cls(True, raw.get("data"), None, meta)


def success_envelope(
    request_id: str,
    data: object,
    route: str = "",
    tick: int = 0,
    page: int = 1,
    per_page: int = DEFAULT_PER_PAGE,
    total: int = 0,
) -> ApiReply:
    """Build a successful reply envelope."""
    meta = ApiMeta(request_id, route, tick, page, per_page, total)
    return ApiReply(True, data, None, meta)


def error_envelope(
    request_id: str,
    code: ApiErrorCode,
    message: str,
    route: str = "",
    tick: int = 0,
    details: Sequence[str] = (),
) -> ApiReply:
    """Build an error reply envelope."""
    meta = ApiMeta(request_id, route, tick)
    return ApiReply(False, None, ApiError(code, message, tuple(details)), meta)


@dataclass(frozen=True, slots=True)
class Request:
    """An in-process API request."""

    method: str = "GET"
    path: str = "/"
    params: Mapping[str, str] = field(default_factory=dict)
    body: Mapping[str, object] = field(default_factory=dict)
    request_id: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "method", self.method.strip().upper() or "GET")
        object.__setattr__(self, "path", self.path.strip() or "/")
        object.__setattr__(self, "params", dict(self.params))
        object.__setattr__(self, "body", dict(self.body))

    @property
    def key(self) -> tuple[str, str]:
        """Return the routing key for this request."""
        return self.method, self.path

    @property
    def action(self) -> str:
        """Return the requested sub-action."""
        return normalize_token(self.param("action") or self.body_str("action"))

    def param(self, name: str, default: str = "") -> str:
        """Read a string query parameter."""
        return self.params.get(name, default)

    def body_str(self, name: str, default: str = "") -> str:
        """Read a string body field."""
        return read_str(self.body.get(name), default)

    def body_int(self, name: str, default: int = 0) -> int:
        """Read an integer body field."""
        return read_int(self.body.get(name), default)

    def body_bool(self, name: str, default: bool = False) -> bool:
        """Read a boolean body field."""
        return read_bool(self.body.get(name), default)

    def body_list(self, name: str) -> tuple[str, ...]:
        """Read a list-of-strings body field."""
        return read_str_tuple(self.body.get(name))

    def body_map(self, name: str) -> Mapping[str, object]:
        """Read a mapping body field."""
        if isinstance(self.body.get(name), Mapping):
            return read_object_map(self.body.get(name))
        return {}

    def with_request_id(self, request_id: str) -> Request:
        """Return a copy carrying a request id."""
        return Request(self.method, self.path, self.params, self.body, request_id)

    def to_dict(self) -> dict[str, object]:
        """Serialize this request to a dictionary."""
        return {
            "method": self.method,
            "path": self.path,
            "params": dict(self.params),
            "body": dict(self.body),
            "request_id": self.request_id,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> Request:
        """Rebuild a request from a decoded dictionary."""
        return cls(
            method=read_str(raw.get("method"), "GET"),
            path=read_str(raw.get("path"), "/"),
            params=read_map(raw.get("params")),
            body=read_object_map(raw.get("body")),
            request_id=read_str(raw.get("request_id")),
        )


@dataclass(frozen=True, slots=True)
class RouteSpec:
    """One dispatchable API route."""

    name: str
    method: str
    path: str
    description: str = ""

    @property
    def key(self) -> tuple[str, str]:
        """Return the routing key."""
        return self.method, self.path

    @property
    def label(self) -> str:
        """Return a compact route label."""
        return f"{self.method} {self.path} -> {self.name}"

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> RouteSpec:
        """Rebuild a route from a decoded dictionary."""
        return cls(
            name=read_str(raw.get("name")),
            method=read_str(raw.get("method"), "GET"),
            path=read_str(raw.get("path"), "/"),
            description=read_str(raw.get("description")),
        )

    def to_dict(self) -> dict[str, object]:
        """Serialize this route to a dictionary."""
        return {
            "name": self.name,
            "method": self.method,
            "path": self.path,
            "description": self.description,
        }


ROUTES: Final[tuple[RouteSpec, ...]] = (
    RouteSpec("list_engagements", "GET", "/engagements", "List engagements with optional filters."),
    RouteSpec("get_engagement", "GET", "/engagements/get", "Read one engagement."),
    RouteSpec("create_engagement", "POST", "/engagements", "Create a draft engagement."),
    RouteSpec("update_engagement", "POST", "/engagements/update", "Update descriptive fields."),
    RouteSpec(
        "transition_engagement", "POST", "/engagements/transition", "Move through lifecycle."
    ),
    RouteSpec("engagement_scope", "GET", "/engagements/scope", "Inspect or modify scope."),
    RouteSpec(
        "engagement_objectives",
        "GET",
        "/engagements/objectives",
        "Inspect or modify objectives.",
    ),
    RouteSpec(
        "engagement_milestones",
        "GET",
        "/engagements/milestones",
        "Inspect or modify milestones.",
    ),
    RouteSpec("engagement_activity", "GET", "/engagements/activity", "Read or append activity."),
    RouteSpec("engagement_digest", "GET", "/engagements/digest", "Compute a digest."),
    RouteSpec("engagement_snapshot", "GET", "/engagements/snapshot", "Create a snapshot."),
    RouteSpec("query_engagements", "POST", "/engagements/query", "Filter, sort, and page."),
)

Handler = Callable[["EngagementApi", Request], ApiReply]


@dataclass(slots=True)
class EngagementApi:
    """Typed local API backed by an engagement service."""

    service: EngagementService = field(default_factory=EngagementService)
    query_engine: QueryEngine = field(default_factory=QueryEngine)

    @property
    def routes(self) -> tuple[RouteSpec, ...]:
        """Return all registered routes."""
        return ROUTES

    def request_id(self, request: Request) -> str:
        """Return or generate a request id."""
        return request.request_id or self.service.next_request_id("api")

    def dispatch(self, request: Request) -> ApiReply:
        """Route a request to its handler and normalize exceptions."""
        handlers: Mapping[tuple[str, str], Handler] = {
            ("GET", "/engagements"): EngagementApi.list_engagements,
            ("GET", "/engagements/get"): EngagementApi.get_engagement,
            ("POST", "/engagements"): EngagementApi.create_engagement,
            ("POST", "/engagements/update"): EngagementApi.update_engagement,
            ("POST", "/engagements/transition"): EngagementApi.transition_engagement,
            ("GET", "/engagements/scope"): EngagementApi.engagement_scope,
            ("POST", "/engagements/scope"): EngagementApi.engagement_scope,
            ("GET", "/engagements/objectives"): EngagementApi.engagement_objectives,
            ("POST", "/engagements/objectives"): EngagementApi.engagement_objectives,
            ("GET", "/engagements/milestones"): EngagementApi.engagement_milestones,
            ("POST", "/engagements/milestones"): EngagementApi.engagement_milestones,
            ("GET", "/engagements/activity"): EngagementApi.engagement_activity,
            ("POST", "/engagements/activity"): EngagementApi.engagement_activity,
            ("GET", "/engagements/digest"): EngagementApi.engagement_digest,
            ("GET", "/engagements/snapshot"): EngagementApi.engagement_snapshot,
            ("POST", "/engagements/query"): EngagementApi.query_engagements,
        }
        handler = handlers.get(request.key)
        request_id = self.request_id(request)
        if handler is None:
            return error_envelope(
                request_id,
                ApiErrorCode.UNKNOWN_ROUTE,
                f"no route for {request.method} {request.path}",
                request.path,
                self.service.tick,
            )
        try:
            return handler(self, request.with_request_id(request_id))
        except EngagementValidationError as error:
            failure = EngagementFailure.from_validation(
                error, request_id, request.path, self.service.tick
            )
            detailed = ApiError(
                failure.error.code,
                failure.error.message,
                tuple(f"{issue.code}: {issue.message}" for issue in error.report.issues),
            )
            return ApiReply(
                False, None, detailed, ApiMeta(request_id, request.path, self.service.tick)
            )
        except TransitionError as error:
            return error_envelope(
                request_id,
                ApiErrorCode.TRANSITION_DENIED,
                str(error),
                request.path,
                self.service.tick,
                error.reasons,
            )
        except (RepositoryError, KeyError, ValueError) as error:
            return error_envelope(
                request_id,
                ApiErrorCode.NOT_FOUND,
                str(error),
                request.path,
                self.service.tick,
            )

    def _meta(self, request: Request, total: int = 0, per_page: int = DEFAULT_PER_PAGE) -> ApiMeta:
        return ApiMeta(
            self.request_id(request),
            request.path,
            self.service.tick,
            1,
            per_page,
            total,
        )

    def _engagement_id(self, request: Request) -> str:
        return request.param("id") or request.body_str("id") or request.body_str("engagement_id")

    def _require_id(self, request: Request) -> str:
        engagement_id = self._engagement_id(request)
        if not engagement_id:
            raise ValueError("engagement id is required")
        return engagement_id

    def list_engagements(self, request: Request) -> ApiReply:
        """List engagements using request parameters."""
        query = EngagementQuery(
            states=tuple(coerce_state(item) for item in request.body_list("states")),
            kinds=tuple(coerce_kind(item) for item in request.body_list("kinds")),
            tags=request.body_list("tags"),
            owners=request.body_list("owners"),
            search=request.param("search") or request.body_str("search"),
            sort_by=request.param("sort") or request.body_str("sort_by"),
            descending=request.param("asc").lower() not in {"1", "true", "yes"},
            limit=read_int(request.param("limit"), DEFAULT_PER_PAGE),
            offset=read_int(request.param("offset")),
            include_archived=request.param("exclude_archived") not in {"1", "true", "yes"},
        )
        result = self.query_engine.apply(query, self.service.list_all(), self.request_id(request))
        return success_envelope(
            self.request_id(request),
            result.to_dict(),
            request.path,
            self.service.tick,
            result.page,
            result.per_page,
            result.total,
        )

    def get_engagement(self, request: Request) -> ApiReply:
        """Return one engagement."""
        engagement = self.service.get(self._require_id(request))
        return success_envelope(
            self.request_id(request), engagement.to_dict(), request.path, self.service.tick
        )

    def create_engagement(self, request: Request) -> ApiReply:
        """Create a draft engagement."""
        engagement = self.service.create(
            request.body_str("kind", EngagementKind.PENTEST.value),
            request.body_str("title"),
            request.body_str("owner"),
            request.body_str("description"),
            request.body_list("tags"),
            request.body_str("id") or None,
            request.body_str("actor", "system"),
        )
        return success_envelope(
            self.request_id(request), engagement.to_dict(), request.path, engagement.updated_tick
        )

    def update_engagement(self, request: Request) -> ApiReply:
        """Update an engagement's descriptive fields."""
        engagement = self.service.update(
            self._require_id(request),
            request.body_str("actor", "system"),
            title=request.body_str("title") or None,
            description=request.body_str("description") or None,
            owner=request.body_str("owner") or None,
            kind=coerce_kind(request.body["kind"]) if "kind" in request.body else None,
            tags=request.body_list("tags") or None,
            reason=request.body_str("reason"),
        )
        return success_envelope(
            self.request_id(request), engagement.to_dict(), request.path, engagement.updated_tick
        )

    def transition_engagement(self, request: Request) -> ApiReply:
        """Commit a lifecycle transition."""
        result: TransitionResult = self.service.transition(
            self._require_id(request),
            coerce_state(request.body_str("to_state") or request.body_str("state")),
            request.body_str("actor", "system"),
            request.body_str("reason"),
            request.body_bool("forced"),
        )
        data = {
            "engagement": result.engagement.to_dict(),
            "transition": result.transition.to_dict(),
            "activity": result.activity.to_dict(),
            "audit": [item.to_dict() for item in result.audit],
        }
        return success_envelope(
            self.request_id(request), data, request.path, result.transition.tick
        )

    def engagement_scope(self, request: Request) -> ApiReply:
        """Inspect or modify scope entries."""
        engagement_id = self._require_id(request)
        action = request.action
        if action == "add":
            engagement = self.service.add_scope(
                engagement_id,
                request.body_str("scope_id"),
                coerce_scope_kind(request.body_str("kind")),
                request.body_str("value"),
                request.body_str("description"),
                coerce_priority(request.body_str("priority")),
                request.body_list("excludes"),
                request.body_list("includes"),
                request.body_str("actor", "system"),
            )
            return success_envelope(
                self.request_id(request),
                engagement.to_dict(),
                request.path,
                engagement.updated_tick,
            )
        if action == "remove":
            engagement = self.service.remove_scope(
                engagement_id,
                request.body_str("scope_id"),
                request.body_str("actor", "system"),
            )
            return success_envelope(
                self.request_id(request),
                engagement.to_dict(),
                request.path,
                engagement.updated_tick,
            )
        registry: ScopeRegistry = self.service.scope_registry(engagement_id)
        if action == "match":
            match = registry.contains(
                request.body_str("value") or request.param("value"),
                coerce_scope_kind(request.body_str("kind")) if "kind" in request.body else None,
            )
            data: object = match.to_dict()
        elif action == "report":
            data = registry.coverage_report(
                request.body_list("probes"), self.service.tick
            ).to_dict()
        else:
            data = registry.to_dict()
        return success_envelope(self.request_id(request), data, request.path, self.service.tick)

    def engagement_objectives(self, request: Request) -> ApiReply:
        """Inspect or modify objectives."""
        engagement_id = self._require_id(request)
        action = request.action
        actor = request.body_str("actor", "system")
        objective_id = request.body_str("objective_id")
        data: object
        if action == "add":
            engagement = self.service.add_objective(
                engagement_id,
                objective_id,
                request.body_str("title"),
                request.body_str("description"),
                coerce_priority(request.body_str("priority")),
                request.body_list("depends_on"),
                request.body_str("owner"),
                request.body_list("tags"),
                request.body_int("due_tick") or None,
                actor,
            )
            data = engagement.to_dict()
        elif action == "complete":
            data = self.service.complete_objective(
                engagement_id, objective_id, actor, request.body_list("evidence_ids")
            ).to_dict()
        elif action == "block":
            data = self.service.block_objective(
                engagement_id, objective_id, request.body_str("reason"), actor
            ).to_dict()
        elif action == "unblock":
            data = self.service.unblock_objective(engagement_id, objective_id, actor).to_dict()
        elif action == "activate":
            data = self.service.activate_objective(engagement_id, objective_id, actor).to_dict()
        elif action == "remove":
            data = self.service.remove_objective(engagement_id, objective_id, actor).to_dict()
        else:
            store: ObjectiveStore = self.service.objective_store(engagement_id)
            if action == "ready":
                data = store.ready().to_dict()
            elif action == "progress":
                data = store.progress().to_dict()
            elif action == "path":
                data = store.critical_path().to_dict()
            else:
                data = store.to_dict()
        return success_envelope(self.request_id(request), data, request.path, self.service.tick)

    def engagement_milestones(self, request: Request) -> ApiReply:
        """Inspect or modify milestones."""
        engagement_id = self._require_id(request)
        action = request.action
        actor = request.body_str("actor", "system")
        milestone_id = request.body_str("milestone_id")
        data: object
        if action == "add":
            engagement = self.service.add_milestone(
                engagement_id,
                milestone_id,
                request.body_str("title"),
                request.body_int("due_tick"),
                request.body_str("description"),
                request.body_str("owner"),
                request.body_list("tags"),
                request.body_int("reminder_ticks", 2),
                actor,
            )
            data = engagement.to_dict()
        elif action == "complete":
            data = self.service.complete_milestone(engagement_id, milestone_id, actor).to_dict()
        elif action == "defer":
            data = self.service.defer_milestone(
                engagement_id, milestone_id, request.body_int("due_tick"), actor
            ).to_dict()
        elif action == "reopen":
            data = self.service.reopen_milestone(
                engagement_id, milestone_id, request.body_int("due_tick"), actor
            ).to_dict()
        elif action == "remove":
            data = self.service.remove_milestone(engagement_id, milestone_id, actor).to_dict()
        else:
            tracker: MilestoneTracker = self.service.milestone_tracker(engagement_id)
            if action == "digest":
                data = tracker.digest(self.service.tick).to_dict()
            elif action == "upcoming":
                data = [item.to_dict() for item in tracker.upcoming(self.service.tick)]
            else:
                data = tracker.to_dict()
        return success_envelope(self.request_id(request), data, request.path, self.service.tick)

    def engagement_activity(self, request: Request) -> ApiReply:
        """Read or append activity lines."""
        engagement_id = self._require_id(request)
        data: object
        if request.method == "POST":
            engagement = self.service.activity(
                engagement_id,
                request.body_str("action"),
                request.body_str("detail"),
                request.body_str("actor", "system"),
                read_map(request.body.get("metadata")),
            )
            data = engagement.activity[-1].to_dict()
        elif request.param("audit") in {"1", "true", "yes"}:
            data = [item.to_dict() for item in self.service.audit_trail(engagement_id)]
        else:
            data = [item.to_dict() for item in self.service.get(engagement_id).activity]
        return success_envelope(self.request_id(request), data, request.path, self.service.tick)

    def engagement_digest(self, request: Request) -> ApiReply:
        """Compute an engagement digest."""
        digest: EngagementDigest = self.service.digest(self._require_id(request))
        return success_envelope(
            self.request_id(request), digest.to_dict(), request.path, digest.generated_tick
        )

    def engagement_snapshot(self, request: Request) -> ApiReply:
        """Create a checksummed snapshot."""
        snapshot: EngagementSnapshot = self.service.snapshot(self._require_id(request))
        return success_envelope(
            self.request_id(request), snapshot.to_dict(), request.path, snapshot.tick
        )

    def query_engagements(self, request: Request) -> ApiReply:
        """Run a full query from a structured body."""
        raw = request.body_map("query")
        query = (
            EngagementQuery.from_dict(raw)
            if raw
            else EngagementQuery(
                search=request.body_str("search"),
                sort_by=request.body_str("sort_by"),
                limit=request.body_int("limit", DEFAULT_PER_PAGE),
            )
        )
        result: EngagementQueryResult = self.query_engine.apply(
            query, self.service.list_all(), self.request_id(request)
        )
        return success_envelope(
            self.request_id(request),
            result.to_dict(),
            request.path,
            self.service.tick,
            result.page,
            result.per_page,
            result.total,
        )

    def help(self) -> tuple[str, ...]:
        """Return a list of available routes."""
        return tuple(route.label for route in ROUTES)

    def route_names(self) -> tuple[str, ...]:
        """Return all route handler names."""
        return tuple(route.name for route in ROUTES)

    def summary(self) -> Mapping[str, str]:
        """Return a compact API summary."""
        return {
            "version": API_VERSION,
            "routes": str(len(ROUTES)),
            "requests": str(self.service.request_count),
            "engagements": str(len(self.service.list_all())),
            "tick": format_tick(self.service.tick),
        }

    def health(self) -> ApiReply:
        """Return an API health envelope."""
        return success_envelope(
            self.service.next_request_id("health"),
            self.summary(),
            "/health",
            self.service.tick,
        )

    def failure(
        self,
        code: ApiErrorCode,
        message: str,
        request_id: str = "",
        details: Sequence[str] = (),
    ) -> EngagementFailure:
        """Build a typed failure bound to this API's current tick."""
        return (
            EngagementFailure(
                code,
                message,
                request_id=request_id or self.service.next_request_id("failure"),
                tick=self.service.tick,
            )
            if not details
            else EngagementFailure(
                code,
                message,
                tuple(ValidationIssue("api_detail", "request", item) for item in details),
                request_id or self.service.next_request_id("failure"),
                tick=self.service.tick,
            )
        )

    def validate_engagement_request(self, request: Request) -> ApiReply | None:
        """Return an error reply when an engagement id is missing."""
        if not self._engagement_id(request):
            return error_envelope(
                self.request_id(request),
                ApiErrorCode.INVALID_REQUEST,
                "engagement id is required",
                request.path,
                self.service.tick,
            )
        return None

    def priority_from_request(self, request: Request) -> Priority:
        """Read a priority field from a request."""
        return coerce_priority(request.body_str("priority"))

    def state_from_request(self, request: Request) -> EngagementState:
        """Read a lifecycle state from a request."""
        return coerce_state(request.body_str("state") or request.param("state"))

    def kind_from_request(self, request: Request) -> EngagementKind:
        """Read an engagement kind from a request."""
        return coerce_kind(request.body_str("kind") or request.param("kind"))

    def scope_kind_from_request(self, request: Request) -> ScopeKind:
        """Read a scope kind from a request."""
        return coerce_scope_kind(request.body_str("kind") or request.param("kind"))

    def envelope_shape(self, reply: ApiReply) -> tuple[str, ...]:
        """Return the top-level keys of a reply's wire shape."""
        return tuple(sorted(reply.to_dict()))

    def engagement_ids(self) -> tuple[str, ...]:
        """Return every stored engagement identifier."""
        return self.service.repository.ids()

    def digest_all(self) -> tuple[EngagementDigest, ...]:
        """Return digests for every engagement."""
        return tuple(self.service.digest(item.id) for item in self.service.list_all())

    def snapshot_all(self) -> tuple[EngagementSnapshot, ...]:
        """Return snapshots for every engagement."""
        return tuple(self.service.snapshot(item.id) for item in self.service.list_all())

    def find_by_state(self, state: EngagementState) -> tuple[Engagement, ...]:
        """Return engagements in a state."""
        return self.service.repository.find_by_state(state)

    def find_by_kind(self, kind: EngagementKind) -> tuple[Engagement, ...]:
        """Return engagements of a kind."""
        return self.service.repository.find_by_kind(kind)

    def available_actions(self) -> Mapping[str, tuple[str, ...]]:
        """Return actions supported by each composite route."""
        return {
            "scope": ("add", "remove", "match", "report", "list"),
            "objectives": (
                "add",
                "complete",
                "block",
                "unblock",
                "activate",
                "remove",
                "ready",
                "progress",
                "path",
                "list",
            ),
            "milestones": (
                "add",
                "complete",
                "defer",
                "reopen",
                "remove",
                "digest",
                "upcoming",
                "list",
            ),
            "activity": ("list", "append", "audit"),
        }
