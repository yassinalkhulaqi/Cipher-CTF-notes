"""Tests for the core finding domain types."""

from __future__ import annotations

import pytest

from redscribe.v6.findings.types import (
    CONFIDENCE_RANK,
    SEVERITY_COLORS,
    SEVERITY_RANK,
    STATE_LABELS,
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
    parse_confidence,
    parse_remediation_state,
    parse_severity,
    parse_state,
    severity_from_score,
)


def make_finding(**overrides: object) -> Finding:
    data: dict[str, object] = {
        "id": "finding-1",
        "title": "SQL injection in login form",
        "summary": "User input is concatenated directly into a SQL query.",
    }
    data.update(overrides)
    return Finding.from_dict(data)


class TestEnums:
    def test_finding_state_labels_cover_every_member(self) -> None:
        assert set(STATE_LABELS) == set(FindingState)
        for state in FindingState:
            assert state.label == STATE_LABELS[state]

    @pytest.mark.parametrize(
        ("state", "terminal", "actionable"),
        [
            (FindingState.DRAFT, False, False),
            (FindingState.OPEN, False, True),
            (FindingState.IN_REVIEW, False, True),
            (FindingState.REMEDIATION, False, True),
            (FindingState.RETEST, False, True),
            (FindingState.CLOSED, True, False),
            (FindingState.ACCEPTED, True, False),
        ],
    )
    def test_finding_state_flags(
        self, state: FindingState, terminal: bool, actionable: bool
    ) -> None:
        assert state.is_terminal is terminal
        assert state.is_actionable is actionable

    def test_severity_ranks_are_ordered(self) -> None:
        ordered = [
            Severity.INFO,
            Severity.LOW,
            Severity.MEDIUM,
            Severity.HIGH,
            Severity.CRITICAL,
        ]
        assert [SEVERITY_RANK[item] for item in ordered] == [0, 1, 2, 3, 4]
        assert set(SEVERITY_COLORS) == set(Severity)

    def test_severity_labels(self) -> None:
        assert Severity.INFO.label == "Info"
        assert Severity.LOW.label == "LOW"
        assert Severity.CRITICAL.label == "CRITICAL"

    def test_severity_colors_are_stable(self) -> None:
        assert Severity.INFO.color_token == "slate"
        assert Severity.CRITICAL.color_token == "red"

    def test_confidence_ranks(self) -> None:
        ordered = [Confidence.LOW, Confidence.MEDIUM, Confidence.HIGH, Confidence.CONFIRMED]
        assert [CONFIDENCE_RANK[item] for item in ordered] == [0, 1, 2, 3]

    def test_remediation_state_flags(self) -> None:
        assert RemediationState.VERIFIED.is_done is True
        assert RemediationState.BLOCKED.is_done is False
        assert RemediationState.PLANNED.is_active is True
        assert RemediationState.IN_PROGRESS.is_active is True
        assert RemediationState.READY.is_active is True
        assert RemediationState.BLOCKED.is_active is False
        assert RemediationState.VERIFIED.is_active is False


class TestParseHelpers:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("info", Severity.INFO),
            ("LOW", Severity.LOW),
            ("critical", Severity.CRITICAL),
            (Severity.HIGH, Severity.HIGH),
            ("  medium  ", Severity.MEDIUM),
        ],
    )
    def test_parse_severity(self, value: object, expected: Severity) -> None:
        assert parse_severity(value) is expected

    @pytest.mark.parametrize("value", ["nope", "", None, 3, Severity.LOW.value.upper() + "x"])
    def test_parse_severity_rejects(self, value: object) -> None:
        with pytest.raises((TypeError, ValueError)):
            parse_severity(value)

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("low", Confidence.LOW),
            ("CONFIRMED", Confidence.CONFIRMED),
            (Confidence.HIGH, Confidence.HIGH),
        ],
    )
    def test_parse_confidence(self, value: object, expected: Confidence) -> None:
        assert parse_confidence(value) is expected

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("draft", FindingState.DRAFT),
            ("OPEN", FindingState.OPEN),
            ("in_review", FindingState.IN_REVIEW),
            ("IN_REVIEW", FindingState.IN_REVIEW),
            (FindingState.RETEST, FindingState.RETEST),
        ],
    )
    def test_parse_state(self, value: object, expected: FindingState) -> None:
        assert parse_state(value) is expected

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("planned", RemediationState.PLANNED),
            ("BLOCKED", RemediationState.BLOCKED),
            (RemediationState.VERIFIED, RemediationState.VERIFIED),
        ],
    )
    def test_parse_remediation_state(self, value: object, expected: RemediationState) -> None:
        assert parse_remediation_state(value) is expected

    @pytest.mark.parametrize("value", ["unknown", 1, None])
    def test_parse_state_rejects(self, value: object) -> None:
        with pytest.raises((TypeError, ValueError)):
            parse_state(value)


