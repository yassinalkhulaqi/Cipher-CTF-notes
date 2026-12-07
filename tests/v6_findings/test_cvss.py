"""Tests for the deterministic CVSS-style vector scorer."""

from __future__ import annotations

import pytest

from redscribe.v6.findings.cvss import (
    ALL_METRICS,
    DEFAULT_OPTIONALS,
    METRIC_NAMES,
    METRIC_VALUES,
    OPTIONAL_METRICS,
    REQUIRED_METRICS,
    VECTOR_PREFIX,
    CvssParseError,
    CvssVector,
    default_vector,
    explain_score,
    normalize_vector,
    parse_vector,
    score_vector,
    severity_for_vector,
    validate_vector,
    vector_metrics,
)
from redscribe.v6.findings.types import Severity

CRITICAL_VECTOR = "CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:H/VI:H/VA:H/SC:H/SI:H/SA:H"
HIGH_VECTOR = "CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:H/VI:H/VA:H/SC:N/SI:N/SA:N"
MEDIUM_VECTOR = "CVSS:4.0/AV:N/AC:L/AT:N/PR:L/UI:N/VC:L/VI:L/VA:N/SC:N/SI:N/SA:N"
LOW_VECTOR = "CVSS:4.0/AV:L/AC:H/AT:P/PR:H/UI:A/VC:L/VI:N/VA:N/SC:N/SI:N/SA:N"
NONE_VECTOR = default_vector()


class TestMetricTables:
    def test_required_and_optional_partition_all(self) -> None:
        assert set(REQUIRED_METRICS).isdisjoint(OPTIONAL_METRICS)
        assert ALL_METRICS == REQUIRED_METRICS + OPTIONAL_METRICS

    def test_every_metric_has_a_name(self) -> None:
        assert set(METRIC_NAMES) == set(ALL_METRICS)

    def test_every_metric_has_value_table(self) -> None:
        assert set(METRIC_VALUES) == set(ALL_METRICS)
        for metric, table in METRIC_VALUES.items():
            assert table, metric

    def test_default_optionals_are_defined(self) -> None:
        assert set(DEFAULT_OPTIONALS) == set(OPTIONAL_METRICS)
        for metric, value in DEFAULT_OPTIONALS.items():
            assert value in METRIC_VALUES[metric]

    def test_prefix(self) -> None:
        assert VECTOR_PREFIX == "CVSS:4.0"


class TestParseVector:
    def test_parse_full_string(self) -> None:
        vector = parse_vector(HIGH_VECTOR)
        assert vector.get("AV") == "N"
        assert vector.get("VC") == "H"
        assert vector.metrics["SC"] == "N"

    def test_parse_without_prefix(self) -> None:
        body = HIGH_VECTOR.split("/", 1)[1]
        vector = parse_vector(body)
        assert vector.vector_string == HIGH_VECTOR

    def test_parse_is_case_insensitive(self) -> None:
        vector = parse_vector(HIGH_VECTOR.lower())
        assert vector.vector_string == HIGH_VECTOR

    def test_parse_tolerates_whitespace(self) -> None:
        padded = f"  {HIGH_VECTOR}  "
        assert parse_vector(padded).vector_string == HIGH_VECTOR

    def test_parse_mapping(self) -> None:
        data = {
            "AV": "N",
            "AC": "L",
            "AT": "N",
            "PR": "N",
            "UI": "N",
            "VC": "H",
            "VI": "H",
            "VA": "H",
            "SC": "N",
            "SI": "N",
            "SA": "N",
        }
        assert parse_vector(data).vector_string == HIGH_VECTOR

    def test_parse_returns_same_instance(self) -> None:
        vector = parse_vector(HIGH_VECTOR)
        assert parse_vector(vector) is vector

    def test_optional_metrics_default(self) -> None:
        vector = parse_vector(HIGH_VECTOR)
        for metric, default in DEFAULT_OPTIONALS.items():
            assert vector.get(metric) == default

    def test_parse_optional_metrics(self) -> None:
        vector = parse_vector(HIGH_VECTOR + "/E:A/CR:H/IR:M/AR:L")
        assert vector.get("E") == "A"
        assert vector.get("CR") == "H"
        assert vector.get("IR") == "M"
        assert vector.get("AR") == "L"

    @pytest.mark.parametrize(
        "vector",
        [
            "",
            "   ",
            "not-a-vector",
            "CVSS:3.1/AV:N",
            HIGH_VECTOR + "/AV:N",
            HIGH_VECTOR + "/ZZ:N",
            "CVSS:4.0/AV:X/AC:L/AT:N/PR:N/UI:N/VC:H/VI:H/VA:H/SC:N/SI:N/SA:N",
            "CVSS:4.0/AC:L/AT:N/PR:N/UI:N/VC:H/VI:H/VA:H/SC:N/SI:N/SA:N",
            "CVSS:4.0/AVN/AC:L/AT:N/PR:N/UI:N/VC:H/VI:H/VA:H/SC:N/SI:N/SA:N",
            "CVSS:4.0/AV:/AC:L/AT:N/PR:N/UI:N/VC:H/VI:H/VA:H/SC:N/SI:N/SA:N",
        ],
    )
    def test_invalid_vectors(self, vector: str) -> None:
        with pytest.raises(CvssParseError):
            parse_vector(vector)

    def test_non_string_rejected(self) -> None:
        with pytest.raises(CvssParseError):
            parse_vector(42)  # type: ignore[arg-type]

    def test_empty_metric_name_rejected(self) -> None:
        with pytest.raises(CvssParseError):
            CvssVector({" ": "N"})


