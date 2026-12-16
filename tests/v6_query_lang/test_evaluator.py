"""Tests for evaluation, facet aggregation and clustering."""

from __future__ import annotations

import pytest

from redscribe.v6.query_lang.evaluator import (
    QueryEvaluationError,
    cluster_matches,
    cluster_records,
    compare,
    evaluate,
    evaluate_node,
    facet_matches,
    facet_records,
    matches,
    matching_field_values,
    profile_records,
    resolve_field,
    scalar_equal,
)
from redscribe.v6.query_lang.parser import parse_expression, parse_query
from redscribe.v6.query_lang.types import (
    ComparisonOperator,
    Match,
    Truth,
)


def truth(text: str, record: dict[str, object]) -> Truth:
    return evaluate_node(parse_expression(text), record)  # type: ignore[arg-type]


class TestScalarSemantics:
    @pytest.mark.parametrize(
        ("left", "right", "expected"),
        [
            (1, 1, True),
            (1, 1.0, True),
            (1.5, 1.5, True),
            (0, -0.0, True),
            ("1", 1, False),
            (True, 1, False),
            (False, 0, False),
            (True, True, True),
            (False, False, True),
            ("open", "open", True),
            ("Open", "open", False),
        ],
    )
    def test_scalar_equal(self, left: object, right: object, expected: bool) -> None:
        assert scalar_equal(left, right) is expected  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("operator", "actual", "expected", "result"),
        [
            (ComparisonOperator.CONTAINS, "SQL Injection", "sql", Truth.TRUE),
            (ComparisonOperator.CONTAINS, "SQL Injection", "INJ", Truth.TRUE),
            (ComparisonOperator.CONTAINS, "SQL Injection", "xss", Truth.FALSE),
            (ComparisonOperator.CONTAINS, 123, "2", Truth.TRUE),
            (ComparisonOperator.CONTAINS, True, "ru", Truth.TRUE),
            (ComparisonOperator.GT, 2, 1.5, Truth.TRUE),
            (ComparisonOperator.GT, "b", "a", Truth.TRUE),
            (ComparisonOperator.GT, "a", "b", Truth.FALSE),
            (ComparisonOperator.LT, 1, 2, Truth.TRUE),
            (ComparisonOperator.GTE, 2, 2.0, Truth.TRUE),
            (ComparisonOperator.LTE, "a", "a", Truth.TRUE),
            (ComparisonOperator.GT, "b", 1, Truth.FALSE),
            (ComparisonOperator.GT, True, False, Truth.FALSE),
        ],
    )
    def test_compare(
        self,
        operator: ComparisonOperator,
        actual: object,
        expected: object,
        result: Truth,
    ) -> None:
        assert compare(operator, actual, expected) is result  # type: ignore[arg-type]

    def test_resolve_field_prefers_exact_then_folded(self) -> None:
        record = {"Status": "open", "status": "closed"}
        assert resolve_field(record, "status") == (True, "closed")
        assert resolve_field(record, "STATUS") == (True, "open")
        assert resolve_field(record, "missing") == (False, None)

    def test_resolve_field_rejects_non_string_keys(self) -> None:
        with pytest.raises(QueryEvaluationError):
            resolve_field({1: "x"}, "x")  # type: ignore[dict-item]


