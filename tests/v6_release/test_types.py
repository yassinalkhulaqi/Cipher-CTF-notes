"""Tests for the release polish vocabulary and shared helpers."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from redscribe.v6.release.types import (
    API_VERSION,
    RELEASE_SECTIONS,
    BudgetOutcome,
    CompletionRule,
    EmptySurface,
    ErrorDomain,
    ErrorSeverity,
    FlagReason,
    IllustrationKind,
    Placement,
    RegressionVerdict,
    ReleaseSection,
    RetryPolicy,
    ServiceEvent,
    SkeletonKind,
    TourStatus,
    as_float,
    as_int,
    canonical_json,
    checksum,
    is_error_code,
    is_machine_key,
    is_semantic_version,
    parse_member,
    ratio,
    require_bool,
    require_int,
    require_key,
    require_ref_key,
    require_text,
    slugify,
    title_case,
    to_jsonable,
    truncate_text,
    unique_tuple,
)


class TestScalarHelpers:
    def test_as_int(self) -> None:
        assert as_int(3) == 3
        assert as_int(" 4 ") == 4
        assert as_int(2.9) == 2
        assert as_int(True) == 1
        assert as_int(None, 7) == 7
        assert as_int("nope", 5) == 5
        assert as_int([], 1) == 1

    def test_as_float(self) -> None:
        assert as_float(1) == 1.0
        assert as_float("2.5") == 2.5
        assert as_float(False) == 0.0
        assert as_float(None, 0.5) == 0.5
        assert as_float("bad", 1.5) == 1.5

    def test_ratio(self) -> None:
        assert ratio(1, 4) == 0.25
        assert ratio(0, 0) == 0.0
        assert ratio(3, 0) == 3.0

    def test_require_text(self) -> None:
        assert require_text("  hello ", "label", 10) == "hello"
        with pytest.raises(ValueError, match="must be text"):
            require_text(1, "label", 10)
        with pytest.raises(ValueError, match="cannot be blank"):
            require_text("   ", "label", 10)
        with pytest.raises(ValueError, match="exceeds"):
            require_text("abcdef", "label", 3)

    def test_require_key(self) -> None:
        assert require_key("First-Run", "id") == "first-run"
        with pytest.raises(ValueError):
            require_key("1bad", "id")
        with pytest.raises(ValueError):
            require_key("has space", "id")

    def test_require_ref_key(self) -> None:
        assert require_ref_key("note.Create", "command") == "note.create"
        assert require_ref_key("a.b-c_d", "command") == "a.b-c_d"
        with pytest.raises(ValueError):
            require_ref_key("note..create", "command")
        with pytest.raises(ValueError):
            require_ref_key(".leading", "command")

    def test_require_int(self) -> None:
        assert require_int(3, "n", minimum=1, maximum=5) == 3
        for bad in (True, 1.5, "3"):
            with pytest.raises(ValueError, match="must be an integer"):
                require_int(bad, "n")
        with pytest.raises(ValueError, match="at least"):
            require_int(0, "n", minimum=1)
        with pytest.raises(ValueError, match="at most"):
            require_int(6, "n", maximum=5)

    def test_require_bool(self) -> None:
        assert require_bool(False, "flag") is False
        with pytest.raises(ValueError, match="boolean"):
            require_bool(1, "flag")

    def test_predicates(self) -> None:
        assert is_error_code("validation.invalid_value")
        assert not is_error_code("Validation")
        assert not is_error_code("nodot")
        assert is_machine_key("first-run")
        assert not is_machine_key("First Run")
        assert is_semantic_version("6.0.0")
        assert is_semantic_version("6.1.0-rc.1")
        assert not is_semantic_version("6.0")

    def test_text_helpers(self) -> None:
        assert slugify("  Hello, World!  ") == "hello-world"
        assert title_case("rollout-percentage") == "Rollout Percentage"
        assert truncate_text("abcdef", 4) == "abc…"
        assert truncate_text("abc", 4) == "abc"
        assert truncate_text("abc", 0) == ""
        assert unique_tuple(["a", "b", "a"]) == ("a", "b")


class TestJsonHelpers:
    def test_canonical_json_sorts_keys(self) -> None:
        assert canonical_json({"b": 1, "a": 2}) == '{"a":2,"b":1}'
        assert canonical_json([1, "x", None]) == '[1,"x",null]'

    def test_canonical_json_normalizes_enums_and_sets(self) -> None:
        assert canonical_json(ErrorDomain.FLAGS) == '"flags"'
        assert canonical_json({"b", "a"}) == '["a","b"]'

    def test_to_jsonable_supports_as_dict(self) -> None:
        event = ServiceEvent(sequence=1, topic="T", revision=2)
        assert to_jsonable(event) == event.as_dict()

    def test_checksum_is_stable(self) -> None:
        assert checksum({"a": 1}) == checksum({"a": 1})
        assert checksum({"a": 1}) != checksum({"a": 2})
        assert len(checksum("x")) == 64


class TestEnums:
    @pytest.mark.parametrize(
        ("enum_type", "raw", "expected"),
        [
            (ErrorDomain, "FLAGS", ErrorDomain.FLAGS),
            (ErrorSeverity, "Critical", ErrorSeverity.CRITICAL),
            (RetryPolicy, "backoff", RetryPolicy.BACKOFF),
            (FlagReason, "rollout_full", FlagReason.ROLLOUT_FULL),
            (TourStatus, "in_progress", TourStatus.IN_PROGRESS),
            (Placement, "Bottom", Placement.BOTTOM),
            (CompletionRule, "interact", CompletionRule.INTERACT),
            (EmptySurface, "Graph", EmptySurface.GRAPH),
            (IllustrationKind, "outline", IllustrationKind.OUTLINE),
            (SkeletonKind, "card", SkeletonKind.CARD),
            (ReleaseSection, "Security", ReleaseSection.SECURITY),
            (BudgetOutcome, "warn", BudgetOutcome.WARN),
            (RegressionVerdict, "regressed", RegressionVerdict.REGRESSED),
        ],
    )
    def test_parse(self, enum_type: type, raw: str, expected: object) -> None:
        assert parse_member(enum_type, raw, "value") is expected

    def test_parse_passthrough(self) -> None:
        assert ErrorSeverity.parse(ErrorSeverity.INFO) is ErrorSeverity.INFO

    def test_parse_rejects_unknown(self) -> None:
        with pytest.raises(ValueError, match="Unknown"):
            ErrorDomain.parse("nope")
        with pytest.raises(ValueError, match="must be a string"):
            ErrorDomain.parse(3)  # type: ignore[arg-type]

    def test_severity_ordering(self) -> None:
        assert ErrorSeverity.CRITICAL.rank > ErrorSeverity.ERROR.rank
        assert ErrorSeverity.ERROR.dominates("warning")
        assert not ErrorSeverity.INFO.dominates(ErrorSeverity.WARNING)

    def test_retry_policy(self) -> None:
        assert not RetryPolicy.NONE.retryable
        assert RetryPolicy.BACKOFF.retryable
        assert "retry" in RetryPolicy.BACKOFF.hint.lower()

    def test_flag_reason_explanations(self) -> None:
        for reason in FlagReason:
            assert reason.explanation
            assert reason.as_dict() == reason.value

    def test_release_sections_order(self) -> None:
        assert RELEASE_SECTIONS == (
            ReleaseSection.ADDED,
            ReleaseSection.CHANGED,
            ReleaseSection.FIXED,
            ReleaseSection.SECURITY,
        )
        assert [section.position for section in RELEASE_SECTIONS] == [0, 1, 2, 3]
        assert ReleaseSection.ADDED.heading == "Added"

    def test_completion_rule(self) -> None:
        assert CompletionRule.INTERACT.requires_interaction
        assert not CompletionRule.ACKNOWLEDGE.requires_interaction


class TestServiceEvent:
    def test_construction(self) -> None:
        event = ServiceEvent(sequence=1, topic=" Tour.Started ", revision=2)
        assert event.topic == "tour.started"
        assert event.fields == {}

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"sequence": 0, "topic": "a", "revision": 1}, "sequence"),
            ({"sequence": 1, "topic": "a", "revision": 0}, "revision"),
            ({"sequence": 1, "topic": "  ", "revision": 1}, "topic"),
            ({"sequence": 1, "topic": "a", "revision": 1, "fields": []}, "fields"),
        ],
    )
    def test_invalid(self, kwargs: dict[str, object], match: str) -> None:
        with pytest.raises(ValueError, match=match):
            ServiceEvent(**kwargs)  # type: ignore[arg-type]

    def test_immutable(self) -> None:
        event = ServiceEvent(sequence=1, topic="a", revision=1, fields={"k": 1})
        with pytest.raises(FrozenInstanceError):
            event.topic = "b"  # type: ignore[misc]
        assert event.as_dict()["fields"] == {"k": 1}

    def test_as_dict(self) -> None:
        event = ServiceEvent(sequence=3, topic="notes.published", revision=4)
        assert event.as_dict() == {
            "sequence": 3,
            "topic": "notes.published",
            "revision": 4,
            "fields": {},
        }

    def test_api_version(self) -> None:
        assert API_VERSION == "6.0"