class TestSeverityFromScore:
    @pytest.mark.parametrize(
        ("score", "expected"),
        [
            (0.0, Severity.INFO),
            (0.01, Severity.INFO),
            (0.1, Severity.LOW),
            (3.9, Severity.LOW),
            (4.0, Severity.MEDIUM),
            (6.9, Severity.MEDIUM),
            (7.0, Severity.HIGH),
            (8.9, Severity.HIGH),
            (9.0, Severity.CRITICAL),
            (10.0, Severity.CRITICAL),
        ],
    )
    def test_boundaries(self, score: float, expected: Severity) -> None:
        assert severity_from_score(score) is expected

    def test_rounds_to_one_decimal_before_mapping(self) -> None:
        assert severity_from_score(6.95) is Severity.HIGH
        assert severity_from_score(3.95) is Severity.MEDIUM

    @pytest.mark.parametrize("value", [-0.1, 10.1])
    def test_out_of_range_rejected(self, value: float) -> None:
        with pytest.raises(ValueError):
            severity_from_score(value)

    @pytest.mark.parametrize("value", [True, False])
    def test_bool_rejected(self, value: bool) -> None:
        with pytest.raises(TypeError):
            severity_from_score(value)


class TestValidationIssue:
    def test_normalizes_defaults(self) -> None:
        issue = ValidationIssue(path="  ", message="  broken  ")
        assert issue.path == "$"
        assert issue.message == "broken"
        assert issue.code == "invalid"
        assert issue.severity == "error"
        assert issue.is_error is True

    def test_warning(self) -> None:
        issue = ValidationIssue(path="a", message="b", severity="WARNING")
        assert issue.severity == "warning"
        assert issue.is_error is False

    def test_invalid_severity(self) -> None:
        with pytest.raises(ValueError):
            ValidationIssue(path="a", message="b", severity="fatal")

    def test_roundtrip(self) -> None:
        issue = ValidationIssue(path="title", message="required", code="req")
        assert ValidationIssue.from_dict(issue.as_dict()) == issue

    def test_from_dict_defaults(self) -> None:
        issue = ValidationIssue.from_dict({})
        assert issue.path == "$"
        assert issue.code == "invalid"


class TestCvssScore:
    def test_normalizes_severity_from_score(self) -> None:
        score = CvssScore(score=9.2, severity=Severity.LOW, vector="CVSS:4.0/x")
        assert score.severity is Severity.CRITICAL
        assert score.score == 9.2

    def test_rounds_score(self) -> None:
        score = CvssScore(score=5.04, severity=Severity.MEDIUM, vector="v")
        assert score.score == 5.0

    def test_optional_components(self) -> None:
        score = CvssScore(
            score=5.0,
            severity=Severity.MEDIUM,
            vector="v",
            base_score=4.5,
            temporal_score=4.9,
            exploitability=2.0,
            impact=3.0,
        )
        assert score.base_score == 4.5
        assert score.temporal_score == 4.9
        assert score.exploitability == 2.0
        assert score.impact == 3.0

    def test_notes_are_cleaned(self) -> None:
        score = CvssScore(score=1.0, severity=Severity.LOW, vector="v", notes=(" a ", "", " b "))
        assert score.notes == ("a", "b")

    def test_vector_is_stripped(self) -> None:
        score = CvssScore(score=1.0, severity=Severity.LOW, vector="   CVSS:4.0/x   ")
        assert score.vector == "CVSS:4.0/x"

    def test_roundtrip(self) -> None:
        score = CvssScore(score=7.3, severity=Severity.HIGH, vector="CVSS:4.0/x", version="4.0")
        restored = CvssScore.from_dict(score.as_dict())
        assert restored == score

    def test_optional_float_validation(self) -> None:
        with pytest.raises(TypeError):
            CvssScore.from_dict(
                {"score": 1.0, "severity": "low", "vector": "v", "base_score": "bad"}
            )


