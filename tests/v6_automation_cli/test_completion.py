"""Tests for prefix completion."""

from __future__ import annotations

import pytest

from redscribe.v6.automation_cli.completion import (
    apply_completion,
    choice_completions,
    command_completions,
    complete_line,
    complete_tokens,
    flag_completions,
)
from redscribe.v6.automation_cli.registry import CommandRegistry
from redscribe.v6.automation_cli.tokenize import tokenize
from redscribe.v6.automation_cli.types import (
    CommandSpec,
    Completion,
    CompletionKind,
    FlagSpec,
    FlagType,
    PositionalSpec,
)


def registry() -> CommandRegistry:
    commands = CommandRegistry()
    commands.register(
        CommandSpec(
            name="note.create",
            summary="Create a note",
            aliases=("nc",),
            positionals=(
                PositionalSpec(name="title"),
                PositionalSpec(
                    name="kind",
                    required=False,
                    type=FlagType.CHOICE,
                    choices=("note", "finding"),
                ),
            ),
            flags=(
                FlagSpec(name="tag", short="t", summary="Tag"),
                FlagSpec(
                    name="format",
                    short="f",
                    type=FlagType.CHOICE,
                    choices=("json", "table"),
                    summary="Format",
                ),
                FlagSpec(name="verbose", type=FlagType.BOOLEAN, short="v"),
            ),
        )
    )
    commands.register(
        CommandSpec(
            name="export",
            summary="Export data",
            flags=(FlagSpec(name="format", type=FlagType.CHOICE, choices=("csv", "md")),),
        )
    )
    commands.register(CommandSpec(name="hidden", summary="Hidden", hidden=True))
    return commands


def values(entries: tuple[Completion, ...]) -> list[str]:
    return [entry.value for entry in entries]


class TestCommandCompletions:
    def test_all(self) -> None:
        entries = command_completions("", registry())
        assert "note.create" in values(entries)
        assert "export" in values(entries)
        assert "hidden" not in values(entries)

    def test_prefix(self) -> None:
        assert values(command_completions("note.", registry())) == ["note.create"]

    def test_alias(self) -> None:
        entries = command_completions("n", registry())
        assert "nc" in values(entries)
        alias = next(entry for entry in entries if entry.value == "nc")
        assert "alias of note.create" in alias.detail

    def test_detail_includes_aliases(self) -> None:
        entries = command_completions("note.create", registry())
        assert "aliases: nc" in entries[0].detail

    def test_limit(self) -> None:
        assert len(command_completions("", registry(), limit=1)) == 1

    def test_trailing_space_matches_everything(self) -> None:
        entries = complete_line("", registry())
        assert len(entries) > 0


class TestFlagCompletions:
    def test_long(self) -> None:
        spec = registry().require("note.create")
        assert values(flag_completions(spec, "--")) == [
            "--format",
            "--no-verbose",
            "--tag",
            "--verbose",
        ]

    def test_long_prefix(self) -> None:
        spec = registry().require("note.create")
        assert values(flag_completions(spec, "--t")) == ["--tag"]

    def test_boolean_negation(self) -> None:
        spec = registry().require("note.create")
        assert "--no-verbose" in values(flag_completions(spec, "--no"))

    def test_short(self) -> None:
        spec = registry().require("note.create")
        assert values(flag_completions(spec, "-")) == ["-f", "-t", "-v"]

    def test_short_prefix(self) -> None:
        spec = registry().require("note.create")
        assert values(flag_completions(spec, "-v")) == ["-v"]

    def test_hidden_flags_skipped(self) -> None:
        spec = CommandSpec(
            name="x",
            summary="x",
            flags=(FlagSpec(name="secret", hidden=True), FlagSpec(name="shown")),
        )
        assert values(flag_completions(spec, "--")) == ["--shown"]

    def test_choice_completions(self) -> None:
        flag = FlagSpec(name="format", type=FlagType.CHOICE, choices=("json", "table"))
        assert values(choice_completions(flag, "")) == ["json", "table"]
        assert values(choice_completions(flag, "t")) == ["table"]


