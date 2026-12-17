"""Shell-like tokenizer for automation command lines.

The scanner understands single quotes (fully literal), double quotes (with
backslash escapes), bare backslash escapes, ``#`` comments that start a word,
and the separators ``;`` and newline. It never expands variables, globs or
substitutions: the output is data, not a shell program.

Positions are zero-based character offsets into the source text. Failures raise
:class:`TokenizeError` with a stable code and the offset of the offending span.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from redscribe.v6.automation_cli.types import (
    MAX_ARGV,
    MAX_TOKENS,
    TOKEN_DANGLING_ESCAPE,
    TOKEN_TOO_LONG,
    TOKEN_TOO_MANY,
    TOKEN_UNTERMINATED_QUOTE,
    Token,
    TokenKind,
    ValidationIssue,
)

_WHITESPACE = frozenset(" \t\r")
_SEPARATORS = frozenset("\n;")

_BARE_ESCAPES: dict[str, str] = {
    "\\": "\\",
    "'": "'",
    '"': '"',
    " ": " ",
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "0": "\0",
    "#": "#",
    ";": ";",
}

_DOUBLE_ESCAPES: dict[str, str] = {
    "\\": "\\",
    '"': '"',
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "0": "\0",
    "$": "$",
}

_SAFE_WORD = re.compile(r"^[A-Za-z0-9_./:=@%+,^-]+$")


class TokenizeError(ValueError):
    """A lexical failure with a stable code and source offset."""

    def __init__(self, code: str, message: str, position: int) -> None:
        super().__init__(f"{message} at position {position}")
        self.code = code
        self.message = message
        self.position = position

    @property
    def issue(self) -> ValidationIssue:
        """Return the structured validation issue for this failure."""
        return ValidationIssue(
            code=self.code,
            message=self.message,
            path=f"argv.{self.position}",
        )


class _Scanner:
    """Stateful single-pass scanner over an argument string."""

    def __init__(self, text: str, max_tokens: int) -> None:
        self.text = text
        self.max_tokens = max_tokens
        self.length = len(text)
        self.index = 0
        self.tokens: list[Token] = []

    def scan(self) -> tuple[Token, ...]:
        """Consume the whole input and return its tokens."""
        while self.index < self.length:
            char = self.text[self.index]
            if char in _WHITESPACE:
                self.index += 1
            elif char in _SEPARATORS:
                self._emit(Token(TokenKind.SEPARATOR, char, char, self.index))
                self.index += 1
            elif char == "#":
                self._skip_comment()
            else:
                self._scan_word()
        return tuple(self.tokens)

    def _emit(self, token: Token) -> None:
        """Append a token, enforcing the token budget."""
        if len(self.tokens) >= self.max_tokens:
            raise TokenizeError(
                TOKEN_TOO_MANY,
                f"Command line exceeds {self.max_tokens} tokens",
                token.position,
            )
        self.tokens.append(token)

    def _skip_comment(self) -> None:
        """Skip from ``#`` to the end of the line, leaving the newline."""
        while self.index < self.length and self.text[self.index] != "\n":
            self.index += 1

    def _scan_word(self) -> None:
        """Scan one word, handling quotes and escapes."""
        start = self.index
        buffer: list[str] = []
        quoted = False
        while self.index < self.length:
            char = self.text[self.index]
            if char in _WHITESPACE or char in _SEPARATORS:
                break
            if char == "'":
                quoted = True
                self.index += 1
                while self.index < self.length and self.text[self.index] != "'":
                    buffer.append(self.text[self.index])
                    self.index += 1
                if self.index >= self.length:
                    raise TokenizeError(
                        TOKEN_UNTERMINATED_QUOTE,
                        "Unterminated single quote",
                        start,
                    )
                self.index += 1
                continue
            if char == '"':
                quoted = True
                buffer.extend(self._scan_double_quoted(start))
                continue
            if char == "\\":
                buffer.append(self._scan_escape())
                quoted = True
                continue
            buffer.append(char)
            self.index += 1
        self._emit(
            Token(
                kind=TokenKind.WORD,
                value="".join(buffer),
                raw=self.text[start : self.index],
                position=start,
                quoted=quoted,
            )
        )

    def _scan_double_quoted(self, start: int) -> list[str]:
        """Scan a double-quoted span, returning its unescaped contents."""
        pieces: list[str] = []
        self.index += 1
        while self.index < self.length and self.text[self.index] != '"':
            char = self.text[self.index]
            if char == "\\":
                following = self.text[self.index + 1] if self.index + 1 < self.length else ""
                if not following:
                    raise TokenizeError(
                        TOKEN_DANGLING_ESCAPE,
                        "Dangling escape in double-quoted string",
                        self.index,
                    )
                mapped = _DOUBLE_ESCAPES.get(following)
                pieces.append(mapped if mapped is not None else "\\" + following)
                self.index += 2
                continue
            pieces.append(char)
            self.index += 1
        if self.index >= self.length:
            raise TokenizeError(TOKEN_UNTERMINATED_QUOTE, "Unterminated double quote", start)
        self.index += 1
        return pieces

    def _scan_escape(self) -> str:
        """Scan a bare backslash escape and return the escaped character."""
        if self.index + 1 >= self.length:
            raise TokenizeError(TOKEN_DANGLING_ESCAPE, "Dangling escape", self.index)
        following = self.text[self.index + 1]
        self.index += 2
        return _BARE_ESCAPES.get(following, following)