class TestEvidenceLink:
    def test_minimal(self) -> None:
        link = EvidenceLink(id="e1", kind="HTTP", uri="https://example.test/a")
        assert link.kind == "http"
        assert link.title == ""

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"id": "", "kind": "http", "uri": "u"},
            {"id": "e", "kind": "", "uri": "u"},
            {"id": "e", "kind": "http", "uri": ""},
        ],
    )
    def test_required_fields(self, kwargs: dict[str, str]) -> None:
        with pytest.raises(ValueError):
            EvidenceLink(**kwargs)

    def test_hash_optional(self) -> None:
        link = EvidenceLink(id="e", kind="file", uri="file://x", hash_sha256="  abc  ")
        assert link.hash_sha256 == "abc"

    def test_roundtrip(self) -> None:
        link = EvidenceLink(id="e", kind="log", uri="file://a", description="d")
        assert EvidenceLink.from_dict(link.as_dict()) == link


class TestReproductionStep:
    def test_minimal(self) -> None:
        step = ReproductionStep(order=1, instruction="Open the page")
        assert step.order == 1
        assert step.evidence_ids == ()

    @pytest.mark.parametrize("order", [0, -1])
    def test_order_must_be_positive(self, order: int) -> None:
        with pytest.raises(ValueError):
            ReproductionStep(order=order, instruction="x")

    def test_instruction_required(self) -> None:
        with pytest.raises(ValueError):
            ReproductionStep(order=1, instruction="   ")

    def test_evidence_ids_cleaned(self) -> None:
        step = ReproductionStep(order=1, instruction="x", evidence_ids=(" a ", "", "b"))
        assert step.evidence_ids == ("a", "b")

    def test_roundtrip(self) -> None:
        step = ReproductionStep(
            order=2,
            instruction="Send payload",
            expected="500",
            command="curl x",
            evidence_ids=("e1",),
        )
        assert ReproductionStep.from_dict(step.as_dict()) == step


class TestRemediationStep:
    def test_defaults(self) -> None:
        step = RemediationStep(id="s1", description="Patch it")
        assert step.state is RemediationState.PLANNED
        assert step.is_done is False
        assert step.is_blocked is False

    def test_required_fields(self) -> None:
        with pytest.raises(ValueError):
            RemediationStep(id="", description="x")
        with pytest.raises(ValueError):
            RemediationStep(id="s", description="")

    def test_blocked_requires_reason(self) -> None:
        with pytest.raises(ValueError):
            RemediationStep(id="s", description="x", state=RemediationState.BLOCKED)

    def test_blocked_with_reason(self) -> None:
        step = RemediationStep(
            id="s",
            description="x",
            state=RemediationState.BLOCKED,
            blocked_reason="waiting on vendor",
        )
        assert step.is_blocked is True

    def test_mark_updates_state(self) -> None:
        step = RemediationStep(id="s", description="x")
        done = step.mark(RemediationState.VERIFIED, notes="deployed")
        assert done.state is RemediationState.VERIFIED
        assert done.notes == "deployed"
        assert done.blocked_reason == ""

    def test_mark_block_requires_reason(self) -> None:
        step = RemediationStep(id="s", description="x")
        with pytest.raises(ValueError):
            step.mark(RemediationState.BLOCKED)

    def test_mark_block_with_reason(self) -> None:
        step = RemediationStep(id="s", description="x")
        blocked = step.mark(RemediationState.BLOCKED, blocked_reason="vendor")
        assert blocked.is_blocked is True
        assert blocked.blocked_reason == "vendor"

    def test_mark_unblocks(self) -> None:
        step = RemediationStep(
            id="s",
            description="x",
            state=RemediationState.BLOCKED,
            blocked_reason="vendor",
        )
        unblocked = step.mark(RemediationState.IN_PROGRESS)
        assert unblocked.blocked_reason == ""

    def test_roundtrip(self) -> None:
        step = RemediationStep(id="s", description="x", owner="alice", due_date="2026-01-01")
        assert RemediationStep.from_dict(step.as_dict()) == step


class TestFindingRevision:
    def test_minimal(self) -> None:
        revision = FindingRevision(
            revision_id="r1",
            finding_id="f1",
            revision=1,
            state=FindingState.DRAFT,
            actor="",
            summary="created",
            timestamp="2026-01-01T00:00:00Z",
        )
        assert revision.actor == "system"

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"revision": 0},
            {"revision": -1},
            {"revision_id": ""},
            {"finding_id": ""},
            {"timestamp": ""},
        ],
    )
    def test_invalid(self, kwargs: dict[str, object]) -> None:
        base: dict[str, object] = {
            "revision_id": "r1",
            "finding_id": "f1",
            "revision": 1,
            "state": FindingState.DRAFT,
            "actor": "a",
            "summary": "s",
            "timestamp": "t",
        }
        base.update(kwargs)
        with pytest.raises(ValueError):
            FindingRevision(**base)  # type: ignore[arg-type]

    def test_changes_must_be_mapping(self) -> None:
        with pytest.raises(TypeError):
            FindingRevision(
                revision_id="r1",
                finding_id="f1",
                revision=1,
                state=FindingState.DRAFT,
                actor="a",
                summary="s",
                timestamp="t",
                changes="not-a-dict",  # type: ignore[arg-type]
            )

    def test_roundtrip(self) -> None:
        revision = FindingRevision(
            revision_id="r1",
            finding_id="f1",
            revision=2,
            state=FindingState.OPEN,
            actor="alice",
            summary="published",
            timestamp="2026-01-01T00:00:00Z",
            changes={"action": "publish", "count": 1},
        )
        assert FindingRevision.from_dict(revision.as_dict()) == revision


