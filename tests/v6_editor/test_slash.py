"""Tests for the slash-command registry."""

from __future__ import annotations

import pytest

from redscribe.v6.editor.slash import (
    DEFAULT_SLASH_COMMANDS,
    MAX_SLASH_RESULTS,
    SlashError,
    SlashRegistry,
    apply_slash_command,
    command_attributes,
    match_command,
    normalize_prefix,
    preset_of,
    score_term,
)
from redscribe.v6.editor.types import Block, BlockKind, SlashCommand


def registry() -> SlashRegistry:
    return SlashRegistry()


class TestDefaults:
    def test_every_block_kind_is_covered(self) -> None:
        kind = {command.block_kind for command in DEFAULT_SLASH_COMMANDS}
        assert kind == set(BlockKind)

    def test_categories(self) -> None:
        assert registry().categories() == ("advanced", "basic", "callouts", "lists")

    def test_all_is_sorted(self) -> None:
        commands = registry().all()
        keys = [(command.category, -command.priority, command.id) for command in commands]
        assert keys == sorted(keys)

    def test_ids_are_unique(self) -> None:
        ids = [command.id for command in DEFAULT_SLASH_COMMANDS]
        assert len(ids) == len(set(ids))

    def test_validate_defaults(self) -> None:
        assert registry().validate().ok


class TestSearch:
    def test_empty_query_returns_by_priority(self) -> None:
        matches = registry().search("")
        assert len(matches) == MAX_SLASH_RESULTS
        scores = [match.score for match in matches]
        assert scores == sorted(scores, reverse=True)

    def test_prefix_matches_id(self) -> None:
        best = registry().search("head")[0]
        assert best.command.id.startswith("heading")
        assert best.field == "id"

    def test_alias_match(self) -> None:
        matches = registry().search("h2")
        assert matches[0].command.id == "heading-2"
        assert matches[0].field in ("id", "alias")

    def test_keyword_match(self) -> None:
        matches = registry().search("todo")
        assert any(match.command.id == "checklist" for match in matches)

    def test_category_filter(self) -> None:
        matches = registry().search("", category="callouts")
        assert matches
        assert all(match.command.category == "callouts" for match in matches)

    def test_case_insensitive(self) -> None:
        assert registry().search("CODE")[0].command.id == "code"

    def test_leading_slash_is_stripped(self) -> None:
        assert registry().search("/quote")[0].command.id == "quote"

    def test_limit(self) -> None:
        assert len(registry().search("", limit=2)) == 2

    def test_invalid_limit(self) -> None:
        with pytest.raises(SlashError, match="positive"):
            registry().search("", limit=0)
        with pytest.raises(SlashError, match="positive"):
            registry().search("", limit=True)  # type: ignore[arg-type]

    def test_no_match(self) -> None:
        assert registry().search("zzzzz") == ()

    def test_best(self) -> None:
        assert registry().best("tabl") is not None
        assert registry().best("tabl").id == "table"  # type: ignore[union-attr]
        assert registry().best("zzzz") is None


class TestScoring:
    def test_score_term(self) -> None:
        assert score_term("heading", "head") > score_term("heading", "ing")
        assert score_term("heading", "heading") > score_term("heading", "head")
        assert score_term("heading", "zzz") == 0
        assert score_term("heading", "") == 0

    def test_match_command_empty_query(self) -> None:
        command = DEFAULT_SLASH_COMMANDS[0]
        match = match_command(command, "")
        assert match is not None
        assert match.field == "all"
        assert match.score == command.priority

    def test_match_command_no_match(self) -> None:
        command = DEFAULT_SLASH_COMMANDS[0]
        assert match_command(command, "zzz") is None


class TestRegistryMutations:
    def test_get(self) -> None:
        assert registry().get("code") is not None
        assert registry().get("missing") is None

    def test_register_replaces(self) -> None:
        reg = registry()
        command = SlashCommand(
            id="code",
            title="Renamed",
            category="basic",
            block_kind=BlockKind.CODE,
        )
        assert reg.register(command).title == "Renamed"
        assert reg.get("code") == command  # type: ignore[comparison-overlap]

    def test_register_rejects_duplicates(self) -> None:
        reg = registry()
        command = SlashCommand(
            id="code",
            title="Renamed",
            category="basic",
            block_kind=BlockKind.CODE,
        )
        with pytest.raises(SlashError, match="Duplicate"):
            reg.register(command, replace=False)

    def test_register_rejects_other_types(self) -> None:
        with pytest.raises(SlashError, match="SlashCommand"):
            registry().register("code")  # type: ignore[arg-type]

    def test_unregister(self) -> None:
        reg = registry()
        assert reg.unregister("code") is True
        assert reg.unregister("code") is False
        assert reg.get("code") is None

    def test_by_category(self) -> None:
        items = registry().by_category("lists")
        assert len(items) == 3
        assert all(command.category == "lists" for command in items)
        assert registry().by_category("missing") == ()

    def test_for_kind(self) -> None:
        commands = registry().for_kind(BlockKind.HEADING)
        assert {command.id for command in commands} == {"heading-1", "heading-2", "heading-3"}
        assert registry().for_kind("paragraph")[0].id == "text"

    def test_as_dicts(self) -> None:
        entries = registry().as_dicts()
        assert len(entries) == len(DEFAULT_SLASH_COMMANDS)
        assert all(isinstance(entry, dict) for entry in entries)

    def test_custom_registry(self) -> None:
        command = SlashCommand(
            id="only",
            title="Only",
            category="custom",
            block_kind="paragraph",
        )
        reg = SlashRegistry([command])
        assert len(reg) == 1
        assert reg.categories() == ("custom",)


class TestApplication:
    def test_command_attributes_merges_preset(self) -> None:
        command = SlashRegistry().get("heading-2")
        assert command is not None
        attributes = command_attributes(command)
        assert attributes["level"] == 2

    def test_command_attributes_defaults(self) -> None:
        command = SlashRegistry().get("checklist")
        assert command is not None
        attributes = command_attributes(command)
        assert attributes["checked"] is False
        assert attributes["ordered"] is False
        assert attributes["indent"] == 0

    def test_preset_copy_is_mutable(self) -> None:
        command = SlashRegistry().get("heading-2")
        assert command is not None
        preset = preset_of(command)
        preset["level"] = 5
        assert command.preset["level"] == 2

    def test_apply_slash_command(self) -> None:
        command = SlashRegistry().get("callout-warning")
        assert command is not None
        block = Block.paragraph("b1", "careful")
        applied = apply_slash_command(block, command)
        assert applied.kind is BlockKind.CALLOUT
        assert applied.attribute("tone") == "warning"
        assert applied.text == "careful"

    def test_apply_slash_command_keeps_id(self) -> None:
        command = SlashRegistry().get("code")
        assert command is not None
        applied = apply_slash_command(Block.paragraph("keep-me", "x"), command)
        assert applied.id == "keep-me"
        assert applied.literal == "x"

    def test_normalize_prefix(self) -> None:
        assert normalize_prefix("  /HEAD  ") == "head"
        assert normalize_prefix("a   b") == "a b"
        assert normalize_prefix("") == ""

    def test_normalize_prefix_rejects_non_string(self) -> None:
        with pytest.raises(SlashError, match="string"):
            normalize_prefix(None)  # type: ignore[arg-type]