def tokenize(text: str, *, max_tokens: int = MAX_TOKENS) -> tuple[Token, ...]:
    """Tokenize an argument string into words and separators."""
    if not isinstance(text, str):
        raise ValueError("Command line must be a string")
    if len(text) > MAX_ARGV:
        raise TokenizeError(
            TOKEN_TOO_LONG,
            f"Command line exceeds {MAX_ARGV} characters",
            0,
        )
    if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens < 1:
        raise ValueError("max_tokens must be a positive integer")
    return _Scanner(text, max_tokens).scan()


def tokenize_safe(
    text: str,
    *,
    max_tokens: int = MAX_TOKENS,
) -> tuple[tuple[Token, ...], ValidationIssue | None]:
    """Tokenize without raising, returning the error as an issue."""
    try:
        return tokenize(text, max_tokens=max_tokens), None
    except TokenizeError as error:
        return (), error.issue


def split_commands(tokens: Iterable[Token]) -> tuple[tuple[Token, ...], ...]:
    """Split a token stream into commands on separators, dropping empty groups."""
    commands: list[tuple[Token, ...]] = []
    current: list[Token] = []
    for token in tokens:
        if token.kind is TokenKind.SEPARATOR:
            if current:
                commands.append(tuple(current))
                current = []
            continue
        current.append(token)
    if current:
        commands.append(tuple(current))
    return tuple(commands)


def tokenize_commands(text: str, *, max_tokens: int = MAX_TOKENS) -> tuple[tuple[Token, ...], ...]:
    """Tokenize and split a multi-command script in one call."""
    return split_commands(tokenize(text, max_tokens=max_tokens))


def render_token(token: Token) -> str:
    """Render one token back to a safely quoted word."""
    return quote_word(token.value)


def render_argv(values: Sequence[str]) -> str:
    """Render argument values as a safely quoted command line."""
    return " ".join(quote_word(value) for value in values)


def quote_word(value: str) -> str:
    """Quote a single word when it contains shell-significant characters."""
    if not value:
        return '""'
    if _SAFE_WORD.match(value):
        return value
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("$", "\\$")
        .replace("`", "\\`")
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


def command_text(tokens: Sequence[Token]) -> str:
    """Render a token group as normalized command text."""
    return render_argv([token.value for token in tokens if token.kind is TokenKind.WORD])
