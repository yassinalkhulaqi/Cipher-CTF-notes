"""Tests for empty states, illustrations and skeleton layouts."""

from __future__ import annotations

import pytest

from redscribe.v6.release.surfaces import (
    DEFAULT_EMPTY_STATES,
    DEFAULT_SKELETONS,
    EmptyAction,
    EmptyState,
    EmptyStateCatalog,
    Illustration,
    SkeletonBlock,
    SkeletonLayout,
    SkeletonLibrary,
    default_empty_catalog,
    default_skeleton_library,
    describe_empty_state,
    group_states_by_tone,
)
from redscribe.v6.release.types import EmptySurface, IllustrationKind, SkeletonKind


def make_state(surface: EmptySurface = EmptySurface.NOTES) -> EmptyState:
    return EmptyState(
        surface=surface,
        title="Nothing here",
        message="Add something to get started.",
        illustration=Illustration(name="box", glyph="□"),
        primary=EmptyAction(label="Create", command="note.create"),
    )


class TestIllustration:
    def test_construction(self) -> None:
        illustration = Illustration(name="Shield", kind="outline", glyph="⚑", tone="Warning")
        assert illustration.name == "shield"
        assert illustration.kind is IllustrationKind.OUTLINE
        assert illustration.tone == "warning"
        assert illustration.describe() == "outline:⚑ (warning)"

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"name": "1bad"}, "illustration name"),
            ({"glyph": " "}, "glyph"),
            ({"tone": "purple"}, "Unknown illustration tone"),
            ({"kind": "3d"}, "Unknown"),
        ],
    )
    def test_invalid(self, kwargs: dict[str, object], match: str) -> None:
        values: dict[str, object] = {"name": "box"}
        values.update(kwargs)
        with pytest.raises(ValueError, match=match):
            Illustration(**values)  # type: ignore[arg-type]

    def test_round_trip(self) -> None:
        illustration = Illustration(name="box", tone="info")
        assert Illustration.from_dict(illustration.as_dict()) == illustration


class TestEmptyAction:
    def test_command(self) -> None:
        action = EmptyAction(label="Create", command="note.create")
        assert action.kind == "command"
        assert action.target() == "note.create"

    def test_href(self) -> None:
        action = EmptyAction(label="Docs", href="https://example.invalid/docs")
        assert action.kind == "href"
        assert EmptyAction(label="Local", href="#help").target() == "#help"
        assert EmptyAction(label="Root", href="/guide").target() == "/guide"

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"label": " "}, "label"),
            ({"command": "note.create", "href": "#x"}, "exactly one"),
            ({}, "exactly one"),
            ({"href": "javascript:alert(1)"}, "href"),
            ({"command": "Bad Command"}, "command"),
        ],
    )
    def test_invalid(self, kwargs: dict[str, object], match: str) -> None:
        values: dict[str, object] = {"label": "Go"}
        values.update(kwargs)
        with pytest.raises(ValueError, match=match):
            EmptyAction(**values)  # type: ignore[arg-type]

    def test_round_trip(self) -> None:
        action = EmptyAction(label="Create", command="note.create")
        assert EmptyAction.from_dict(action.as_dict()) == action


class TestEmptyState:
    def test_construction(self) -> None:
        state = make_state()
        assert state.surface is EmptySurface.NOTES
        assert [action.label for action in state.actions] == ["Create"]
        assert state.secondary is None

    def test_actions_order(self) -> None:
        state = EmptyState(
            surface="search",
            title="No matches",
            message="Try again.",
            illustration=Illustration(name="lens"),
            primary=EmptyAction(label="Clear", command="search.clear"),
            secondary=EmptyAction(label="Help", href="#help"),
        )
        assert [action.label for action in state.actions] == ["Clear", "Help"]

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"surface": "nope"}, "Unknown"),
            ({"title": ""}, "title"),
            ({"message": ""}, "message"),
            ({"illustration": "box"}, "illustration"),
            ({"primary": "go"}, "action"),
        ],
    )
    def test_invalid(self, kwargs: dict[str, object], match: str) -> None:
        values: dict[str, object] = {
            "surface": "notes",
            "title": "T",
            "message": "M",
            "illustration": Illustration(name="box"),
        }
        values.update(kwargs)
        with pytest.raises(ValueError, match=match):
            EmptyState(**values)  # type: ignore[arg-type]

    def test_round_trip(self) -> None:
        state = make_state()
        assert EmptyState.from_dict(state.as_dict()) == state


