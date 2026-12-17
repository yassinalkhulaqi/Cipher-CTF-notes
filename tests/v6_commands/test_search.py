"""Tests for fuzzy command search and ranking."""

from __future__ import annotations

import pytest

from redscribe.v6.commands.search import (
    SCORE_ACRONYM,
    SCORE_EXACT_ID,
    SCORE_KEYWORD_EXACT,
    SCORE_TITLE_PREFIX,
    SearchMatch,
    acronym,
    best_match,
    id_acronym,
    is_subsequence,
    normalize_query,
    query_tokens,
    rank_commands,
    score_command,
)
from redscribe.v6.commands.types import CommandDefinition, MatchKind


def command(command_id: str, **overrides: object) -> CommandDefinition:
    values: dict[str, object] = {
        "id": command_id,
        "title": command_id.replace(".", " ").title(),
        "category": "General",
        "keywords": (),
    }
    values.update(overrides)
    return CommandDefinition(**values)  # type: ignore[arg-type]


class TestTextHelpers:
    def test_normalize_query(self) -> None:
        assert normalize_query("  Save   NOTE ") == "save note"

    def test_query_tokens(self) -> None:
        assert query_tokens(" Save  note ") == ("save", "note")
        assert query_tokens("") == ()

    def test_acronym(self) -> None:
        assert acronym("Save note as") == "sna"
        assert acronym("entity.create") == "ec"

    def test_id_acronym(self) -> None:
        assert id_acronym("entity.create") == "ec"
        assert id_acronym("vault.lock") == "vl"

    def test_is_subsequence(self) -> None:
        assert is_subsequence("svn", "save note")
        assert not is_subsequence("nvs", "save note")
        assert is_subsequence("", "anything")


class TestScoring:
    def test_empty_query_scores_everything(self) -> None:
        match = score_command("", command("note.create"))
        assert match is not None
        assert match.score >= 0
        assert match.kinds == ()

    def test_empty_query_with_recency(self) -> None:
        match = score_command("", command("note.create"), recency=3)
        assert match is not None
        assert match.kinds == (MatchKind.RECENT,)
        assert match.score > 0

    def test_exact_id(self) -> None:
        match = score_command("note.create", command("note.create"))
        assert match is not None
        assert match.score >= SCORE_EXACT_ID
        assert match.kinds == (MatchKind.EXACT,)

    def test_id_prefix(self) -> None:
        match = score_command("note", command("note.create"))
        assert match is not None
        assert MatchKind.PREFIX in match.kinds

    def test_title_prefix(self) -> None:
        match = score_command(
            "save",
            command("file.write", title="Save note"),
        )
        assert match is not None
        assert match.score >= SCORE_TITLE_PREFIX
        assert MatchKind.PREFIX in match.kinds

    def test_title_acronym(self) -> None:
        match = score_command(
            "sna",
            command("file.write", title="Save note as"),
        )
        assert match is not None
        assert match.score >= SCORE_ACRONYM
        assert match.kinds == (MatchKind.ACRONYM,)

    def test_id_acronym(self) -> None:
        match = score_command("ec", command("entity.create"))
        assert match is not None
        assert MatchKind.ACRONYM in match.kinds

    def test_keyword_exact(self) -> None:
        match = score_command(
            "persist",
            command("file.save", keywords=("persist",)),
        )
        assert match is not None
        assert match.score >= SCORE_KEYWORD_EXACT
        assert match.kinds == (MatchKind.KEYWORD,)

    def test_keyword_prefix(self) -> None:
        match = score_command(
            "pers",
            command("file.save", keywords=("persist",)),
        )
        assert match is not None
        assert MatchKind.KEYWORD in match.kinds

    def test_title_substring(self) -> None:
        match = score_command("ote", command("x.y", title="Create note"))
        assert match is not None
        assert MatchKind.SUBSTRING in match.kinds

    def test_id_segment(self) -> None:
        match = score_command("cre", command("entity.create"))
        assert match is not None

    def test_subsequence(self) -> None:
        match = score_command("svn", command("x.y", title="Save note"))
        assert match is not None
        assert match.kinds == (MatchKind.SUBSTRING,)
        assert score_command("zzz", command("x.y", title="Save note")) is None

    def test_multi_token_requires_all(self) -> None:
        target = command("note.create", title="Create note")
        assert score_command("note create", target) is not None
        assert score_command("note missing", target) is None

    def test_multi_token_merges_kinds(self) -> None:
        match = score_command("note new", command("note.create", keywords=("new",)))
        assert match is not None
        assert MatchKind.KEYWORD in match.kinds
        assert MatchKind.PREFIX in match.kinds

    def test_priority_boost(self) -> None:
        low = score_command("note", command("note.create", priority=0))
        high = score_command("note", command("note.create", priority=5))
        assert low is not None
        assert high is not None
        assert high.score > low.score

    def test_recency_boost(self) -> None:
        plain = score_command("note", command("note.create"))
        recent = score_command("note", command("note.create"), recency=4)
        assert plain is not None
        assert recent is not None
        assert recent.score > plain.score


class TestRanking:
    def test_stable_ties_by_id(self) -> None:
        commands = [command("b.two"), command("a.one"), command("c.three")]
        ranked = rank_commands("", commands)
        assert [match.command_id for match in ranked] == ["a.one", "b.two", "c.three"]

    def test_ranks_best_first(self) -> None:
        commands = [
            command("note.search", title="Search notes"),
            command("note.create", title="Create note"),
        ]
        ranked = rank_commands("create", commands)
        assert ranked[0].command_id == "note.create"

    def test_limit(self) -> None:
        commands = [command(f"c{index}") for index in range(5)]
        assert len(rank_commands("", commands, limit=2)) == 2
        assert len(rank_commands("", commands, limit=0)) == 0

    def test_negative_limit_rejected(self) -> None:
        with pytest.raises(ValueError, match="negative"):
            rank_commands("", [command("a.b")], limit=-1)

    def test_hidden_and_disabled_filtered(self) -> None:
        commands = [
            command("shown.ok"),
            command("hidden.ok", hidden=True),
            command("disabled.ok", enabled=False),
        ]
        assert [match.command_id for match in rank_commands("", commands)] == ["shown.ok"]
        assert len(rank_commands("", commands, include_hidden=True)) == 2
        assert len(rank_commands("", commands, enabled_only=False, include_hidden=True)) == 3

    def test_recency_mapping_boosts(self) -> None:
        commands = [command("a.one"), command("b.two")]
        ranked = rank_commands("", commands, recency={"b.two": 5})
        assert ranked[0].command_id == "b.two"

    def test_best_match(self) -> None:
        commands = [command("note.create", title="Create note")]
        assert best_match("create", commands) is not None
        assert best_match("zzz", commands) is None

    def test_match_as_dict(self) -> None:
        match = SearchMatch(command_id="a.b", score=3, kinds=(MatchKind.PREFIX,), title="A")
        assert match.as_dict() == {
            "command_id": "a.b",
            "title": "A",
            "score": 3,
            "kinds": ["prefix"],
        }
