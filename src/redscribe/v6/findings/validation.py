"""Validation helpers for findings and patches."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace

from redscribe.v6.findings.cvss import validate_vector
from redscribe.v6.findings.remediation import validate_plan
from redscribe.v6.findings.types import (
    CvssScore,
    EvidenceLink,
    Finding,
    FindingRevision,
    FindingState,
    ReproductionStep,
    ValidationIssue,
    parse_confidence,
    parse_severity,
    parse_state,
)


def _issue(
    path: str, message: str, *, code: str = "invalid", severity: str = "error"
) -> ValidationIssue:
    return ValidationIssue(path=path, message=message, code=code, severity=severity)


def validate_finding(finding: Finding, *, strict: bool = False) -> list[ValidationIssue]:
    """Validate a finding and return issues."""
    issues: list[ValidationIssue] = []

    if not finding.id:
        issues.append(_issue("id", "id is required", code="required"))
    if len(finding.id) > 128:
        issues.append(_issue("id", "id must be <= 128 characters", code="too_long"))
    if not finding.title:
        issues.append(_issue("title", "title is required", code="required"))
    if len(finding.title) < 4:
        issues.append(
            _issue(
                "title",
                "title should be at least 4 characters",
                code="too_short",
                severity="warning" if not strict else "error",
            )
        )
    if not finding.summary:
        issues.append(_issue("summary", "summary is required", code="required"))
    if len(finding.summary) < 10:
        issues.append(
            _issue(
                "summary",
                "summary should be at least 10 characters",
                code="too_short",
                severity="warning" if not strict else "error",
            )
        )

    # State-specific checks
    if (
        finding.state
        in {
            FindingState.OPEN,
            FindingState.IN_REVIEW,
            FindingState.REMEDIATION,
            FindingState.RETEST,
        }
        and not finding.owner
    ):
        issues.append(
            _issue(
                "owner",
                "owner is recommended for actionable findings",
                code="recommended",
                severity="warning" if not strict else "error",
            )
        )
    if (
        finding.state in {FindingState.IN_REVIEW, FindingState.REMEDIATION, FindingState.RETEST}
        and not finding.reproduction_steps
    ):
        issues.append(
            _issue(
                "reproduction_steps",
                "reproduction steps are required for review/remediation/retest",
                code="required",
            )
        )
    if finding.state in {FindingState.RETEST, FindingState.CLOSED} and not finding.evidence:
        issues.append(
            _issue(
                "evidence",
                "evidence is recommended before retest/close",
                code="recommended",
                severity="warning",
            )
        )
    if finding.state is FindingState.ACCEPTED and not finding.risk_accepted:
        issues.append(
            _issue(
                "risk_accepted",
                "risk_accepted must be true when state is accepted",
                code="inconsistent",
            )
        )
    if finding.duplicate_of and finding.duplicate_of == finding.id:
        issues.append(_issue("duplicate_of", "finding cannot duplicate itself", code="invalid"))

    # CVSS consistency
    if finding.cvss is not None:
        issues.extend(_validate_cvss_score(finding.cvss, path="cvss"))
        if finding.severity != finding.cvss.severity:
            issues.append(
                _issue("severity", "severity must match cvss.severity", code="inconsistent")
            )

    # Evidence
    seen_evidence: set[str] = set()
    for index, item in enumerate(finding.evidence):
        issues.extend(_validate_evidence(item, path=f"evidence[{index}]"))
        if item.id in seen_evidence:
            issues.append(
                _issue(
                    f"evidence[{index}].id", f"duplicate evidence id: {item.id}", code="duplicate"
                )
            )
        seen_evidence.add(item.id)

    # Repro steps
    seen_orders: set[int] = set()
    for index, step in enumerate(finding.reproduction_steps):
        issues.extend(_validate_reproduction_step(step, path=f"reproduction_steps[{index}]"))
        if step.order in seen_orders:
            issues.append(
                _issue(
                    f"reproduction_steps[{index}].order",
                    f"duplicate reproduction order: {step.order}",
                    code="duplicate",
                )
            )
        seen_orders.add(step.order)
        # Ensure referenced evidence IDs exist when evidence present.
        if finding.evidence:
            known = {e.id for e in finding.evidence}
            for ev_id in step.evidence_ids:
                if ev_id not in known:
                    issues.append(
                        _issue(
                            f"reproduction_steps[{index}].evidence_ids",
                            f"unknown evidence id: {ev_id}",
                            code="dangling_reference",
                            severity="warning",
                        )
                    )

    # Remediation plan
    issues.extend(validate_plan(finding.remediation_steps))

    # Tags / refs
    for index, tag in enumerate(finding.tags):
        if not tag.strip():
            issues.append(_issue(f"tags[{index}]", "tag must not be empty", code="required"))
        if tag != tag.lower():
            issues.append(
                _issue(f"tags[{index}]", "tag must be normalized to lowercase", code="normalized")
            )
        if " " in tag:
            issues.append(_issue(f"tags[{index}]", "tag must not contain spaces", code="invalid"))

    for index, ref in enumerate(finding.references):
        if not ref.strip():
            issues.append(
                _issue(f"references[{index}]", "reference must not be empty", code="required")
            )
        if not (
            ref.startswith("http://")
            or ref.startswith("https://")
            or ref.startswith("file:")
            or ref.startswith("jira:")
            or ref.startswith("CVE-")
        ):
            issues.append(
                _issue(
                    f"references[{index}]",
                    "reference should be a URL or known identifier",
                    code="format",
                    severity="warning",
                )
            )

    # timestamps
    for name in ("created_at", "updated_at"):
        value = getattr(finding, name)
        if value and "T" not in value and " " not in value and len(value) < 10:
            issues.append(
                _issue(name, "timestamp should be ISO-like", code="format", severity="warning")
            )
    if finding.created_at and finding.updated_at and finding.updated_at < finding.created_at:
        issues.append(
            _issue("updated_at", "updated_at cannot be before created_at", code="inconsistent")
        )
    if finding.closed_at and finding.state not in {FindingState.CLOSED, FindingState.ACCEPTED}:
        issues.append(
            _issue(
                "closed_at",
                "closed_at is only valid for closed/accepted findings",
                code="inconsistent",
            )
        )
    if finding.state in {FindingState.CLOSED, FindingState.ACCEPTED} and not finding.closed_at:
        issues.append(
            _issue(
                "closed_at",
                "closed_at should be set for closed/accepted findings",
                code="recommended",
                severity="warning",
            )
        )

    return issues


def _validate_cvss_score(score: CvssScore, *, path: str) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    vector_errors = validate_vector(score.vector)
    for err in vector_errors:
        issues.append(_issue(f"{path}.vector", err, code="invalid_vector"))
    if score.version not in {"3.1", "4.0", "4.0-redscribe"}:
        issues.append(
            _issue(
                f"{path}.version",
                "unsupported CVSS version",
                code="unsupported",
                severity="warning",
            )
        )
    if (
        score.base_score is not None
        and abs(score.base_score - score.score) > 6.0
        and score.temporal_score is None
    ):
        issues.append(
            _issue(
                f"{path}.base_score",
                "base_score differs unexpectedly from score",
                code="suspicious",
                severity="warning",
            )
        )
    return issues


def _validate_evidence(item: EvidenceLink, *, path: str) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if not item.id:
        issues.append(_issue(f"{path}.id", "evidence id is required", code="required"))
    if not item.kind:
        issues.append(_issue(f"{path}.kind", "evidence kind is required", code="required"))
    if item.kind and item.kind not in {
        "http",
        "screenshot",
        "log",
        "pcap",
        "file",
        "video",
        "command",
        "trace",
        "other",
        "note",
    }:
        issues.append(
            _issue(
                f"{path}.kind",
                f"unknown evidence kind: {item.kind}",
                code="unknown_kind",
                severity="warning",
            )
        )
    if not item.uri:
        issues.append(_issue(f"{path}.uri", "evidence uri is required", code="required"))
    if item.hash_sha256 and len(item.hash_sha256) not in {32, 40, 64}:
        issues.append(
            _issue(
                f"{path}.hash_sha256",
                "hash_sha256 should be a hex digest length",
                code="format",
                severity="warning",
            )
        )
    return issues


def _validate_reproduction_step(step: ReproductionStep, *, path: str) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if step.order <= 0:
        issues.append(_issue(f"{path}.order", "order must be positive", code="invalid"))
    if not step.instruction:
        issues.append(_issue(f"{path}.instruction", "instruction is required", code="required"))
    return issues


def validate_finding_patch(
    patch: Mapping[str, object], *, partial: bool = True
) -> list[ValidationIssue]:
    """Validate a patch payload before applying it."""
    issues: list[ValidationIssue] = []
    allowed = {
        "id",
        "title",
        "summary",
        "state",
        "severity",
        "confidence",
        "owner",
        "asset",
        "category",
        "cvss",
        "evidence",
        "reproduction_steps",
        "remediation_steps",
        "tags",
        "affected_assets",
        "references",
        "related_finding_ids",
        "duplicate_of",
        "created_at",
        "updated_at",
        "reported_at",
        "closed_at",
        "risk_accepted",
        "template_id",
        "source",
        "external_id",
    }
    for key in patch:
        if key not in allowed:
            issues.append(_issue(key, f"unknown field: {key}", code="unknown_field"))

    if not partial:
        for required in ("id", "title", "summary"):
            if required not in patch:
                issues.append(_issue(required, f"{required} is required", code="required"))

    if "title" in patch and not isinstance(patch["title"], str):
        issues.append(_issue("title", "title must be a string", code="type"))
    if "summary" in patch and not isinstance(patch["summary"], str):
        issues.append(_issue("summary", "summary must be a string", code="type"))
    if "owner" in patch and not isinstance(patch["owner"], str):
        issues.append(_issue("owner", "owner must be a string", code="type"))
    if "asset" in patch and not isinstance(patch["asset"], str):
        issues.append(_issue("asset", "asset must be a string", code="type"))
    if "category" in patch and not isinstance(patch["category"], str):
        issues.append(_issue("category", "category must be a string", code="type"))
    if "state" in patch:
        try:
            parse_state(patch["state"])
        except Exception as exc:
            issues.append(_issue("state", str(exc), code="invalid_enum"))
    if "severity" in patch:
        try:
            parse_severity(patch["severity"])
        except Exception as exc:
            issues.append(_issue("severity", str(exc), code="invalid_enum"))
    if "confidence" in patch:
        try:
            parse_confidence(patch["confidence"])
        except Exception as exc:
            issues.append(_issue("confidence", str(exc), code="invalid_enum"))
    if "tags" in patch and not isinstance(patch["tags"], (list, tuple)):
        issues.append(_issue("tags", "tags must be a list of strings", code="type"))
    if "references" in patch and not isinstance(patch["references"], (list, tuple)):
        issues.append(_issue("references", "references must be a list of strings", code="type"))
    if "risk_accepted" in patch and not isinstance(patch["risk_accepted"], bool):
        issues.append(_issue("risk_accepted", "risk_accepted must be a bool", code="type"))
    if "cvss" in patch:
        cvss = patch["cvss"]
        if cvss is not None and not isinstance(cvss, Mapping):
            issues.append(_issue("cvss", "cvss must be an object or null", code="type"))
        elif isinstance(cvss, Mapping):
            vector = cvss.get("vector")
            if not isinstance(vector, str):
                issues.append(_issue("cvss.vector", "cvss.vector is required", code="required"))
            else:
                for err in validate_vector(vector):
                    issues.append(_issue("cvss.vector", err, code="invalid_vector"))
    for list_field in ("evidence", "reproduction_steps", "remediation_steps"):
        if list_field in patch and not isinstance(patch[list_field], (list, tuple)):
            issues.append(_issue(list_field, f"{list_field} must be a list", code="type"))
    return issues


def validate_revision(revision: FindingRevision) -> list[ValidationIssue]:
    """Validate a revision record."""
    issues: list[ValidationIssue] = []
    if not revision.revision_id:
        issues.append(_issue("revision_id", "revision_id is required", code="required"))
    if not revision.finding_id:
        issues.append(_issue("finding_id", "finding_id is required", code="required"))
    if revision.revision <= 0:
        issues.append(_issue("revision", "revision must be positive", code="invalid"))
    if not revision.summary:
        issues.append(_issue("summary", "summary is required", code="required"))
    if not revision.timestamp:
        issues.append(_issue("timestamp", "timestamp is required", code="required"))
    return issues


def is_valid(finding: Finding, *, strict: bool = False) -> bool:
    """Return True when no error-level issues exist."""
    return not has_errors(validate_finding(finding, strict=strict))


def has_errors(issues: Sequence[ValidationIssue]) -> bool:
    return any(issue.is_error for issue in issues)


def error_messages(issues: Sequence[ValidationIssue]) -> list[str]:
    return [f"{issue.path}: {issue.message}" for issue in issues if issue.is_error]


def apply_patch(finding: Finding, patch: Mapping[str, object]) -> Finding:
    """Apply a validated patch mapping to a finding.

    This function is intentionally strict and only supports a known schema.
    """
    issues = validate_finding_patch(patch, partial=True)
    if has_errors(issues):
        raise ValueError("; ".join(error_messages(issues)))

    data = finding.as_dict()
    for key, value in patch.items():
        if key == "cvss" and isinstance(value, Mapping):
            data["cvss"] = dict(value)
        elif key in {
            "evidence",
            "reproduction_steps",
            "remediation_steps",
            "tags",
            "affected_assets",
            "references",
            "related_finding_ids",
        } and isinstance(value, list):
            data[key] = list(value)
        else:
            data[key] = value  # type: ignore[assignment]
    return Finding.from_dict(data)


def ensure_valid(finding: Finding, *, strict: bool = False) -> Finding:
    """Raise ValueError if finding is invalid, else return it."""
    issues = validate_finding(finding, strict=strict)
    errors = error_messages(issues)
    if errors:
        raise ValueError("; ".join(errors))
    return finding


def normalize_finding(finding: Finding) -> Finding:
    """Normalize common fields without changing meaning."""
    # Rebuild via as_dict/from_dict to normalize tags/enum values.
    normalized = Finding.from_dict(finding.as_dict())
    # Ensure deterministic reproduction step ordering by order then instruction.
    if normalized.reproduction_steps:
        ordered = tuple(
            sorted(normalized.reproduction_steps, key=lambda step: (step.order, step.instruction))
        )
        normalized = replace(normalized, reproduction_steps=ordered)
    return normalized
