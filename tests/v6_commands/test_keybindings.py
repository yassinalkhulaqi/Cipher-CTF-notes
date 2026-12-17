"""Tests for keybinding parsing, platform resolution and conflict detection."""

from __future__ import annotations

import pytest

from redscribe.v6.commands.keybindings import (
    BoundBinding,
    KeyEvent,
    binding_key,
    chord_from_event,
    conflict_issue,
    current_platform,
    detect_conflicts,
    format_binding,
    format_stroke,
    hint_for,
    match_event,
    normalize_binding,
    parse_binding,
    resolve_binding,
    try_parse_binding,
    validate_binding,
)
from redscribe.v6.commands.types import KeyChord, KeyStroke, Platform


class TestParsing:
    def test_parse_binding(self) -> None:
        chord = parse_binding("Mod+K")
        assert chord.strokes[0].modifiers == ("mod",)

    def test_parse_rejects_blank(self) -> None:
        with pytest.raises(ValueError, match="cannot be blank"):
            parse_binding("  ")

    def test_try_parse(self) -> None:
        assert try_parse_binding("Ctrl+K") is not None
        assert try_parse_binding("Ctrl+") is None
        assert try_parse_binding("nope") is None

    def test_normalize_binding(self) -> None:
        assert normalize_binding("cmd+shift+p", Platform.MAC) == "⇧⌘P"
        assert normalize_binding("Mod+K", Platform.WINDOWS) == "Ctrl+K"

    def test_resolve_binding(self) -> None:
        resolved = resolve_binding(KeyChord.parse("Mod+K"), Platform.MAC)
        assert resolved.strokes[0].modifiers == ("meta",)

    def test_binding_key(self) -> None:
        assert binding_key(KeyChord.parse("Mod+K"), Platform.LINUX) == "ctrl+k"
        assert binding_key(KeyChord.parse("Mod+K"), Platform.MAC) == "meta+k"


class TestFormatting:
    def test_format_stroke(self) -> None:
        assert format_stroke(KeyStroke.parse("ctrl+shift+p")) == "Ctrl+Shift+P"
        assert format_stroke(KeyStroke.parse("g")) == "G"

    def test_format_binding(self) -> None:
        assert format_binding(KeyChord.parse("Mod+K"), Platform.MAC) == "⌘K"
        assert format_binding(KeyChord.parse("g g"), Platform.LINUX) == "G G"

    def test_hint_for(self) -> None:
        assert hint_for(None) == ""
        assert hint_for(KeyChord.parse("Mod+K"), Platform.LINUX) == "Ctrl+K"


class TestMatching:
    def test_match_event(self) -> None:
        chord = KeyChord.parse("Mod+K")
        assert match_event(chord, KeyEvent(key="k", ctrl=True), Platform.LINUX)
        assert match_event(chord, KeyEvent(key="k", meta=True), Platform.MAC)
        assert not match_event(chord, KeyEvent(key="k"), Platform.LINUX)

    def test_key_event_matches(self) -> None:
        event = KeyEvent(key="p", ctrl=True, shift=True)
        assert event.matches(KeyStroke.parse("Ctrl+Shift+P"))
        assert not event.matches(KeyStroke.parse("Ctrl+P"))

    def test_chord_from_event(self) -> None:
        chord = chord_from_event(KeyEvent(key="k", ctrl=True, shift=True))
        assert chord.label() == "Ctrl+Shift+K"
        assert chord_from_event(KeyEvent(key="g")).label() == "G"

    def test_matching_rejects_mod(self) -> None:
        with pytest.raises(ValueError, match="Resolve Mod"):
            KeyStroke.parse("Mod+K").matches(key="k", ctrl=True)


class TestValidation:
    @pytest.mark.parametrize("text", ["Mod+K", "Ctrl+Shift+P", "g g", "F5"])
    def test_valid(self, text: str) -> None:
        assert validate_binding(text) == ()

    @pytest.mark.parametrize("text", ["", "Ctrl+", "Hyper+K", "g g g g g"])
    def test_invalid(self, text: str) -> None:
        issues = validate_binding(text)
        assert len(issues) == 1
        assert issues[0].code == "invalid_binding"

    def test_non_text(self) -> None:
        assert validate_binding(3)[0].code == "invalid_binding"

    def test_custom_path(self) -> None:
        assert validate_binding("", "bindings[0]")[0].path == "bindings[0]"


class TestConflicts:
    def test_detects_definite_conflict(self) -> None:
        bindings = (
            BoundBinding(command_id="file.save", chord=KeyChord.parse("Ctrl+S")),
            BoundBinding(command_id="file.save_as", chord=KeyChord.parse("Mod+S")),
        )
        conflicts = detect_conflicts(bindings, Platform.LINUX)
        assert len(conflicts) == 1
        assert conflicts[0].definite
        assert conflicts[0].severity == "error"
        assert conflicts[0].command_ids == ("file.save", "file.save_as")

    def test_disjoint_when_is_potential(self) -> None:
        bindings = (
            BoundBinding(command_id="a.one", chord=KeyChord.parse("Ctrl+S"), when="editor"),
            BoundBinding(command_id="b.two", chord=KeyChord.parse("Ctrl+S"), when="browser"),
        )
        conflicts = detect_conflicts(bindings, Platform.LINUX)
        assert len(conflicts) == 1
        assert not conflicts[0].definite
        assert conflicts[0].severity == "warning"

    def test_same_when_is_definite(self) -> None:
        bindings = (
            BoundBinding(command_id="a.one", chord=KeyChord.parse("Ctrl+S"), when="editor"),
            BoundBinding(command_id="b.two", chord=KeyChord.parse("Ctrl+S"), when="editor"),
        )
        assert detect_conflicts(bindings, Platform.LINUX)[0].definite

    def test_no_conflict_for_distinct_bindings(self) -> None:
        bindings = (
            BoundBinding(command_id="a.one", chord=KeyChord.parse("Ctrl+S")),
            BoundBinding(command_id="b.two", chord=KeyChord.parse("Ctrl+O")),
        )
        assert detect_conflicts(bindings) == ()

    def test_same_command_does_not_conflict(self) -> None:
        bindings = (
            BoundBinding(command_id="a.one", chord=KeyChord.parse("Ctrl+S")),
            BoundBinding(command_id="a.one", chord=KeyChord.parse("Mod+S")),
        )
        assert detect_conflicts(bindings) == ()

    def test_platform_changes_resolution(self) -> None:
        bindings = (
            BoundBinding(command_id="a.one", chord=KeyChord.parse("Ctrl+S")),
            BoundBinding(command_id="b.two", chord=KeyChord.parse("Mod+S")),
        )
        assert detect_conflicts(bindings, Platform.LINUX)
        assert detect_conflicts(bindings, Platform.MAC) == ()

    def test_conflict_issue(self) -> None:
        conflict = detect_conflicts(
            (
                BoundBinding(command_id="a", chord=KeyChord.parse("Ctrl+S")),
                BoundBinding(command_id="b", chord=KeyChord.parse("Ctrl+S")),
            )
        )[0]
        issue = conflict_issue(conflict)
        assert issue.code == "binding_conflict"
        assert "a, b" in issue.message
        assert conflict.as_dict()["severity"] == "error"

    def test_bound_binding_display(self) -> None:
        bound = BoundBinding(command_id="a", chord=KeyChord.parse("Mod+K"))
        assert bound.display == "Mod+K"


def test_current_platform_is_supported() -> None:
    assert current_platform() in tuple(Platform)
