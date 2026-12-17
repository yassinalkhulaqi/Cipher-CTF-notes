"""Deterministic fuzzy command search and ranking.

Each query token is scored against the command id, title, keywords and
acronyms. Scores are additive across tokens and then boosted by the command's
declared priority and by recency weight from the invocation history. Ties are
always broken by command id so rankings are stable across processes.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from redscribe.v6.commands.types import CommandDefinition, MatchKind

SCORE_EXACT_ID = 1000
SCORE_ID_PREFIX = 860
SCORE_TITLE_PREFIX = 820
SCORE_ACRONYM = 760
SCORE_KEYWORD_EXACT = 720
SCORE_ID_SEGMENT = 660
SCORE_TITLE_WORD = 620
SCORE_TITLE_SUBSTRING = 540
SCORE_ID_SUBSTRING = 480
SCORE_KEYWORD_PREFIX = 420
SCORE_KEYWORD_SUBSTRING = 360
SCORE_SUBSEQUENCE = 200
RECENCY_BONUS = 40
PRIORITY_WEIGHT = 2
MAX_RECENCY_BONUS = 240

_WORD_SPLIT = re.compile(r"[^a-z0-9]+")
_SEGMENT_SPLIT = re.compile(r"[._-]+")


@dataclass(frozen=True, slots=True)
class SearchMatch:
    """One ranked hit with the reasons it matched."""

    command_id: str
    score: int
    kinds: tuple[MatchKind, ...] = ()
    title: str = ""

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "command_id": self.command_id,
            "title": self.title,
            "score": self.score,
            "kinds": [kind.value for kind in self.kinds],
        }


def normalize_query(text: str) -> str:
    """Collapse whitespace and lowercase a query."""
    return " ".join(text.strip().casefold().split())


def query_tokens(text: str) -> tuple[str, ...]:
    """Split a query into normalized tokens."""
    normalized = normalize_query(text)
    return tuple(normalized.split(" ")) if normalized else ()


def acronym(text: str) -> str:
    """Return the first letter of every word in text."""
    words = [word for word in _WORD_SPLIT.split(text.casefold()) if word]
    return "".join(word[0] for word in words)


def id_acronym(command_id: str) -> str:
    """Return the first letter of every id segment, e.g. ``entity.create`` -> ec."""
    segments = [segment for segment in _SEGMENT_SPLIT.split(command_id.casefold()) if segment]
    return "".join(segment[0] for segment in segments)


def is_subsequence(needle: str, haystack: str) -> bool:
    """Return whether needle characters appear in order inside haystack."""
    iterator = iter(haystack)
    return all(char in iterator for char in needle)


def _score_token(
    token: str,
    command: CommandDefinition,
) -> tuple[int, tuple[MatchKind, ...]] | None:
    """Score one query token against one command."""
    command_id = command.id.casefold()
    title = command.title.casefold()
    title_words = [word for word in _WORD_SPLIT.split(title) if word]
    keywords = tuple(keyword.casefold() for keyword in command.keywords)
    if command_id == token:
        return SCORE_EXACT_ID, (MatchKind.EXACT,)
    if command_id.startswith(token):
        return SCORE_ID_PREFIX, (MatchKind.PREFIX,)
    if title.startswith(token):
        return SCORE_TITLE_PREFIX, (MatchKind.PREFIX,)
    if token == acronym(command.title) or token == id_acronym(command.id):
        return SCORE_ACRONYM, (MatchKind.ACRONYM,)
    if token in keywords:
        return SCORE_KEYWORD_EXACT, (MatchKind.KEYWORD,)
    segments = [segment for segment in _SEGMENT_SPLIT.split(command_id) if segment]
    if any(segment.startswith(token) for segment in segments):
        return SCORE_ID_SEGMENT, (MatchKind.PREFIX,)
    if any(word.startswith(token) for word in title_words):
        return SCORE_TITLE_WORD, (MatchKind.PREFIX,)
    if token in title:
        return SCORE_TITLE_SUBSTRING, (MatchKind.SUBSTRING,)
    if token in command_id:
        return SCORE_ID_SUBSTRING, (MatchKind.SUBSTRING,)
    if any(keyword.startswith(token) for keyword in keywords):
        return SCORE_KEYWORD_PREFIX, (MatchKind.KEYWORD,)
    if any(token in keyword for keyword in keywords):
        return SCORE_KEYWORD_SUBSTRING, (MatchKind.KEYWORD,)
    if len(token) >= 2 and (is_subsequence(token, title) or is_subsequence(token, command_id)):
        return SCORE_SUBSEQUENCE, (MatchKind.SUBSTRING,)
    return None


def _merge_kinds(groups: Iterable[tuple[MatchKind, ...]]) -> tuple[MatchKind, ...]:
    """Union match kinds preserving first-seen order."""
    seen: list[MatchKind] = []
    for group in groups:
        for kind in group:
            if kind not in seen:
                seen.append(kind)
    return tuple(seen)


def score_command(
    query: str,
    command: CommandDefinition,
    *,
    recency: int = 0,
) -> SearchMatch | None:
    """Score one command against a query, or return ``None`` when it misses."""
    tokens = query_tokens(query)
    if not tokens:
        bonus = min(recency * RECENCY_BONUS, MAX_RECENCY_BONUS)
        kinds: tuple[MatchKind, ...] = (MatchKind.RECENT,) if recency > 0 else ()
        return SearchMatch(
            command_id=command.id,
            title=command.title,
            score=command.priority * PRIORITY_WEIGHT + bonus,
            kinds=kinds,
        )
    total = 0
    groups: list[tuple[MatchKind, ...]] = []
    for token in tokens:
        result = _score_token(token, command)
        if result is None:
            return None
        score, kinds = result
        total += score
        groups.append(kinds)
    total += command.priority * PRIORITY_WEIGHT
    total += min(recency * RECENCY_BONUS, MAX_RECENCY_BONUS)
    return SearchMatch(
        command_id=command.id,
        title=command.title,
        score=total,
        kinds=_merge_kinds(groups),
    )


def rank_commands(
    query: str,
    commands: Iterable[CommandDefinition],
    *,
    recency: Mapping[str, int] | None = None,
    limit: int | None = None,
    include_hidden: bool = False,
    enabled_only: bool = True,
) -> tuple[SearchMatch, ...]:
    """Rank commands for a query with stable tie-breaking by id."""
    weights = recency or {}
    matches: list[SearchMatch] = []
    for command in commands:
        if command.hidden and not include_hidden:
            continue
        if enabled_only and not command.enabled:
            continue
        match = score_command(query, command, recency=weights.get(command.id, 0))
        if match is not None:
            matches.append(match)
    matches.sort(key=lambda entry: (-entry.score, entry.command_id))
    if limit is not None:
        if limit < 0:
            raise ValueError("Limit cannot be negative")
        matches = matches[:limit]
    return tuple(matches)


def best_match(
    query: str,
    commands: Iterable[CommandDefinition],
) -> SearchMatch | None:
    """Return the top-ranked match for a query, if any."""
    ranked = rank_commands(query, commands, limit=1)
    return ranked[0] if ranked else None
