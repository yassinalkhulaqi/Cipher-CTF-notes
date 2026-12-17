"""Tests for the invocation parser."""

from __future__ import annotations

import pytest

from redscribe.v6.automation_cli.parse import (
    build_invocation,
    parse_argv,
    parse_script,
    parse_tokens,
)
from redscribe.v6.automation_cli.registry import CommandRegistry
from redscribe.v6.automation_cli.tokenize import tokenize
from redscribe.v6.automation_cli.types import (
    CommandSpec,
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
            positionals=(PositionalSpec(name="title"),),
            flags=(
                FlagSpec(name="tag", short="t", repeatable=True),
                FlagSpec(name="body", short="b"),
                FlagSpec(name="limit", type=FlagType.INTEGER, default=10),
                FlagSpec(name="verbose", type=FlagType.BOOLEAN, short="v"),
                FlagSpec(
                    name="format",
                    type=FlagType.CHOICE,
                    choices=("json", "table"),
                    default="table",
                ),
            ),
        )
    )
    commands.register(
        CommandSpec(
            name="note.list",
            summary="List notes",
            positionals=(
                PositionalSpec(
                    name="kind", required=False, type=FlagType.CHOICE, choices=("a", "b")
                ),
                PositionalSpec(name="files", variadic=True, required=False),
            ),
            flags=(FlagSpec(name="tag", short="t"),),
        )
    )
    commands.register(
        CommandSpec(
            name="macro.run",
            summary="Run a macro",
            positionals=(PositionalSpec(name="name"),),
            flags=(FlagSpec(name="set", short="s", repeatable=True),),
        )
    )
    return commands


class TestBasics:
    def test_simple(self) -> None:
        result = parse_argv("note.create Hello", registry())
        assert result.ok
        assert result.invocation is not None
        assert result.invocation.command == "note.create"
        assert result.invocation.positionals == ("Hello",)

    def test_alias_resolves_to_canonical(self) -> None:
        result = parse_argv("nc Hello", registry())
        assert result.invocation is not None
        assert result.invocation.command == "note.create"

    def test_empty(self) -> None:
        result = parse_argv("   ", registry())
        assert not result.ok
        assert result.codes() == ("empty_command",)

    def test_unknown_command(self) -> None:
        result = parse_argv("nope x", registry())
        assert result.codes() == ("unknown_command",)
        assert result.invocation is None

    def test_source_recorded(self) -> None:
        result = parse_argv("  note.create Hello  ", registry())
        assert result.invocation is not None
        assert result.invocation.source == "note.create Hello"

    def test_parse_tokens_stops_at_separator(self) -> None:
        tokens = tokenize("note.create Hello; note.list")
        result = parse_tokens(tokens, registry())
        assert result.ok
        assert len(result.tokens) == 2

    def test_non_string(self) -> None:
        with pytest.raises(ValueError, match="must be a string"):
            parse_argv(None, registry())  # type: ignore[arg-type]


class TestFlags:
    def test_long_value(self) -> None:
        result = parse_argv("note.create T --body text", registry())
        assert result.invocation is not None
        assert result.invocation.flag("body") == "text"

    def test_long_inline_value(self) -> None:
        result = parse_argv("note.create T --body=text", registry())
        assert result.invocation is not None
        assert result.invocation.flag("body") == "text"

    def test_short_value(self) -> None:
        result = parse_argv("note.create T -b text", registry())
        assert result.invocation is not None
        assert result.invocation.flag("body") == "text"

    def test_short_attached_value(self) -> None:
        result = parse_argv("note.create T -btext", registry())
        assert result.invocation is not None
        assert result.invocation.flag("body") == "text"

    def test_short_inline_value(self) -> None:
        result = parse_argv("note.create T -b=text", registry())
        assert result.invocation is not None
        assert result.invocation.flag("body") == "text"

    def test_boolean_presence(self) -> None:
        result = parse_argv("note.create T --verbose", registry())
        assert result.invocation is not None
        assert result.invocation.flag("verbose") is True

    def test_boolean_inline_false(self) -> None:
        result = parse_argv("note.create T --verbose=false", registry())
        assert result.invocation is not None
        assert result.invocation.flag("verbose") is False

    def test_boolean_negation(self) -> None:
        result = parse_argv("note.create T --no-verbose", registry())
        assert result.invocation is not None
        assert result.invocation.flag("verbose") is False

    def test_boolean_negation_rejects_value(self) -> None:
        result = parse_argv("note.create T --no-verbose=true", registry())
        assert result.codes() == ("invalid_flag_value",)

    def test_short_cluster(self) -> None:
        result = parse_argv("note.create T -vt x", registry())
        assert result.invocation is not None
        assert result.invocation.flag("verbose") is True
        assert result.invocation.flag("tag") == "x"

    def test_short_cluster_with_attached_value(self) -> None:
        result = parse_argv("note.create T -tb", registry())
        assert result.invocation is not None
        assert result.invocation.flag_values("tag") == ("b",)

    def test_repeatable(self) -> None:
        result = parse_argv("note.create T -t a -t b --tag c", registry())
        assert result.invocation is not None
        assert result.invocation.flag_values("tag") == ("a", "b", "c")
        assert result.invocation.flag("tag") == "c"

    def test_duplicate_non_repeatable(self) -> None:
        result = parse_argv("note.create T --body a --body b", registry())
        assert result.codes() == ("duplicate_flag",)
        assert result.invocation is None

    def test_default_applied(self) -> None:
        result = parse_argv("note.create T", registry())
        assert result.invocation is not None
        assert result.invocation.flag("limit") == 10
        assert result.invocation.flag("format") == "table"

    def test_default_overridden(self) -> None:
        result = parse_argv("note.create T --limit 3", registry())
        assert result.invocation is not None
        assert result.invocation.flag("limit") == 3

    def test_integer_rejects_text(self) -> None:
        result = parse_argv("note.create T --limit many", registry())
        assert result.codes() == ("invalid_flag_value",)

    def test_choice_accepts(self) -> None:
        result = parse_argv("note.create T --format json", registry())
        assert result.invocation is not None
        assert result.invocation.flag("format") == "json"

    def test_choice_rejects(self) -> None:
        result = parse_argv("note.create T --format yaml", registry())
        assert result.codes() == ("invalid_choice",)

    def test_unknown_long(self) -> None:
        result = parse_argv("note.create T --nope", registry())
        assert result.codes() == ("unknown_flag",)

    def test_unknown_short(self) -> None:
        result = parse_argv("note.create T -z", registry())
        assert result.codes() == ("unknown_flag",)

    def test_missing_value(self) -> None:
        result = parse_argv("note.create T --body", registry())
        assert result.codes() == ("missing_flag_value",)

    def test_missing_value_before_flag(self) -> None:
        result = parse_argv("note.create T --body --limit 2", registry())
        assert result.codes() == ("missing_flag_value",)

    def test_missing_short_value(self) -> None:
        result = parse_argv("note.create T -b", registry())
        assert result.codes() == ("missing_flag_value",)

    def test_inline_missing_short_value(self) -> None:
        result = parse_argv("note.create T -b --limit 2", registry())
        assert result.codes() == ("missing_flag_value",)

    def test_double_dash_ends_flags(self) -> None:
        result = parse_argv("note.create -- --body", registry())
        assert result.ok
        assert result.invocation is not None
        assert result.invocation.positionals == ("--body",)
        assert not result.invocation.has_flag("body")

    def test_value_can_be_dash(self) -> None:
        result = parse_argv("note.create T --body -", registry())
        assert result.invocation is not None
        assert result.invocation.flag("body") == "-"

    def test_multiple_issues_collected(self) -> None:
        result = parse_argv("note.create T --nope --body", registry())
        assert set(result.codes()) == {"unknown_flag", "missing_flag_value"}


