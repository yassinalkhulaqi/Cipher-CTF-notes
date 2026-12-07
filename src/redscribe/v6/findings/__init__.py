"""Finding studio domain package for RedScribe v6.

This package provides typed finding models, scoring, workflow, dedupe,
repository/service layers, query helpers, API/CLI adapters, and validation.
"""

from __future__ import annotations

from redscribe.v6.findings.cvss import (
    CvssVector,
    explain_score,
    parse_vector,
    score_vector,
    validate_vector,
)
from redscribe.v6.findings.dedupe import (
    DuplicateCluster,
    MergeSuggestion,
    cluster_findings,
    similarity_score,
    suggest_merge,
)
from redscribe.v6.findings.query import (
    QueryResult,
    filter_findings,
    paginate_findings,
    query_findings,
    sort_findings,
)
from redscribe.v6.findings.remediation import (
    RemediationPlan,
    build_plan,
    plan_progress,
    summarize_plan,
)
from redscribe.v6.findings.repository import FindingRepository, InMemoryFindingRepository
from redscribe.v6.findings.service import FindingService, ServiceError
from redscribe.v6.findings.types import (
    Confidence,
    CvssScore,
    EvidenceLink,
    Finding,
    FindingDigest,
    FindingQuery,
    FindingRevision,
    FindingState,
    RemediationState,
    RemediationStep,
    ReproductionStep,
    Severity,
    ValidationIssue,
    parse_severity,
    severity_from_score,
)
from redscribe.v6.findings.validation import validate_finding, validate_finding_patch
from redscribe.v6.findings.workflow import (
    TransitionError,
    Workflow,
    allowed_transitions,
    can_transition,
    transition,
)

__all__ = [
    "Confidence",
    "CvssScore",
    "CvssVector",
    "DuplicateCluster",
    "EvidenceLink",
    "Finding",
    "FindingDigest",
    "FindingQuery",
    "FindingRepository",
    "FindingRevision",
    "FindingService",
    "FindingState",
    "InMemoryFindingRepository",
    "MergeSuggestion",
    "QueryResult",
    "RemediationPlan",
    "RemediationState",
    "RemediationStep",
    "ReproductionStep",
    "ServiceError",
    "Severity",
    "TransitionError",
    "ValidationIssue",
    "Workflow",
    "allowed_transitions",
    "build_plan",
    "can_transition",
    "cluster_findings",
    "explain_score",
    "filter_findings",
    "paginate_findings",
    "parse_severity",
    "parse_vector",
    "plan_progress",
    "query_findings",
    "score_vector",
    "severity_from_score",
    "similarity_score",
    "sort_findings",
    "suggest_merge",
    "summarize_plan",
    "transition",
    "validate_finding",
    "validate_finding_patch",
    "validate_vector",
]
