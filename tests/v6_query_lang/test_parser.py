"""Tests for the tokenizer and recursive-descent parser."""

from __future__ import annotations

import pytest

from redscribe.v6.query_lang.parser import (
    Parser,
    Tokenizer,
    normalize_query,
    parse_expression,
    parse_query,
    scan,
    tokenize,
    try_parse,
)
from redscribe.v6.query_lang.types import (
    MAX_QUERY_LENGTH,
    BooleanOp,
    BooleanOperator,
    Comparison,
    ComparisonOperator,
    Membership,
    Not,
    QueryParseError,
    TokenKind,
)

PARSE_CODES = {
    "empty": "empty_query",
    "too_long": "query_too_long",
    "unexpected_char": "unexpected_character",
    "unexpected_token": "unexpected_token",
    "unterminated": "unterminated_string",
    "invalid_escape": "invalid_escape",
    "invalid_number": "invalid_number",
    "expected_field": "expected_field",
    "expected_operator": "expected_operator",
    "expected_value": "expected_value",
    "empty_in": "empty_membership",
    "unbalanced": "unbalanced_parenthesis",
    "trailing": "trailing_input",
    "too_many": "too_many_terms",
    "too_deep": "too_deep",
}


def kinds(text: str) -> list[TokenKind]:
    return [token.kind for token in tokenize(text)]


class TestTokenizer:
    def test_positions(self) -> None:
        tokens = tokenize('status = "open"')
        assert [token.position for token in tokens] == [0, 7, 9, 15]
        assert [token.kind for token in tokens] == [
            TokenKind.IDENTIFIER,
            TokenKind.OPERATOR,
            TokenKind.STRING,
            TokenKind.EOF,
        ]
        assert tokens[2].value == "open"
        assert tokens[2].text == '"open"'
        assert tokens[2].end == 15
        assert tokens[-1].text == ""

    def test_all_token_kinds(self) -> None:
        text = 'a AND b OR NOT c IN (TRUE, false, 1, -2.5, "s", x) != ~ < <= > >='
        assert kinds(text) == [
            TokenKind.IDENTIFIER,
            TokenKind.AND,
            TokenKind.IDENTIFIER,
            TokenKind.OR,
            TokenKind.NOT,
            TokenKind.IDENTIFIER,
            TokenKind.IN,
            TokenKind.LPAREN,
            TokenKind.BOOLEAN,
            TokenKind.COMMA,
            TokenKind.BOOLEAN,
            TokenKind.COMMA,
            TokenKind.NUMBER,
            TokenKind.COMMA,
            TokenKind.NUMBER,
            TokenKind.COMMA,
            TokenKind.STRING,
            TokenKind.COMMA,
            TokenKind.IDENTIFIER,
            TokenKind.RPAREN,
            TokenKind.OPERATOR,
            TokenKind.OPERATOR,
            TokenKind.OPERATOR,
            TokenKind.OPERATOR,
            TokenKind.OPERATOR,
            TokenKind.OPERATOR,
            TokenKind.EOF,
        ]

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("true", True),
            ("FALSE", False),
            ("True", True),
        ],
    )
    def test_boolean_values(self, text: str, expected: bool) -> None:
        token = tokenize(text)[0]
        assert token.kind is TokenKind.BOOLEAN
        assert token.value is expected

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("12", 12),
            ("-4", -4),
            ("3.5", 3.5),
            ("-0.25", -0.25),
        ],
    )
    def test_number_values(self, text: str, expected: float) -> None:
        token = tokenize(text)[0]
        assert token.kind is TokenKind.NUMBER
        assert token.value == expected

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ('"plain"', "plain"),
            ("'single'", "single"),
            ('"a\\"b"', 'a"b'),
            ("'it\\'s'", "it's"),
            ('"line\\nbreak"', "line\nbreak"),
            ('"tab\\there"', "tab\there"),
            ('"back\\\\slash"', "back\\slash"),
            ('"zero\\0"', "zero\0"),
        ],
    )
    def test_string_values(self, text: str, expected: str) -> None:
        token = tokenize(text)[0]
        assert token.kind is TokenKind.STRING
        assert token.value == expected

    def test_keywords_are_case_insensitive(self) -> None:
        assert kinds("and AnD or Or not NoT in In") == [
            TokenKind.AND,
            TokenKind.AND,
            TokenKind.OR,
            TokenKind.OR,
            TokenKind.NOT,
            TokenKind.NOT,
            TokenKind.IN,
            TokenKind.IN,
            TokenKind.EOF,
        ]

    def test_dotted_identifier(self) -> None:
        token = tokenize("finding.severity")[0]
        assert token.kind is TokenKind.IDENTIFIER
        assert token.value == "finding.severity"

    def test_operator_longest_match(self) -> None:
        tokens = tokenize("!= >= <= = ~ > <")
        assert [token.text for token in tokens[:-1]] == ["!=", ">=", "<=", "=", "~", ">", "<"]

    @pytest.mark.parametrize(
        ("text", "code", "position"),
        [
            ("a @ b", PARSE_CODES["unexpected_char"], 2),
            ('"open', PARSE_CODES["unterminated"], 0),
            ('"bad \\q escape"', PARSE_CODES["invalid_escape"], 5),
            ("3.", PARSE_CODES["invalid_number"], 1),
            ("-", PARSE_CODES["unexpected_char"], 0),
            ("!", PARSE_CODES["unexpected_char"], 0),
        ],
    )
    def test_lexical_errors(self, text: str, code: str, position: int) -> None:
        with pytest.raises(QueryParseError) as caught:
            tokenize(text)
        assert caught.value.code == code
        assert caught.value.position == position

    def test_query_length_limit(self) -> None:
        with pytest.raises(QueryParseError) as caught:
            tokenize("a" * (MAX_QUERY_LENGTH + 1))
        assert caught.value.code == PARSE_CODES["too_long"]

    def test_tokenizer_rejects_non_string(self) -> None:
        with pytest.raises(ValueError):
            Tokenizer(1)  # type: ignore[arg-type]

    def test_scan_returns_partial_outcome(self) -> None:
        tokens, error = scan("a = 1")
        assert error is None
        assert tokens[-1].kind is TokenKind.EOF
        tokens, error = scan('"unterminated')
        assert tokens == ()
        assert error is not None
        assert error.code == PARSE_CODES["unterminated"]


