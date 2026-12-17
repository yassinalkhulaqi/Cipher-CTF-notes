"""Tests for the immutable query-language value types."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from redscribe.v6.query_lang.types import (
    API_VERSION,
    MAX_IN_VALUES,
    ApiEnvelope,
    ApiErrorBody,
    ApiMeta,
    ApiReply,
    BooleanOp,
    BooleanOperator,
    Cluster,
    ClusterReport,
    Comparison,
    ComparisonOperator,
    EvaluationResult,
    Facet,
    FacetValue,
    FieldVocabulary,
    Match,
    Membership,
    Not,
    ParseError,
    ParseOutcome,
    Query,
    QueryIssue,
    QueryParseError,
    QueryValidationError,
    SavedSearch,
    Suggestion,
    SuggestionKind,
    Token,
    TokenKind,
    Truth,
    canonical_json,
    checksum,
    format_scalar,
    is_field_name,
    is_number,
    paginate,
    query_stats,
    render_query,
)


class TestTruth:
    def test_lift_and_match(self) -> None:
        assert Truth.of(True) is Truth.TRUE
        assert Truth.of(False) is Truth.FALSE
        assert Truth.TRUE.matched
        assert not Truth.FALSE.matched
        assert not Truth.UNKNOWN.matched

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (Truth.TRUE, Truth.FALSE),
            (Truth.FALSE, Truth.TRUE),
            (Truth.UNKNOWN, Truth.UNKNOWN),
        ],
    )
    def test_negation(self, value: Truth, expected: Truth) -> None:
        assert value.negated() is expected
        assert value.negated().negated() is value

    @pytest.mark.parametrize(
        ("left", "right", "conjoined", "disjoined"),
        [
            (Truth.TRUE, Truth.TRUE, Truth.TRUE, Truth.TRUE),
            (Truth.TRUE, Truth.FALSE, Truth.FALSE, Truth.TRUE),
            (Truth.TRUE, Truth.UNKNOWN, Truth.UNKNOWN, Truth.TRUE),
            (Truth.FALSE, Truth.FALSE, Truth.FALSE, Truth.FALSE),
            (Truth.FALSE, Truth.UNKNOWN, Truth.FALSE, Truth.UNKNOWN),
            (Truth.UNKNOWN, Truth.UNKNOWN, Truth.UNKNOWN, Truth.UNKNOWN),
        ],
    )
    def test_kleene_tables(
        self,
        left: Truth,
        right: Truth,
        conjoined: Truth,
        disjoined: Truth,
    ) -> None:
        assert left.conjoin(right) is conjoined
        assert right.conjoin(left) is conjoined
        assert left.disjoin(right) is disjoined
        assert right.disjoin(left) is disjoined

    def test_wire_value(self) -> None:
        assert Truth.UNKNOWN.as_dict() == "unknown"


class TestScalars:
    @pytest.mark.parametrize(
        ("value", "text"),
        [
            ("web", "web"),
            (True, "true"),
            (False, "false"),
            (7, "7"),
            (7.0, "7"),
            (7.5, "7.5"),
            (-0.25, "-0.25"),
            (0, "0"),
        ],
    )
    def test_format_scalar(self, value: object, text: str) -> None:
        assert format_scalar(value) == text  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (1, True),
            (1.5, True),
            (True, False),
            (False, False),
            ("1", False),
            (None, False),
            (float("nan"), False),
            (float("inf"), False),
        ],
    )
    def test_is_number(self, value: object, expected: bool) -> None:
        assert is_number(value) is expected

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("title", True),
            ("a.b_c-d", True),
            ("_private", True),
            ("1abc", False),
            ("", False),
            ("has space", False),
            (None, False),
        ],
    )
    def test_is_field_name(self, value: object, expected: bool) -> None:
        assert is_field_name(value) is expected

    def test_canonical_json_and_checksum(self) -> None:
        left = {"b": [1, 2], "a": {"y": True, "x": None}}
        right = {"a": {"x": None, "y": True}, "b": [1, 2]}
        assert canonical_json(left) == canonical_json(right)
        assert canonical_json(left) == '{"a":{"x":null,"y":true},"b":[1,2]}'
        assert checksum(left) == checksum(right)
        assert len(checksum(left)) == 64

    def test_canonical_json_rejects_nan(self) -> None:
        with pytest.raises(ValueError):
            canonical_json({"value": float("nan")})

    def test_canonical_json_renders_dataclasses(self) -> None:
        rendered = canonical_json(Match(index=2, record={"title": "x"}))
        assert rendered == '{"index":2,"record":{"title":"x"}}'


class TestToken:
    def test_position_and_end(self) -> None:
        token = Token(kind=TokenKind.IDENTIFIER, text="status", value="status", position=4)
        assert token.end == 10
        assert token.as_dict() == {
            "kind": "identifier",
            "text": "status",
            "value": "status",
            "position": 4,
        }

    def test_eof_token(self) -> None:
        token = Token(kind=TokenKind.EOF, text="", position=12)
        assert token.end == 12

    def test_rejects_negative_position(self) -> None:
        with pytest.raises(ValueError):
            Token(kind=TokenKind.EOF, text="", position=-1)

    def test_is_frozen(self) -> None:
        token = Token(kind=TokenKind.EOF, text="", position=0)
        with pytest.raises(FrozenInstanceError):
            token.position = 4  # type: ignore[misc]


class TestParseError:
    def test_defaults_and_issue(self) -> None:
        error = ParseError(code="unexpected_token", message="Unexpected", position=3, length=2)
        assert error.end == 5
        issue = error.as_issue("query")
        assert issue.code == "unexpected_token"
        assert issue.position == 3
        assert issue.as_dict() == {
            "code": "unexpected_token",
            "message": "Unexpected",
            "path": "query",
            "position": 3,
        }

    def test_rejects_bad_span(self) -> None:
        with pytest.raises(ValueError):
            ParseError(code="x", message="y", position=-1)
        with pytest.raises(ValueError):
            ParseError(code="x", message="y", length=-1)
        with pytest.raises(ValueError):
            ParseError(code="", message="y")

    def test_exception_wraps_error(self) -> None:
        error = ParseError(code="expected_value", message="Expected a value", position=8)
        wrapped = QueryParseError(error)
        assert wrapped.code == "expected_value"
        assert wrapped.position == 8
        assert str(wrapped) == "Expected a value at position 8"
        assert wrapped.as_dict()["position"] == 8


class TestQueryIssue:
    def test_omits_absent_position(self) -> None:
        issue = QueryIssue(code="invalid_value", message="Bad", path="query")
        assert issue.as_dict() == {
            "code": "invalid_value",
            "message": "Bad",
            "path": "query",
        }

    def test_at_keeps_position(self) -> None:
        issue = QueryIssue(code="invalid_value", message="Bad", path="a", position=2)
        moved = issue.at("b.c")
        assert moved.path == "b.c"
        assert moved.position == 2

    def test_validation_error_requires_issues(self) -> None:
        with pytest.raises(ValueError):
            QueryValidationError(())
        error = QueryValidationError((QueryIssue(code="x", message="bad"),))
        assert error.as_dict()["code"] == "validation_failed"


class TestAst:
    def test_comparison_normalizes_operator(self) -> None:
        node = Comparison(field="status", operator=">=", value=3)
        assert node.operator is ComparisonOperator.GTE
        assert node.as_dict() == {
            "kind": "comparison",
            "field": "status",
            "operator": ">=",
            "value": 3,
            "position": 0,
        }

    def test_comparison_rejects_bad_input(self) -> None:
        with pytest.raises(ValueError):
            Comparison(field="bad field", operator="=", value=1)
        with pytest.raises(ValueError):
            Comparison(field="ok", operator="==", value=1)
        with pytest.raises(ValueError):
            Comparison(field="ok", operator="=", value=None)  # type: ignore[arg-type]

    def test_membership_validation(self) -> None:
        node = Membership(field="tag", values=("web", 2))
        assert node.values == ("web", 2)
        with pytest.raises(ValueError):
            Membership(field="tag", values=())
        with pytest.raises(ValueError):
            Membership(field="tag", values=tuple(range(MAX_IN_VALUES + 1)))

    def test_boolean_flattening(self) -> None:
        left = Comparison(field="a", operator="=", value=1)
        right = Comparison(field="b", operator="=", value=2)
        third = Comparison(field="c", operator="=", value=3)
        nested = BooleanOp(operator=BooleanOperator.AND, operands=(left, right))
        flattened = BooleanOp(operator="and", operands=(nested, third))
        assert flattened.operands == (left, right, third)
        assert flattened.as_dict()["kind"] == "boolean"

    def test_boolean_requires_two_operands(self) -> None:
        single = Comparison(field="a", operator="=", value=1)
        with pytest.raises(ValueError):
            BooleanOp(operator=BooleanOperator.OR, operands=(single,))

    def test_not_children(self) -> None:
        inner = Comparison(field="a", operator="=", value=1)
        node = Not(operand=inner, position=2)
        assert node.children() == (inner,)
        assert node.depth() == 2
        assert node.as_dict()["kind"] == "not"

    def test_fields_and_walk(self) -> None:
        root = BooleanOp(
            operator=BooleanOperator.OR,
            operands=(
                Comparison(field="status", operator="=", value="open"),
                Not(operand=Membership(field="tag", values=("web",))),
            ),
        )
        assert root.fields() == ("status", "tag")
        assert len(root.walk()) == 4
        stats = query_stats(root)
        assert stats.terms == 2
        assert stats.comparisons == 1
        assert stats.memberships == 1
        assert stats.negations == 1
        assert stats.boolean_ops == 1
        assert stats.depth == 3

    def test_render_precedence(self) -> None:
        comparison = Comparison(field="a", operator="=", value="x")
        other = Comparison(field="b", operator="!=", value=2)
        third = Comparison(field="c", operator="~", value=True)
        or_node = BooleanOp(
            operator=BooleanOperator.OR,
            operands=(
                comparison,
                BooleanOp(operator=BooleanOperator.AND, operands=(other, third)),
            ),
        )
        assert render_query(or_node) == 'a = "x" OR b != 2 AND c ~ TRUE'
        nested = BooleanOp(
            operator=BooleanOperator.AND,
            operands=(comparison, BooleanOp(operator=BooleanOperator.OR, operands=(other, third))),
        )
        assert render_query(nested) == 'a = "x" AND (b != 2 OR c ~ TRUE)'

    def test_render_not_and_membership(self) -> None:
        node = Not(
            operand=BooleanOp(
                operator=BooleanOperator.AND,
                operands=(
                    Membership(field="tag", values=("web", "crypto")),
                    Comparison(field="score", operator=">", value=1.5),
                ),
            )
        )
        assert render_query(node) == 'NOT (tag IN ("web", "crypto") AND score > 1.5)'

    def test_render_escapes_strings(self) -> None:
        node = Comparison(field="title", operator="=", value='say "hi"\n')
        assert render_query(node) == 'title = "say \\"hi\\"\\n"'


class TestQuery:
    def _query(self) -> Query:
        return Query(
            expression="status = open",
            root=Comparison(field="status", operator="=", value="open"),
            term_count=1,
        )

    def test_properties(self) -> None:
        query = self._query()
        assert query.normalized == 'status = "open"'
        assert query.fields == ("status",)
        assert query.stats.terms == 1
        payload = query.as_dict()
        assert payload["term_count"] == 1
        assert payload["ast"]["kind"] == "comparison"

    def test_rejects_bad_term_count(self) -> None:
        root = Comparison(field="status", operator="=", value="open")
        with pytest.raises(ValueError):
            Query(expression="x", root=root, term_count=0)

    def test_parse_outcome_invariant(self) -> None:
        query = self._query()
        outcome = ParseOutcome.success(query)
        assert outcome.ok
        assert outcome.as_dict()["query"] is not None
        failure = ParseOutcome.failure(ParseError(code="x", message="y"))
        assert not failure.ok
        assert failure.as_dict()["error"] is not None
        with pytest.raises(ValueError):
            ParseOutcome()


class TestEvaluationModels:
    def test_match_copies_record(self) -> None:
        source = {"title": "one"}
        match = Match(index=0, record=source)
        source["title"] = "two"
        assert match.record == {"title": "one"}
        assert match.as_dict() == {"index": 0, "record": {"title": "one"}}

    def test_match_rejects_bad_index(self) -> None:
        with pytest.raises(ValueError):
            Match(index=-1, record={})

    def test_evaluation_result(self) -> None:
        result = EvaluationResult(
            expression="a = 1",
            normalized="a = 1",
            scanned=3,
            matches=(Match(index=1, record={"a": 1}),),
        )
        assert result.total == 1
        assert result.rejected == 2
        assert result.records() == ({"a": 1},)
        payload = result.as_dict()
        assert payload["scanned"] == 3
        assert payload["total"] == 1
        page = result.page(page=1, per_page=1)
        assert page.total == 1
        assert page.scanned == 3

    def test_evaluation_result_rejects_unordered_matches(self) -> None:
        with pytest.raises(ValueError):
            EvaluationResult(
                expression="a = 1",
                normalized="a = 1",
                scanned=2,
                matches=(Match(index=1, record={}), Match(index=0, record={})),
            )
        with pytest.raises(ValueError):
            EvaluationResult(
                expression="a = 1",
                normalized="a = 1",
                scanned=1,
                matches=(Match(index=0, record={}), Match(index=2, record={})),
            )


class TestFacets:
    def test_values_sort_by_count_then_text(self) -> None:
        facet = Facet(
            field="tag",
            values=(FacetValue("b", 1), FacetValue("a", 2), FacetValue("c", 1)),
            missing=2,
        )
        assert [entry.value for entry in facet.values] == ["a", "b", "c"]
        assert facet.distinct == 3
        assert facet.total == 6
        assert facet.top(1) == (FacetValue("a", 2),)

    def test_truncated_facet_keeps_full_totals(self) -> None:
        facet = Facet(
            field="tag",
            values=(FacetValue("a", 2),),
            missing=1,
            distinct=9,
            total=11,
        )
        assert facet.distinct == 9
        assert facet.total == 11

    def test_rejects_inconsistent_counts(self) -> None:
        with pytest.raises(ValueError):
            Facet(field="tag", values=(FacetValue("a", 2),), distinct=0, total=1)
        with pytest.raises(ValueError):
            Facet(field="bad field")
        with pytest.raises(ValueError):
            FacetValue("a", 0)

    def test_cluster_report(self) -> None:
        report = ClusterReport(
            field="status",
            clusters=(Cluster("open", 1, (0,)), Cluster("closed", 3, (1, 2, 3))),
            missing=2,
        )
        assert [entry.key for entry in report.clusters] == ["closed", "open"]
        assert report.distinct == 2
        assert report.total == 6
        assert report.top(1)[0].count == 3

    def test_cluster_samples_dedupe(self) -> None:
        cluster = Cluster(key="x", count=3, samples=(2, 2, 1))
        assert cluster.samples == (2, 1)


class TestSavedSearch:
    def test_normalizes_text(self) -> None:
        saved = SavedSearch(id=3, name="  Web recon ", query="  tag = web  ")
        assert saved.name == "Web recon"
        assert saved.query == "tag = web"
        assert saved.as_dict() == {
            "id": 3,
            "name": "Web recon",
            "query": "tag = web",
            "pinned": False,
        }

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"id": 0, "name": "x", "query": "a = 1"},
            {"id": True, "name": "x", "query": "a = 1"},
            {"id": 1, "name": "   ", "query": "a = 1"},
            {"id": 1, "name": "x", "query": "   "},
            {"id": 1, "name": "x" * 81, "query": "a = 1"},
            {"id": 1, "name": "x", "query": "a = 1", "pinned": "yes"},
        ],
    )
    def test_rejects_invalid(self, kwargs: dict[str, object]) -> None:
        with pytest.raises(ValueError):
            SavedSearch(**kwargs)  # type: ignore[arg-type]

    def test_copy_helpers(self) -> None:
        saved = SavedSearch(id=1, name="one", query="a = 1")
        assert saved.renamed("two").name == "two"
        assert saved.with_query("b = 2").query == "b = 2"
        assert saved.with_pinned(True).pinned
        assert saved.id == 1

    def test_from_dict(self) -> None:
        saved = SavedSearch.from_dict({"id": 2, "name": "n", "query": "a = 1", "pinned": True})
        assert saved.pinned
        with pytest.raises(ValueError):
            SavedSearch.from_dict({"name": "n", "query": "a = 1"})
        with pytest.raises(ValueError):
            SavedSearch.from_dict({"id": True, "name": "n", "query": "a = 1"})


class TestSuggestions:
    def test_field_suggestion(self) -> None:
        entry = Suggestion(field="status", score=2)
        assert entry.kind is SuggestionKind.FIELD
        assert entry.label == "status"
        assert entry.insert_text == "status"
        payload = entry.as_dict()
        assert payload["kind"] == "field"
        assert payload["value"] is None

    def test_value_suggestion(self) -> None:
        entry = Suggestion(field="status", kind="value", value="open")
        assert entry.label == "status: open"
        assert entry.insert_text == 'status = "open"'

    def test_rejects_invalid(self) -> None:
        with pytest.raises(ValueError):
            Suggestion(field="bad field")
        with pytest.raises(ValueError):
            Suggestion(field="ok", value="x")
        with pytest.raises(ValueError):
            Suggestion(field="ok", kind=SuggestionKind.VALUE)
        with pytest.raises(ValueError):
            Suggestion(field="ok", score=-1)


class TestFieldVocabulary:
    def test_normalizes_fields_and_values(self) -> None:
        vocabulary = FieldVocabulary(fields={"status": ("open", "Open", "closed"), "tag": ("web",)})
        assert vocabulary.field_names() == ("status", "tag")
        assert vocabulary.values_for("STATUS") == ("closed", "Open", "open")
        assert vocabulary.values_for("missing") == ()
        assert vocabulary.as_dict() == {
            "fields": {"status": ["closed", "Open", "open"], "tag": ["web"]}
        }

    def test_with_values(self) -> None:
        vocabulary = FieldVocabulary()
        updated = vocabulary.with_values("tag", ["b", "a"])
        assert updated.values_for("tag") == ("a", "b")
        assert vocabulary.field_names() == ()

    def test_rejects_invalid(self) -> None:
        with pytest.raises(ValueError):
            FieldVocabulary(fields={"bad field": ("x",)})
        with pytest.raises(ValueError):
            FieldVocabulary(fields={"ok": ("",)})
        with pytest.raises(ValueError):
            FieldVocabulary(fields={"ok": "not-a-sequence"})


class TestApiModels:
    def test_meta(self) -> None:
        meta = ApiMeta(request_id="req-1", page=2, per_page=10, total=15)
        assert meta.version == API_VERSION
        assert meta.as_dict()["page"] == 2
        with pytest.raises(ValueError):
            ApiMeta(page=0)
        with pytest.raises(ValueError):
            ApiMeta(total=-1)

    def test_envelope(self) -> None:
        meta = ApiMeta(request_id="req-1")
        envelope = ApiEnvelope(
            data={"b": 1, "a": SavedSearch(id=1, name="n", query="a = 1")}, meta=meta
        )
        payload = envelope.as_dict()
        assert payload["meta"]["request_id"] == "req-1"
        assert payload["data"]["a"]["name"] == "n"

    def test_error_body(self) -> None:
        error = ApiErrorBody(code="bad", message="Bad request", details={"x": 1})
        assert error.as_dict() == {
            "code": "bad",
            "message": "Bad request",
            "details": {"x": 1},
        }
        with pytest.raises(ValueError):
            ApiErrorBody(code="", message="x")

    def test_reply(self) -> None:
        reply = ApiReply(
            status=200, body={"data": {"x": 1}, "meta": {"request_id": "r", "etag": "e"}}
        )
        assert reply.ok
        assert reply.data() == {"x": 1}
        assert reply.error() == {}
        assert reply.request_id == "r"
        assert reply.etag == "e"
        failure = ApiReply(status=400, body={"error": {"code": "bad"}, "meta": {}})
        assert not failure.ok
        assert failure.data() is None
        assert failure.error() == {"code": "bad"}
        with pytest.raises(ValueError):
            ApiReply(status=99)


class TestPagination:
    def test_windows(self) -> None:
        items = tuple(range(7))
        window, total = paginate(items, page=2, per_page=3)
        assert window == (3, 4, 5)
        assert total == 7
        window, _ = paginate(items, page=3, per_page=3)
        assert window == (6,)
        window, _ = paginate(items, page=4, per_page=3)
        assert window == ()

    def test_rejects_bad_arguments(self) -> None:
        with pytest.raises(ValueError):
            paginate([1], page=0)
        with pytest.raises(ValueError):
            paginate([1], per_page=0)
        with pytest.raises(ValueError):
            paginate([1], page=True)
