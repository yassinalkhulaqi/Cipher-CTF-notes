"""Small HTTP-style API adapter for finding services.

This is framework-agnostic and uses plain dict payloads so it can be wired to
FastAPI/Flask/etc. without importing web dependencies.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from redscribe.v6.findings.query import QueryResult
from redscribe.v6.findings.repository import DuplicateIdError, NotFoundError
from redscribe.v6.findings.service import ConflictError, FindingService, ValidationFailed
from redscribe.v6.findings.types import Finding, FindingQuery, parse_state

JsonDict = dict[str, Any]
Handler = Callable[[JsonDict], JsonDict]


@dataclass(frozen=True, slots=True)
class ApiResponse:
    """Structured API response."""

    status: int
    body: JsonDict

    def as_dict(self) -> JsonDict:
        return {"status": self.status, "body": self.body}


def _ok(data: Any, *, status: int = 200) -> ApiResponse:
    return ApiResponse(status=status, body={"ok": True, "data": data})


def _error(status: int, code: str, message: str, *, details: Any = None) -> ApiResponse:
    body: JsonDict = {"ok": False, "error": {"code": code, "message": message}}
    if details is not None:
        body["error"]["details"] = details
    return ApiResponse(status=status, body=body)


def _finding_data(finding: Finding) -> JsonDict:
    return finding.as_dict()


def _query_result_data(result: QueryResult) -> JsonDict:
    return result.as_dict()


class FindingApi:
    """Simple request/response facade over FindingService."""

    def __init__(self, service: FindingService) -> None:
        self.service = service

    def handle(
        self, method: str, path: str, payload: Mapping[str, Any] | None = None
    ) -> ApiResponse:
        """Dispatch a request.

        Supported routes:
        - GET /findings
        - POST /findings
        - GET /findings/{id}
        - PATCH /findings/{id}
        - DELETE /findings/{id}
        - POST /findings/{id}/transition
        - POST /findings/{id}/cvss
        - POST /findings/{id}/remediation/steps
        - POST /findings/{id}/remediation/steps/{step_id}
        - GET /findings/{id}/remediation/progress
        - GET /findings/{id}/duplicates
        - POST /findings/{id}/merge
        - GET /findings/{id}/revisions
        - GET /findings/clusters
        """
        method_norm = method.upper().strip()
        payload_map: Mapping[str, Any] = payload or {}
        try:
            return self._dispatch(method_norm, path.strip(), payload_map)
        except NotFoundError as exc:
            return _error(404, "not_found", str(exc), details={"finding_id": exc.finding_id})
        except DuplicateIdError as exc:
            return _error(409, "duplicate_id", str(exc), details={"finding_id": exc.finding_id})
        except ValidationFailed as exc:
            return _error(
                422,
                "validation_failed",
                str(exc),
                details=[issue.as_dict() for issue in exc.issues],
            )
        except ConflictError as exc:
            return _error(409, "conflict", str(exc))
        except ValueError as exc:
            return _error(400, "bad_request", str(exc))
        except Exception as exc:
            return _error(500, "internal_error", f"unexpected error: {exc.__class__.__name__}")

    def _dispatch(self, method: str, path: str, payload: Mapping[str, Any]) -> ApiResponse:
        parts = [part for part in path.split("/") if part]
        if parts == ["findings"] and method == "GET":
            return self.list_findings(payload)
        if parts == ["findings"] and method == "POST":
            return self.create_finding(payload)
        if parts == ["findings", "clusters"] and method == "GET":
            return self.duplicate_clusters(payload)
        if len(parts) == 2 and parts[0] == "findings" and method == "GET":
            return self.get_finding(parts[1])
        if len(parts) == 2 and parts[0] == "findings" and method == "PATCH":
            return self.update_finding(parts[1], payload)
        if len(parts) == 2 and parts[0] == "findings" and method == "DELETE":
            return self.delete_finding(parts[1])
        if (
            len(parts) == 3
            and parts[0] == "findings"
            and parts[2] == "transition"
            and method == "POST"
        ):
            return self.transition_finding(parts[1], payload)
        if len(parts) == 3 and parts[0] == "findings" and parts[2] == "cvss" and method == "POST":
            return self.set_cvss(parts[1], payload)
        if (
            len(parts) == 4
            and parts[0] == "findings"
            and parts[2] == "remediation"
            and parts[3] == "steps"
            and method == "POST"
        ):
            return self.add_remediation_step(parts[1], payload)
        if (
            len(parts) == 5
            and parts[0] == "findings"
            and parts[2] == "remediation"
            and parts[3] == "steps"
            and method == "POST"
        ):
            return self.update_remediation_step(parts[1], parts[4], payload)
        if (
            len(parts) == 5
            and parts[0] == "findings"
            and parts[2] == "remediation"
            and parts[3] == "progress"
            and method == "GET"
        ):
            return self.remediation_progress(parts[1])
        if (
            len(parts) == 4
            and parts[0] == "findings"
            and parts[2] == "remediation"
            and parts[3] == "progress"
            and method == "GET"
        ):
            return self.remediation_progress(parts[1])
        if (
            len(parts) == 3
            and parts[0] == "findings"
            and parts[2] == "duplicates"
            and method == "GET"
        ):
            return self.duplicates(parts[1], payload)
        if len(parts) == 3 and parts[0] == "findings" and parts[2] == "merge" and method == "POST":
            return self.merge(parts[1], payload)
        if (
            len(parts) == 3
            and parts[0] == "findings"
            and parts[2] == "revisions"
            and method == "GET"
        ):
            return self.revisions(parts[1])
        return _error(404, "route_not_found", f"no route for {method} {path}")

    def create_finding(self, payload: Mapping[str, Any]) -> ApiResponse:
        actor = str(payload.get("actor", "api"))
        timestamp = str(payload.get("timestamp", "1970-01-01T00:00:00Z"))
        data = payload.get("finding")
        if not isinstance(data, Mapping):
            return _error(400, "bad_request", "finding object is required")
        finding = self.service.create_finding(data, actor=actor, timestamp=timestamp)
        return _ok(_finding_data(finding), status=201)

    def list_findings(self, payload: Mapping[str, Any]) -> ApiResponse:
        query_payload = payload.get("query", payload)
        query = FindingQuery.from_dict(query_payload if isinstance(query_payload, Mapping) else {})
        result = self.service.query(query)
        return _ok(_query_result_data(result))

    def get_finding(self, finding_id: str) -> ApiResponse:
        finding = self.service.get_finding(finding_id)
        return _ok(_finding_data(finding))

    def update_finding(self, finding_id: str, payload: Mapping[str, Any]) -> ApiResponse:
        patch = payload.get("patch")
        if not isinstance(patch, Mapping):
            return _error(400, "bad_request", "patch object is required")
        actor = str(payload.get("actor", "api"))
        timestamp = str(payload.get("timestamp", "1970-01-01T00:00:00Z"))
        finding = self.service.update_finding(finding_id, patch, actor=actor, timestamp=timestamp)
        return _ok(_finding_data(finding))

    def delete_finding(self, finding_id: str) -> ApiResponse:
        deleted = self.service.delete_finding(finding_id)
        if not deleted:
            return _error(404, "not_found", f"finding not found: {finding_id}")
        return _ok({"deleted": True, "id": finding_id})

    def transition_finding(self, finding_id: str, payload: Mapping[str, Any]) -> ApiResponse:
        target = payload.get("state") or payload.get("target")
        if not isinstance(target, str):
            return _error(400, "bad_request", "state is required")
        actor = str(payload.get("actor", "api"))
        timestamp = str(payload.get("timestamp", "1970-01-01T00:00:00Z"))
        context = payload.get("context")
        ctx = context if isinstance(context, Mapping) else None
        # allow top-level risk acceptance convenience
        if ctx is None:
            ctx = {
                k: v for k, v in payload.items() if k in {"risk_accepted", "risk_acceptance_reason"}
            }
        finding = self.service.transition_finding(
            finding_id,
            parse_state(target),
            actor=actor,
            timestamp=timestamp,
            context=ctx,
        )
        return _ok(_finding_data(finding))

    def set_cvss(self, finding_id: str, payload: Mapping[str, Any]) -> ApiResponse:
        vector = payload.get("vector")
        if not isinstance(vector, str):
            return _error(400, "bad_request", "vector is required")
        actor = str(payload.get("actor", "api"))
        timestamp = str(payload.get("timestamp", "1970-01-01T00:00:00Z"))
        finding = self.service.set_cvss(finding_id, vector, actor=actor, timestamp=timestamp)
        return _ok(_finding_data(finding))

    def add_remediation_step(self, finding_id: str, payload: Mapping[str, Any]) -> ApiResponse:
        step = payload.get("step")
        if not isinstance(step, Mapping):
            return _error(400, "bad_request", "step object is required")
        actor = str(payload.get("actor", "api"))
        timestamp = str(payload.get("timestamp", "1970-01-01T00:00:00Z"))
        finding = self.service.add_remediation_step(
            finding_id, step, actor=actor, timestamp=timestamp
        )
        return _ok(_finding_data(finding), status=201)

    def update_remediation_step(
        self, finding_id: str, step_id: str, payload: Mapping[str, Any]
    ) -> ApiResponse:
        state = payload.get("state")
        if not isinstance(state, str):
            return _error(400, "bad_request", "state is required")
        actor = str(payload.get("actor", "api"))
        timestamp = str(payload.get("timestamp", "1970-01-01T00:00:00Z"))
        owner = payload.get("owner")
        owner_str = str(owner) if isinstance(owner, str) else None
        notes = str(payload.get("notes", ""))
        blocked_reason = str(payload.get("blocked_reason", ""))
        finding = self.service.update_remediation_step(
            finding_id,
            step_id,
            state=state,
            actor=actor,
            timestamp=timestamp,
            owner=owner_str,
            notes=notes,
            blocked_reason=blocked_reason,
        )
        return _ok(_finding_data(finding))

    def remediation_progress(self, finding_id: str) -> ApiResponse:
        return _ok(self.service.remediation_progress(finding_id))

    def duplicates(self, finding_id: str, payload: Mapping[str, Any]) -> ApiResponse:
        threshold = payload.get("threshold", 0.72)
        limit = payload.get("limit", 10)
        threshold_val = (
            float(threshold)
            if isinstance(threshold, (int, float)) and not isinstance(threshold, bool)
            else 0.72
        )
        limit_val = int(limit) if isinstance(limit, int) and not isinstance(limit, bool) else 10
        suggestions = self.service.suggest_duplicates(
            finding_id, threshold=threshold_val, limit=limit_val
        )
        return _ok([item.as_dict() for item in suggestions])

    def duplicate_clusters(self, payload: Mapping[str, Any]) -> ApiResponse:
        threshold = payload.get("threshold", 0.72)
        threshold_val = (
            float(threshold)
            if isinstance(threshold, (int, float)) and not isinstance(threshold, bool)
            else 0.72
        )
        clusters = self.service.duplicate_clusters(threshold=threshold_val)
        return _ok([cluster.as_dict() for cluster in clusters])

    def merge(self, primary_id: str, payload: Mapping[str, Any]) -> ApiResponse:
        duplicate_id = payload.get("duplicate_id")
        if not isinstance(duplicate_id, str):
            return _error(400, "bad_request", "duplicate_id is required")
        actor = str(payload.get("actor", "api"))
        timestamp = str(payload.get("timestamp", "1970-01-01T00:00:00Z"))
        finding = self.service.merge_duplicates(
            primary_id, duplicate_id, actor=actor, timestamp=timestamp
        )
        return _ok(_finding_data(finding))

    def revisions(self, finding_id: str) -> ApiResponse:
        revisions = self.service.list_revisions(finding_id)
        return _ok([rev.as_dict() for rev in revisions])


def routes() -> list[dict[str, str]]:
    """Return supported route patterns for documentation/tests."""
    return [
        {"method": "GET", "path": "/findings"},
        {"method": "POST", "path": "/findings"},
        {"method": "GET", "path": "/findings/{id}"},
        {"method": "PATCH", "path": "/findings/{id}"},
        {"method": "DELETE", "path": "/findings/{id}"},
        {"method": "POST", "path": "/findings/{id}/transition"},
        {"method": "POST", "path": "/findings/{id}/cvss"},
        {"method": "POST", "path": "/findings/{id}/remediation/steps"},
        {"method": "POST", "path": "/findings/{id}/remediation/steps/{step_id}"},
        {"method": "GET", "path": "/findings/{id}/remediation/progress"},
        {"method": "GET", "path": "/findings/{id}/duplicates"},
        {"method": "POST", "path": "/findings/{id}/merge"},
        {"method": "GET", "path": "/findings/{id}/revisions"},
        {"method": "GET", "path": "/findings/clusters"},
    ]
