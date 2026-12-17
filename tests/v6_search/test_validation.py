"""Tests for structured search validation."""

from __future__ import annotations

import pytest

from redscribe.v6.search.types import IndexSnapshot, SearchDocument
from redscribe.v6.search.validation import (
    CODE_INVALID_CHECKSUM,
    CODE_INVALID_FIELD,
    CODE_INVALID_ID,
    CODE_INVALID_OPTIONS,
    CODE_INVALID_QUERY,
    CODE_INVALID_RANKING,
    CODE_INVALID_TAG,
    CODE_INVALID_TYPE,
    CODE_MISSING_FIELD,
    CODE_TOO_LONG,
    CODE_TOO_MANY,
    CODE_UNKNOWN_FIELD,
    SearchValidationError,
    document_issues,
    parse_analyzer_config,
    parse_document_input,
    parse_ranking_config,
    parse_snapshot,
    validate_analyzer_payload,
    validate_document,
    validate_document_payload,
    validate_query_text,
    validate_ranking_payload,
    validate_search_options,
    validate_snapshot_payload,
)


def valid_payload() -> dict[str, object]:
    return {
        "id": "n1",
        "title": "SQL injection",
        "body": "Prepared statements.",
        "tags": ["web", "sqli"],
        "fields": {"target": "example.com"},
    }


def codes(raw: object, path: str = "document") -> list[str]:
    return [issue.code for issue in validate_document_payload(raw, path).issues]


class TestDocumentPayload:
    def test_valid(self) -> None:
        report = validate_document_payload(valid_payload())
        assert report.ok
        assert report.issues == ()

    def test_non_mapping(self) -> None:
        assert codes(["nope"]) == [CODE_INVALID_TYPE]

    def test_missing_fields(self) -> None:
        result = codes({})
        assert CODE_MISSING_FIELD in result
        assert len(result) == 2

    def test_unknown_field(self) -> None:
        payload = {**valid_payload(), "extra": 1}
        assert CODE_UNKNOWN_FIELD in codes(payload)

    def test_metadata_rejected_by_default(self) -> None:
        payload = {**valid_payload(), "revision": 1}
        assert CODE_UNKNOWN_FIELD in codes(payload)
        report = validate_document_payload(payload, allow_metadata=True)
        assert report.ok

    def test_metadata_validated(self) -> None:
        payload = {**valid_payload(), "revision": 0, "sequence": "x"}
        report = validate_document_payload(payload, allow_metadata=True)
        assert not report.ok
        assert {issue.path for issue in report.issues} == {
            "document.revision",
            "document.sequence",
        }

    @pytest.mark.parametrize(
        ("update", "expected"),
        [
            ({"id": 5}, CODE_INVALID_TYPE),
            ({"id": ""}, CODE_INVALID_ID),
            ({"id": "bad id"}, CODE_INVALID_ID),
            ({"title": 5}, CODE_INVALID_TYPE),
            ({"title": "  "}, "invalid_value"),
            ({"title": "x" * 300}, CODE_TOO_LONG),
            ({"body": 5}, CODE_INVALID_TYPE),
            ({"body": "x" * 100_001}, CODE_TOO_LONG),
            ({"tags": "web"}, CODE_INVALID_TYPE),
            ({"tags": ["bad tag!"]}, CODE_INVALID_TAG),
            ({"tags": [5]}, CODE_INVALID_TYPE),
            ({"tags": ["t"] * 33}, CODE_TOO_MANY),
            ({"fields": []}, CODE_INVALID_TYPE),
            ({"fields": {"bad name!": "v"}}, CODE_INVALID_FIELD),
            ({"fields": {"ok": 5}}, CODE_INVALID_TYPE),
            ({"fields": {"ok": "x" * 9000}}, CODE_TOO_LONG),
            ({"fields": {f"f{i}": "v" for i in range(17)}}, CODE_TOO_MANY),
        ],
    )
    def test_invalid_entries(self, update: dict[str, object], expected: str) -> None:
        payload = {**valid_payload(), **update}
        assert expected in codes(payload)

    def test_document_issues_helper(self) -> None:
        assert document_issues(valid_payload()) == ()
        assert document_issues({})


class TestDocumentModel:
    def test_valid(self) -> None:
        document = SearchDocument(id="n1", title="T")
        assert validate_document(document).ok

    def test_wrong_type(self) -> None:
        assert validate_document({}).issues[0].code == CODE_INVALID_TYPE


class TestQueryText:
    def test_valid(self) -> None:
        assert validate_query_text("").ok
        assert validate_query_text('title:"sql injection" AND (a OR b)').ok

    def test_non_text(self) -> None:
        assert validate_query_text(5).issues[0].code == CODE_INVALID_TYPE

    def test_too_long(self) -> None:
        assert validate_query_text("x" * 600).issues[0].code == CODE_TOO_LONG

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ('"unterminated', "Unterminated"),
            ("(a", "Unbalanced opening"),
            ("a)", "Unbalanced closing"),
        ],
    )
    def test_structural_errors(self, text: str, message: str) -> None:
        issues = validate_query_text(text).issues
        assert issues[0].code == CODE_INVALID_QUERY
        assert message in issues[0].message


class TestRankingValidation:
    def test_valid(self) -> None:
        assert validate_ranking_payload({"k1": 2, "b": 0.5}).ok
        assert validate_ranking_payload({}).ok

    def test_non_mapping(self) -> None:
        assert validate_ranking_payload([]).issues[0].code == CODE_INVALID_TYPE

    def test_unknown_key(self) -> None:
        assert validate_ranking_payload({"gamma": 1}).issues[0].code == CODE_UNKNOWN_FIELD

    def test_bad_number_type(self) -> None:
        issues = validate_ranking_payload({"k1": "many"}).issues
        assert issues[0].code == CODE_INVALID_TYPE

    def test_invalid_value(self) -> None:
        assert validate_ranking_payload({"b": 2}).issues[0].code == CODE_INVALID_RANKING