class TestFinding:
    def test_defaults(self) -> None:
        finding = make_finding()
        assert finding.state is FindingState.DRAFT
        assert finding.severity is Severity.INFO
        assert finding.confidence is Confidence.MEDIUM
        assert finding.source == "manual"
        assert finding.tags == ()
        assert finding.score == 0.0

    @pytest.mark.parametrize(
        "overrides",
        [
            {"id": "  "},
            {"title": "  "},
            {"summary": "   "},
        ],
    )
    def test_required_text(self, overrides: dict[str, str]) -> None:
        with pytest.raises(ValueError):
            make_finding(**overrides)

    def test_tags_normalized(self) -> None:
        finding = make_finding(tags=["Web", "web", " SQLi ", ""])
        assert finding.tags == ("web", "sqli")

    def test_properties(self) -> None:
        finding = make_finding(state="open", owner="a")
        assert finding.is_open is True
        assert finding.is_terminal is False
        assert finding.severity_rank == 0

    def test_cvss_overrides_severity(self) -> None:
        cvss = CvssScore(score=9.5, severity=Severity.CRITICAL, vector="v")
        finding = make_finding(severity="low", cvss=cvss.as_dict())
        assert finding.severity is Severity.CRITICAL
        assert finding.score == 9.5

    def test_accepted_implies_risk_accepted(self) -> None:
        finding = make_finding(state="accepted")
        assert finding.risk_accepted is True

    def test_with_state_closes(self) -> None:
        finding = make_finding(state="open")
        closed = finding.with_state(FindingState.CLOSED, updated_at="2026-01-01T00:00:00Z")
        assert closed.state is FindingState.CLOSED
        assert closed.closed_at == "2026-01-01T00:00:00Z"
        assert closed.risk_accepted is False

    def test_with_state_reopen_clears_closed(self) -> None:
        finding = make_finding(state="closed", closed_at="2026-01-01T00:00:00Z")
        reopened = finding.with_state(FindingState.OPEN, updated_at="2026-01-02T00:00:00Z")
        assert reopened.closed_at is None

    def test_with_state_accepts(self) -> None:
        finding = make_finding(state="open")
        accepted = finding.with_state(FindingState.ACCEPTED, updated_at="2026-01-01T00:00:00Z")
        assert accepted.risk_accepted is True

    def test_touch(self) -> None:
        finding = make_finding()
        touched = finding.touch(updated_at="2026-02-02T00:00:00Z")
        assert touched.updated_at == "2026-02-02T00:00:00Z"
        assert finding.updated_at == ""

    def test_identity_key(self) -> None:
        finding = make_finding(asset="App", category="SQLi", title="Login Injection")
        assert finding.identity_key == "app::sqli::login injection"

    def test_identity_key_unscoped(self) -> None:
        finding = make_finding(category="", title="Title")
        assert finding.identity_key.startswith("unscoped::")

    def test_to_digest(self) -> None:
        finding = make_finding(owner="alice", asset="a", category="c", tags=["t"])
        digest = finding.to_digest()
        assert digest.id == finding.id
        assert digest.tags == ("t",)
        assert digest.updated_at == finding.updated_at

    def test_roundtrip(self) -> None:
        finding = make_finding(
            state="open",
            severity="high",
            confidence="confirmed",
            owner="alice",
            asset="app",
            category="sqli",
            tags=["web"],
            affected_assets=["app", "api"],
            references=["https://example.test"],
            related_finding_ids=["other"],
            created_at="2026-01-01T00:00:00Z",
            updated_at="2026-01-02T00:00:00Z",
        )
        restored = Finding.from_dict(finding.as_dict())
        assert restored == finding

    def test_from_dict_nested(self) -> None:
        finding = make_finding(
            evidence=[
                {"id": "e1", "kind": "log", "uri": "file://log"},
            ],
            reproduction_steps=[{"order": 1, "instruction": "do"}],
            remediation_steps=[{"id": "s1", "description": "fix"}],
        )
        assert finding.evidence[0].id == "e1"
        assert finding.reproduction_steps[0].order == 1
        assert finding.remediation_steps[0].id == "s1"

    def test_from_dict_ignores_non_mapping_nested_items(self) -> None:
        finding = make_finding(evidence=["not-a-link"])
        assert finding.evidence == ()

    def test_direct_nested_type_is_checked(self) -> None:
        with pytest.raises(TypeError):
            Finding(
                id="f",
                title="Title",
                summary="Summary text",
                evidence=("not-a-link",),  # type: ignore[arg-type]
            )

    def test_duplicate_of_self_not_rejected_by_type(self) -> None:
        finding = make_finding(duplicate_of="finding-1")
        assert finding.duplicate_of == "finding-1"


