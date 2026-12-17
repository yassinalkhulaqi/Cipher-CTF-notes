"""The inline tokenizer shared by the Markdown parser and renderer.

Supported syntax is deliberately small and fully round-trippable:

- ``**bold**`` and ``__bold__``
- ``*italic*`` and ``_italic_`` (underscore only at word boundaries)
- ``~~strikethrough~~``
- ```code``` with a matching backtick run
- ``[label](href)`` links, with ``<href>`` accepted for awkward destinations

Backslash escapes the characters ``\\ ` * _ ~ [ ]``. Emphasis and links may
nest inside each other; code spans never contain markup. Anything that does not
match stays literal text, so parsing never loses characters.
"""

from __future__ import annotations

from collections.abc import Iterable

from redscribe.v6.editor.types import Inline, InlineKind, plain_text

ESCAPABLE = frozenset("\\`*_~[]")
_MARKERS: tuple[tuple[str, InlineKind], ...] = (
    ("**", InlineKind.BOLD),
    ("__", InlineKind.BOLD),
    ("~~", InlineKind.STRIKETHROUGH),
    ("*", InlineKind.ITALIC),
    ("_", InlineKind.ITALIC),
)
_SAFE_HREF = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-._~:/?#@!$&'+=,;%"
)


class InlineError(ValueError):
    """Raised when inline content cannot be represented."""


def _is_word(char: str) -> bool:
    """Return whether a character is alphanumeric."""
    return char.isalnum()


def _index(text: str, position: int) -> str:
    """Return a character or an empty string past the end."""
    return text[position] if 0 <= position < len(text) else ""


def _merge_text(tokens: list[Inline], text: str) -> None:
    """Append text, merging with a preceding text token."""
    if not text:
        return
    if tokens and tokens[-1].kind is InlineKind.TEXT:
        last = tokens[-1]
        tokens[-1] = Inline.text_token(last.text + text)
        return
    tokens.append(Inline.text_token(text))


def _find_closing(text: str, marker: str, start: int) -> int:
    """Find the next unescaped occurrence of a marker at or after ``start``."""
    position = start
    while position < len(text):
        char = text[position]
        if char == "\\":
            position += 2
            continue
        if text.startswith(marker, position):
            return position
        position += 1
    return -1


def _find_bracket(text: str, start: int) -> int:
    """Find the closing bracket matching an opening bracket at ``start - 1``."""
    depth = 0
    position = start
    while position < len(text):
        char = text[position]
        if char == "\\":
            position += 2
            continue
        if char == "[":
            depth += 1
        elif char == "]":
            if depth == 0:
                return position
            depth -= 1
        position += 1
    return -1


def _parse_link_href(raw: str) -> str:
    """Extract the destination from the parentheses part of a link."""
    href = raw.strip()
    if href.startswith("<") and href.endswith(">"):
        return href[1:-1].strip()
    return href


def tokenize_inline(text: str) -> tuple[Inline, ...]:
    """Tokenize inline Markdown into a tuple of immutable tokens."""
    if not isinstance(text, str):
        raise InlineError("Inline text must be a string")
    tokens = _scan(text)
    return tuple(tokens)


def _scan(text: str) -> list[Inline]:
    """Scan text into tokens with a single left-to-right pass."""
    tokens: list[Inline] = []
    position = 0
    literal_start = 0

    def flush(end: int) -> None:
        nonlocal literal_start
        if end > literal_start:
            _merge_text(tokens, text[literal_start:end])
        literal_start = end

    while position < len(text):
        char = text[position]
        if char == "\\" and _index(text, position + 1) in ESCAPABLE:
            flush(position)
            _merge_text(tokens, text[position + 1])
            position += 2
            literal_start = position
            continue
        if char == "`":
            flush(position)
            consumed = _read_code(text, position, tokens)
            if consumed:
                position += consumed
                literal_start = position
                continue
            position += 1
            continue
        if char == "[":
            flush(position)
            consumed = _read_link(text, position, tokens)
            if consumed:
                position += consumed
                literal_start = position
                continue
            position += 1
            continue
        matched = False
        for marker, kind in _MARKERS:
            if not text.startswith(marker, position):
                continue
            if marker == "_" and position > 0 and _is_word(text[position - 1]):
                continue
            closing = _find_closing(text, marker, position + len(marker))
            if closing < 0:
                continue
            inner = text[position + len(marker) : closing]
            if marker.startswith("_"):
                following = _index(text, closing + len(marker))
                if following and _is_word(following):
                    continue
            children = _scan(inner)
            if not children:
                continue
            flush(position)
            tokens.append(Inline.mark(kind, children))
            position = closing + len(marker)
            literal_start = position
            matched = True
            break
        if matched:
            continue
        position += 1
    flush(len(text))
    return tokens


