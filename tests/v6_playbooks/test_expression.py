"""Tests for the safe expression language and template interpolation."""

from __future__ import annotations

import pytest

from redscribe.v6.playbooks.expression import (
    Binary,
    Call,
    ExpressionError,
    Literal,
    Name,
    Unary,
    describe_node,
    evaluate,
    evaluate_condition,
    expression_names,
    interpolate,
    interpolate_checked,
    parse_expression,
    render_scalar,
    template_refs,
    tokenize,
    truthy,
    validate_expression,
    validate_template,
)
from redscribe.v6.playbooks.types import MAX_EXPRESSION_LENGTH


class TestTokenize:
    def test_lexes_all_token_kinds(self) -> None:
        tokens = tokenize("a and b >= 3.5 or f('x, y', 2)")
        kinds = [token.kind for token in tokens]
        assert kinds[0] == "name"
        assert "string" in kinds
        assert "number" in kinds
        assert "comma" in kinds
        assert kinds[-1] == "eof"

    def test_string_escapes(self) -> None:
        assert tokenize(r"'it\'s'")[0].value == "it's"
        assert tokenize(r'"a\\b"')[0].value == "a\\b"

    def test_rejects_unknown_character(self) -> None:
        with pytest.raises(ExpressionError, match="Unexpected character"):
            tokenize("a @ b")

    def test_rejects_unterminated_string(self) -> None:
        with pytest.raises(ExpressionError, match="Unterminated"):
            tokenize("'open")

    def test_rejects_oversized_expression(self) -> None:
        with pytest.raises(ExpressionError, match="exceeds"):
            tokenize("a" * (MAX_EXPRESSION_LENGTH + 1))

    def test_rejects_non_text(self) -> None:
        with pytest.raises(ExpressionError, match="must be text"):
            tokenize(3)  # type: ignore[arg-type]


class TestParser:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("1 + 2 * 3", "(1 + (2 * 3))"),
            ("(1 + 2) * 3", "((1 + 2) * 3)"),
            ("a or b and c", "(a or (b and c))"),
            ("not a and b", "(not a and b)"),
            ("a == 1", "(a == 1)"),
            ("a in b", "(a in b)"),
            ("-a + 1", "(- a + 1)"),
            ("defined(a)", "defined(a)"),
            ("length(a) == 2", "(length(a) == 2)"),
            ("true and false", "(true and false)"),
            ("null == x", "(null == x)"),
            ("'text'", "'text'"),
        ],
    )
    def test_shape(self, text: str, expected: str) -> None:
        assert describe_node(parse_expression(text)) == expected

    def test_ast_nodes_are_typed(self) -> None:
        node = parse_expression("a + 1")
        assert isinstance(node, Binary)
        assert isinstance(node.left, Name)
        assert isinstance(node.right, Literal)
        unary = parse_expression("not a")
        assert isinstance(unary, Unary)
        call = parse_expression("empty(a)")
        assert isinstance(call, Call)
        assert call.name == "empty"

    def test_rejects_empty(self) -> None:
        with pytest.raises(ExpressionError, match="empty"):
            parse_expression("   ")

    def test_rejects_trailing_tokens(self) -> None:
        with pytest.raises(ExpressionError, match="Unexpected token"):
            parse_expression("a b")

    def test_rejects_unknown_function(self) -> None:
        with pytest.raises(ExpressionError, match="Unknown function"):
            parse_expression("exec(a)")

    def test_rejects_unbalanced_parenthesis(self) -> None:
        with pytest.raises(ExpressionError):
            parse_expression("(a + 1")

    def test_rejects_keyword_operand(self) -> None:
        with pytest.raises(ExpressionError):
            parse_expression("a and and b")

    def test_depth_guard(self) -> None:
        with pytest.raises(ExpressionError, match="depth"):
            parse_expression("(" * 30 + "a" + ")" * 30)


