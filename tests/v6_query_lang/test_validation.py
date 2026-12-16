"""Tests for structured validation helpers and the report accumulator."""

from __future__ import annotations

import pytest

from redscribe.v6.query_lang.types import (
    MAX_QUERY_LENGTH,
    MAX_RECORDS,
    QueryIssue,
    QueryValidationError,
    SavedSearch,
)
from redscribe.v6.query_lang.validation import (
    CODE_INVALID_NAME,
    CODE_INVALID_QUERY,
    CODE_INVALID_TYPE,
    CODE_MISSING_FIELD,
    CODE_TOO_LONG,
    CODE_TOO_MANY,
    CODE_UNKNOWN_FIELD,
    QueryValidation,
    coerce_fields,
    coerce_records,
    first_issue_code,
    issue,
    join_paths,
    validate_facet_fields,
    validate_field_name,
    validate_limit,
    validate_query_text,
    validate_record,
    validate_records,
    validate_saved_search,
    validate_saved_search_patch,
    validate_saved_search_payload,
    validate_vocabulary,
)


class TestReport:
    def test_accumulates_issues(self) -> None:
        report = QueryValidation()
        assert report.ok
        assert report.first() is None
        report.error("bad", "Bad value", "a.b")
        assert not report.ok
        assert report.first() == QueryIssue(code="bad", message="Bad value", path="a.b")
        report.add(issue("other", "Other", "c"))
        assert len(report.issues) == 2
        payload = report.as_dict()
        assert payload["ok"] is False
        assert payload["count"] == 2

    def test_extend_merge_and_of(self) -> None:
        left = QueryValidation.of([issue("a", "A")])
        right = QueryValidation().error("b", "B")
        left.merge(right)
        assert [entry.code for entry in left.issues] == ["a", "b"]

    def test_as_error(self) -> None:
        report = QueryValidation().error("bad", "Bad value", "query")
        error = report.as_error()
        assert error.code == "validation_failed"
        assert error.message == "Bad value"
        assert error.details["issues"] == [{"code": "bad", "message": "Bad value", "path": "query"}]
        empty = QueryValidation().as_error("custom")
        assert empty.code == "custom"
        assert empty.message == "Validation failed"


class TestQueryText:
    def test_accepts_valid(self) -> None:
        assert validate_query_text("a = 1 AND b IN (x, 2)") == ()

    def test_rejects_non_string(self) -> None:
        issues = validate_query_text(1)
        assert issues[0].code == CODE_INVALID_TYPE
        assert issues[0].path == "query"

    def test_rejects_blank(self) -> None:
        issues = validate_query_text("   ")
        assert issues[0].code == CODE_INVALID_QUERY

    def test_rejects_too_long(self) -> None:
        issues = validate_query_text("a" * (MAX_QUERY_LENGTH + 1))
        assert issues[0].code == CODE_TOO_LONG

    def test_surfaces_parse_error_position(self) -> None:
        issues = validate_query_text("status =", "filters[0]")
        assert len(issues) == 1
        assert issues[0].code == "expected_value"
        assert issues[0].position == 8
        assert issues[0].path == "filters[0]"
        assert issues[0].as_dict()["position"] == 8


class TestFieldNames:
    @pytest.mark.parametrize(
        ("value", "ok"),
        [("title", True), ("a.b_c", True), ("1x", False), (None, False), ("", False)],
    )
    def test_field_name(self, value: object, ok: bool) -> None:
        assert (validate_field_name(value) == ()) is ok

    def test_facet_fields(self) -> None:
        assert validate_facet_fields(["a", "b.c"]) == ()
        assert validate_facet_fields("a")[0].code == CODE_INVALID_TYPE
        issues = validate_facet_fields(["ok", "bad field"])
        assert issues[0].code == "invalid_field"
        assert issues[0].path == "facet_fields[1]"


