"""Tests for the safe when-clause expression language."""

from __future__ import annotations

import pytest

from redscribe.v6.commands.when import (
    WhenAnd,
    WhenComparison,
    WhenField,
    WhenLiteral,
    WhenNot,
    WhenOr,
    WhenSyntaxError,
    collect_fields,
    context_from_pairs,
    describe_when,
    evaluate_when,
    parse_when,
    resolve_field,
    tokenize_when,
    truthy,
    validate_when,
)


class TestTokenize:
    def test_simple(self) -> None:
        tokens = tokenize_when("editor.mode == 'vim'")
        assert [token.kind for token in tokens] == [
            "ident",
            "dot",
            "ident",
            "eq",
            "string",
            "end",
        ]

    def test_operators(self) -> None:
        kinds = [token.kind for token in tokenize_when("a && b || !c != d")]
        assert kinds == [
            "ident",
            "and",
            "ident",
            "or",
            "not",
            "ident",
            "ne",
            "ident",
            "end",
        ]

    def test_literals(self) -> None:
        tokens = tokenize_when("true false null 42 4.5 -3")
        assert [token.value for token in tokens[:-1]] == [True, False, None, 42, 4.5, -3]

    def test_unterminated_string(self) -> None:
        with pytest.raises(WhenSyntaxError, match="Unterminated string"):
            tokenize_when("a == 'oops")

    def test_unexpected_character(self) -> None:
        with pytest.raises(WhenSyntaxError, match="Unexpected character"):
            tokenize_when("a == @")

    def test_non_text(self) -> None:
        with pytest.raises(WhenSyntaxError, match="must be text"):
            tokenize_when(None)  # type: ignore[arg-type]


class TestParse:
    def test_empty_is_always(self) -> None:
        assert parse_when("") == WhenLiteral(True)
        assert parse_when("   ") == WhenLiteral(True)

    def test_field(self) -> None:
        assert parse_when("editor") == WhenField(path=("editor",))

    def test_dotted_field(self) -> None:
        assert parse_when("editor.mode") == WhenField(path=("editor", "mode"))

    def test_comparison(self) -> None:
        assert parse_when("mode == 'vim'") == WhenComparison(
            path=("mode",),
            operator="==",
            value="vim",
        )

    def test_precedence_and_over_or(self) -> None:
        node = parse_when("a && b || c")
        assert isinstance(node, WhenOr)
        assert isinstance(node.left, WhenAnd)

    def test_not_binds_tighter(self) -> None:
        node = parse_when("!a && b")
        assert isinstance(node, WhenAnd)
        assert isinstance(node.left, WhenNot)

    def test_parentheses(self) -> None:
        node = parse_when("a && (b || c)")
        assert isinstance(node, WhenAnd)
        assert isinstance(node.right, WhenOr)

    def test_unbalanced(self) -> None:
        with pytest.raises(WhenSyntaxError, match="closing parenthesis"):
            parse_when("(a && b")

    def test_trailing(self) -> None:
        with pytest.raises(WhenSyntaxError, match="trailing"):
            parse_when("a b")

    def test_missing_operand(self) -> None:
        with pytest.raises(WhenSyntaxError, match="Expected"):
            parse_when("&&")
        with pytest.raises(WhenSyntaxError, match="Expected"):
            parse_when("a ==")

    def test_unexpected_rparen(self) -> None:
        with pytest.raises(WhenSyntaxError, match="Unexpected"):
            parse_when(")")

    def test_too_long(self) -> None:
        with pytest.raises(WhenSyntaxError, match="exceeds"):
            parse_when("a " * 200)

    def test_position_reported(self) -> None:
        with pytest.raises(WhenSyntaxError) as info:
            parse_when("a && )")
        assert info.value.position > 0
        assert info.value.as_issue("when").path == "when"


class TestEvaluate:
    def test_literal(self) -> None:
        assert evaluate_when(parse_when("")) is True
        assert evaluate_when(WhenLiteral(False)) is False

    def test_field_truthiness(self) -> None:
        assert evaluate_when("editor", {"editor": True})
        assert evaluate_when("editor", {"editor": "vim"})
        assert not evaluate_when("editor", {"editor": False})
        assert not evaluate_when("editor", {"editor": ""})
        assert not evaluate_when("editor", {"editor": 0})
        assert not evaluate_when("editor", {})

    def test_comparison(self) -> None:
        assert evaluate_when("mode == 'vim'", {"mode": "vim"})
        assert not evaluate_when("mode == 'vim'", {"mode": "emacs"})
        assert evaluate_when("mode != 'vim'", {"mode": "emacs"})
        assert evaluate_when("count == 3", {"count": 3})
        assert evaluate_when("flag == true", {"flag": True})

    def test_strict_boolean_numbers(self) -> None:
        assert not evaluate_when("flag == 1", {"flag": True})
        assert not evaluate_when("count == true", {"count": 1})

    def test_dotted_context(self) -> None:
        context = {"editor": {"mode": "vim", "focused": True}}
        assert evaluate_when("editor.mode == 'vim'", context)
        assert evaluate_when("editor.focused", context)
        assert not evaluate_when("editor.missing", context)

    def test_boolean_operators(self) -> None:
        context = {"a": True, "b": False}
        assert evaluate_when("a && !b", context)
        assert evaluate_when("a || b", context)
        assert not evaluate_when("a && b", context)
        assert evaluate_when("!(!a || b)", context)

    def test_short_circuit(self) -> None:
        assert not evaluate_when("missing && missing.deeper == 1", {})

    def test_raw_text_accepted(self) -> None:
        assert evaluate_when("mode == 'vim'", {"mode": "vim"})

    def test_none_context(self) -> None:
        assert not evaluate_when("editor")


class TestHelpers:
    def test_truthy(self) -> None:
        assert truthy(1)
        assert truthy("x")
        assert truthy([0])
        assert not truthy(None)
        assert not truthy(False)
        assert not truthy(0)
        assert not truthy([])

    def test_resolve_field(self) -> None:
        context = {"a": {"b": 3}}
        assert resolve_field(context, ("a", "b")) == 3
        assert resolve_field(context, ("a", "missing")) is None
        assert resolve_field(context, ("a", "b", "c")) is None

    def test_describe_when(self) -> None:
        assert describe_when("") == "true"
        assert describe_when("editor.mode") == "editor.mode"
        assert describe_when("mode == 'vim'") == 'mode == "vim"'
        assert describe_when("!a") == "!(a)"
        assert describe_when("a && b") == "(a && b)"
        assert describe_when("a || b") == "(a || b)"

    def test_collect_fields(self) -> None:
        assert collect_fields("a.b == 1 && c || !d") == ("a.b", "c", "d")

    def test_context_from_pairs(self) -> None:
        context = context_from_pairs({"a": 1}, b=2)
        assert context == {"a": 1, "b": 2}


class TestValidation:
    @pytest.mark.parametrize("text", ["", "a", "a && b", "mode == 'vim'", "!(a || b.c)"])
    def test_valid(self, text: str) -> None:
        assert validate_when(text) == ()

    @pytest.mark.parametrize("text", ["(", "a ==", "a @ b", "a b"])
    def test_invalid(self, text: str) -> None:
        issues = validate_when(text)
        assert len(issues) == 1
        assert issues[0].path == "when"

    def test_non_text(self) -> None:
        assert validate_when(3)[0].code == "invalid_when"

    def test_custom_path(self) -> None:
        assert validate_when("(", "command.when")[0].path == "command.when"