class TestEvaluate:
    def test_arithmetic(self) -> None:
        values: dict[str, object] = {"a": 4, "b": 2}
        assert evaluate(parse_expression("a + b * 2"), values) == 8
        assert evaluate(parse_expression("a - b"), values) == 2
        assert evaluate(parse_expression("a / b"), values) == 2.0
        assert evaluate(parse_expression("-a"), values) == -4

    def test_arithmetic_rejects_non_numbers(self) -> None:
        with pytest.raises(ExpressionError, match="requires a number"):
            evaluate(parse_expression("a + 1"), {"a": "text"})
        with pytest.raises(ExpressionError, match="Division by zero"):
            evaluate(parse_expression("a / 0"), {"a": 1})

    def test_comparisons(self) -> None:
        values: dict[str, object] = {"n": 3, "s": "beta"}
        assert evaluate(parse_expression("n > 2"), values) is True
        assert evaluate(parse_expression("n <= 3"), values) is True
        assert evaluate(parse_expression("s == 'beta'"), values) is True
        assert evaluate(parse_expression("s != 'alpha'"), values) is True
        assert evaluate(parse_expression("s < 'gamma'"), values) is True

    def test_mismatched_comparison(self) -> None:
        with pytest.raises(ExpressionError, match="Cannot compare"):
            evaluate(parse_expression("a < b"), {"a": 1, "b": "two"})

    def test_membership(self) -> None:
        values: dict[str, object] = {"hosts": ["a", "b"], "text": "abc", "mapping": {"a": 1}}
        assert evaluate(parse_expression("'a' in hosts"), values) is True
        assert evaluate(parse_expression("'z' in hosts"), values) is False
        assert evaluate(parse_expression("'b' in text"), values) is True
        assert evaluate(parse_expression("'a' in mapping"), values) is True
        with pytest.raises(ExpressionError, match="requires a collection"):
            evaluate(parse_expression("'a' in n"), {"n": 3})

    def test_boolean_short_circuit(self) -> None:
        assert evaluate(parse_expression("false and missing"), {}) is False
        assert evaluate(parse_expression("true or missing"), {}) is True
        with pytest.raises(ExpressionError, match="Unknown variable"):
            evaluate(parse_expression("true and missing"), {})

    def test_boolean_returns_operand(self) -> None:
        assert evaluate(parse_expression("a or b"), {"a": "left", "b": "right"}) == "left"
        assert evaluate(parse_expression("a and b"), {"a": 1, "b": 2}) == 2

    def test_not(self) -> None:
        assert evaluate(parse_expression("not a"), {"a": False}) is True
        assert evaluate(parse_expression("not a"), {"a": [1]}) is False

    def test_negation_requires_number(self) -> None:
        with pytest.raises(ExpressionError, match="requires a number"):
            evaluate(parse_expression("-a"), {"a": "text"})

    def test_unknown_variable(self) -> None:
        with pytest.raises(ExpressionError, match="Unknown variable: mode"):
            evaluate(parse_expression("mode"), {})

    def test_functions(self) -> None:
        values: dict[str, object] = {"a": 1, "empty_list": [], "text": "abc"}
        assert evaluate(parse_expression("defined(a)"), values) is True
        assert evaluate(parse_expression("defined(missing)"), values) is False
        assert evaluate(parse_expression("empty(empty_list)"), values) is True
        assert evaluate(parse_expression("empty(a)"), values) is False
        assert evaluate(parse_expression("length(text)"), values) == 3

    def test_function_errors(self) -> None:
        with pytest.raises(ExpressionError, match="defined"):
            evaluate(parse_expression("defined(1)"), {})
        with pytest.raises(ExpressionError, match="empty"):
            evaluate(parse_expression("empty()"), {})
        with pytest.raises(ExpressionError, match="length"):
            evaluate(parse_expression("length(a)"), {"a": 3})
        with pytest.raises(ExpressionError, match="one argument"):
            evaluate(parse_expression("length(a, b)"), {"a": 1, "b": 2})

    def test_condition_truthiness(self) -> None:
        assert evaluate_condition("a", {"a": [1]}) is True
        assert evaluate_condition("a", {"a": ""}) is False
        assert evaluate_condition("1 + 1", {}) is True
        assert evaluate_condition("0", {}) is False

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (None, False),
            (False, False),
            (True, True),
            (0, False),
            (0.0, False),
            (2, True),
            ("", False),
            ("x", True),
            ([], False),
            ([0], True),
            ({}, False),
            ({"a": 1}, True),
        ],
    )
    def test_truthy(self, value: object, expected: bool) -> None:
        assert truthy(value) is expected