class TestParserBasics:
    def test_simple_comparison(self) -> None:
        query = parse_query("status = open")
        assert isinstance(query.root, Comparison)
        assert query.root.field == "status"
        assert query.root.operator is ComparisonOperator.EQ
        assert query.root.value == "open"
        assert query.term_count == 1
        assert query.expression == "status = open"

    def test_numbers_and_booleans(self) -> None:
        root = parse_expression("score >= 3.5 AND archived = FALSE")
        assert isinstance(root, BooleanOp)
        first, second = root.operands
        assert isinstance(first, Comparison)
        assert first.operator is ComparisonOperator.GTE
        assert first.value == 3.5
        assert isinstance(second, Comparison)
        assert second.value is False

    def test_string_value(self) -> None:
        root = parse_expression('title ~ "sql injection"')
        assert isinstance(root, Comparison)
        assert root.operator is ComparisonOperator.CONTAINS
        assert root.value == "sql injection"

    def test_membership(self) -> None:
        root = parse_expression('tag IN ("web", crypto, 3)')
        assert isinstance(root, Membership)
        assert root.values == ("web", "crypto", 3)
        assert root.field == "tag"

    def test_not_in(self) -> None:
        root = parse_expression("NOT tag IN (web)")
        assert isinstance(root, Not)
        assert isinstance(root.operand, Membership)

    def test_precedence(self) -> None:
        root = parse_expression("a = 1 OR b = 2 AND c = 3")
        assert isinstance(root, BooleanOp)
        assert root.operator is BooleanOperator.OR
        assert isinstance(root.operands[0], Comparison)
        assert isinstance(root.operands[1], BooleanOp)
        assert root.operands[1].operator is BooleanOperator.AND

    def test_grouping_overrides_precedence(self) -> None:
        root = parse_expression("(a = 1 OR b = 2) AND c = 3")
        assert isinstance(root, BooleanOp)
        assert root.operator is BooleanOperator.AND
        first = root.operands[0]
        assert isinstance(first, BooleanOp)
        assert first.operator is BooleanOperator.OR

    def test_flattening(self) -> None:
        root = parse_expression("a = 1 AND b = 2 AND c = 3")
        assert isinstance(root, BooleanOp)
        assert len(root.operands) == 3

    def test_not_binds_tighter_than_and(self) -> None:
        root = parse_expression("NOT a = 1 AND b = 2")
        assert isinstance(root, BooleanOp)
        assert root.operator is BooleanOperator.AND
        assert isinstance(root.operands[0], Not)
        assert isinstance(root.operands[1], Comparison)

    def test_double_negation(self) -> None:
        root = parse_expression("NOT NOT a = 1")
        assert isinstance(root, Not)
        assert isinstance(root.operand, Not)

    def test_parse_expression_matches_query_root(self) -> None:
        assert parse_expression("a = 1") == parse_query("a = 1").root

    def test_parser_requires_eof(self) -> None:
        with pytest.raises(ValueError):
            Parser(tokens=tuple(tokenize("a = 1"))[:-1], expression="a = 1")

    def test_parse_query_rejects_non_string(self) -> None:
        with pytest.raises(QueryParseError):
            parse_query(1)  # type: ignore[arg-type]


