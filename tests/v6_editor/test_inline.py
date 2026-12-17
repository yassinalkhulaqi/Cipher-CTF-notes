"""Tests for the shared inline tokenizer and renderer."""

from __future__ import annotations

import pytest

from redscribe.v6.editor.inline import (
    ESCAPABLE,
    InlineError,
    count_tokens,
    inline_text,
    normalize_inline,
    render_inline,
    tokenize_inline,
)
from redscribe.v6.editor.types import Inline, InlineKind


def kinds(tokens: tuple[Inline, ...]) -> tuple[InlineKind, ...]:
    return tuple(token.kind for token in tokens)


class TestTokenize:
    def test_plain_text(self) -> None:
        assert tokenize_inline("hello world") == (Inline.text_token("hello world"),)

    def test_empty(self) -> None:
        assert tokenize_inline("") == ()

    def test_bold(self) -> None:
        tokens = tokenize_inline("**strong**")
        assert kinds(tokens) == (InlineKind.BOLD,)
        assert tokens[0].plain_text() == "strong"

    def test_bold_underscores(self) -> None:
        tokens = tokenize_inline("__strong__")
        assert kinds(tokens) == (InlineKind.BOLD,)

    def test_italic(self) -> None:
        tokens = tokenize_inline("*soft*")
        assert kinds(tokens) == (InlineKind.ITALIC,)

    def test_strikethrough(self) -> None:
        tokens = tokenize_inline("~~gone~~")
        assert kinds(tokens) == (InlineKind.STRIKETHROUGH,)

    def test_code(self) -> None:
        tokens = tokenize_inline("`x = 1`")
        assert tokens == (Inline.code("x = 1"),)

    def test_code_with_inner_backtick(self) -> None:
        tokens = tokenize_inline("``a ` b``")
        assert tokens == (Inline.code("a ` b"),)

    def test_code_strips_one_padding_space(self) -> None:
        tokens = tokenize_inline("` padded `")
        assert tokens == (Inline.code("padded"),)

    def test_link(self) -> None:
        tokens = tokenize_inline("[label](https://example.com)")
        assert kinds(tokens) == (InlineKind.LINK,)
        assert tokens[0].href == "https://example.com"
        assert tokens[0].plain_text() == "label"

    def test_link_with_angle_href(self) -> None:
        tokens = tokenize_inline("[label](<https://example.com/a b>)")
        assert tokens[0].href == "https://example.com/a b"

    def test_link_with_nested_markup(self) -> None:
        tokens = tokenize_inline("[**bold**](https://example.com)")
        assert tokens[0].children[0].kind is InlineKind.BOLD

    def test_nested_bold_italic(self) -> None:
        tokens = tokenize_inline("**a *b* c**")
        assert kinds(tokens) == (InlineKind.BOLD,)
        inner = tokens[0].children
        assert kinds(inner) == (InlineKind.TEXT, InlineKind.ITALIC, InlineKind.TEXT)

    @pytest.mark.parametrize("char", sorted(ESCAPABLE))
    def test_escapes(self, char: str) -> None:
        tokens = tokenize_inline(f"a\\{char}b")
        assert inline_text(tokens) == f"a{char}b"

    def test_escaped_marker_is_not_emphasis(self) -> None:
        tokens = tokenize_inline("\\*not italic\\*")
        assert kinds(tokens) == (InlineKind.TEXT,)
        assert tokens[0].text == "*not italic*"

    def test_unknown_escape_kept(self) -> None:
        assert inline_text(tokenize_inline("\\q")) == "\\q"

    def test_unmatched_marker_is_literal(self) -> None:
        tokens = tokenize_inline("a * b")
        assert tokens == (Inline.text_token("a * b"),)

    def test_unmatched_bold_is_literal(self) -> None:
        assert inline_text(tokenize_inline("**open")) == "**open"

    def test_underscore_word_boundary(self) -> None:
        tokens = tokenize_inline("snake_case_name")
        assert kinds(tokens) == (InlineKind.TEXT,)
        assert tokens[0].text == "snake_case_name"

    def test_underscore_emphasis_at_boundary(self) -> None:
        assert kinds(tokenize_inline("_word_")) == (InlineKind.ITALIC,)

    def test_underscore_closing_before_word_ignored(self) -> None:
        assert kinds(tokenize_inline("_a_b")) == (InlineKind.TEXT,)

    def test_adjacent_text_merged(self) -> None:
        tokens = tokenize_inline("a\\*b")
        assert len(tokens) == 1
        assert tokens[0].text == "a*b"

    def test_code_never_nests(self) -> None:
        tokens = tokenize_inline("`**x**`")
        assert tokens == (Inline.code("**x**"),)

    def test_broken_link_is_literal(self) -> None:
        tokens = tokenize_inline("[x] (y)")
        assert inline_text(tokens) == "[x] (y)"

    def test_link_without_label_is_literal(self) -> None:
        assert inline_text(tokenize_inline("[](https://example.com)")) == (
            "[](https://example.com)"
        )

    def test_rejects_non_string(self) -> None:
        with pytest.raises(InlineError, match="must be a string"):
            tokenize_inline(None)  # type: ignore[arg-type]


class TestRender:
    @pytest.mark.parametrize(
        "text",
        [
            "plain",
            "**bold**",
            "*italic*",
            "~~gone~~",
            "`code`",
            "[label](https://example.com)",
            "**a *b* c**",
            "a\\*b",
            "snake_case_name",
            "`a ` b`",
            "[x](<https://example.com/a b>)",
        ],
    )
    def test_render_reparses_to_same_tokens(self, text: str) -> None:
        tokens = tokenize_inline(text)
        assert tokenize_inline(render_inline(tokens)) == tokens

    def test_canonicalizes_underscore_bold(self) -> None:
        assert render_inline(tokenize_inline("__x__")) == "**x**"

    def test_escapes_literal_markers(self) -> None:
        tokens = (Inline.text_token("*_[x]`~\\"),)
        rendered = render_inline(tokens)
        assert tokenize_inline(rendered) == (Inline.text_token("*_[x]`~\\"),)

    def test_link_with_space_uses_angle_brackets(self) -> None:
        tokens = (Inline.link("https://example.com/a b", (Inline.text_token("x"),)),)
        assert "<" in render_inline(tokens)

    def test_link_without_children_uses_text(self) -> None:
        token = Inline(kind=InlineKind.LINK, text="raw", href="https://example.com")
        assert render_inline((token,)) == "[raw](https://example.com)"


class TestUtilities:
    def test_normalize_is_idempotent(self) -> None:
        tokens = tokenize_inline("__a__ and ~~b~~")
        once = normalize_inline(tokens)
        assert normalize_inline(once) == once

    def test_count_tokens_includes_descendants(self) -> None:
        tokens = tokenize_inline("**a `b`**")
        assert count_tokens(tokens) == 3
        assert count_tokens(()) == 0

    def test_inline_text(self) -> None:
        assert inline_text(tokenize_inline("a **b** `c`")) == "a b c"