class TestNames:
    def test_names_are_collected_and_deduplicated(self) -> None:
        names = expression_names("a > 1 and (b == 'x' or a < 3) and defined(c)")
        assert names == ("a", "b", "c")

    def test_names_include_function_arguments(self) -> None:
        assert expression_names("length(items) > 0") == ("items",)

    def test_names_of_literal(self) -> None:
        assert expression_names("1 + 2") == ()


class TestValidateExpression:
    def test_valid(self) -> None:
        assert validate_expression("a > 1") == ()
        assert validate_expression("") == ()
        assert validate_expression("   ") == ()

    def test_syntax_error(self) -> None:
        issues = validate_expression("a >")
        assert issues[0].code == "invalid_expression"
        assert issues[0].path == "when"

    def test_unknown_names(self) -> None:
        issues = validate_expression("a > b", {"a"})
        assert len(issues) == 1
        assert issues[0].code == "unknown_variable"
        assert "b" in issues[0].message

    def test_known_names(self) -> None:
        assert validate_expression("a > b", {"a", "b"}) == ()

    def test_non_text(self) -> None:
        issues = validate_expression(3)
        assert issues[0].code == "invalid_expression"


class TestTemplates:
    def test_refs(self) -> None:
        assert template_refs("host {{ target }} port {{ port }} again {{ target }}") == (
            "target",
            "port",
        )
        assert template_refs("no refs") == ()

    def test_interpolate(self) -> None:
        values: dict[str, object] = {
            "name": "apollo",
            "count": 2,
            "flag": True,
            "missing": None,
            "items": [1, 2],
            "ratio": 1.5,
        }
        assert interpolate("{{name}}-{{ count }}", values) == "apollo-2"
        assert interpolate("{{ flag }} {{ missing }}", values) == "true "
        assert interpolate("{{ items }}", values) == "1, 2"
        assert interpolate("{{ ratio }}", values) == "1.5"
        assert interpolate("plain", values) == "plain"

    def test_interpolate_errors(self) -> None:
        with pytest.raises(ExpressionError, match="Unknown template variable"):
            interpolate("{{ nope }}", {})
        with pytest.raises(ExpressionError, match="unbalanced"):
            interpolate("{{ a", {"a": 1})
        with pytest.raises(ExpressionError, match="must be text"):
            interpolate(3, {})  # type: ignore[arg-type]

    def test_validate_template(self) -> None:
        assert validate_template("host {{ target }}", {"target"}) == ()
        assert validate_template("plain") == ()

    def test_validate_template_unknown(self) -> None:
        issues = validate_template("{{ nope }}", {"known"})
        assert issues[0].code == "unknown_template_ref"

    def test_validate_template_unbalanced_and_long(self) -> None:
        assert validate_template("{{ a")[0].code == "invalid_template"
        long_text = "x" * 2049
        assert validate_template(long_text)[0].code == "invalid_template"
        assert validate_template(3)[0].code == "invalid_template"

    def test_interpolate_checked(self) -> None:
        rendered, issues = interpolate_checked("host {{ target }}", {"target": "a"})
        assert rendered == "host a"
        assert issues == ()
        rendered, issues = interpolate_checked("host {{ target }}", {})
        assert rendered == ""
        assert issues[0].code == "unknown_template_ref"

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (None, ""),
            (True, "true"),
            (False, "false"),
            (3, "3"),
            (2.0, "2.0"),
            ("text", "text"),
            ([1, "a"], "1, a"),
            ((), ""),
        ],
    )
    def test_render_scalar(self, value: object, expected: str) -> None:
        assert render_scalar(value) == expected


class TestDescribe:
    def test_every_node_kind(self) -> None:
        assert describe_node(Literal(value=None)) == "null"
        assert describe_node(Literal(value=True)) == "true"
        assert describe_node(Literal(value=2)) == "2"
        assert describe_node(Name(identifier="a")) == "a"
        assert describe_node(Unary(operator="not", operand=Name(identifier="a"))) == "not a"
        assert (
            describe_node(
                Call(name="length", arguments=(Name(identifier="items"),)),
            )
            == "length(items)"
        )
        assert (
            describe_node(
                Binary(
                    operator="+",
                    left=Literal(value=1),
                    right=Literal(value=2),
                )
            )
            == "(1 + 2)"
        )
