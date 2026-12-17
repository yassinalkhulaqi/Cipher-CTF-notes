"""Tests for tokenization, stemming and analyzer configuration."""

from __future__ import annotations

import pytest

from redscribe.v6.search.analysis import (
    Analyzer,
    analyze_terms,
    split_camel,
    split_identifier,
    stem,
    term_frequencies,
    term_positions,
)
from redscribe.v6.search.types import AnalyzerConfig


class TestIdentifierSplitting:
    def test_snake_and_kebab(self) -> None:
        assert split_identifier("snake_case") == ("snake", "case")
        assert split_identifier("kebab-case") == ("kebab", "case")
        assert split_identifier("mixed_snake-kebab") == ("mixed", "snake", "kebab")

    def test_camel_case(self) -> None:
        assert split_camel("camelCase") == ("camel", "case")
        assert split_camel("XMLParser") == ("xml", "parser")
        assert split_camel("already") == ("already",)
        assert split_camel("") == ()

    def test_numbers_are_kept(self) -> None:
        assert split_identifier("cvss_v31") == ("cvss", "v31")
        assert split_identifier("port_8080") == ("port", "8080")


class TestStemmer:
    @pytest.mark.parametrize(
        ("word", "expected"),
        [
            ("queries", "query"),
            ("hashes", "hash"),
            ("boxes", "box"),
            ("branches", "branch"),
            ("running", "run"),
            ("testing", "test"),
            ("notes", "note"),
            ("classes", "class"),
            ("status", "status"),
            ("analysis", "analysis"),
            ("8080", "8080"),
            ("sql", "sql"),
        ],
    )
    def test_rules(self, word: str, expected: str) -> None:
        assert stem(word) == expected

    def test_idempotent_for_short_words(self) -> None:
        assert stem("is") == "is"
        assert stem("bus") == "bus"

    def test_never_returns_empty(self) -> None:
        for word in ("ing", "ings", "ss", "ies"):
            assert stem(word)


class TestAnalyzer:
    def test_terms_and_positions(self) -> None:
        analyzer = Analyzer()
        tokens = analyzer.analyze("Port scanning with nmap gives service banners")
        assert [token.term for token in tokens] == [
            "port",
            "scan",
            "nmap",
            "give",
            "service",
            "banner",
        ]
        assert [token.position for token in tokens] == list(range(6))

    def test_offsets_map_back_to_source(self) -> None:
        analyzer = Analyzer()
        text = "SQL injection in snake_case and XMLParser"
        for token in analyzer.analyze(text):
            assert text[token.start : token.end].casefold() == token.source.casefold()
            assert token.term

    def test_offsets_survive_non_ascii(self) -> None:
        analyzer = Analyzer(AnalyzerConfig(stem=False))
        text = "café ÜBER straße"
        for token in analyzer.analyze(text):
            assert 0 <= token.start < token.end <= len(text)
            assert text[token.start : token.end] == token.source

    def test_stop_words_are_dropped(self) -> None:
        analyzer = Analyzer()
        assert analyzer.terms("the quick and the dead") == ("quick", "dead")

    def test_custom_stop_words(self) -> None:
        analyzer = Analyzer(AnalyzerConfig(stop_words=frozenset({"quick"})))
        assert analyzer.terms("the quick fox") == ("the", "fox")

    def test_stemming_can_be_disabled(self) -> None:
        analyzer = Analyzer(AnalyzerConfig(stem=False))
        assert analyzer.terms("running notes") == ("running", "notes")

    def test_length_bounds(self) -> None:
        analyzer = Analyzer(AnalyzerConfig(min_length=3, max_length=5))
        assert analyzer.terms("a ab abc abcd abcdef") == ("abc", "abcd")

    def test_camel_splitting_is_configurable(self) -> None:
        analyzer = Analyzer(AnalyzerConfig(split_camel=False, stem=False))
        assert analyzer.terms("camelCase") == ("camelcase",)

    def test_prefix_of(self) -> None:
        analyzer = Analyzer()
        assert analyzer.prefix_of("SQL inject*") == "inject"
        assert analyzer.prefix_of("snake_ca") == "ca"
        assert analyzer.prefix_of("") == ""

    def test_invalid_input(self) -> None:
        analyzer = Analyzer()
        with pytest.raises(ValueError):
            analyzer.analyze(5)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            Analyzer("nope")  # type: ignore[arg-type]

    def test_as_dict(self) -> None:
        payload = Analyzer().as_dict()
        assert payload["stem"] is True
        assert "the" in payload["stop_words"]


class TestHelpers:
    def test_analyze_terms(self) -> None:
        assert analyze_terms("Running tests") == ("run", "test")

    def test_term_frequencies(self) -> None:
        counts = term_frequencies(["a", "b", "a"])
        assert counts == {"a": 2, "b": 1}
        assert list(counts) == ["a", "b"]

    def test_term_positions(self) -> None:
        positions = term_positions(["a", "b", "a"])
        assert positions == {"a": (0, 2), "b": (1,)}