def _read_code(text: str, start: int, tokens: list[Inline]) -> int:
    """Read a code span at ``start``; return consumed characters or zero."""
    run = 0
    while _index(text, start + run) == "`":
        run += 1
    fence = "`" * run
    closing = text.find(fence, start + run)
    while closing >= 0 and _index(text, closing + run) == "`":
        closing = text.find(fence, closing + run + 1)
    if closing < 0:
        return 0
    content = text[start + run : closing]
    if len(content) >= 2 and content.startswith(" ") and content.endswith(" "):
        content = content[1:-1]
    if not content:
        return 0
    tokens.append(Inline.code(content))
    return closing + run - start


def _read_link(text: str, start: int, tokens: list[Inline]) -> int:
    """Read a link at ``start``; return consumed characters or zero."""
    label_end = _find_bracket(text, start + 1)
    if label_end < 0 or _index(text, label_end + 1) != "(":
        return 0
    depth = 0
    position = label_end + 2
    while position < len(text):
        char = text[position]
        if char == "\\":
            position += 2
            continue
        if char == "(":
            depth += 1
        elif char == ")":
            if depth == 0:
                break
            depth -= 1
        position += 1
    if position >= len(text):
        return 0
    label = text[start + 1 : label_end]
    href = _parse_link_href(text[label_end + 2 : position])
    if not href:
        return 0
    children = _scan(label)
    if not children:
        return 0
    tokens.append(Inline.link(href, children))
    return position + 1 - start


def _escape_text(text: str) -> str:
    """Escape literal text so that re-parsing yields the same text."""
    out: list[str] = []
    for char in text:
        if char in ESCAPABLE:
            out.append("\\")
        out.append(char)
    return "".join(out)


def _render_code(text: str) -> str:
    """Render a code span with a fence longer than any embedded run."""
    longest = 0
    run = 0
    for char in text:
        run = run + 1 if char == "`" else 0
        longest = max(longest, run)
    fence = "`" * (longest + 1)
    padded = f" {text} " if text.startswith("`") or text.endswith("`") else text
    return f"{fence}{padded}{fence}"


def _render_href(href: str) -> str:
    """Render a link destination, using angle brackets when needed."""
    if href and all(char in _SAFE_HREF for char in href):
        return href
    return f"<{href.replace('>', '%3E')}>"


def render_inline(tokens: Iterable[Inline]) -> str:
    """Render inline tokens back to canonical Markdown."""
    parts: list[str] = []
    for token in tokens:
        kind = token.kind
        if kind is InlineKind.TEXT:
            parts.append(_escape_text(token.text))
        elif kind is InlineKind.CODE:
            parts.append(_render_code(token.text))
        elif kind is InlineKind.BOLD:
            parts.append(f"**{render_inline(token.children)}**")
        elif kind is InlineKind.ITALIC:
            parts.append(f"*{render_inline(token.children)}*")
        elif kind is InlineKind.STRIKETHROUGH:
            parts.append(f"~~{render_inline(token.children)}~~")
        elif kind is InlineKind.LINK:
            label = render_inline(token.children) if token.children else _escape_text(token.text)
            parts.append(f"[{label}]({_render_href(token.href)})")
    return "".join(parts)


def normalize_inline(tokens: Iterable[Inline]) -> tuple[Inline, ...]:
    """Return tokens re-parsed from their canonical rendering.

    The result is idempotent: normalizing twice equals normalizing once, which
    makes it a convenient canonical form for comparisons and storage.
    """
    return tokenize_inline(render_inline(tokens))


def inline_text(tokens: Iterable[Inline]) -> str:
    """Return the readable text of inline tokens."""
    return plain_text(tokens)


def count_tokens(tokens: Iterable[Inline]) -> int:
    """Count every token including descendants."""
    total = 0
    for token in tokens:
        total += 1 + count_tokens(token.children)
    return total
