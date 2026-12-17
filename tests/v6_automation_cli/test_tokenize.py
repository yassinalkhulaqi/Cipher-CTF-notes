"""Tests for the shell-like argument tokenizer."""

from __future__ import annotations

import pytest

from redscribe.v6.automation_cli.tokenize import (
    TokenizeError,
    command_text,
    quote_word,
    render_argv,
    render_token,
    split_commands,
    tokenize,
    tokenize_commands,
    tokenize_safe,
)
from redscribe.v6.automation_cli.types import MAX_TOKENS, Token, TokenKind


def values(text: str) -> list[str]:
    return [token.value for token in tokenize(text) if token.kind is TokenKind.WORD]


class TestWords:
    def test_simple(self) -> None:
        assert values("note.create hello world") == ["note.create", "hello", "world"]

    def test_collapses_whitespace(self) -> None:
        assert values("  a\t b\r\n c ") == ["a", "b", "c"]

    def test_positions_track_source(self) -> None:
        tokens = tokenize("ab  cd")
        assert [(token.value, token.position) for token in tokens] == [("ab", 0), ("cd", 4)]

    def test_raw_preserves_quotes(self) -> None:
        token = tokenize("'hello world'")[0]
        assert token.raw == "'hello world'"
        assert token.value == "hello world"
        assert token.quoted

    def test_empty_input(self) -> None:
        assert tokenize("") == ()

    def test_non_string(self) -> None:
        with pytest.raises(ValueError, match="must be a string"):
            tokenize(None)  # type: ignore[arg-type]


class TestQuotes:
    def test_single_quotes_are_literal(self) -> None:
        assert values("'a \\n $HOME'") == ["a \\n $HOME"]

    def test_double_quote_escapes(self) -> None:
        assert values(r'"a\nb\tc"') == ["a\nb\tc"]
        assert values(r'"quote \" inner"') == ['quote " inner']
        assert values(r'"back \\ slash"') == ["back \\ slash"]

    def test_unknown_double_escape_keeps_backslash(self) -> None:
        assert values(r'"a\qb"') == [r"a\qb"]

    def test_bare_escapes(self) -> None:
        assert values(r"a\ b") == ["a b"]
        assert values(r"a\#b") == ["a#b"]
        assert values(r"a\nb") == ["a\nb"]

    def test_unknown_bare_escape_drops_backslash(self) -> None:
        assert values(r"a\qb") == ["aqb"]

    def test_concatenated_segments(self) -> None:
        assert values("pre'mid'\"post\"") == ["premidpost"]

    def test_empty_quoted_word(self) -> None:
        tokens = tokenize("\"\" ''")
        assert [token.value for token in tokens] == ["", ""]
        assert all(token.kind is TokenKind.WORD for token in tokens)

    def test_unterminated_single_quote(self) -> None:
        with pytest.raises(TokenizeError) as caught:
            tokenize("echo 'oops")
        assert caught.value.code == "unterminated_quote"
        assert caught.value.position == 5
        assert caught.value.issue.path == "argv.5"

    def test_unterminated_double_quote(self) -> None:
        with pytest.raises(TokenizeError) as caught:
            tokenize('echo "oops')
        assert caught.value.code == "unterminated_quote"

    def test_dangling_bare_escape(self) -> None:
        with pytest.raises(TokenizeError) as caught:
            tokenize("echo \\")
        assert caught.value.code == "dangling_escape"

    def test_dangling_double_quote_escape(self) -> None:
        with pytest.raises(TokenizeError) as caught:
            tokenize('"abc\\')
        assert caught.value.code == "dangling_escape"


class TestComments:
    def test_comment_to_end_of_line(self) -> None:
        tokens = tokenize("note.list # list everything\nnote.show x")
        words = [token.value for token in tokens if token.kind is TokenKind.WORD]
        assert words == ["note.list", "note.show", "x"]

    def test_hash_inside_word_is_literal(self) -> None:
        assert values("tag#1") == ["tag#1"]

    def test_hash_inside_quotes_is_literal(self) -> None:
        assert values("'# not a comment'") == ["# not a comment"]

    def test_comment_after_closing_quote(self) -> None:
        assert values("''#tail") == ["#tail"]


class TestSeparators:
    def test_semicolon_and_newline(self) -> None:
        tokens = tokenize("a; b\nc")
        kinds = [token.kind for token in tokens]
        assert kinds == [
            TokenKind.WORD,
            TokenKind.SEPARATOR,
            TokenKind.WORD,
            TokenKind.SEPARATOR,
            TokenKind.WORD,
        ]

    def test_split_commands(self) -> None:
        groups = tokenize_commands("a b; c\n\n d")
        assert [[token.value for token in group] for group in groups] == [["a", "b"], ["c"], ["d"]]

    def test_split_drops_empty_groups(self) -> None:
        assert split_commands(tokenize(";;\n;")) == ()

    def test_split_accepts_iterable(self) -> None:
        tokens = (Token(TokenKind.WORD, "a", "a", 0),)
        assert split_commands(tokens) == (tokens,)


class TestLimits:
    def test_too_many_tokens(self) -> None:
        text = " ".join("x" for _ in range(MAX_TOKENS + 1))
        with pytest.raises(TokenizeError) as caught:
            tokenize(text)
        assert caught.value.code == "too_many_tokens"

    def test_custom_token_budget(self) -> None:
        with pytest.raises(TokenizeError):
            tokenize("a b c", max_tokens=2)

    def test_invalid_budget(self) -> None:
        with pytest.raises(ValueError, match="positive integer"):
            tokenize("a", max_tokens=0)

    def test_argv_too_long(self) -> None:
        with pytest.raises(TokenizeError) as caught:
            tokenize("x" * 5000)
        assert caught.value.code == "argv_too_long"

    def test_tokenize_safe_success(self) -> None:
        tokens, error = tokenize_safe("a b")
        assert error is None
        assert len(tokens) == 2

    def test_tokenize_safe_failure(self) -> None:
        tokens, error = tokenize_safe("'oops")
        assert tokens == ()
        assert error is not None
        assert error.code == "unterminated_quote"


class TestRendering:
    @pytest.mark.parametrize(
        "word",
        ["plain", "with space", 'quote"inside', "back\\slash", "", "dollar$sign", "new\nline"],
    )
    def test_quote_round_trip(self, word: str) -> None:
        assert values(quote_word(word)) == [word]

    def test_quote_keeps_safe_words(self) -> None:
        assert quote_word("note.create") == "note.create"
        assert quote_word("a/b:c=d") == "a/b:c=d"

    def test_empty_word_quoted(self) -> None:
        assert quote_word("") == '""'

    def test_render_argv(self) -> None:
        assert render_argv(["note.create", "hello world"]) == 'note.create "hello world"'

    def test_render_token(self) -> None:
        token = Token(TokenKind.WORD, "a b", "'a b'", 0, quoted=True)
        assert render_token(token) == '"a b"'

    def test_command_text(self) -> None:
        tokens = tokenize("note.show 'note one'; ignored")
        group = split_commands(tokens)[0]
        assert command_text(group) == 'note.show "note one"'