class TestParserErrors:
    @pytest.mark.parametrize(
        ("text", "code", "position"),
        [
            ("", PARSE_CODES["empty"], 0),
            ("   ", PARSE_CODES["empty"], 0),
            ("= 1", PARSE_CODES["expected_field"], 0),
            ("AND a = 1", PARSE_CODES["expected_field"], 0),
            ("status", PARSE_CODES["expected_operator"], 6),
            ("status =", PARSE_CODES["expected_value"], 8),
            ("status = AND b = 1", PARSE_CODES["expected_value"], 9),
            ("a = 1)", PARSE_CODES["trailing"], 5),
            ("(a = 1", PARSE_CODES["unbalanced"], 6),
            ("a IN ()", PARSE_CODES["empty_in"], 6),
            ("a IN (1,)", PARSE_CODES["expected_value"], 8),
            ("a IN 1", PARSE_CODES["expected_value"], 5),
            ("a IN (1 2)", PARSE_CODES["unexpected_token"], 8),
            ("a = 1 AND", PARSE_CODES["expected_field"], 9),
            ("NOT", PARSE_CODES["expected_field"], 3),
        ],
    )
    def test_structured_errors(self, text: str, code: str, position: int) -> None:
        with pytest.raises(QueryParseError) as caught:
            parse_query(text)
        assert caught.value.code == code
        assert caught.value.position == position
        payload = caught.value.as_dict()
        assert payload["code"] == code
        assert payload["position"] == position

    def test_unbalanced_inside_group(self) -> None:
        with pytest.raises(QueryParseError) as caught:
            parse_query("((a = 1)")
        assert caught.value.code == PARSE_CODES["unbalanced"]

    def test_too_many_terms(self) -> None:
        text = " OR ".join(["a=1"] * 65)
        with pytest.raises(QueryParseError) as caught:
            parse_query(text)
        assert caught.value.code == PARSE_CODES["too_many"]
        assert caught.value.position > 0

    def test_too_deep(self) -> None:
        text = "(" * 33 + "a = 1" + ")" * 33
        with pytest.raises(QueryParseError) as caught:
            parse_query(text)
        assert caught.value.code == PARSE_CODES["too_deep"]
        assert caught.value.position == 32

    def test_in_too_many_values(self) -> None:
        values = ", ".join(str(index) for index in range(33))
        with pytest.raises(QueryParseError) as caught:
            parse_query(f"a IN ({values})")
        assert caught.value.code == PARSE_CODES["too_many"]

    def test_query_length_limit(self) -> None:
        with pytest.raises(QueryParseError) as caught:
            parse_query("a" * (MAX_QUERY_LENGTH + 1))
        assert caught.value.code == PARSE_CODES["too_long"]


class TestParseHelpers:
    def test_try_parse(self) -> None:
        outcome = try_parse("a = 1")
        assert outcome.ok
        assert outcome.query is not None
        failure = try_parse("a =")
        assert not failure.ok
        assert failure.error is not None
        assert failure.error.code == PARSE_CODES["expected_value"]

    def test_normalize_round_trip(self) -> None:
        cases = [
            "a = 1",
            "a=1",  # no whitespace is fine
            "tag IN (web, 'crypto')",
            "NOT (a = 1 OR b ~ x) AND c >= 2.5",
            "a = TRUE OR b = false",
        ]
        for text in cases:
            normalized = normalize_query(text)
            assert normalize_query(normalized) == normalized

    def test_normalize_canonicalizes_keywords(self) -> None:
        assert normalize_query("a in (1,2) and not b = true") == ("a IN (1, 2) AND NOT b = TRUE")

    def test_normalize_requires_valid_query(self) -> None:
        with pytest.raises(QueryParseError):
            normalize_query("a =")
