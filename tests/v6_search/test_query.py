"""Tests for the search query lexer and parser."""

from __future__ import annotations

import pytest

from redscribe.v6.search.analysis import Analyzer
from redscribe.v6.search.query import (
    QueryError,
    QueryParser,
    is_empty_query,
    lex_query,
    parse_query,
    parse_query_safe,
    query_field_names,
)
from redscribe.v6.search.types import (
    AndQuery,
    EmptyQuery,
    FieldQuery,
    NotQuery,
    OrQuery,
    PhraseQuery,
    PrefixQuery,
    TermQuery,
)


class TestLexer:
    def test_words_and_operators(self) -> None:
        tokens = lex_query("sql AND xss OR NOT nmap")
        assert [token.kind for token in tokens] == [
            "word",
            "and",
            "word",
            "or",
            "not",
            "word",
        ]
        assert [token.text for token in tokens] == ["sql", "AND", "xss", "OR", "NOT", "nmap"]

    def test_symbolic_operators(self) -> None:
        tokens = lex_query("a && b || !c -d")
        assert [token.kind for token in tokens] == [
            "word",
            "and",
            "word",
            "or",
            "not",
            "word",
            "not",
            "word",
        ]

    def test_phrase_and_parentheses(self) -> None:
        tokens = lex_query('title:"sql injection"')
        assert tokens[0].text == "title:"
        assert tokens[1].kind == "phrase"
        assert tokens[1].text == "sql injection"
        assert lex_query("(a)")[0].kind == "lparen"

    def test_positions(self) -> None:
        tokens = lex_query("ab cd")
        assert [token.position for token in tokens] == [0, 3]

    def test_hyphen_inside_word_is_kept(self) -> None:
        tokens = lex_query("kebab-case")
        assert tokens[0].text == "kebab-case"

    def test_unterminated_phrase(self) -> None:
        with pytest.raises(QueryError, match="Unterminated phrase"):
            lex_query('"oops')

    def test_non_text(self) -> None:
        with pytest.raises(QueryError):
            lex_query(5)  # type: ignore[arg-type]

    def test_too_long(self) -> None:
        with pytest.raises(QueryError, match="exceeds"):
            lex_query("x" * 600)


class TestParser:
    def test_empty(self) -> None:
        assert isinstance(parse_query(""), EmptyQuery)
        assert isinstance(parse_query("   "), EmptyQuery)

    def test_single_term(self) -> None:
        assert parse_query("SQL") == TermQuery("sql")

    def test_implicit_and(self) -> None:
        assert parse_query("sql injection") == AndQuery((TermQuery("sql"), TermQuery("injection")))

    def test_explicit_and(self) -> None:
        assert parse_query("sql AND injection") == AndQuery(
            (TermQuery("sql"), TermQuery("injection"))
        )

    def test_or_binds_looser_than_and(self) -> None:
        tree = parse_query("sql OR xss AND nmap")
        assert isinstance(tree, OrQuery)
        assert isinstance(tree.children[1], AndQuery)

    def test_parentheses_override_precedence(self) -> None:
        tree = parse_query("(sql OR xss) AND nmap")
        assert isinstance(tree, AndQuery)
        assert isinstance(tree.children[0], OrQuery)

    def test_not_binds_tighter(self) -> None:
        tree = parse_query("NOT sql AND xss")
        assert isinstance(tree, AndQuery)
        assert isinstance(tree.children[0], NotQuery)

    def test_double_negation(self) -> None:
        tree = parse_query("NOT NOT sql")
        assert isinstance(tree, NotQuery)
        assert isinstance(tree.child, NotQuery)

    def test_phrase_is_analyzed(self) -> None:
        tree = parse_query('"prepared statements"')
        assert tree == PhraseQuery(("prepared", "statement"))

    def test_phrase_with_stop_words(self) -> None:
        tree = parse_query('"the sql"')
        assert tree == PhraseQuery(("sql",))

    def test_stop_word_only_is_empty(self) -> None:
        assert isinstance(parse_query("the"), EmptyQuery)
        assert isinstance(parse_query('"the of"'), EmptyQuery)

    def test_prefix(self) -> None:
        assert parse_query("sec*") == PrefixQuery("sec")

    def test_prefix_of_stop_word_stays_a_prefix(self) -> None:
        assert parse_query("the*") == PrefixQuery("the")

    def test_field_scope(self) -> None:
        assert parse_query("title:sql") == FieldQuery("title", TermQuery("sql"))

    def test_field_scope_alias(self) -> None:
        assert parse_query("tag:web") == FieldQuery("tags", TermQuery("web"))
        assert parse_query("text:web") == FieldQuery("body", TermQuery("web"))

    def test_field_scope_group(self) -> None:
        tree = parse_query("title:(sql OR xss)")
        assert isinstance(tree, FieldQuery)
        assert isinstance(tree.child, OrQuery)

    def test_field_scope_phrase_and_prefix(self) -> None:
        assert parse_query('title:"sql injection"') == FieldQuery(
            "title", PhraseQuery(("sql", "injection"))
        )
        assert parse_query("title:sql*") == FieldQuery("title", PrefixQuery("sql"))

    def test_custom_field(self) -> None:
        assert parse_query("target_host:example") == FieldQuery("target_host", TermQuery("example"))

    def test_invalid_field(self) -> None:
        with pytest.raises(QueryError, match="Field"):
            parse_query("bad field!:x")

    def test_identifier_splits_into_and(self) -> None:
        tree = parse_query("snake_case")
        assert isinstance(tree, AndQuery)
        assert tree.children == (TermQuery("snake"), TermQuery("case"))

    def test_not_prefix(self) -> None:
        assert parse_query("-web") == NotQuery(TermQuery("web"))

    @pytest.mark.parametrize(
        "text",
        ["AND a", "a AND", "a OR", "(a", "a)", "()", "OR"],
    )
    def test_syntax_errors(self, text: str) -> None:
        with pytest.raises(QueryError):
            parse_query(text)

    def test_clause_budget(self) -> None:
        with pytest.raises(QueryError, match="clauses"):
            parse_query(" ".join(["x"] * 65))

    def test_parser_is_reusable(self) -> None:
        parser = QueryParser(lex_query("sql OR xss"), Analyzer())
        tree = parser.parse()
        assert isinstance(tree, OrQuery)


class TestHelpers:
    def test_safe_parse_success(self) -> None:
        tree, error = parse_query_safe("sql")
        assert tree == TermQuery("sql")
        assert error == ""

    def test_safe_parse_failure(self) -> None:
        tree, error = parse_query_safe("(sql")
        assert isinstance(tree, EmptyQuery)
        assert "parenthesis" in error

    def test_field_names(self) -> None:
        tree = parse_query("title:sql OR tags:web AND target:example")
        assert query_field_names(tree) == ("title", "tags", "target")

    def test_is_empty(self) -> None:
        assert is_empty_query(parse_query("the"))
        assert not is_empty_query(parse_query("sql"))