class TestVectorString:
    def test_canonical_order(self) -> None:
        vector = parse_vector(HIGH_VECTOR)
        assert vector.vector_string == HIGH_VECTOR

    def test_optionals_omitted_when_default(self) -> None:
        vector = parse_vector(HIGH_VECTOR)
        assert "E:" not in vector.vector_string
        assert vector.vector_string.count("/") == len(REQUIRED_METRICS)

    def test_optionals_included_when_set(self) -> None:
        vector = parse_vector(HIGH_VECTOR + "/E:P")
        assert vector.vector_string.endswith("/E:P")

    def test_as_dict_copy(self) -> None:
        vector = parse_vector(HIGH_VECTOR)
        data = vector.as_dict()
        data["AV"] = "X"
        assert vector.get("AV") == "N"

    def test_get_unknown(self) -> None:
        with pytest.raises(KeyError):
            parse_vector(HIGH_VECTOR).get("ZZ")


class TestWithMetric:
    def test_updates_metric(self) -> None:
        vector = parse_vector(HIGH_VECTOR)
        updated = vector.with_metric("AV", "l")
        assert updated.get("AV") == "L"
        assert vector.get("AV") == "N"

    def test_unknown_metric(self) -> None:
        with pytest.raises(CvssParseError):
            parse_vector(HIGH_VECTOR).with_metric("ZZ", "N")

    def test_invalid_value(self) -> None:
        with pytest.raises(CvssParseError):
            parse_vector(HIGH_VECTOR).with_metric("AV", "X")


class TestValidateVector:
    def test_valid(self) -> None:
        assert validate_vector(HIGH_VECTOR) == []

    def test_invalid(self) -> None:
        errors = validate_vector("garbage")
        assert len(errors) == 1
        assert "CVSS:4.0" in errors[0]

    def test_mapping_valid(self) -> None:
        assert validate_vector(parse_vector(HIGH_VECTOR).metrics) == []