class TestFindingDigest:
    def test_roundtrip(self) -> None:
        digest = FindingDigest(
            id="f1",
            title="Title",
            state=FindingState.OPEN,
            severity=Severity.HIGH,
            score=8.1,
            owner="alice",
            asset="app",
            category="xss",
            tags=["web"],
        )
        assert FindingDigest.from_dict(digest.as_dict()) == digest

    def test_score_validation(self) -> None:
        with pytest.raises(ValueError):
            FindingDigest(
                id="f",
                title="t",
                state=FindingState.OPEN,
                severity=Severity.LOW,
                score=11.0,
            )


class TestFindingQuery:
    def test_matches_text(self) -> None:
        finding = make_finding(owner="alice", asset="app", tags=["web"])
        assert FindingQuery(text="sql").matches(finding) is True
        assert FindingQuery(text="nope").matches(finding) is False

    def test_matches_states(self) -> None:
        finding = make_finding(state="open")
        assert FindingQuery(states=(FindingState.OPEN,)).matches(finding) is True
        assert FindingQuery(states=(FindingState.CLOSED,)).matches(finding) is False

    def test_only_open(self) -> None:
        finding = make_finding(state="closed")
        assert FindingQuery(only_open=True).matches(finding) is False

    def test_include_duplicates(self) -> None:
        finding = make_finding(duplicate_of="x")
        assert FindingQuery(include_duplicates=False).matches(finding) is False
        assert FindingQuery(include_duplicates=True).matches(finding) is True

    def test_tags_require_subset(self) -> None:
        finding = make_finding(tags=["web", "sqli"])
        assert FindingQuery(tags=("web",)).matches(finding) is True
        assert FindingQuery(tags=("web", "xss")).matches(finding) is False

    def test_score_bounds(self) -> None:
        cvss = CvssScore(score=7.0, severity=Severity.HIGH, vector="v")
        finding = make_finding(cvss=cvss.as_dict())
        assert FindingQuery(min_score=6.0).matches(finding) is True
        assert FindingQuery(min_score=8.0).matches(finding) is False
        assert FindingQuery(max_score=7.0).matches(finding) is True
        assert FindingQuery(max_score=6.0).matches(finding) is False

    def test_invalid_bounds(self) -> None:
        with pytest.raises(ValueError):
            FindingQuery(min_score=5.0, max_score=4.0)

    @pytest.mark.parametrize("sort_by", ["nope", "ID", "updated-at"])
    def test_invalid_sort(self, sort_by: str) -> None:
        with pytest.raises(ValueError):
            FindingQuery(sort_by=sort_by)

    def test_valid_sort(self) -> None:
        assert FindingQuery(sort_by="score").sort_by == "score"

    def test_limit_validation(self) -> None:
        with pytest.raises(ValueError):
            FindingQuery(limit=0)
        assert FindingQuery(limit=5).limit == 5
        assert FindingQuery().limit is None

    def test_offset_validation(self) -> None:
        with pytest.raises(ValueError):
            FindingQuery(offset=-1)
        assert FindingQuery(offset=3).offset == 3

    def test_roundtrip(self) -> None:
        query = FindingQuery(
            text="sql",
            states=(FindingState.OPEN,),
            severities=(Severity.HIGH,),
            owners=("alice",),
            assets=("app",),
            categories=("sqli",),
            tags=("web",),
            min_score=4.0,
            max_score=9.0,
            include_duplicates=False,
            only_open=True,
            sort_by="score",
            descending=False,
            limit=10,
            offset=5,
        )
        restored = FindingQuery.from_dict(query.as_dict())
        assert restored == query

    def test_from_dict_defaults(self) -> None:
        query = FindingQuery.from_dict({})
        assert query.sort_by == "updated_at"
        assert query.descending is True
        assert query.include_duplicates is True
