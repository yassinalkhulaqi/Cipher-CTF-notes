"""Tests for redaction rules and the span-reporting engine."""

from __future__ import annotations

import pytest

from redscribe.v6.security.redaction import (
    DEFAULT_REDACTION_RULES,
    RedactionPolicy,
    RedactionRule,
    make_preview,
    merge_policies,
    policy_from_rules,
    redact_fields,
    redact_text,
    redact_value,
    span_signature,
    validate_redaction_rules,
)

AWS_KEY = "AKIAIOSFODNN7EXAMPLE"
JWT = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"
    ".eyJzdWIiOiIxMjM0NTY3ODkwIn0"
    ".dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"
)


class TestRedactionRule:
    def test_valid_rule(self) -> None:
        rule = RedactionRule(id="api.key", pattern=r"key=(\w+)", group=1)
        assert rule.matches("key=abc123 key=def456") == ((4, 10), (15, 21))
        assert rule.as_dict()["group"] == 1

    def test_missing_group_falls_back(self) -> None:
        rule = RedactionRule(id="token.rule", pattern=r"tok-\d+", group=5)
        assert rule.matches("tok-123") == ((0, 7),)

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"id": "", "pattern": "x"},
            {"id": "Bad Id", "pattern": "x"},
            {"id": "bad.regex", "pattern": "("},
            {"id": "bad.group", "pattern": "x", "group": -1},
        ],
    )
    def test_invalid_rules(self, kwargs: dict[str, object]) -> None:
        with pytest.raises(ValueError):
            RedactionRule(**kwargs)  # type: ignore[arg-type]


class TestRedaction:
    def test_default_rules_cover_common_secrets(self) -> None:
        text = (
            f"password=hunter2hunter2 bearer abcdefghijklmnop "
            f"aws={AWS_KEY} jwt={JWT} code=ABCD-EFGH-JKLM-NPQR"
        )
        result = redact_text(text)
        for secret in ("hunter2hunter2", "abcdefghijklmnop", AWS_KEY, JWT, "ABCD-EFGH-JKLM-NPQR"):
            assert secret not in result.text
        assert result.replacements >= 5
        assert "[redacted]" in result.text
        assert sum(result.counts.values()) == result.replacements

    def test_spans_match_replacements(self) -> None:
        text = f"before {AWS_KEY} after"
        result = redact_text(text)
        assert len(result.spans) == 1
        span = result.spans[0]
        assert text[span.start : span.end] == AWS_KEY
        assert span.rule_id == "aws.key"
        assert span.original_length == len(AWS_KEY)
        assert result.text == f"before {span.replacement} after"

    def test_overlap_resolution_prefers_declaration_order(self) -> None:
        text = "token=abcdef1234567890"
        first = RedactionRule(id="a.first", pattern=r"token=([a-z0-9]+)", group=1)
        second = RedactionRule(id="b.second", pattern=r"([a-z0-9]{10,})", group=1)
        result = redact_text(text, (first, second))
        assert [span.rule_id for span in result.spans] == ["a.first"]
        assert result.text == "token=[redacted]"
        reversed_result = redact_text(text, (second, first))
        assert [span.rule_id for span in reversed_result.spans] == ["b.second"]

    def test_adjacent_matches_are_kept(self) -> None:
        rule = RedactionRule(id="digit.run", pattern=r"\d+")
        result = redact_text("12ab34", (rule,))
        assert [span.rule_id for span in result.spans] == ["digit.run", "digit.run"]
        assert result.text == "[redacted]ab[redacted]"

    def test_no_matches(self) -> None:
        result = redact_text("nothing sensitive here")
        assert result.text == "nothing sensitive here"
        assert not result.changed
        assert result.as_dict()["replacements"] == 0

    def test_custom_fallback_is_used(self) -> None:
        rule = RedactionRule(id="custom.rule", pattern=r"secret-\d+", replacement="")
        result = redact_text("secret-123", (rule,), fallback="<hidden>")
        assert result.text == "<hidden>"

    def test_rejects_bad_input(self) -> None:
        with pytest.raises(ValueError):
            redact_text(5)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            redact_text("x" * 300_000)

    def test_span_signature_is_deterministic(self) -> None:
        first = redact_text(f"key {AWS_KEY}")
        second = redact_text(f"key {AWS_KEY}")
        assert span_signature(first) == span_signature(second)
        assert span_signature(first) != span_signature(redact_text("clean text"))


