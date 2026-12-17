"""Typed request/reply layer over the v6 testing-harness service.

Every route accepts a mapping payload and returns a :class:`HarnessReply` with
either a success envelope (``data`` plus ``meta``) or a structured error body.
Request identifiers are monotonic and ETags are derived from canonical JSON, so
replies are reproducible across processes.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.foundation.types import (
    ApiEnvelope,
    ApiError,
    ApiMeta,
    ValidationIssue,
    canonical_json,
)
from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.harness.service import (
    HarnessError,
    HarnessService,
    render_report,
)
from redscribe.v6.harness.storage import StoreError
from redscribe.v6.harness.types import (
    API_VERSION,
    CoverageBudget,
    FixtureSpec,
    PropertySpec,
    ReportFormat,
    SuiteSpec,
)
from redscribe.v6.harness.validation import (
    HarnessValidationError,
    raise_for_report,
    validate_coverage_budget,
    validate_fixture_spec,
    validate_path_value_payload,
    validate_property_spec,
    validate_suite_spec,
)

RouteHandler = Callable[[Mapping[str, Any]], object]

STATUS_OK = 200
STATUS_CREATED = 201
STATUS_BAD_REQUEST = 400
STATUS_NOT_FOUND = 404
STATUS_CONFLICT = 409
STATUS_UNPROCESSABLE = 422

ROUTE_HEALTH = "health"
ROUTE_VALIDATE = "validate"
ROUTE_FIXTURE_CREATE = "fixture.create"
ROUTE_FIXTURE_LIST = "fixture.list"
ROUTE_FIXTURE_BUILD = "fixture.build"
ROUTE_PROPERTY_REGISTER = "property.register"
ROUTE_PROPERTY_RUN = "property.run"
ROUTE_GOLDEN_CHECK = "golden.check"
ROUTE_GOLDEN_UPDATE = "golden.update"
ROUTE_GOLDEN_LIST = "golden.list"
ROUTE_SNAPSHOT_ASSERT = "snapshot.assert"
ROUTE_SNAPSHOT_APPROVE = "snapshot.approve"
ROUTE_SNAPSHOT_PENDING = "snapshot.pending"
ROUTE_SUITE_REGISTER = "suite.register"
ROUTE_SUITE_LIST = "suite.list"
ROUTE_SUITE_RUN = "suite.run"
ROUTE_REPORT_SUMMARY = "report.summary"
ROUTE_REPORT_RENDER = "report.render"
ROUTE_COVERAGE_BUDGET = "coverage.budget"
ROUTE_HISTORY = "history"

ROUTE_SUMMARIES: dict[str, str] = {
    ROUTE_HEALTH: "Harness subsystem counts and integrity",
    ROUTE_VALIDATE: "Validate registered specs and runs",
    ROUTE_FIXTURE_CREATE: "Register a declarative fixture spec",
    ROUTE_FIXTURE_LIST: "List registered fixture specs",
    ROUTE_FIXTURE_BUILD: "Materialize fixture records",
    ROUTE_PROPERTY_REGISTER: "Register a property spec",
    ROUTE_PROPERTY_RUN: "Run a property with shrinking",
    ROUTE_GOLDEN_CHECK: "Compare output with a golden file",
    ROUTE_GOLDEN_UPDATE: "Update a golden file",
    ROUTE_GOLDEN_LIST: "List golden baselines and pending changes",
    ROUTE_SNAPSHOT_ASSERT: "Assert a path-based snapshot",
    ROUTE_SNAPSHOT_APPROVE: "Approve a received snapshot",
    ROUTE_SNAPSHOT_PENDING: "List pending snapshot approvals",
    ROUTE_SUITE_REGISTER: "Register a suite spec",
    ROUTE_SUITE_LIST: "List registered suites",
    ROUTE_SUITE_RUN: "Run a suite and record the result",
    ROUTE_REPORT_SUMMARY: "Summarize the combined report",
    ROUTE_REPORT_RENDER: "Render the combined report",
    ROUTE_COVERAGE_BUDGET: "Compute a coverage budget",
    ROUTE_HISTORY: "List recorded harness runs",
}


@dataclass(frozen=True, slots=True)
class HarnessReply:
    """A status code paired with an error or success envelope body."""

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


class HarnessApi:
    """A stateless router that delegates all work to a service."""

    def __init__(self, service: HarnessService, *, version: str = API_VERSION) -> None:
        self.service = service
        self.version = version
        self._counter = 0
        self._routes: dict[str, RouteHandler] = {
            ROUTE_HEALTH: self._route_health,
            ROUTE_VALIDATE: self._route_validate,
            ROUTE_FIXTURE_CREATE: self._route_fixture_create,
            ROUTE_FIXTURE_LIST: self._route_fixture_list,
            ROUTE_FIXTURE_BUILD: self._route_fixture_build,
            ROUTE_PROPERTY_REGISTER: self._route_property_register,
            ROUTE_PROPERTY_RUN: self._route_property_run,
            ROUTE_GOLDEN_CHECK: self._route_golden_check,
            ROUTE_GOLDEN_UPDATE: self._route_golden_update,
            ROUTE_GOLDEN_LIST: self._route_golden_list,
            ROUTE_SNAPSHOT_ASSERT: self._route_snapshot_assert,
            ROUTE_SNAPSHOT_APPROVE: self._route_snapshot_approve,
            ROUTE_SNAPSHOT_PENDING: self._route_snapshot_pending,
            ROUTE_SUITE_REGISTER: self._route_suite_register,
            ROUTE_SUITE_LIST: self._route_suite_list,
            ROUTE_SUITE_RUN: self._route_suite_run,
            ROUTE_REPORT_SUMMARY: self._route_report_summary,
            ROUTE_REPORT_RENDER: self._route_report_render,
            ROUTE_COVERAGE_BUDGET: self._route_coverage_budget,
            ROUTE_HISTORY: self._route_history,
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
    ) -> HarnessReply:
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
        except HarnessValidationError as error:
            return self.error_reply(
                code=error.code,
                message=str(error),
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
                details={"issues": [issue.as_dict() for issue in error.issues]},
            )
        except (ValueError, TypeError) as error:
            return self.error_reply(
                code="invalid_request",
                message=str(error),
                status=STATUS_BAD_REQUEST,
                request_id=identifier,
            )
        except (HarnessError, StoreError) as error:
            return self.error_reply(
                code="conflict",
                message=str(error),
                status=STATUS_CONFLICT,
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
    ) -> HarnessReply:
        """Build a success reply with an ETag."""
        identifier = request_id or self.next_request_id()
        rendered = canonical_json(data)
        etag = _hash_tag(rendered)
        meta = ApiMeta.for_page(identifier, page, per_page, total).with_etag(etag)
        envelope = ApiEnvelope(data=data, meta=meta)
        envelope_body: dict[str, object] = envelope.as_dict()
        meta_payload: dict[str, object] = meta.as_dict()
        meta_payload["version"] = self.version
        envelope_body["meta"] = meta_payload
        return HarnessReply(status=status, body=envelope_body)

    def error_reply(
        self,
        *,
        code: str,
        message: str,
        status: int,
        request_id: str = "",
        details: Mapping[str, Any] | None = None,
        path: str = "",
    ) -> HarnessReply:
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
        return HarnessReply(
            status=status,
            body={"error": error.as_dict(), "meta": meta.as_dict()},
        )

    def health(self) -> HarnessReply:
        """Return the harness health report."""
        return self.handle(ROUTE_HEALTH)

    def fixture_create(self, spec: Mapping[str, Any]) -> HarnessReply:
        """Register a fixture spec."""
        return self.handle(ROUTE_FIXTURE_CREATE, spec)

    def fixture_build(self, name: str) -> HarnessReply:
        """Materialize a registered fixture."""
        return self.handle(ROUTE_FIXTURE_BUILD, {"name": name})

    def property_run(self, name: str, target: str = "") -> HarnessReply:
        """Run a registered property."""
        return self.handle(ROUTE_PROPERTY_RUN, {"name": name, "target": target})

    def golden_check(self, path: str, value: object) -> HarnessReply:
        """Compare a value against a golden file."""
        return self.handle(ROUTE_GOLDEN_CHECK, {"path": path, "value": value})

    def snapshot_assert(self, path: str, value: object) -> HarnessReply:
        """Assert a path-based snapshot."""
        return self.handle(ROUTE_SNAPSHOT_ASSERT, {"path": path, "value": value})

    def suite_register(self, spec: Mapping[str, Any]) -> HarnessReply:
        """Register a suite spec."""
        return self.handle(ROUTE_SUITE_REGISTER, spec)

    def suite_run(self, suite_id: str) -> HarnessReply:
        """Run a registered suite."""
        return self.handle(ROUTE_SUITE_RUN, {"id": suite_id})

    def report_render(self, fmt: ReportFormat | str = ReportFormat.TEXT) -> HarnessReply:
        """Render the combined report."""
        return self.handle(ROUTE_REPORT_RENDER, {"format": ReportFormat.parse(fmt).value})

    def coverage_budget(self, budget: Mapping[str, Any]) -> HarnessReply:
        """Compute a coverage budget."""
        return self.handle(ROUTE_COVERAGE_BUDGET, budget)

    def _route_health(self, values: Mapping[str, Any]) -> dict[str, Any]:
        """Health route implementation."""
        return self.service.health_report()

    def _route_validate(self, values: Mapping[str, Any]) -> dict[str, Any]:
        """Validation route implementation."""
        return self.service.validate().as_dict()

    def _route_fixture_create(self, values: Mapping[str, Any]) -> dict[str, Any]:
        """Fixture registration route implementation."""
        raise_for_report(validate_fixture_spec(values))
        spec = self.service.register_fixture(FixtureSpec.from_dict(values))
        return spec.as_dict()

    def _route_fixture_list(self, values: Mapping[str, Any]) -> dict[str, Any]:
        """Fixture listing route implementation."""
        specs = self.service.fixtures.specs()
        return {"specs": [spec.as_dict() for spec in specs], "count": len(specs)}

    def _route_fixture_build(self, values: Mapping[str, Any]) -> dict[str, Any]:
        """Fixture build route implementation."""
        inline = values.get("spec")
        name = values.get("name")
        if inline is not None:
            if not isinstance(inline, Mapping):
                raise ValueError("spec must be a mapping")
            raise_for_report(validate_fixture_spec(inline))
            fixture_set = self.service.fixtures.build(FixtureSpec.from_dict(inline))
        elif isinstance(name, str) and name:
            fixture_set = self.service.fixtures.build(name)
        else:
            raise ValueError("Provide a fixture name or spec")
        return fixture_set.as_dict()

    def _route_property_register(self, values: Mapping[str, Any]) -> dict[str, Any]:
        """Property registration route implementation."""
        raise_for_report(validate_property_spec(values))
        spec = self.service.register_property(PropertySpec.from_dict(values))
        return spec.as_dict()

    def _route_property_run(self, values: Mapping[str, Any]) -> dict[str, Any]:
        """Property run route implementation."""
        name = _require_text(values, "name")
        target_name = str(values.get("target", ""))
        target = None if not target_name else self.service.properties.require_target(target_name)
        outcome = self.service.properties.run(name, target)
        return outcome.as_dict()

    def _route_golden_check(self, values: Mapping[str, Any]) -> dict[str, Any]:
        """Golden comparison route implementation."""
        raise_for_report(validate_path_value_payload(values))
        path = str(values["path"])
        content = values.get("content")
        result = (
            self.service.golden.check_text(path, str(content))
            if content is not None
            else self.service.golden.check(path, values.get("value"))
        )
        return result.as_dict()

    def _route_golden_update(self, values: Mapping[str, Any]) -> dict[str, Any]:
        """Golden update route implementation."""
        raise_for_report(validate_path_value_payload(values))
        path = str(values["path"])
        content = values.get("content")
        result = (
            self.service.golden.update_text(path, str(content))
            if content is not None
            else self.service.golden.update(path, values.get("value"))
        )
        return result.as_dict()

    def _route_golden_list(self, values: Mapping[str, Any]) -> dict[str, Any]:
        """Golden listing route implementation."""
        return {
            "approved": self.service.golden.approved_mapping(),
            "received": self.service.golden.received_mapping(),
            "pending": list(self.service.golden.pending()),
            "checksum": self.service.golden.checksum(),
        }

    def _route_snapshot_assert(self, values: Mapping[str, Any]) -> dict[str, Any]:
        """Snapshot assertion route implementation."""
        raise_for_report(validate_path_value_payload(values))
        path = str(values["path"])
        content = values.get("content")
        approval = (
            self.service.snapshots.assert_text(path, str(content))
            if content is not None
            else self.service.snapshots.assert_value(path, values.get("value"))
        )
        return approval.as_dict()

    def _route_snapshot_approve(self, values: Mapping[str, Any]) -> dict[str, Any]:
        """Snapshot approval route implementation."""
        path = _require_text(values, "path")
        return {"path": path, "approved": self.service.snapshots.approve(path)}

    def _route_snapshot_pending(self, values: Mapping[str, Any]) -> dict[str, Any]:
        """Snapshot pending route implementation."""
        return {
            "pending": list(self.service.snapshots.pending()),
            "approved": self.service.snapshots.approved_mapping(),
            "received": self.service.snapshots.received_mapping(),
        }

    def _route_suite_register(self, values: Mapping[str, Any]) -> dict[str, Any]:
        """Suite registration route implementation."""
        raise_for_report(validate_suite_spec(values))
        spec = self.service.register_suite(SuiteSpec.from_dict(values))
        return spec.as_dict()

    def _route_suite_list(self, values: Mapping[str, Any]) -> dict[str, Any]:
        """Suite listing route implementation."""
        suites = self.service.runner.suites()
        return {"suites": [spec.as_dict() for spec in suites], "count": len(suites)}

    def _route_suite_run(self, values: Mapping[str, Any]) -> dict[str, Any]:
        """Suite run route implementation."""
        run = self.service.run_suite(_require_text(values, "id"))
        return run.as_dict()

    def _route_report_summary(self, values: Mapping[str, Any]) -> dict[str, Any]:
        """Report summary route implementation."""
        report = self.service.combined_report()
        return {
            "sequence": report.sequence,
            "seed": report.seed,
            "summary": report.summary.as_dict(),
            "ok": report.ok,
        }

    def _route_report_render(self, values: Mapping[str, Any]) -> dict[str, Any]:
        """Report rendering route implementation."""
        fmt = ReportFormat.parse(values.get("format", ReportFormat.TEXT.value))
        return {"format": fmt.value, "text": render_report(self.service.combined_report(), fmt)}

    def _route_coverage_budget(self, values: Mapping[str, Any]) -> dict[str, Any]:
        """Coverage budget route implementation."""
        raise_for_report(validate_coverage_budget(values))
        return self.service.coverage(CoverageBudget.from_dict(values))

    def _route_history(self, values: Mapping[str, Any]) -> dict[str, Any]:
        """Run history route implementation."""
        runs = self.service.history()
        return {
            "sequence": self.service.runs.sequence,
            "runs": [
                {
                    "sequence": run.sequence,
                    "suite": run.suite,
                    "status": run.status.value,
                    "ok": run.ok,
                    "ticks": run.ticks,
                }
                for run in runs
            ],
        }


def _require_text(values: Mapping[str, Any], key: str) -> str:
    """Read a required non-empty string parameter."""
    value = values.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} must be a non-empty string")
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


def api_error_from_report(
    api: HarnessApi,
    report: ValidationReport,
    *,
    status: int = STATUS_BAD_REQUEST,
    request_id: str = "",
) -> HarnessReply:
    """Convert a validation report into an error reply."""
    issues: tuple[ValidationIssue, ...] = report.issues
    details = {"issues": [issue.as_dict() for issue in issues]}
    first = issues[0] if issues else None
    message = first.message if first is not None else "Validation failed"
    code = first.code if first is not None else "validation_failed"
    return api.error_reply(
        code=code,
        message=message,
        status=status,
        request_id=request_id,
        details=details,
    )


def route_names(api: HarnessApi) -> tuple[str, ...]:
    """Return the sorted route names exposed by an API."""
    return api.routes()


def envelope_data(reply: HarnessReply) -> Any:
    """Return the data payload of a successful reply."""
    return reply.data()
