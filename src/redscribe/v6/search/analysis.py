"""Deterministic text analysis for the v6 search index.

The analyzer is the single source of truth for how text becomes terms: it
lowercases, splits identifiers on ``_`` and ``-``, separates camelCase
boundaries, drops configured stop words, enforces length bounds and applies a
small plural/``ing`` stemmer. Indexing and querying share the same analyzer, so
a document term and a query term always compare equal.

Character offsets are preserved for every surviving token, which lets snippets
highlight the original text without re-tokenizing it with a different policy.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from redscribe.v6.search.types import (
    DEFAULT_ANALYZER,
    AnalyzedToken,
    AnalyzerConfig,
)

_TOKEN_PATTERN = re.compile(r"[^\W_]+(?:[_-][^\W_]+)*", re.UNICODE)
_IDENTIFIER_SEPARATOR = re.compile(r"[_-]+")
_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_DIGITS = re.compile(r"^\d+$")


def split_camel(part: str) -> tuple[str, ...]:
    """Split a camelCase or PascalCase run into lowercase pieces."""
    if not part:
        return ()
    pieces = _CAMEL_BOUNDARY.split(part)
    return tuple(piece.casefold() for piece in pieces if piece)


def _identifier_parts(
    segment: str,
    *,
    camel: bool = True,
) -> tuple[tuple[str, int, int], ...]:
    """Split one identifier run, keeping exact offsets for every part."""
    parts: list[tuple[str, int, int]] = []
    for match in re.finditer(r"[^_-]+", segment):
        run = match.group(0)
        base = match.start()
        if not camel:
            parts.append((run, base, base + len(run)))
            continue
        cursor = 0
        for boundary in _CAMEL_BOUNDARY.finditer(run):
            if boundary.start() > cursor:
                parts.append(
                    (run[cursor : boundary.start()], base + cursor, base + boundary.start())
                )
            cursor = boundary.start()
        if cursor < len(run):
            parts.append((run[cursor:], base + cursor, base + len(run)))
    return tuple(parts)


def split_identifier(token: str) -> tuple[str, ...]:
    """Split ``snake_case``, ``kebab-case`` and camelCase into parts."""
    return tuple(part.casefold() for part, _start, _end in _identifier_parts(token))


def stem(term: str) -> str:
    """Apply a conservative English plural/``ing`` stemmer.

    The rules are intentionally small and deterministic:

    - ``ies`` becomes ``y`` (``queries`` -> ``query``)
    - ``sses``/``xes``/``ches``/``shes`` drop ``es`` (``hashes`` -> ``hash``)
    - ``ing`` is dropped when at least five characters remain
    - a trailing ``s`` is dropped unless the word ends in ``ss``/``us``/``is``

    Numbers are never stemmed.
    """
    if len(term) < 4 or _DIGITS.match(term):
        return term
    if term.endswith("ies") and len(term) > 4:
        return term[:-3] + "y"
    for suffix in ("sses", "xes", "ches", "shes"):
        if term.endswith(suffix):
            return term[:-2]
    if term.endswith("ing") and len(term) >= 6:
        base = term[:-3]
        if len(base) >= 3:
            if len(base) >= 2 and base[-1] == base[-2] and base[-1] not in "aeiou":
                return base[:-1]
            return base
    if term.endswith("s") and not term.endswith(("ss", "us", "is")) and len(term) > 3:
        return term[:-1]
    return term


class Analyzer:
    """Applies one :class:`AnalyzerConfig` to arbitrary text."""

    def __init__(self, config: AnalyzerConfig = DEFAULT_ANALYZER) -> None:
        if not isinstance(config, AnalyzerConfig):
            raise ValueError("Analyzer requires an AnalyzerConfig")
        self.config = config

    def normalize(self, text: str) -> str:
        """Return the canonical lowercase form used for term matching."""
        if not isinstance(text, str):
            raise ValueError("Analyzer input must be text")
        return text.casefold()

    def tokenize(self, text: str) -> tuple[tuple[str, int, int], ...]:
        """Return raw token pieces with their offsets in the source text."""
        if not isinstance(text, str):
            raise ValueError("Analyzer input must be text")
        pieces: list[tuple[str, int, int]] = []
        for match in _TOKEN_PATTERN.finditer(text):
            base = match.start()
            for part, start, end in _identifier_parts(
                match.group(0), camel=self.config.split_camel
            ):
                pieces.append((part.casefold(), base + start, base + end))
        return tuple(pieces)

    def terms(self, text: str) -> tuple[str, ...]:
        """Return the filtered term sequence without offsets."""
        return tuple(token.term for token in self.analyze(text))

    def analyze(self, text: str) -> tuple[AnalyzedToken, ...]:
        """Return normalized tokens with ordinal positions and offsets."""
        tokens: list[AnalyzedToken] = []
        position = 0
        for part, start, end in self.tokenize(text):
            term = stem(part) if self.config.stem else part
            if not self.config.accepts(term):
                continue
            tokens.append(
                AnalyzedToken(
                    term=term,
                    position=position,
                    source=text[start:end],
                    start=start,
                    end=end,
                )
            )
            position += 1
        return tuple(tokens)

    def analyze_query(self, text: str) -> tuple[str, ...]:
        """Return query terms using the same pipeline as indexing."""
        return self.terms(text)

    def prefix_of(self, text: str) -> str:
        """Return the normalized prefix for a wildcard query fragment."""
        normalized = self.normalize(text.strip())
        pieces = [part for part, _start, _end in self.tokenize(normalized)]
        if not pieces:
            return normalized
        return pieces[-1]

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation of the configuration."""
        return self.config.as_dict()


def analyze_terms(text: str, config: AnalyzerConfig = DEFAULT_ANALYZER) -> tuple[str, ...]:
    """Convenience wrapper returning analyzed terms for text."""
    return Analyzer(config).terms(text)


def term_frequencies(terms: Iterable[str]) -> dict[str, int]:
    """Count term occurrences while preserving first-seen order."""
    counts: dict[str, int] = {}
    for term in terms:
        counts[term] = counts.get(term, 0) + 1
    return counts


def term_positions(terms: Iterable[str]) -> dict[str, tuple[int, ...]]:
    """Collect the token positions of every term."""
    positions: dict[str, list[int]] = {}
    for position, term in enumerate(terms):
        positions.setdefault(term, []).append(position)
    return {term: tuple(values) for term, values in positions.items()}
