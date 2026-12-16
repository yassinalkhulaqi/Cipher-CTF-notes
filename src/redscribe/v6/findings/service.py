"""Service layer for finding operations."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace

from redscribe.v6.findings.cvss import parse_vector, score_vector
from redscribe.v6.findings.dedupe import (
    DuplicateCluster,
    MergeSuggestion,
    cluster_findings,
    find_potential_duplicates,
    merge_finding,
)
from redscribe.v6.findings.query import QueryResult, query_findings
from redscribe.v6.findings.remediation import (
    apply_template,
    mark_step,
    plan_progress,
    summarize_plan,
    validate_plan,
)
from redscribe.v6.findings.repository import (
    DuplicateIdError,
    FindingRepository,
    ensure_found,
)
from redscribe.v6.findings.types import (
    CvssScore,
    Finding,
    FindingQuery,
    FindingRevision,
    FindingState,
    JsonValue,
    RemediationState,
    ValidationIssue,
    parse_state,
    severity_from_score,
)
from redscribe.v6.findings.validation import (
    apply_patch,
    has_errors,
    normalize_finding,
    validate_finding,
    validate_finding_patch,
)
from redscribe.v6.findings.workflow import TransitionError, can_transition, transition


class ServiceError(RuntimeError):
    """Base service error."""


class ValidationError(ServiceError):
    """Raised when validation fails."""

    def __init__(self, issues: Sequence[ValidationIssue]) -> None:
        self.issues = list(issues)
        errors = [issue for issue in self.issues if issue.is_error]
        message = (
            "; ".join(f"{issue.path}: {issue.message}" for issue in errors) or "validation failed"
        )
        super().__init__(message)


class ConflictError(ServiceError):
    """Raised for id conflicts and invalid state changes."""


ValidationFailed = ValidationError


def _now_or(value: str | None, fallback: str) -> str:
    if value is None:
        return fallback
    cleaned = value.strip()
    return cleaned or fallback


def _revision_id(finding_id: str, revision: int) -> str:
    return f"{finding_id}:r{revision:04d}"


def _json_value(value: object) -> JsonValue:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    if isinstance(value, Mapping):
        return {str(key): _json_value(item) for key, item in value.items()}
    return str(value)


class FindingService:
    """Coordinates validation, workflow, dedupe, and persistence."""

    def __init__(self, repository: FindingRepository) -> None:
        self.repository = repository

    def create_finding(
        self,
        payload: Mapping[str, object],
        *,
        actor: str = "system",
        timestamp: str = "1970-01-01T00:00:00Z",
    ) -> Finding:
        issues = validate_finding_patch(payload, partial=False)
        if has_errors(issues):
            raise ValidationError(issues)
        finding = Finding.from_dict(payload)
        finding = self._normalize_scoring(finding)
        if not finding.created_at:
            finding = replace(finding, created_at=timestamp)
        if not finding.updated_at:
            finding = replace(finding, updated_at=finding.created_at)
        finding = normalize_finding(finding)
        issues = validate_finding(finding)
        if has_errors(issues):
            raise ValidationError(issues)
        if self.repository.exists(finding.id):
            raise DuplicateIdError(finding.id)
        saved = self.repository.save(finding)
        self._record_revision(
            saved,
            actor=actor,
            summary="created finding",
            timestamp=saved.updated_at or timestamp,
            changes={"action": "create"},
        )
        return saved

    def get_finding(self, finding_id: str) -> Finding:
        return ensure_found(self.repository, finding_id)

    def list_findings(self, query: FindingQuery | None = None) -> list[Finding]:
        return self.repository.list(query)

    def query(self, query: FindingQuery) -> QueryResult:
        return query_findings(self.repository.list(None), query)

    def update_finding(
        self,
        finding_id: str,
        patch: Mapping[str, object],
        *,
        actor: str = "system",
        timestamp: str = "1970-01-01T00:00:00Z",
    ) -> Finding:
        existing = ensure_found(self.repository, finding_id)
        patch_issues = validate_finding_patch(patch, partial=True)
        if has_errors(patch_issues):
            raise ValidationError(patch_issues)
        if "id" in patch and str(patch["id"]) != finding_id:
            raise ConflictError("changing finding id via update is not supported")
        updated = apply_patch(existing, patch)
        if not updated.updated_at or updated.updated_at == existing.updated_at:
            updated = replace(updated, updated_at=timestamp)
        if "state" in patch and updated.state != existing.state:
            # enforce transitions for state changes
            context = {
                "risk_accepted": updated.risk_accepted,
                "risk_acceptance_reason": str(patch.get("risk_acceptance_reason", "")),
            }
            try:
                updated = transition(
                    existing, updated.state, updated_at=updated.updated_at, context=context
                )
            except TransitionError as exc:
                raise ConflictError(str(exc)) from exc
            # preserve non-state fields from patch
            merged = apply_patch(existing, {k: v for k, v in patch.items() if k != "state"})
            updated = replace(
                merged,
                state=updated.state,
                closed_at=updated.closed_at,
                risk_accepted=updated.risk_accepted,
                updated_at=updated.updated_at,
            )
        updated = self._normalize_scoring(updated)
        updated = normalize_finding(updated)
        issues = validate_finding(updated)
        if has_errors(issues):
            raise ValidationError(issues)
        saved = self.repository.save(updated)
        changes = {key: patch[key] for key in patch}
        self._record_revision(
            saved,
            actor=actor,
            summary="updated finding",
            timestamp=saved.updated_at or timestamp,
            changes=changes,
        )
        return saved

    def transition_finding(
        self,
        finding_id: str,
        target: FindingState | str,
        *,
        actor: str = "system",
        timestamp: str = "1970-01-01T00:00:00Z",
        context: Mapping[str, object] | None = None,
    ) -> Finding:
        finding = ensure_found(self.repository, finding_id)
        target_state = parse_state(target)
        try:
            updated = transition(finding, target_state, updated_at=timestamp, context=context)
        except TransitionError as exc:
            raise ConflictError(str(exc)) from exc
        updated = normalize_finding(updated)
        issues = validate_finding(updated)
        if has_errors(issues):
            raise ValidationError(issues)
        saved = self.repository.save(updated)
        self._record_revision(
            saved,
            actor=actor,
            summary=f"transitioned {finding.state.value} -> {saved.state.value}",
            timestamp=timestamp,
            changes={
                "from": finding.state.value,
                "to": saved.state.value,
                "context": dict(context or {}),
            },
        )
        return saved

    def set_cvss(
        self,
        finding_id: str,
        vector: str,
        *,
        actor: str = "system",
        timestamp: str = "1970-01-01T00:00:00Z",
    ) -> Finding:
        finding = ensure_found(self.repository, finding_id)
        parsed = parse_vector(vector)
        score = score_vector(parsed)
        updated = replace(
            finding, cvss=score, severity=severity_from_score(score.score), updated_at=timestamp
        )
        updated = normalize_finding(updated)
        issues = validate_finding(updated)
        if has_errors(issues):
            raise ValidationError(issues)
        saved = self.repository.save(updated)
        self._record_revision(
            saved,
            actor=actor,
            summary="updated cvss score",
            timestamp=timestamp,
            changes={
                "vector": score.vector,
                "score": score.score,
                "severity": score.severity.value,
            },
        )
        return saved

    def add_remediation_step(
        self,
        finding_id: str,
        step: Mapping[str, object],
        *,
        actor: str = "system",
        timestamp: str = "1970-01-01T00:00:00Z",
    ) -> Finding:
        finding = ensure_found(self.repository, finding_id)
        from redscribe.v6.findings.types import RemediationStep

        new_step = RemediationStep.from_dict(step)
        if any(existing.id == new_step.id for existing in finding.remediation_steps):
            raise ConflictError(f"remediation step already exists: {new_step.id}")
        updated = replace(
            finding, remediation_steps=(*finding.remediation_steps, new_step), updated_at=timestamp
        )
        issues = validate_plan(updated.remediation_steps)
        if has_errors(issues):
            raise ValidationError(issues)
        saved = self.repository.save(normalize_finding(updated))
        self._record_revision(
            saved,
            actor=actor,
            summary="added remediation step",
            timestamp=timestamp,
            changes={"step_id": new_step.id},
        )
        return saved

    def update_remediation_step(
        self,
        finding_id: str,
        step_id: str,
        *,
        state: RemediationState | str,
        actor: str = "system",
        timestamp: str = "1970-01-01T00:00:00Z",
        owner: str | None = None,
        notes: str = "",
        blocked_reason: str = "",
    ) -> Finding:
        finding = ensure_found(self.repository, finding_id)
        try:
            steps = mark_step(
                finding.remediation_steps,
                step_id,
                state,
                owner=owner,
                notes=notes,
                blocked_reason=blocked_reason,
            )
        except ValueError as exc:
            raise ConflictError(str(exc)) from exc
        updated = replace(finding, remediation_steps=steps, updated_at=timestamp)
        issues = validate_plan(updated.remediation_steps)
        if has_errors(issues):
            raise ValidationError(issues)
        saved = self.repository.save(normalize_finding(updated))
        self._record_revision(
            saved,
            actor=actor,
            summary="updated remediation step",
            timestamp=timestamp,
            changes={"step_id": step_id, "state": getattr(state, "value", str(state))},
        )
        return saved

    def remediation_progress(self, finding_id: str) -> dict[str, object]:
        finding = ensure_found(self.repository, finding_id)
        progress = plan_progress(finding)
        progress["summary"] = summarize_plan(finding)
        return progress

    def apply_remediation_template(
        self,
        finding_id: str,
        *,
        overwrite: bool = False,
        actor: str = "system",
        timestamp: str = "1970-01-01T00:00:00Z",
    ) -> Finding:
        finding = ensure_found(self.repository, finding_id)
        updated = apply_template(finding, overwrite=overwrite)
        if updated == finding:
            return finding
        updated = replace(updated, updated_at=timestamp)
        saved = self.repository.save(normalize_finding(updated))
        self._record_revision(
            saved,
            actor=actor,
            summary="applied remediation template",
            timestamp=timestamp,
            changes={"overwrite": overwrite},
        )
        return saved

    def suggest_duplicates(
        self, finding_id: str, *, threshold: float = 0.72, limit: int = 10
    ) -> list[MergeSuggestion]:
        finding = ensure_found(self.repository, finding_id)
        candidates = [item for item in self.repository.list(None) if item.id != finding_id]
        return list(
            find_potential_duplicates(finding, candidates, threshold=threshold, limit=limit)
        )

    def duplicate_clusters(self, *, threshold: float = 0.72) -> list[DuplicateCluster]:
        return list(cluster_findings(self.repository.list(None), threshold=threshold))

    def merge_duplicates(
        self,
        primary_id: str,
        duplicate_id: str,
        *,
        actor: str = "system",
        timestamp: str = "1970-01-01T00:00:00Z",
    ) -> Finding:
        primary = ensure_found(self.repository, primary_id)
        duplicate = ensure_found(self.repository, duplicate_id)
        if primary.id == duplicate.id:
            raise ConflictError("cannot merge a finding into itself")
        merged = merge_finding(primary, duplicate)
        merged = replace(merged, updated_at=timestamp)
        duplicate_updated = replace(
            duplicate,
            duplicate_of=primary.id,
            updated_at=timestamp,
            related_finding_ids=tuple(sorted(set(duplicate.related_finding_ids) | {primary.id})),
        )
        merged = normalize_finding(merged)
        duplicate_updated = normalize_finding(duplicate_updated)
        if has_errors(validate_finding(merged)):
            raise ValidationError(validate_finding(merged))
        if has_errors(validate_finding(duplicate_updated)):
            raise ValidationError(validate_finding(duplicate_updated))
        self.repository.save(duplicate_updated)
        saved = self.repository.save(merged)
        self._record_revision(
            saved,
            actor=actor,
            summary="merged duplicate finding",
            timestamp=timestamp,
            changes={"duplicate_id": duplicate_id},
        )
        self._record_revision(
            duplicate_updated,
            actor=actor,
            summary="marked as duplicate",
            timestamp=timestamp,
            changes={"duplicate_of": primary_id},
        )
        return saved

    def list_revisions(self, finding_id: str) -> list[FindingRevision]:
        ensure_found(self.repository, finding_id)
        return self.repository.list_revisions(finding_id)

    def can_transition(
        self,
        finding_id: str,
        target: FindingState | str,
        *,
        context: Mapping[str, object] | None = None,
    ) -> bool:
        finding = ensure_found(self.repository, finding_id)
        return can_transition(finding, parse_state(target), context=context)

    def delete_finding(self, finding_id: str) -> bool:
        return self.repository.delete(finding_id)

    def _normalize_scoring(self, finding: Finding) -> Finding:
        if finding.cvss is None:
            return finding
        score = finding.cvss
        # Recompute severity deterministically from score.
        normalized_score: CvssScore = replace(score, severity=severity_from_score(score.score))
        if finding.severity != normalized_score.severity:
            return replace(finding, cvss=normalized_score, severity=normalized_score.severity)
        if score.severity != normalized_score.severity:
            return replace(finding, cvss=normalized_score)
        return finding

    def _record_revision(
        self,
        finding: Finding,
        *,
        actor: str,
        summary: str,
        timestamp: str,
        changes: Mapping[str, object],
    ) -> FindingRevision:
        existing = self.repository.list_revisions(finding.id)
        revision_num = (existing[-1].revision + 1) if existing else 1
        revision = FindingRevision(
            revision_id=_revision_id(finding.id, revision_num),
            finding_id=finding.id,
            revision=revision_num,
            state=finding.state,
            actor=actor,
            summary=summary,
            timestamp=timestamp,
            changes={str(key): _json_value(value) for key, value in changes.items()},
        )
        return self.repository.add_revision(revision)


def build_default_service() -> FindingService:
    """Create a service with an in-memory repository."""
    from redscribe.v6.findings.repository import InMemoryFindingRepository

    return FindingService(InMemoryFindingRepository())