class TestThreeValuedLogic:
    def test_missing_field_is_unknown(self) -> None:
        for text in ("missing = 1", "missing != 1", "missing > 1", "missing ~ x", "missing IN (1)"):
            assert truth(text, {}) is Truth.UNKNOWN

    def test_negation_of_missing_stays_unknown(self) -> None:
        assert truth("NOT missing = 1", {}) is Truth.UNKNOWN
        assert not matches(parse_expression("NOT missing = 1"), {})

    def test_ne_and_not_eq_agree_for_missing(self) -> None:
        ne = matches(parse_expression("missing != 1"), {})
        negated = matches(parse_expression("NOT missing = 1"), {})
        assert ne is negated is False

    def test_null_is_treated_as_missing(self) -> None:
        assert truth("field = 1", {"field": None}) is Truth.UNKNOWN
        assert truth("NOT field = 1", {"field": None}) is Truth.UNKNOWN

    def test_present_field_is_definite(self) -> None:
        assert truth("field = 1", {"field": 1}) is Truth.TRUE
        assert truth("field = 1", {"field": 2}) is Truth.FALSE
        assert truth("field != 1", {"field": 2}) is Truth.TRUE

    def test_kleene_and_or(self) -> None:
        record = {"present": 1}
        assert truth("missing = 1 OR present = 1", record) is Truth.TRUE
        assert truth("missing = 1 AND present = 1", record) is Truth.UNKNOWN
        assert truth("missing = 1 AND present = 2", record) is Truth.FALSE
        assert truth("missing = 1 OR present = 2", record) is Truth.UNKNOWN

    def test_membership(self) -> None:
        record = {"tag": "web"}
        assert truth("tag IN (web, crypto)", record) is Truth.TRUE
        assert truth("tag IN (crypto)", record) is Truth.FALSE
        assert truth("tag IN (WEB)", record) is Truth.FALSE
        assert truth("tag IN (1, 2.0)", {"tag": 2}) is Truth.TRUE

    def test_unsupported_node(self) -> None:
        from redscribe.v6.query_lang.types import Node

        with pytest.raises(QueryEvaluationError):
            evaluate_node(Node(), {})


class TestEvaluate:
    def test_indices_and_counts(self) -> None:
        records = [
            {"kind": "note", "score": 1},
            {"kind": "finding", "score": 2},
            {"kind": "note", "score": 3},
        ]
        result = evaluate(parse_query("kind = note"), records)
        assert result.total == 2
        assert result.scanned == 3
        assert result.rejected == 1
        assert [match.index for match in result.matches] == [0, 2]
        assert result.normalized == 'kind = "note"'

    def test_requires_query(self) -> None:
        with pytest.raises(QueryEvaluationError):
            evaluate("kind = note", [])  # type: ignore[arg-type]

    def test_rejects_non_mapping_record(self) -> None:
        with pytest.raises(QueryEvaluationError):
            evaluate(parse_query("a = 1"), [1])  # type: ignore[list-item]

    def test_rejects_unsupported_value(self) -> None:
        with pytest.raises(QueryEvaluationError):
            evaluate(parse_query("a = 1"), [{"a": ["nested"]}])  # type: ignore[list-item]

    def test_rejects_non_finite_number(self) -> None:
        with pytest.raises(QueryEvaluationError):
            evaluate(parse_query("a = 1"), [{"a": float("nan")}])

    def test_empty_record_set(self) -> None:
        result = evaluate(parse_query("a = 1"), [])
        assert result.total == 0
        assert result.scanned == 0