class TestPolicy:
    def test_default_policy(self) -> None:
        policy = RedactionPolicy.default()
        assert "aws.key" in policy.ids()
        assert policy.rule("aws.key") is not None
        assert policy.rule("missing.rule") is None
        preview = policy.preview(f"token {AWS_KEY} and more")
        assert AWS_KEY not in preview
        assert policy.as_dict()["fallback"] == "[redacted]"

    def test_preview_truncates(self) -> None:
        policy = RedactionPolicy.default()
        preview = policy.preview("word " * 100, limit=30)
        assert len(preview) <= 30
        assert preview.endswith("…")

    def test_policy_rejects_duplicate_rules(self) -> None:
        rule = RedactionRule(id="dup.rule", pattern="x")
        with pytest.raises(ValueError):
            RedactionPolicy(rules=(rule, rule))

    def test_policy_rejects_blank_fallback(self) -> None:
        with pytest.raises(ValueError):
            RedactionPolicy(fallback="")

    def test_merge_policies_keeps_first_rule(self) -> None:
        first = RedactionPolicy(
            rules=(RedactionRule(id="shared.rule", pattern="a", replacement="<a>"),)
        )
        second = RedactionPolicy(
            rules=(
                RedactionRule(id="shared.rule", pattern="b", replacement="<b>"),
                RedactionRule(id="only.second", pattern="c"),
            ),
            fallback="<fallback>",
        )
        merged = merge_policies(first, second)
        assert merged.rule("shared.rule").pattern == "a"  # type: ignore[union-attr]
        assert merged.rule("only.second") is not None
        assert merged.fallback == "<fallback>"

    def test_policy_from_rules(self) -> None:
        policy = policy_from_rules((RedactionRule(id="single.rule", pattern="x"),))
        assert policy.ids() == ("single.rule",)

    def test_validate_duplicates(self) -> None:
        rule = RedactionRule(id="dup.rule", pattern="x")
        assert validate_redaction_rules((rule,)) == ()
        assert validate_redaction_rules((rule, rule)) == ("duplicate redaction rule id: dup.rule",)


class TestValueRedaction:
    def test_nested_values(self) -> None:
        value = {
            "outer": [f"token {AWS_KEY}", {"inner": "clean"}],
            "count": 3,
        }
        rendered = redact_value(value)
        assert isinstance(rendered, dict)
        assert AWS_KEY not in str(rendered)
        assert rendered["count"] == 3
        assert rendered["outer"][1]["inner"] == "clean"  # type: ignore[index]

    def test_depth_limit(self) -> None:
        value: object = "leaf"
        for _ in range(20):
            value = {"next": value}
        rendered = redact_value(value)
        assert isinstance(rendered, dict)

    def test_redact_fields_returns_dict(self) -> None:
        assert (
            redact_fields({"password": "password=hunter2hunter2"})["password"]
            == "password=[redacted]"
        )
        assert redact_fields({}) == {}


class TestPreview:
    def test_make_preview(self) -> None:
        preview = make_preview(f"line one\nkey {AWS_KEY}", limit=200)
        assert AWS_KEY not in preview.text
        assert "\n" not in preview.text
        assert not preview.truncated
        assert preview.original_length == len(f"line one\nkey {AWS_KEY}")

    def test_make_preview_truncates(self) -> None:
        preview = make_preview("x" * 400, limit=50)
        assert preview.truncated
        assert len(preview.text) == 50
        assert preview.as_dict()["truncated"] is True

    def test_default_rules_are_stable(self) -> None:
        ids = tuple(rule.id for rule in DEFAULT_REDACTION_RULES)
        assert ids == tuple(rule.id for rule in RedactionPolicy.default().rules)