class TestScoreVector:
    @pytest.mark.parametrize(
        ("vector", "score", "severity"),
        [
            (HIGH_VECTOR, 7.2, Severity.HIGH),
            (MEDIUM_VECTOR, 3.5, Severity.LOW),
            (LOW_VECTOR, 1.0, Severity.LOW),
            (NONE_VECTOR, 0.0, Severity.INFO),
            (CRITICAL_VECTOR, 8.2, Severity.HIGH),
        ],
    )
    def test_known_scores(self, vector: str, score: float, severity: Severity) -> None:
        result = score_vector(vector)
        assert result.score == score
        assert result.severity is severity

    def test_result_fields(self) -> None:
        result = score_vector(HIGH_VECTOR)
        assert result.vector == HIGH_VECTOR
        assert result.base_score == 7.2
        assert result.temporal_score is None
        assert result.exploitability is not None
        assert result.impact is not None
        assert result.score == result.base_score

    def test_deterministic(self) -> None:
        first = score_vector(HIGH_VECTOR)
        second = score_vector(HIGH_VECTOR)
        assert first == second

    def test_ordering(self) -> None:
        high = score_vector(HIGH_VECTOR).score
        medium = score_vector(MEDIUM_VECTOR).score
        low = score_vector(LOW_VECTOR).score
        none = score_vector(NONE_VECTOR).score
        assert high > medium > low > none

    @pytest.mark.parametrize(
        "vector",
        [HIGH_VECTOR, MEDIUM_VECTOR, LOW_VECTOR, NONE_VECTOR, CRITICAL_VECTOR],
    )
    def test_score_in_range(self, vector: str) -> None:
        assert 0.0 <= score_vector(vector).score <= 10.0

    def test_all_none_impact_is_zero(self) -> None:
        result = score_vector(NONE_VECTOR)
        assert result.score == 0.0
        assert result.impact == 0.0
        assert result.severity is Severity.INFO

    def test_no_impact_floor(self) -> None:
        result = score_vector(LOW_VECTOR)
        assert result.score >= 1.0

    def test_network_easier_than_local(self) -> None:
        network = parse_vector(HIGH_VECTOR)
        local = network.with_metric("AV", "L")
        assert score_vector(network).score >= score_vector(local).score

    def test_low_complexity_higher(self) -> None:
        vector = parse_vector(HIGH_VECTOR)
        low = vector.with_metric("AC", "H")
        assert score_vector(vector).score >= score_vector(low).score

    def test_no_privileges_higher(self) -> None:
        vector = parse_vector(HIGH_VECTOR)
        high_privs = vector.with_metric("PR", "H")
        assert score_vector(vector).score >= score_vector(high_privs).score

    def test_user_interaction_reduces(self) -> None:
        vector = parse_vector(HIGH_VECTOR)
        active = vector.with_metric("UI", "A")
        assert score_vector(vector).score >= score_vector(active).score

    def test_attack_requirements_reduce(self) -> None:
        vector = parse_vector(HIGH_VECTOR)
        present = vector.with_metric("AT", "P")
        assert score_vector(vector).score >= score_vector(present).score

    def test_exploit_maturity(self) -> None:
        base = parse_vector(HIGH_VECTOR)
        attacked = score_vector(base.with_metric("E", "A"))
        poc = score_vector(base.with_metric("E", "P"))
        unproven = score_vector(base.with_metric("E", "U"))
        assert attacked.score >= poc.score >= unproven.score
        assert attacked.temporal_score == attacked.score
        assert poc.temporal_score is not None
        assert unproven.temporal_score is not None

    @pytest.mark.parametrize(
        ("value", "expected"),
        [("X", 7.2), ("A", 7.2), ("P", 6.8), ("U", 6.5)],
    )
    def test_exploit_maturity_exact(self, value: str, expected: float) -> None:
        vector = parse_vector(HIGH_VECTOR).with_metric("E", value)
        assert score_vector(vector).score == expected

    def test_requirements_adjust_impact(self) -> None:
        vector = parse_vector(HIGH_VECTOR)
        high_req = score_vector(vector.with_metric("CR", "H"))
        low_req = score_vector(vector.with_metric("CR", "L"))
        assert high_req.score >= low_req.score

    @pytest.mark.parametrize("metric", ["CR", "IR", "AR"])
    def test_each_requirement(self, metric: str) -> None:
        vector = parse_vector(HIGH_VECTOR)
        high = score_vector(vector.with_metric(metric, "H"))
        low = score_vector(vector.with_metric(metric, "L"))
        assert high.score >= low.score

    def test_scope_change_increases(self) -> None:
        base = parse_vector(HIGH_VECTOR)
        changed = base.with_metric("SC", "H").with_metric("SI", "H").with_metric("SA", "H")
        assert score_vector(changed).score >= score_vector(base).score

    def test_accepts_mapping(self) -> None:
        assert score_vector(parse_vector(HIGH_VECTOR).metrics) == score_vector(HIGH_VECTOR)

    def test_bad_vector(self) -> None:
        with pytest.raises(CvssParseError):
            score_vector("nonsense")