class TestPositionals:
    def test_missing_required(self) -> None:
        result = parse_argv("note.create", registry())
        assert result.codes() == ("missing_positional",)

    def test_optional_default(self) -> None:
        result = parse_argv("note.list", registry())
        assert result.ok
        assert result.invocation is not None
        assert result.invocation.positionals == ()

    def test_variadic(self) -> None:
        result = parse_argv("note.list a one two three", registry())
        assert result.invocation is not None
        assert result.invocation.positionals == ("a", "one", "two", "three")

    def test_variadic_accepts_arbitrary_tokens(self) -> None:
        result = parse_argv("note.list a b zzz", registry())
        assert result.ok
        assert result.invocation is not None
        assert result.invocation.positionals == ("a", "b", "zzz")

    def test_choice_positional(self) -> None:
        result = parse_argv("note.list zzz", registry())
        assert result.codes() == ("invalid_choice",)

    def test_unexpected_extra(self) -> None:
        result = parse_argv("note.create one two", registry())
        assert result.codes() == ("unexpected_positional",)


class TestScripts:
    def test_multiple_commands(self) -> None:
        results = parse_script("note.create A; note.create B\nnote.create C", registry())
        assert len(results) == 3
        assert all(result.ok for result in results)

    def test_partial_failure(self) -> None:
        results = parse_script("note.create A; nope", registry())
        assert results[0].ok
        assert results[1].codes() == ("unknown_command",)

    def test_tokenize_failure_is_issue(self) -> None:
        results = parse_script("note.create 'oops", registry())
        assert len(results) == 1
        assert results[0].codes() == ("unterminated_quote",)

    def test_non_string(self) -> None:
        with pytest.raises(ValueError, match="must be a string"):
            parse_script(3, registry())  # type: ignore[arg-type]


class TestBuildInvocation:
    def test_build(self) -> None:
        spec = registry().require("note.create")
        invocation = build_invocation(spec, ["T"], {"tag": ["a", "b"], "verbose": True})
        assert invocation.positionals == ("T",)
        assert invocation.flag_values("tag") == ("a", "b")
        assert invocation.flag("limit") == 10

    def test_unknown_flag(self) -> None:
        with pytest.raises(ValueError, match="Unknown flag"):
            build_invocation(registry().require("note.create"), ["T"], {"nope": 1})

    def test_non_repeatable_multiple(self) -> None:
        with pytest.raises(ValueError, match="not repeatable"):
            build_invocation(registry().require("note.create"), ["T"], {"body": ["a", "b"]})

    def test_invalid_value(self) -> None:
        with pytest.raises(ValueError, match="one of"):
            build_invocation(registry().require("note.create"), ["T"], {"format": "yaml"})

    def test_too_few_positionals(self) -> None:
        with pytest.raises(ValueError, match="at least"):
            build_invocation(registry().require("note.create"), [])

    def test_too_many_positionals(self) -> None:
        with pytest.raises(ValueError, match="at most"):
            build_invocation(registry().require("note.create"), ["a", "b"])
