"""Tests for the command registry and fuzzy scoring."""

from __future__ import annotations

import pytest

from redscribe.v6.automation_cli.registry import (
    CommandMatch,
    CommandRegistry,
    RegistryError,
    score_command,
)
from redscribe.v6.automation_cli.types import CommandSpec


def spec(name: str, summary: str = "Summary", **kwargs: object) -> CommandSpec:
    return CommandSpec(name=name, summary=summary, **kwargs)  # type: ignore[arg-type]


class TestScoring:
    def test_exact_name(self) -> None:
        match = score_command(spec("note.create"), "note.create")
        assert match is not None
        assert match.score == 100
        assert match.matched == "note.create"

    def test_exact_alias_scores_lower(self) -> None:
        match = score_command(spec("note.create", aliases=("nc",)), "nc")
        assert match is not None
        assert match.score == 95

    def test_prefix(self) -> None:
        match = score_command(spec("note.create"), "note.c")
        assert match is not None
        assert match.score == 80

    def test_substring(self) -> None:
        match = score_command(spec("note.create"), "create")
        assert match is not None
        assert match.score == 60

    def test_subsequence(self) -> None:
        match = score_command(spec("note.create"), "nct")
        assert match is not None
        assert match.score == 30

    def test_summary_fallback(self) -> None:
        match = score_command(spec("note.create", summary="Create a note"), "note")
        assert match is not None
        assert match.score == 80

    def test_summary_only_match(self) -> None:
        match = score_command(spec("zzz", summary="Create a note"), "create")
        assert match is not None
        assert match.score == 20

    def test_no_match(self) -> None:
        assert score_command(spec("note.create", summary="Create"), "qqq") is None

    def test_empty_query_matches_everything(self) -> None:
        match = score_command(spec("note.create"), "")
        assert match is not None
        assert match.score == 1


class TestRegistry:
    def test_register_and_get(self) -> None:
        registry = CommandRegistry()
        command = registry.register(spec("note.create"))
        assert registry.get("note.create") is command
        assert len(registry) == 1

    def test_resolve_alias(self) -> None:
        registry = CommandRegistry()
        command = registry.register(spec("note.create", aliases=("nc",)))
        assert registry.resolve("nc") is command
        assert registry.resolve("NC") is command
        assert registry.resolve("missing") is None

    def test_require(self) -> None:
        registry = CommandRegistry()
        registry.register(spec("note.create"))
        assert registry.require("note.create").name == "note.create"
        with pytest.raises(RegistryError, match="Unknown command"):
            registry.require("missing")

    def test_duplicate_name(self) -> None:
        registry = CommandRegistry()
        registry.register(spec("note.create"))
        with pytest.raises(RegistryError, match="already registered"):
            registry.register(spec("note.create"))

    def test_duplicate_alias(self) -> None:
        registry = CommandRegistry()
        registry.register(spec("note.create", aliases=("nc",)))
        with pytest.raises(RegistryError, match="already registered"):
            registry.register(spec("note.delete", aliases=("nc",)))

    def test_replace(self) -> None:
        registry = CommandRegistry()
        registry.register(spec("note.create", summary="old"))
        registry.replace(spec("note.create", summary="new"))
        assert registry.get("note.create").summary == "new"  # type: ignore[union-attr]
        assert len(registry) == 1

    def test_replace_keeps_alias_consistency(self) -> None:
        registry = CommandRegistry()
        registry.register(spec("note.create", aliases=("nc",)))
        registry.replace(spec("note.create", aliases=("new",)))
        assert registry.resolve("new") is not None
        assert registry.resolve("nc") is None

    def test_add_and_unregister(self) -> None:
        registry = CommandRegistry()
        registry.add(spec("a"))
        assert registry.unregister("a")
        assert not registry.unregister("a")
        assert len(registry) == 0

    def test_rejects_non_spec(self) -> None:
        with pytest.raises(RegistryError, match="Only CommandSpec"):
            CommandRegistry().register("nope")  # type: ignore[arg-type]

    def test_ordering_and_categories(self) -> None:
        registry = CommandRegistry()
        registry.register(spec("b.command", category="beta"))
        registry.register(spec("a.command", category="alpha"))
        registry.register(spec("hidden", hidden=True, category="alpha"))
        assert [entry.name for entry in registry.all()] == ["a.command", "b.command", "hidden"]
        assert [entry.name for entry in registry.visible()] == ["a.command", "b.command"]
        assert registry.categories() == ("alpha", "beta")
        grouped = registry.by_category()
        assert [entry.name for entry in grouped["alpha"]] == ["a.command"]

    def test_names_includes_aliases(self) -> None:
        registry = CommandRegistry()
        registry.register(spec("note.create", aliases=("nc", "new")))
        assert registry.names() == ("note.create", "nc", "new")

    def test_search_ordering_and_limit(self) -> None:
        registry = CommandRegistry()
        registry.register(spec("note.create"))
        registry.register(spec("note.delete"))
        registry.register(spec("finding.create"))
        matches = registry.search("note")
        assert [match.spec.name for match in matches] == ["note.create", "note.delete"]
        assert len(registry.search("", limit=2)) == 2

    def test_search_invalid_limit(self) -> None:
        with pytest.raises(ValueError, match="positive integer"):
            CommandRegistry().search("x", limit=0)

    def test_validate_clean(self) -> None:
        registry = CommandRegistry()
        registry.register(spec("a", aliases=("b",)))
        registry.register(spec("c"))
        assert registry.validate() == ()

    def test_shared_alias_rejected_at_registration(self) -> None:
        registry = CommandRegistry()
        registry.register(spec("a", aliases=("shared",)))
        with pytest.raises(RegistryError, match="already registered"):
            registry.register(spec("b", aliases=("shared",)))

    def test_validate_clean_after_replace(self) -> None:
        registry = CommandRegistry()
        registry.register(spec("a", aliases=("x",)))
        registry.replace(spec("a", aliases=("y",)))
        assert registry.validate() == ()

    def test_match_as_dict(self) -> None:
        match = CommandMatch(spec=spec("a"), score=10, matched="a")
        assert match.as_dict() == {"name": "a", "score": 10, "matched": "a"}