class TestCompleteLine:
    def test_command_position(self) -> None:
        entries = complete_line("no", registry())
        assert values(entries) == ["note.create"]

    def test_after_command_space_lists_flags(self) -> None:
        entries = complete_line("note.create ", registry())
        assert "--tag" in values(entries)

    def test_long_flag_prefix(self) -> None:
        entries = complete_line("note.create --ta", registry())
        assert values(entries) == ["--tag"]

    def test_short_flag_prefix(self) -> None:
        entries = complete_line("note.create -v", registry())
        assert values(entries) == ["-v"]

    def test_choice_after_flag(self) -> None:
        entries = complete_line("note.create T --format ", registry())
        assert values(entries) == ["json", "table"]

    def test_choice_with_prefix(self) -> None:
        entries = complete_line("note.create T --format t", registry())
        assert values(entries) == ["table"]

    def test_choice_inline(self) -> None:
        entries = complete_line("note.create T --format=j", registry())
        assert values(entries) == ["json"]

    def test_short_flag_choice(self) -> None:
        entries = complete_line("note.create T -f ", registry())
        assert values(entries) == ["json", "table"]

    def test_positional_choices(self) -> None:
        entries = complete_line("note.create T ", registry())
        assert "note" in values(entries)
        assert "finding" in values(entries)

    def test_positional_choice_prefix(self) -> None:
        entries = complete_line("note.create T f", registry())
        assert values(entries) == ["finding"]

    def test_unknown_command_falls_back(self) -> None:
        entries = complete_line("ghost --", registry())
        assert values(entries) == []

    def test_unknown_command_prefix(self) -> None:
        entries = complete_line("exp", registry())
        assert values(entries) == ["export"]

    def test_unterminated_quote_recovers_partial_value(self) -> None:
        entries = complete_line("note.create T --format 'j", registry())
        assert values(entries) == ["json"]

    def test_unterminated_quote_without_prefix(self) -> None:
        entries = complete_line("'unterminated", registry())
        assert entries == command_completions("unterminated", registry())

    def test_non_string(self) -> None:
        with pytest.raises(ValueError, match="must be a string"):
            complete_line(None, registry())  # type: ignore[arg-type]

    def test_limit_validation(self) -> None:
        with pytest.raises(ValueError, match="positive integer"):
            complete_tokens((), registry(), limit=0)

    def test_complete_tokens_trailing(self) -> None:
        tokens = tokenize("note.create")
        assert values(complete_tokens(tokens, registry(), trailing=True))[0] == "--format"

    def test_pending_flag_without_trailing(self) -> None:
        tokens = tokenize("note.create T -f")
        entries = complete_tokens(tokens, registry())
        assert values(entries) == ["-f"]


class TestApply:
    def test_command_adds_space(self) -> None:
        completion = Completion(kind=CompletionKind.COMMAND, value="note.create")
        assert apply_completion("no", completion) == "note.create "

    def test_choice_no_space(self) -> None:
        completion = Completion(kind=CompletionKind.CHOICE, value="json")
        assert apply_completion("note.create --format j", completion) == "note.create --format json"

    def test_flag_adds_space(self) -> None:
        completion = Completion(kind=CompletionKind.FLAG, value="--tag")
        assert apply_completion("note.create --t", completion) == "note.create --tag "

    def test_replaces_only_last_word(self) -> None:
        completion = Completion(kind=CompletionKind.COMMAND, value="export")
        assert apply_completion("note.create exp", completion) == "note.create export "

    def test_non_string(self) -> None:
        with pytest.raises(ValueError, match="must be a string"):
            apply_completion(None, Completion(kind=CompletionKind.FLAG, value="x"))  # type: ignore[arg-type]