class TestFacets:
    def test_counts_missing_and_ordering(self) -> None:
        records = [
            {"tag": "web", "status": "open"},
            {"tag": "web", "status": "closed"},
            {"tag": "crypto"},
            {},
        ]
        facets = facet_records(records, ("tag",))
        assert len(facets) == 1
        facet = facets[0]
        assert [(entry.value, entry.count) for entry in facet.values] == [
            ("web", 2),
            ("crypto", 1),
        ]
        assert facet.missing == 1
        assert facet.distinct == 2
        assert facet.total == 4

    def test_defaults_to_all_observed_fields(self) -> None:
        facets = facet_records([{"b": 1, "a": "x"}, {"c": True}])
        assert [facet.field for facet in facets] == ["a", "b", "c"]

    def test_preserves_requested_order_and_dedupes(self) -> None:
        records = [{"b": 1, "a": 2}]
        facets = facet_records(records, ("b", "a", "B"))
        assert [facet.field for facet in facets] == ["b", "a"]

    def test_grouping_keys_are_canonical(self) -> None:
        records = [{"n": 3}, {"n": 3.0}, {"n": "3"}, {"n": True}, {"n": 1}]
        facet = facet_records(records, ("n",))[0]
        counts = {entry.value: entry.count for entry in facet.values}
        assert counts == {"3": 3, "1": 1, "true": 1}
        assert facet.distinct == 3

    def test_case_sensitive_grouping(self) -> None:
        facet = facet_records([{"tag": "Web"}, {"tag": "web"}], ("tag",))[0]
        assert facet.distinct == 2

    def test_limit_truncates_values_not_totals(self) -> None:
        records = [{"tag": f"t{index}"} for index in range(5)]
        facet = facet_records(records, ("tag",), limit=2)[0]
        assert len(facet.values) == 2
        assert facet.distinct == 5
        assert facet.total == 5

    def test_missing_field_counts(self) -> None:
        facet = facet_records([{"other": 1}, {"tag": None}], ("tag",))[0]
        assert facet.values == ()
        assert facet.missing == 2
        assert facet.total == 2

    def test_facet_matches_uses_match_records(self) -> None:
        matches_in = (Match(index=3, record={"tag": "web"}), Match(index=5, record={}))
        facet = facet_matches(matches_in, ("tag",))[0]
        assert facet.values[0].value == "web"
        assert facet.missing == 1

    def test_rejects_bad_fields_and_limits(self) -> None:
        with pytest.raises(QueryEvaluationError):
            facet_records([{}], ("bad field",))
        with pytest.raises(QueryEvaluationError):
            facet_records([{}], ("tag",), limit=0)


class TestClusters:
    def test_ordering_samples_and_missing(self) -> None:
        matches_in = (
            Match(index=0, record={"status": "open"}),
            Match(index=1, record={"status": "closed"}),
            Match(index=2, record={"status": "closed"}),
            Match(index=3, record={}),
            Match(index=4, record={"status": "closed"}),
        )
        report = cluster_matches(matches_in, "status")
        assert [cluster.key for cluster in report.clusters] == ["closed", "open"]
        assert report.clusters[0].count == 3
        assert report.clusters[0].samples == (1, 2, 4)
        assert report.missing == 1
        assert report.distinct == 2
        assert report.total == 5

    def test_cluster_records(self) -> None:
        report = cluster_records([{"k": "a"}, {"k": "b"}, {"k": "a"}], "k")
        assert report.clusters[0].key == "a"
        assert report.clusters[0].samples == (0, 2)

    def test_max_clusters_keeps_totals(self) -> None:
        records = [{"k": f"v{index}"} for index in range(5)]
        report = cluster_records(records, "k", max_clusters=2)
        assert len(report.clusters) == 2
        assert report.distinct == 5
        assert report.total == 5

    def test_rejects_bad_field_and_limit(self) -> None:
        with pytest.raises(QueryEvaluationError):
            cluster_records([{}], "bad field")
        with pytest.raises(QueryEvaluationError):
            cluster_records([{}], "tag", max_clusters=0)


class TestProfiles:
    def test_profile(self) -> None:
        records = [
            {"tag": "web", "score": 1},
            {"tag": "web", "score": 2.5},
            {"tag": "crypto"},
            {},
        ]
        profiles = profile_records(records, ("tag", "score"))
        assert [entry.field for entry in profiles] == ["tag", "score"]
        tag = profiles[0]
        assert (tag.present, tag.missing, tag.distinct, tag.kinds) == (3, 1, 2, ("string",))
        score = profiles[1]
        assert (score.present, score.missing, score.kinds) == (2, 2, ("integer", "number"))
        assert tag.as_dict()["distinct"] == 2

    def test_defaults_to_all_fields(self) -> None:
        profiles = profile_records([{"b": 1, "a": "x"}])
        assert [entry.field for entry in profiles] == ["a", "b"]

    def test_matching_field_values(self) -> None:
        matches_in = (
            Match(index=0, record={"tag": "web"}),
            Match(index=1, record={"tag": "crypto"}),
            Match(index=2, record={"tag": "web"}),
            Match(index=3, record={}),
        )
        assert matching_field_values(matches_in, "tag") == ("crypto", "web")
        assert matching_field_values(matches_in, "missing") == ()