class TestAnalyzerValidation:
    def test_valid(self) -> None:
        assert validate_analyzer_payload({"stem": False}).ok

    def test_non_mapping(self) -> None:
        assert validate_analyzer_payload("x").issues[0].code == CODE_INVALID_TYPE

    def test_unknown_key(self) -> None:
        assert validate_analyzer_payload({"lang": "en"}).issues[0].code == CODE_UNKNOWN_FIELD


class TestSearchOptions:
    def test_valid(self) -> None:
        assert validate_search_options(
            {
                "limit": 5,
                "facet_kinds": ["tag", "field"],
                "snippet_length": 80,
                "snippet_field": "title",
                "ranking": {"k1": 1.5},
            }
        ).ok

    @pytest.mark.parametrize(
        "raw",
        [
            {"limit": 0},
            {"limit": 101},
            {"limit": True},
            {"snippet_length": 2},
            {"snippet_length": 999},
            {"snippet_field": ""},
            {"facet_kinds": "tag"},
            {"facet_kinds": ["nope"]},
            {"ranking": {"b": 4}},
            {"unknown": 1},
        ],
    )
    def test_invalid(self, raw: dict[str, object]) -> None:
        assert not validate_search_options(raw).ok

    def test_non_mapping(self) -> None:
        assert validate_search_options(5).issues[0].code == CODE_INVALID_TYPE

    def test_invalid_facet_kind_code(self) -> None:
        issues = validate_search_options({"facet_kinds": ["nope"]}).issues
        assert issues[0].code == CODE_INVALID_OPTIONS


class TestSnapshotValidation:
    def snapshot_payload(self) -> dict[str, object]:
        document = SearchDocument(id="n1", title="T", revision=1, sequence=1)
        snapshot = IndexSnapshot(revision=1, documents=(document,))
        return snapshot.as_dict()

    def test_valid(self) -> None:
        assert validate_snapshot_payload(self.snapshot_payload()).ok

    def test_non_mapping(self) -> None:
        assert validate_snapshot_payload([]).issues[0].code == CODE_INVALID_TYPE

    def test_missing_revision(self) -> None:
        payload = self.snapshot_payload()
        del payload["revision"]
        assert validate_snapshot_payload(payload).issues[0].code == CODE_MISSING_FIELD

    @pytest.mark.parametrize("revision", [-1, True, "1"])
    def test_bad_revision(self, revision: object) -> None:
        payload = {**self.snapshot_payload(), "revision": revision}
        assert not validate_snapshot_payload(payload).ok

    def test_documents_must_be_sequence(self) -> None:
        payload = {**self.snapshot_payload(), "documents": "x"}
        assert validate_snapshot_payload(payload).issues[0].code == CODE_INVALID_TYPE

    def test_duplicate_ids(self) -> None:
        document = SearchDocument(id="n1", title="T", revision=1, sequence=1)
        payload = {
            "revision": 2,
            "documents": [document.as_dict(), {**document.as_dict(), "sequence": 2}],
        }
        assert CODE_INVALID_ID in [
            issue.code for issue in validate_snapshot_payload(payload).issues
        ]

    def test_bad_checksum(self) -> None:
        payload = {**self.snapshot_payload(), "checksum": "xyz"}
        assert validate_snapshot_payload(payload).issues[0].code == CODE_INVALID_CHECKSUM

    def test_bad_document(self) -> None:
        payload = {**self.snapshot_payload(), "documents": [{"id": "n1"}]}
        assert not validate_snapshot_payload(payload).ok


class TestParseHelpers:
    def test_parse_document_input(self) -> None:
        parsed = parse_document_input(valid_payload())
        assert parsed.id == "n1"
        assert parsed.tags == ("sqli", "web")

    def test_parse_document_input_failure(self) -> None:
        with pytest.raises(SearchValidationError) as info:
            parse_document_input({"id": "n1"})
        assert info.value.codes
        assert info.value.as_issue_dicts()[0]["code"] == CODE_MISSING_FIELD

    def test_parse_ranking_defaults(self) -> None:
        assert parse_ranking_config(None).k1 == 1.2
        assert parse_ranking_config({"k1": 2}).k1 == 2.0
        with pytest.raises(SearchValidationError):
            parse_ranking_config({"b": 3})

    def test_parse_analyzer_defaults(self) -> None:
        assert parse_analyzer_config(None).stem is True
        assert parse_analyzer_config({"stem": False}).stem is False
        with pytest.raises(SearchValidationError):
            parse_analyzer_config({"max_length": 999})

    def test_parse_snapshot(self) -> None:
        document = SearchDocument(id="n1", title="T", revision=1, sequence=1)
        snapshot = IndexSnapshot(revision=1, documents=(document,))
        parsed = parse_snapshot(snapshot.as_dict())
        assert parsed == snapshot

    def test_parse_snapshot_failure(self) -> None:
        document = SearchDocument(id="n1", title="T", revision=1, sequence=1)
        snapshot = IndexSnapshot(revision=1, documents=(document,))
        payload = {**snapshot.as_dict(), "checksum": "0" * 64}
        with pytest.raises(SearchValidationError):
            parse_snapshot(payload)

    def test_parse_snapshot_non_mapping(self) -> None:
        with pytest.raises(SearchValidationError):
            parse_snapshot("nope")