class TestNotes:
    def test_network_note(self) -> None:
        assert "Remotely exploitable" in " ".join(score_vector(HIGH_VECTOR).notes)

    def test_local_note(self) -> None:
        notes = " ".join(score_vector(LOW_VECTOR).notes)
        assert "local access" in notes

    def test_physical_note(self) -> None:
        vector = parse_vector(HIGH_VECTOR).with_metric("AV", "P")
        assert "physical access" in " ".join(score_vector(vector).notes)

    def test_no_privileges_note(self) -> None:
        assert "No privileges required" in " ".join(score_vector(HIGH_VECTOR).notes)

    def test_high_privileges_note(self) -> None:
        assert "high privileges" in " ".join(score_vector(LOW_VECTOR).notes)

    def test_no_interaction_note(self) -> None:
        assert "No user interaction" in " ".join(score_vector(HIGH_VECTOR).notes)

    def test_active_interaction_note(self) -> None:
        assert "active user interaction" in " ".join(score_vector(LOW_VECTOR).notes)

    def test_high_impact_note(self) -> None:
        notes = " ".join(score_vector(HIGH_VECTOR).notes)
        assert "High impact" in notes

    def test_no_impact_note(self) -> None:
        assert "No confidentiality" in " ".join(score_vector(NONE_VECTOR).notes)

    def test_exploit_notes(self) -> None:
        base = parse_vector(HIGH_VECTOR)
        for value, fragment in [
            ("A", "reported as attacked"),
            ("P", "Proof-of-concept"),
            ("U", "Unreported"),
        ]:
            notes = " ".join(score_vector(base.with_metric("E", value)).notes)
            assert fragment in notes

    def test_requirements_note(self) -> None:
        vector = parse_vector(HIGH_VECTOR).with_metric("CR", "H")
        assert "Security requirements adjusted" in " ".join(score_vector(vector).notes)


class TestExplainScore:
    def test_structure(self) -> None:
        explanation = explain_score(HIGH_VECTOR)
        assert explanation["vector"] == HIGH_VECTOR
        assert explanation["score"] == 7.2
        assert explanation["severity"] == "high"
        assert isinstance(explanation["metrics"], list)
        assert len(explanation["metrics"]) == len(ALL_METRICS)

    def test_metric_details(self) -> None:
        explanation = explain_score(HIGH_VECTOR)
        rows = explanation["metrics"]
        assert isinstance(rows, list)
        for row in rows:
            assert isinstance(row, dict)
            assert row["metric"] in ALL_METRICS
            assert row["name"] == METRIC_NAMES[row["metric"]]
            assert row["meaning"]

    def test_temporal_none_without_exploit(self) -> None:
        assert explain_score(HIGH_VECTOR)["temporal_score"] is None

    def test_temporal_present_with_exploit(self) -> None:
        explanation = explain_score(HIGH_VECTOR + "/E:P")
        assert explanation["temporal_score"] is not None

    def test_notes_present(self) -> None:
        explanation = explain_score(HIGH_VECTOR)
        notes = explanation["notes"]
        assert isinstance(notes, list)
        assert notes

    def test_matches_score(self) -> None:
        explanation = explain_score(MEDIUM_VECTOR)
        result = score_vector(MEDIUM_VECTOR)
        assert explanation["score"] == result.score
        assert explanation["base_score"] == result.base_score
        assert float(explanation["impact"]) == pytest.approx(result.impact, abs=0.05)
        assert float(explanation["exploitability"]) == pytest.approx(
            result.exploitability, abs=0.05
        )


class TestConvenience:
    def test_severity_for_vector(self) -> None:
        assert severity_for_vector(HIGH_VECTOR) is Severity.HIGH

    def test_normalize_vector(self) -> None:
        assert normalize_vector(HIGH_VECTOR.lower()) == HIGH_VECTOR

    def test_vector_metrics_is_copy(self) -> None:
        metrics = vector_metrics(HIGH_VECTOR)
        metrics["AV"] = "X"
        assert vector_metrics(HIGH_VECTOR)["AV"] == "N"

    def test_default_vector_scores_zero(self) -> None:
        assert default_vector() == NONE_VECTOR
        assert score_vector(default_vector()).score == 0.0

    def test_default_vector_is_canonical(self) -> None:
        assert normalize_vector(default_vector()) == default_vector()

    def test_roundtrip_vector(self) -> None:
        result = score_vector(HIGH_VECTOR)
        assert parse_vector(result.vector).vector_string == HIGH_VECTOR