class TestSavedSearch:
    def test_valid_payload(self) -> None:
        report = validate_saved_search_payload(
            {"name": "Web", "query": "tag = web", "pinned": True}
        )
        assert report.ok

    def test_requires_mapping(self) -> None:
        report = validate_saved_search_payload([])
        assert report.issues[0].code == CODE_INVALID_TYPE

    def test_missing_fields(self) -> None:
        report = validate_saved_search_payload({})
        assert [entry.code for entry in report.issues] == [
            CODE_MISSING_FIELD,
            CODE_MISSING_FIELD,
        ]
        assert report.issues[0].path == "saved_search.name"

    def test_unknown_field(self) -> None:
        report = validate_saved_search_payload({"name": "n", "query": "a = 1", "extra": True})
        assert report.issues[0].code == CODE_UNKNOWN_FIELD
        assert report.issues[0].path == "saved_search.extra"

    def test_bad_name(self) -> None:
        assert validate_saved_search_payload({"name": 1, "query": "a = 1"}).issues[0].code == (
            CODE_INVALID_TYPE
        )
        report = validate_saved_search_payload({"name": "   ", "query": "a = 1"})
        assert report.issues[0].code == CODE_INVALID_NAME

    def test_bad_query(self) -> None:
        report = validate_saved_search_payload({"name": "n", "query": "a ="})
        assert report.issues[0].code == "expected_value"

    def test_bad_pinned_and_id(self) -> None:
        report = validate_saved_search_payload(
            {"name": "n", "query": "a = 1", "pinned": "yes", "id": 0}
        )
        codes = [entry.code for entry in report.issues]
        assert codes == [CODE_INVALID_TYPE, "invalid_value"]

    def test_object_validation(self) -> None:
        assert validate_saved_search(SavedSearch(id=1, name="n", query="a = 1")) == ()
        assert validate_saved_search("nope")[0].code == CODE_INVALID_TYPE
        issues = validate_saved_search(SavedSearch(id=1, name="n", query="a = 1"))
        assert issues == ()
        pinned = SavedSearch(id=1, name="n", query="a = 1", pinned=True)
        assert pinned.pinned
        assert validate_saved_search(pinned) == ()

    def test_patch(self) -> None:
        assert validate_saved_search_patch({"name": "new"}).ok
        assert validate_saved_search_patch({}).issues[0].code == "invalid_value"
        assert validate_saved_search_patch([]).issues[0].code == CODE_INVALID_TYPE
        report = validate_saved_search_patch({"nope": 1})
        assert report.issues[0].code == CODE_UNKNOWN_FIELD
        assert validate_saved_search_patch({"name": 1}).issues[0].code == CODE_INVALID_TYPE
        assert validate_saved_search_patch({"query": "a ="}).issues[0].code == "expected_value"
        assert validate_saved_search_patch({"pinned": 1}).issues[0].code == CODE_INVALID_TYPE


class TestRecords:
    def test_valid_record(self) -> None:
        assert validate_record({"title": "x", "score": 1.5, "flag": True, "note": None}) == ()

    def test_record_errors(self) -> None:
        assert validate_record([])[0].code == CODE_INVALID_TYPE
        assert validate_record({1: "x"})[0].code == "invalid_record"  # type: ignore[dict-item]
        assert validate_record({"a": ["list"]})[0].code == "invalid_record"
        assert validate_record({"a": float("nan")})[0].code == "invalid_value"

    def test_records_sequence(self) -> None:
        assert validate_records([{"a": 1}, {}]) == ()
        assert validate_records("bad")[0].code == CODE_INVALID_TYPE
        assert validate_records([[]])[0].path == "records[0]"
        assert validate_records([{}] * (MAX_RECORDS + 1))[0].code == CODE_TOO_MANY

    def test_coerce_records(self) -> None:
        records = coerce_records([{"a": 1, "b": "x", "c": None, "d": True}])
        assert records == ({"a": 1, "b": "x", "c": None, "d": True},)
        with pytest.raises(QueryValidationError):
            coerce_records([{"a": ["bad"]}])
        with pytest.raises(QueryValidationError):
            coerce_records("bad")
        with pytest.raises(QueryValidationError):
            coerce_records([{"a": float("inf")}])

    def test_coerce_fields(self) -> None:
        assert coerce_fields([" a ", "b.c"]) == ("a", "b.c")
        with pytest.raises(QueryValidationError):
            coerce_fields("a")
        with pytest.raises(QueryValidationError):
            coerce_fields(["bad field"])


class TestVocabulary:
    def test_valid(self) -> None:
        report = validate_vocabulary({"status": ["open", "closed"], "tag": ["web"]})
        assert report.ok

    def test_errors(self) -> None:
        assert validate_vocabulary([]).issues[0].code == CODE_INVALID_TYPE
        report = validate_vocabulary({"bad field": ["x"]})
        assert report.issues[0].code == "invalid_field"
        report = validate_vocabulary({"tag": "web"})
        assert report.issues[0].code == CODE_INVALID_TYPE
        report = validate_vocabulary({"tag": [""]})
        assert report.issues[0].code == "invalid_value"
        report = validate_vocabulary({f"f{index}": [] for index in range(65)})
        assert report.issues[0].code == CODE_TOO_MANY
        report = validate_vocabulary({"tag": [f"v{index}" for index in range(501)]})
        assert report.issues[0].code == CODE_TOO_MANY


class TestLimits:
    @pytest.mark.parametrize(
        ("value", "ok"),
        [(1, True), (10, True), (0, False), (11, False), (True, False), ("5", False)],
    )
    def test_limit(self, value: object, ok: bool) -> None:
        assert (validate_limit(value, maximum=10) == ()) is ok

    def test_paths(self) -> None:
        issues = validate_limit(0, path="page_size", maximum=10)
        assert issues[0].path == "page_size"
        assert issues[0].message == "Limit must be between 1 and 10"


class TestHelpers:
    def test_first_issue_code(self) -> None:
        assert first_issue_code([]) == ""
        assert first_issue_code([issue("a", "A"), issue("b", "B")]) == "a"

    def test_join_paths(self) -> None:
        assert join_paths("a", "", "b.c") == "a.b.c"
        assert join_paths() == ""
