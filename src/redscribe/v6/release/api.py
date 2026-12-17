"""Typed request/reply facade over the release polish service.

Every route returns a :class:`ReleaseReply` carrying either a success envelope
(``data`` plus ``meta``) or an error envelope (``error`` plus ``meta``). Request
identifiers are monotonic (``rel-000001``), ETags are derived from the canonical
payload, and raised exceptions are translated through the error taxonomy so
clients always receive a catalogued code, severity and remediation hint.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.foundation.types import API_VERSION, ApiError, ApiMeta, ValidationIssue
from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.release.budgets import BudgetBaseline
from redscribe.v6.release.flags import FlagDefinition
from redscribe.v6.release.notes import ReleaseNotes
from redscribe.v6.release.service import ReleaseError, ReleaseService, create_service
from redscribe.v6.release.storage import StorageError
from redscribe.v6.release.surfaces import EmptyState, SkeletonLayout
from redscribe.v6.release.taxonomy import AppError, TaxonomyError, domain_of_code
from redscribe.v6.release.types import (
    ErrorDomain,
    ErrorSeverity,
    FlagReason,
    RetryPolicy,
    canonical_json,
    checksum,
    to_jsonable,
)
from redscribe.v6.release.validation import (
    validate_empty_state_payload,
    validate_error_catalog,
    validate_skeleton_layout_payload,
)

RouteHandler = Callable[[Mapping[str, Any]], object]

REQUEST_PREFIX = "rel"

STATUS_OK = 200
STATUS_CREATED = 201
STATUS_BAD_REQUEST = 400
STATUS_FORBIDDEN = 403
STATUS_NOT_FOUND = 404
STATUS_CONFLICT = 409
STATUS_UNPROCESSABLE = 422
STATUS_BAD_GATEWAY = 502
STATUS_INTERNAL = 500

ERROR_STATUS: dict[ErrorDomain, int] = {
    ErrorDomain.VALIDATION: STATUS_BAD_REQUEST,
    ErrorDomain.STORAGE: STATUS_CONFLICT,
    ErrorDomain.NETWORK: STATUS_BAD_GATEWAY,
    ErrorDomain.AUTH: STATUS_FORBIDDEN,
    ErrorDomain.RELEASE: STATUS_INTERNAL,
    ErrorDomain.PERFORMANCE: STATUS_UNPROCESSABLE,
    ErrorDomain.ONBOARDING: STATUS_UNPROCESSABLE,
    ErrorDomain.SURFACES: STATUS_UNPROCESSABLE,
    ErrorDomain.NOTES: STATUS_UNPROCESSABLE,
    ErrorDomain.FLAGS: STATUS_UNPROCESSABLE,
    ErrorDomain.PLUGIN: STATUS_INTERNAL,
    ErrorDomain.RENDER: STATUS_INTERNAL,
}

ROUTE_HEALTH = "health"
ROUTE_ERRORS = "errors.catalog"
ROUTE_ERROR_LOOKUP = "errors.lookup"
ROUTE_ERROR_EXPLAIN = "errors.explain"
ROUTE_BUDGETS = "budgets.list"
ROUTE_BUDGET_MEASURE = "budgets.measure"
ROUTE_BUDGET_EVALUATE = "budgets.evaluate"
ROUTE_BUDGET_COMPARE = "budgets.compare"
ROUTE_TOURS = "onboarding.tours"
ROUTE_TOUR_START = "onboarding.start"
ROUTE_TOUR_COMPLETE = "onboarding.complete"
ROUTE_TOUR_SKIP = "onboarding.skip"
ROUTE_TOUR_RESUME = "onboarding.resume"
ROUTE_TOUR_PROGRESS = "onboarding.progress"
ROUTE_EMPTY_STATES = "surfaces.empty"
ROUTE_EMPTY_STATE_PUT = "surfaces.empty.put"
ROUTE_SKELETONS = "surfaces.skeletons"
ROUTE_SKELETON_PUT = "surfaces.skeleton.put"
ROUTE_NOTES = "notes.list"
ROUTE_NOTES_PUT = "notes.put"
ROUTE_NOTES_RENDER = "notes.render"
ROUTE_FLAGS = "flags.list"
ROUTE_FLAG_PUT = "flags.put"
ROUTE_FLAG_EVALUATE = "flags.evaluate"
ROUTE_FLAG_EVALUATE_ALL = "flags.evaluate_all"
ROUTE_SNAPSHOT = "snapshot"
ROUTE_VALIDATE = "validate"

ROUTE_SUMMARIES: dict[str, str] = {
    ROUTE_HEALTH: "Subsystem counts and validation",
    ROUTE_ERRORS: "Browse the error catalog",
    ROUTE_ERROR_LOOKUP: "Look up one error code",
    ROUTE_ERROR_EXPLAIN: "Explain an exception through the taxonomy",
    ROUTE_BUDGETS: "List budgets and latest evaluations",
    ROUTE_BUDGET_MEASURE: "Record a performance measurement",
    ROUTE_BUDGET_EVALUATE: "Evaluate the latest measurement",
    ROUTE_BUDGET_COMPARE: "Compare measurements to a baseline",
    ROUTE_TOURS: "Summarize onboarding tours",
    ROUTE_TOUR_START: "Start or resume a tour",
    ROUTE_TOUR_COMPLETE: "Complete a tour step",
    ROUTE_TOUR_SKIP: "Skip a tour",
    ROUTE_TOUR_RESUME: "Resume a skipped tour",
    ROUTE_TOUR_PROGRESS: "Read tour progress",
    ROUTE_EMPTY_STATES: "List contextual empty states",
    ROUTE_EMPTY_STATE_PUT: "Register an empty state",
    ROUTE_SKELETONS: "List skeleton layouts",
    ROUTE_SKELETON_PUT: "Register a skeleton layout",
    ROUTE_NOTES: "List release notes",
    ROUTE_NOTES_PUT: "Publish release notes",
    ROUTE_NOTES_RENDER: "Render release notes markdown",
    ROUTE_FLAGS: "List feature flags",
    ROUTE_FLAG_PUT: "Define a feature flag",
    ROUTE_FLAG_EVALUATE: "Evaluate one flag",
    ROUTE_FLAG_EVALUATE_ALL: "Evaluate every flag for a subject",
    ROUTE_SNAPSHOT: "Export a full service snapshot",
    ROUTE_VALIDATE: "Validate every subsystem",
}

EXCEPTION_KINDS: dict[str, type[BaseException]] = {
    "connection": ConnectionError,
    "file_not_found": FileNotFoundError,
    "key": KeyError,
    "os": OSError,
    "permission": PermissionError,
    "runtime": RuntimeError,
    "timeout": TimeoutError,
    "type": TypeError,
    "value": ValueError,
}


@dataclass(frozen=True, slots=True)
class ReleaseReply:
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
        """Return the error payload, or an empty mapping for a success reply."""
        value = self.body.get("error")
        return dict(value) if isinstance(value, Mapping) else {}

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"status": self.status, "body": dict(self.body)}


def status_for_error(error: AppError) -> int:
    """Map a catalogued error onto an HTTP status code."""
    if error.code == "storage.missing":
        return STATUS_NOT_FOUND
    return ERROR_STATUS.get(error.domain, STATUS_INTERNAL)


def _request_number(request_id: str) -> int:
    """Return the numeric component of a request id."""
    tail = request_id.rsplit("-", 1)[-1]
    return int(tail) if tail.isdigit() else 0


def _hash_tag(text: str) -> str:
    """Build a short entity tag for a payload."""
    return f'W/"{checksum(text)[:24]}"'


def _required_text(values: Mapping[str, Any], name: str) -> str:
    """Return a required text parameter."""
    value = values.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value.strip()


def _optional_int(values: Mapping[str, Any], name: str, default: int) -> int:
    """Return an optional integer parameter."""
    value = values.get(name, default)
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{name} must be an integer")
    return value


def _optional_bool(values: Mapping[str, Any], name: str, default: bool = False) -> bool:
    """Return an optional boolean parameter."""
    value = values.get(name, default)
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be a boolean")
    return value


def _optional_float(values: Mapping[str, Any], name: str, default: float) -> float:
    """Return an optional finite numeric parameter."""
    value = values.get(name, default)
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"{name} must be numeric")
    return float(value)


class ReleaseApi:
    """A stateless router that delegates all work to a release service."""

    def __init__(self, service: ReleaseService, *, version: str = API_VERSION) -> None:
        self.service = service
        self.version = version
        self._counter = 0
        self._routes: dict[str, RouteHandler] = {
            ROUTE_HEALTH: self._route_health,
            ROUTE_ERRORS: self._route_errors,
            ROUTE_ERROR_LOOKUP: self._route_error_lookup,
            ROUTE_ERROR_EXPLAIN: self._route_error_explain,
            ROUTE_BUDGETS: self._route_budgets,
            ROUTE_BUDGET_MEASURE: self._route_budget_measure,
            ROUTE_BUDGET_EVALUATE: self._route_budget_evaluate,
            ROUTE_BUDGET_COMPARE: self._route_budget_compare,
            ROUTE_TOURS: self._route_tours,
            ROUTE_TOUR_START: self._route_tour_start,
            ROUTE_TOUR_COMPLETE: self._route_tour_complete,
            ROUTE_TOUR_SKIP: self._route_tour_skip,
            ROUTE_TOUR_RESUME: self._route_tour_resume,
            ROUTE_TOUR_PROGRESS: self._route_tour_progress,
            ROUTE_EMPTY_STATES: self._route_empty_states,
            ROUTE_EMPTY_STATE_PUT: self._route_empty_state_put,
            ROUTE_SKELETONS: self._route_skeletons,
            ROUTE_SKELETON_PUT: self._route_skeleton_put,
            ROUTE_NOTES: self._route_notes,
            ROUTE_NOTES_PUT: self._route_notes_put,
            ROUTE_NOTES_RENDER: self._route_notes_render,
            ROUTE_FLAGS: self._route_flags,
            ROUTE_FLAG_PUT: self._route_flag_put,
            ROUTE_FLAG_EVALUATE: self._route_flag_evaluate,
            ROUTE_FLAG_EVALUATE_ALL: self._route_flag_evaluate_all,
            ROUTE_SNAPSHOT: self._route_snapshot,
            ROUTE_VALIDATE: self._route_validate,
        }

    def routes(self) -> tuple[str, ...]:
        """Return all route names in stable order."""
        return tuple(sorted(self._routes))

    def describe(self) -> dict[str, object]:
        """Return a route manifest for clients."""
        return {
            "version": self.version,
            "request_prefix": REQUEST_PREFIX,
            "routes": [
                {"name": name, "summary": ROUTE_SUMMARIES.get(name, "")} for name in self.routes()
            ],
        }

    def next_request_id(self) -> str:
        """Return a monotonic request identifier."""
        self._counter += 1
        return f"{REQUEST_PREFIX}-{self._counter:06d}"

    def handle(
        self,
        route: str,
        payload: object | None = None,
        *,
        request_id: str = "",
    ) -> ReleaseReply:
        """Dispatch one route and always return an envelope."""
        identifier = request_id or self.next_request_id()
        if request_id:
            self._counter = max(self._counter, _request_number(request_id))
        handler = self._routes.get(route)
        if handler is None:
            return self.error_reply(
                code="release.unknown",
                message=f"Unknown route: {route}",
                status=STATUS_NOT_FOUND,
                request_id=identifier,
            )
        values: object = {} if payload is None else payload
        if not isinstance(values, Mapping):
            return self.error_reply(
                code="validation.invalid_type",
                message="Payload must be a mapping",
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
            )
        try:
            data = handler(values)
        except ReleaseError as error:
            return self.error_reply(
                code=error.code,
                message=str(error),
                status=status_for_error(error.error),
                request_id=identifier,
                details={**error.error.as_dict(), **error.details},
            )
        except KeyError as error:
            return self.error_reply(
                code="storage.missing",
                message=f"Missing resource: {error.args[0] if error.args else 'unknown'}",
                status=STATUS_NOT_FOUND,
                request_id=identifier,
            )
        except TypeError as error:
            return self.error_reply(
                code="validation.invalid_type",
                message=str(error),
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
            )
        except ValueError as error:
            return self.error_reply(
                code="validation.invalid_value",
                message=str(error),
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
            )
        except StorageError as error:
            return self.error_reply(
                code="storage.io_failure",
                message=str(error),
                status=STATUS_CONFLICT,
                request_id=identifier,
            )
        except TaxonomyError as error:
            return self.error_reply(
                code="validation.duplicate_code",
                message=str(error),
                status=STATUS_CONFLICT,
                request_id=identifier,
            )
        except RuntimeError as error:
            return self.error_reply(
                code="release.internal",
                message=str(error),
                status=STATUS_INTERNAL,
                request_id=identifier,
            )
        return self.success(data, request_id=identifier)

    def success(
        self,
        data: object,
        *,
        request_id: str = "",
        status: int = STATUS_OK,
        page: int = 1,
        per_page: int = 50,
        total: int = 0,
    ) -> ReleaseReply:
        """Build a success reply with an ETag."""
        identifier = request_id or self.next_request_id()
        rendered = canonical_json(data)
        meta = ApiMeta(
            request_id=identifier,
            page=page,
            per_page=per_page,
            total=total,
            etag=_hash_tag(rendered),
            version=self.version,
        )
        return ReleaseReply(
            status=status,
            body={"data": to_jsonable(data), "meta": meta.as_dict()},
        )

    def error_reply(
        self,
        *,
        code: str,
        message: str,
        status: int,
        request_id: str = "",
        details: Mapping[str, Any] | None = None,
    ) -> ReleaseReply:
        """Build an error envelope enriched with taxonomy guidance."""
        identifier = request_id or self.next_request_id()
        entry = self.service.catalog.get(code)
        if entry is None:
            try:
                entry = AppError(
                    code=code,
                    domain=domain_of_code(code),
                    severity=ErrorSeverity.ERROR,
                    message=message,
                )
            except ValueError:
                entry = None
        if entry is None:
            guidance: dict[str, Any] = {
                "domain": domain_of_code(code).value,
                "severity": ErrorSeverity.ERROR.value,
                "remediation": "",
                "retryable": False,
                "retry": RetryPolicy.NONE.value,
            }
        else:
            guidance = {
                "domain": entry.domain.value,
                "severity": entry.severity.value,
                "remediation": entry.remediation,
                "retryable": entry.retryable,
                "retry": entry.retry.value,
            }
        merged: dict[str, Any] = dict(guidance)
        if details:
            merged.update(dict(details))
        error = ApiError(code=code, message=message, details=merged)
        meta = ApiMeta(request_id=identifier, version=self.version)
        return ReleaseReply(status=status, body={"error": error.as_dict(), "meta": meta.as_dict()})

    # Typed route helpers -------------------------------------------------

    def health(self) -> ReleaseReply:
        """Return the health report."""
        return self.handle(ROUTE_HEALTH)

    def errors(self) -> ReleaseReply:
        """Browse the error catalog."""
        return self.handle(ROUTE_ERRORS)

    def lookup_error(self, code: str) -> ReleaseReply:
        """Look up one error code."""
        return self.handle(ROUTE_ERROR_LOOKUP, {"code": code})

    def explain_error(self, kind: str, message: str = "") -> ReleaseReply:
        """Explain an exception kind through the taxonomy."""
        return self.handle(ROUTE_ERROR_EXPLAIN, {"kind": kind, "message": message})

    def budgets(self) -> ReleaseReply:
        """List budgets and latest evaluations."""
        return self.handle(ROUTE_BUDGETS)

    def measure(self, name: str, ticks: int, allocations: int, label: str = "") -> ReleaseReply:
        """Record a performance measurement."""
        return self.handle(
            ROUTE_BUDGET_MEASURE,
            {"name": name, "ticks": ticks, "allocations": allocations, "label": label},
        )

    def evaluate_budget(self, name: str) -> ReleaseReply:
        """Evaluate the latest measurement of a budget."""
        return self.handle(ROUTE_BUDGET_EVALUATE, {"name": name})

    def compare_budgets(self, threshold: float = 0.1) -> ReleaseReply:
        """Compare measurements against their baseline."""
        return self.handle(ROUTE_BUDGET_COMPARE, {"threshold": threshold})

    def tours(self) -> ReleaseReply:
        """Summarize onboarding tours."""
        return self.handle(ROUTE_TOURS)

    def start_tour(self, tour_id: str) -> ReleaseReply:
        """Start or resume a tour."""
        return self.handle(ROUTE_TOUR_START, {"tour": tour_id})

    def complete_step(
        self, tour_id: str, step_id: str, *, interacted: bool = False
    ) -> ReleaseReply:
        """Complete a tour step."""
        return self.handle(
            ROUTE_TOUR_COMPLETE,
            {"tour": tour_id, "step": step_id, "interacted": interacted},
        )

    def skip_tour(self, tour_id: str) -> ReleaseReply:
        """Skip a tour."""
        return self.handle(ROUTE_TOUR_SKIP, {"tour": tour_id})

    def resume_tour(self, tour_id: str) -> ReleaseReply:
        """Resume a skipped tour."""
        return self.handle(ROUTE_TOUR_RESUME, {"tour": tour_id})

    def tour_progress(self, tour_id: str) -> ReleaseReply:
        """Read tour progress."""
        return self.handle(ROUTE_TOUR_PROGRESS, {"tour": tour_id})

    def empty_states(self) -> ReleaseReply:
        """List contextual empty states."""
        return self.handle(ROUTE_EMPTY_STATES)

    def put_empty_state(self, payload: Mapping[str, Any]) -> ReleaseReply:
        """Register an empty state."""
        return self.handle(ROUTE_EMPTY_STATE_PUT, payload)

    def skeletons(self) -> ReleaseReply:
        """List skeleton layouts."""
        return self.handle(ROUTE_SKELETONS)

    def put_skeleton(self, payload: Mapping[str, Any]) -> ReleaseReply:
        """Register a skeleton layout."""
        return self.handle(ROUTE_SKELETON_PUT, payload)

    def notes(self) -> ReleaseReply:
        """List release notes."""
        return self.handle(ROUTE_NOTES)

    def put_notes(self, payload: Mapping[str, Any]) -> ReleaseReply:
        """Publish release notes."""
        return self.handle(ROUTE_NOTES_PUT, payload)

    def render_notes(self, version: str) -> ReleaseReply:
        """Render release notes markdown."""
        return self.handle(ROUTE_NOTES_RENDER, {"version": version})

    def flags(self) -> ReleaseReply:
        """List feature flags."""
        return self.handle(ROUTE_FLAGS)

    def put_flag(self, payload: Mapping[str, Any]) -> ReleaseReply:
        """Define a feature flag."""
        return self.handle(ROUTE_FLAG_PUT, payload)

    def evaluate_flag(self, key: str, subject: str) -> ReleaseReply:
        """Evaluate one flag."""
        return self.handle(ROUTE_FLAG_EVALUATE, {"key": key, "subject": subject})

    def evaluate_flags(self, subject: str) -> ReleaseReply:
        """Evaluate every flag for a subject."""
        return self.handle(ROUTE_FLAG_EVALUATE_ALL, {"subject": subject})

    def snapshot(self) -> ReleaseReply:
        """Export a snapshot."""
        return self.handle(ROUTE_SNAPSHOT)

    def validate(self) -> ReleaseReply:
        """Validate every subsystem."""
        return self.handle(ROUTE_VALIDATE)

    # Route implementations ----------------------------------------------

    def _route_health(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Health route implementation."""
        return self.service.health_report()

    def _route_errors(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Error catalog route implementation."""
        catalog = self.service.catalog
        report = validate_error_catalog(catalog)
        return {**catalog.as_dict(), "issues": [issue.as_dict() for issue in report.issues]}

    def _route_error_lookup(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Error lookup route implementation."""
        entry = self.service.lookup_error(_required_text(values, "code"))
        if entry is None:
            raise KeyError(str(values.get("code", "")))
        return entry.as_dict()

    def _route_error_explain(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Exception explanation route implementation."""
        kind = _required_text(values, "kind").casefold().replace("-", "_")
        exception_type = EXCEPTION_KINDS.get(kind)
        if exception_type is None:
            raise ValueError(
                f"Unknown exception kind: {kind} (expected one of "
                f"{', '.join(sorted(EXCEPTION_KINDS))})"
            )
        message = str(values.get("message", "")).strip() or "synthetic failure"
        try:
            exception = exception_type(message)
        except TypeError:  # pragma: no cover - constructor signature guard
            exception = RuntimeError(message)
        return self.service.explain_exception(exception).as_dict()

    def _route_budgets(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Budget listing route implementation."""
        evaluations = self.service.evaluate_all()
        return {
            "budgets": [budget.as_dict() for budget in self.service.budgets.ordered()],
            "evaluations": [evaluation.as_dict() for evaluation in evaluations],
            "summary": self.service.budget_summary(),
            "measurements": {
                name: len(self.service.measurements(name)) for name in self.service.budgets.names()
            },
        }

    def _route_budget_measure(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Budget measurement route implementation."""
        measurement = self.service.record_measurement(
            _required_text(values, "name"),
            _optional_int(values, "ticks", 0),
            _optional_int(values, "allocations", 0),
            label=str(values.get("label", "")),
        )
        return measurement.as_dict()

    def _route_budget_evaluate(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Budget evaluation route implementation."""
        return self.service.evaluate_budget(_required_text(values, "name")).as_dict()

    def _route_budget_compare(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Budget regression route implementation."""
        threshold = _optional_float(values, "threshold", 0.1)
        baseline = self.service.baseline(label="api")
        return self.service.compare_against(baseline, threshold=threshold).as_dict()

    def _route_tours(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Tour listing route implementation."""
        return {
            "tours": [summary.as_dict() for summary in self.service.tour_summaries()],
        }

    def _route_tour_start(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Tour start route implementation."""
        return self.service.start_tour(_required_text(values, "tour")).as_dict()

    def _route_tour_complete(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Tour step completion route implementation."""
        return self.service.complete_step(
            _required_text(values, "tour"),
            _required_text(values, "step"),
            interacted=_optional_bool(values, "interacted"),
        ).as_dict()

    def _route_tour_skip(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Tour skip route implementation."""
        return self.service.skip_tour(_required_text(values, "tour")).as_dict()

    def _route_tour_resume(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Tour resume route implementation."""
        return self.service.resume_tour(_required_text(values, "tour")).as_dict()

    def _route_tour_progress(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Tour progress route implementation."""
        tour_id = _required_text(values, "tour")
        progress = self.service.progress(tour_id)
        return {
            "tour": tour_id,
            "status": self.service.tour_status(tour_id).value,
            "next_step": self.service.next_step(tour_id),
            "progress": None if progress is None else progress.as_dict(),
        }

    def _route_empty_states(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Empty-state listing route implementation."""
        issues = self.service.empty.validate()
        return {
            **self.service.empty.as_dict(),
            "actions": [action.as_dict() for action in self.service.empty.actions()],
            "issues": [issue.as_dict() for issue in issues],
        }

    def _route_empty_state_put(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Empty-state registration route implementation."""
        report = validate_empty_state_payload(values)
        if not report.ok:
            first = report.first()
            raise ValueError(first.message if first is not None else "Invalid empty state")
        return self.service.put_empty_state(EmptyState.from_dict(values)).as_dict()

    def _route_skeletons(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Skeleton listing route implementation."""
        return self.service.skeletons.as_dict()

    def _route_skeleton_put(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Skeleton registration route implementation."""
        report = validate_skeleton_layout_payload(values)
        if not report.ok:
            first = report.first()
            raise ValueError(first.message if first is not None else "Invalid skeleton")
        return self.service.put_skeleton(SkeletonLayout.from_dict(values)).as_dict()

    def _route_notes(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Release notes listing route implementation."""
        return {
            "releases": [notes.as_dict() for notes in self.service.release_list()],
        }

    def _route_notes_put(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Release notes publication route implementation."""
        return self.service.publish_notes(ReleaseNotes.from_dict(values)).as_dict()

    def _route_notes_render(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Release notes rendering route implementation."""
        version = _required_text(values, "version")
        markdown = self.service.render_notes(version)
        return {
            "version": version,
            "markdown": markdown,
            "checksum": checksum(markdown),
        }

    def _route_flags(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Feature flag listing route implementation."""
        return {
            **self.service.flags.as_dict(),
            "reasons": [reason.value for reason in FlagReason],
            "issues": [issue.as_dict() for issue in self.service.flags.validate()],
        }

    def _route_flag_put(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Feature flag definition route implementation."""
        return self.service.define_flag(FlagDefinition.from_dict(values)).as_dict()

    def _route_flag_evaluate(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Feature flag evaluation route implementation."""
        return self.service.evaluate_flag(
            _required_text(values, "key"),
            _required_text(values, "subject"),
        ).as_dict()

    def _route_flag_evaluate_all(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Feature flag batch evaluation route implementation."""
        subject = _required_text(values, "subject")
        evaluations = self.service.evaluate_flags(subject)
        return {
            "subject": subject,
            "evaluations": [evaluation.as_dict() for evaluation in evaluations],
            "enabled": [evaluation.key for evaluation in evaluations if evaluation.enabled],
        }

    def _route_snapshot(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Snapshot route implementation."""
        return self.service.snapshot()

    def _route_validate(self, values: Mapping[str, Any]) -> dict[str, object]:
        """Validation route implementation."""
        return self.service.validate().as_dict()


def api_error_from_report(
    api: ReleaseApi,
    report: ValidationReport,
    *,
    status: int = STATUS_BAD_REQUEST,
    request_id: str = "",
) -> ReleaseReply:
    """Convert a validation report into an error reply."""
    issues: tuple[ValidationIssue, ...] = report.issues
    first = issues[0] if issues else None
    return api.error_reply(
        code=first.code if first is not None else "validation.invalid_value",
        message=first.message if first is not None else "Validation failed",
        status=status,
        request_id=request_id,
        details={"issues": [issue.as_dict() for issue in issues]},
    )


def default_api() -> ReleaseApi:
    """Build an API over a default service."""
    return ReleaseApi(create_service())


def retry_hint(error: Mapping[str, Any]) -> str:
    """Return the retry hint for a rendered error body."""
    policy = str(error.get("retry", RetryPolicy.NONE.value))
    return RetryPolicy.parse(policy).hint


def summarize_reply(reply: ReleaseReply) -> str:
    """Render a reply as a compact status line."""
    if reply.ok:
        return f"{reply.status} ok {reply.request_id}".strip()
    error = reply.error()
    return f"{reply.status} {error.get('code', 'error')}: {error.get('message', '')}".strip()


def group_errors_by_domain(api: ReleaseApi) -> dict[str, tuple[str, ...]]:
    """Return catalogued error codes grouped by domain."""
    catalog = api.service.catalog
    return {
        domain.value: tuple(entry.code for entry in catalog.by_domain(domain))
        for domain in catalog.domains()
    }


def baseline_payload(api: ReleaseApi) -> BudgetBaseline:
    """Return the current measurement baseline of an API's service."""
    return api.service.baseline(label="api")
