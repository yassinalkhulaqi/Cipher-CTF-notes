"""Tests for generated help pages."""

from __future__ import annotations

import pytest

from redscribe.v6.automation_cli.help import (
    command_help_page,
    flag_detail,
    flag_display,
    overview_help_page,
    positional_display,
    render_command_help,
    render_overview,
    wrap_text,
)
from redscribe.v6.automation_cli.types import (
    CommandSpec,
    ExampleSpec,
    FlagSpec,
    FlagType,
    PositionalSpec,
)


def spec() -> CommandSpec:
    return CommandSpec(
        name="note.create",
        summary="Create a note",
        category="notes",
        aliases=("nc",),
        positionals=(
            PositionalSpec(name="title", summary="Note title"),
            PositionalSpec(name="files", required=False, variadic=True),
        ),
        flags=(
            FlagSpec(name="tag", short="t", summary="Tag to attach", repeatable=True),
            FlagSpec(
                name="format",
                type=FlagType.CHOICE,
                choices=("json", "table"),
                default="table",
                summary="Output format",
            ),
            FlagSpec(name="secret", hidden=True),
            FlagSpec(name="verbose", type=FlagType.BOOLEAN, required=True),
        ),
        examples=(ExampleSpec("note.create Hello", "Create one"),),
    )


class TestWrap:
    def test_wraps_on_words(self) -> None:
        assert wrap_text("the quick brown fox", 9) == ("the quick", "brown fox")

    def test_long_word_is_broken(self) -> None:
        assert wrap_text("abcdefghij", 4) == ("abcd", "efgh", "ij")

    def test_empty(self) -> None:
        assert wrap_text("", 10) == ()

    def test_invalid_width(self) -> None:
        with pytest.raises(ValueError, match="positive"):
            wrap_text("x", 0)


class TestDisplays:
    def test_flag_display_value(self) -> None:
        assert flag_display(FlagSpec(name="tag", short="t")) == "-t, --tag STRING"

    def test_flag_display_boolean(self) -> None:
        assert flag_display(FlagSpec(name="verbose", type=FlagType.BOOLEAN)) == "--verbose"

    def test_flag_display_no_short(self) -> None:
        assert flag_display(FlagSpec(name="tag")) == "--tag STRING"

    def test_flag_detail_default(self) -> None:
        detail = flag_detail(FlagSpec(name="limit", type=FlagType.INTEGER, default=5))
        assert "default: 5" in detail

    def test_flag_detail_required_choices(self) -> None:
        detail = flag_detail(
            FlagSpec(
                name="f", type=FlagType.CHOICE, choices=("a", "b"), required=True, repeatable=True
            )
        )
        assert "required" in detail
        assert "choices: a, b" in detail
        assert "repeatable" in detail

    def test_flag_detail_empty(self) -> None:
        assert flag_detail(FlagSpec(name="tag")) == ""

    def test_positional_display(self) -> None:
        assert positional_display(PositionalSpec(name="title")) == "TITLE"
        assert positional_display(PositionalSpec(name="extra", required=False)) == "[EXTRA]"
        assert (
            positional_display(PositionalSpec(name="files", variadic=True, required=False))
            == "FILES..."
        )


class TestCommandHelp:
    def test_page_structure(self) -> None:
        page = command_help_page(spec())
        assert page.title == "note.create - Create a note"
        assert page.usage.startswith("redscribe note.create")
        titles = [section.title for section in page.sections]
        assert titles == ["Arguments:", "Options:", "Aliases:", "Examples:"]

    def test_hidden_flag_skipped(self) -> None:
        page = command_help_page(spec())
        options = next(section for section in page.sections if section.title == "Options:")
        joined = "\n".join(options.lines)
        assert "--format" in joined
        assert "--secret" not in joined

    def test_examples_include_summaries(self) -> None:
        page = command_help_page(spec(), prog="rs")
        examples = next(section for section in page.sections if section.title == "Examples:")
        assert examples.lines[0] == "rs note.create Hello"
        assert examples.lines[1].strip() == "Create one"

    def test_render(self) -> None:
        text = render_command_help(spec())
        assert "Usage: redscribe note.create" in text
        assert "Create a note" in text
        assert "Aliases:" in text
        assert "  nc" in text

    def test_render_wraps(self) -> None:
        long_spec = CommandSpec(
            name="long",
            summary="S" * 10,
            flags=(FlagSpec(name="flag", summary="word " * 40),),
        )
        text = render_command_help(long_spec, width=40)
        assert all(len(line) <= 80 for line in text.splitlines())

    def test_render_width_bounds(self) -> None:
        for width in (0, 10, 500):
            with pytest.raises(ValueError, match="width"):
                render_command_help(spec(), width=width)


class TestOverview:
    def test_groups_by_category(self) -> None:
        other = CommandSpec(name="finding.create", summary="Create a finding", category="findings")
        hidden = CommandSpec(name="secret", summary="Hidden", hidden=True)
        page = overview_help_page((spec(), other, hidden))
        titles = [section.title for section in page.sections]
        assert titles == ["Findings:", "Notes:"]
        notes = next(section for section in page.sections if section.title == "Notes:")
        assert "(aliases: nc)" in notes.lines[0]

    def test_render_overview(self) -> None:
        text = render_overview((spec(),))
        assert "automation command reference" in text
        assert "note.create" in text
        assert "help <command>" in text

    def test_empty_overview(self) -> None:
        text = render_overview(())
        assert "automation command reference" in text