class TestEmptyStateCatalog:
    def test_default_catalog(self) -> None:
        catalog = default_empty_catalog()
        assert len(catalog) == len(DEFAULT_EMPTY_STATES)
        assert catalog.missing() == ()
        assert catalog.validate() == ()
        assert EmptySurface.NOTES in catalog
        assert catalog.get("notes") is not None
        assert catalog.surfaces() == tuple(EmptySurface)

    def test_actions_are_distinct(self) -> None:
        catalog = default_empty_catalog()
        actions = catalog.actions()
        assert len(actions) == len({(action.kind, action.target()) for action in actions})
        assert all(action.label for action in actions)

    def test_register_and_remove(self) -> None:
        catalog = EmptyStateCatalog()
        state = make_state()
        assert catalog.register(state) == state
        with pytest.raises(ValueError, match="already"):
            catalog.register(state)
        replaced = make_state(EmptySurface.FINDINGS)
        assert catalog.register(replaced, replace=True) is replaced
        assert catalog.unregister("notes")
        assert not catalog.unregister("notes")
        with pytest.raises(KeyError):
            catalog.require("notes")

    def test_register_rejects_non_state(self) -> None:
        with pytest.raises(ValueError, match="EmptyState"):
            EmptyStateCatalog().register({"surface": "notes"})  # type: ignore[arg-type]

    def test_missing(self) -> None:
        catalog = EmptyStateCatalog([make_state(EmptySurface.NOTES)])
        assert EmptySurface.FINDINGS in catalog.missing()
        assert catalog.missing([EmptySurface.NOTES]) == ()

    def test_validate_reports_missing(self) -> None:
        catalog = EmptyStateCatalog([make_state(EmptySurface.NOTES)])
        issues = catalog.validate()
        assert len(issues) == len(EmptySurface) - 1
        assert all(issue.code == "release.surfaces.missing_empty_state" for issue in issues)

    def test_validate_reports_duplicate_action(self) -> None:
        catalog = EmptyStateCatalog(
            [make_state(EmptySurface.NOTES), make_state(EmptySurface.FINDINGS)]
        )
        issues = catalog.validate()
        assert any(issue.code == "release.surfaces.duplicate_action" for issue in issues)

    def test_round_trip(self) -> None:
        catalog = default_empty_catalog()
        assert EmptyStateCatalog.from_dict(catalog.as_dict()).as_dict() == catalog.as_dict()
        with pytest.raises(ValueError, match="sequence"):
            EmptyStateCatalog.from_dict({"states": "nope"})


class TestSkeleton:
    def test_block(self) -> None:
        block = SkeletonBlock(kind="text", width=80, height=12, lines=2, label="Line")
        assert block.kind is SkeletonKind.TEXT
        assert block.area == 80 * 12 * 2

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"width": 0}, "block width"),
            ({"width": 101}, "block width"),
            ({"height": 0}, "block height"),
            ({"lines": 13}, "block lines"),
            ({"kind": "sparkle"}, "Unknown"),
        ],
    )
    def test_block_invalid(self, kwargs: dict[str, object], match: str) -> None:
        values: dict[str, object] = {"kind": "block"}
        values.update(kwargs)
        with pytest.raises(ValueError, match=match):
            SkeletonBlock(**values)  # type: ignore[arg-type]

    def test_layout(self) -> None:
        layout = SkeletonLayout(
            name="notes_list",
            surface="notes",
            blocks=(
                SkeletonBlock(kind="card", width=100, height=72),
                SkeletonBlock(kind="text", width=90, height=12, lines=2),
            ),
        )
        assert layout.block_count == 2
        assert layout.height == 72 + 24
        assert layout.kinds() == (SkeletonKind.CARD, SkeletonKind.TEXT)
        assert layout.describe() == "notes: 2 blocks, 96px (card, text)"
        assert layout.area == 100 * 72 + 90 * 12 * 2

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"name": "1bad"}, "skeleton name"),
            ({"blocks": ()}, "at least one block"),
            ({"surface": "nope"}, "Unknown"),
        ],
    )
    def test_layout_invalid(self, kwargs: dict[str, object], match: str) -> None:
        values: dict[str, object] = {
            "name": "ok",
            "surface": "notes",
            "blocks": (SkeletonBlock(kind="block"),),
        }
        values.update(kwargs)
        with pytest.raises(ValueError, match=match):
            SkeletonLayout(**values)  # type: ignore[arg-type]

    def test_layout_round_trip(self) -> None:
        layout = DEFAULT_SKELETONS[0]
        assert SkeletonLayout.from_dict(layout.as_dict()) == layout

    def test_library(self) -> None:
        library = default_skeleton_library()
        assert len(library) == len(DEFAULT_SKELETONS)
        assert library.names() == tuple(sorted(library.names()))
        assert "notes_list" in library
        assert library.get("notes_list") is not None
        assert library.get("nope") is None
        with pytest.raises(KeyError):
            library.require("nope")
        assert [layout.name for layout in library.by_surface("notes")] == ["notes_list"]
        assert EmptySurface.TOURS in library.surfaces_without()
        assert library.validate() == ()

    def test_library_register(self) -> None:
        library = SkeletonLibrary()
        layout = DEFAULT_SKELETONS[0]
        library.register(layout)
        with pytest.raises(ValueError, match="Duplicate"):
            library.register(layout)
        assert library.unregister(layout.name)
        assert not library.unregister(layout.name)

    def test_library_validate_flags_varied_text(self) -> None:
        layout = SkeletonLayout(
            name="varied",
            surface="notes",
            blocks=tuple(SkeletonBlock(kind="text", width=width) for width in (10, 20, 30, 40)),
        )
        issues = SkeletonLibrary([layout]).validate()
        assert [issue.code for issue in issues] == ["release.surfaces.skeleton_too_varied"]

    def test_library_round_trip(self) -> None:
        library = default_skeleton_library()
        assert SkeletonLibrary.from_dict(library.as_dict()).as_dict() == library.as_dict()


class TestSurfaceHelpers:
    def test_describe_empty_state(self) -> None:
        assert describe_empty_state(make_state()) == "[notes] Nothing here -> note.create"

    def test_group_by_tone(self) -> None:
        grouped = group_states_by_tone(DEFAULT_EMPTY_STATES)
        assert "accent" in grouped
        assert grouped == dict(sorted(grouped.items()))
        for tone, states in grouped.items():
            assert all(state.illustration.tone == tone for state in states)
