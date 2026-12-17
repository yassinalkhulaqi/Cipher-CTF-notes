"""Tests for chord parsing and keyboard conflict detection."""

from __future__ import annotations

import pytest

from redscribe.v6.a11y.keyboard import (
    DEFAULT_SHORTCUTS,
    RESERVED_CHORDS,
    KeyboardError,
    KeyboardMap,
    chord_from_payload,
    chord_id,
    default_keyboard_map,
    detect_conflicts,
    format_chord,
    is_modifier,
    key_label,
    normalize_key,
    parse_chord,
    parse_chords,
    shortcut_rows,
)
from redscribe.v6.a11y.types import ConflictKind, IssueSeverity, KeyChord, ShortcutSpec


def shortcut(
    shortcut_id: str,
    chord: str,
    scope: str = "global",
) -> ShortcutSpec:
    return ShortcutSpec(
        id=shortcut_id,
        title=f"Shortcut {shortcut_id}",
        chord=parse_chord(chord),
        scope=scope,
    )


class TestParsing:
    @pytest.mark.parametrize(
        ("raw", "canonical"),
        [
            ("Ctrl+K", "ctrl+k"),
            ("shift+ctrl+K", "ctrl+shift+k"),
            ("Cmd+Option+P", "alt+meta+p"),
            ("super+shift+z", "shift+meta+z"),
            ("?", "?"),
            ("Escape", "escape"),
            ("Spacebar", "space"),
            ("ArrowUp", "arrowup"),
            ("Ctrl+Space", "ctrl+space"),
        ],
    )
    def test_parse(self, raw: str, canonical: str) -> None:
        chord = parse_chord(raw)
        assert chord.canonical == canonical
        assert chord_id(chord) == canonical

    @pytest.mark.parametrize("raw", ["", "   ", "ctrl", "ctrl+a+b", "hyper+k"])
    def test_parse_rejects(self, raw: str) -> None:
        with pytest.raises(ValueError):
            parse_chord(raw)

    def test_parse_passthrough(self) -> None:
        chord = KeyChord(key="k")
        assert parse_chord(chord) is chord
        assert parse_chords(["a", "b"]) == (KeyChord(key="a"), KeyChord(key="b"))

    def test_normalize(self) -> None:
        assert normalize_key("ESC") == "escape"
        assert normalize_key("Del") == "delete"
        assert normalize_key("A") == "a"
        assert is_modifier("Ctrl")
        assert not is_modifier("k")
        with pytest.raises(KeyboardError):
            normalize_key("")

    def test_labels(self) -> None:
        assert key_label("escape") == "Esc"
        assert key_label("arrowdown") == "Down"
        assert key_label("k") == "K"
        assert key_label("f1") == "F1"

    def test_format(self) -> None:
        chord = parse_chord("Shift+Ctrl+K")
        assert format_chord(chord) == "Ctrl+Shift+K"
        assert format_chord(chord, platform="mac") == "⌃⇧K"
        assert format_chord(parse_chord("?")) == "?"
        assert format_chord(parse_chord("Cmd+Option+P"), platform="mac") == "⌥⌘P"

    def test_payload(self) -> None:
        chord = parse_chord("Ctrl+Shift+K")
        assert chord_from_payload("ctrl+shift+k") == chord
        assert chord_from_payload(chord.as_dict()) == chord
        with pytest.raises(KeyboardError):
            chord_from_payload(42)

    def test_chord_matching(self) -> None:
        left = parse_chord("Ctrl+Shift+K")
        right = parse_chord("shift+ctrl+k")
        assert left.matches(right)
        assert not left.matches(parse_chord("ctrl+k"))

    def test_rows(self) -> None:
        rows = shortcut_rows(DEFAULT_SHORTCUTS)
        assert rows == tuple(sorted(rows, key=lambda row: row[0]))
        assert rows[0][0] == "command.palette"


class TestConflicts:
    def test_duplicate(self) -> None:
        conflicts = detect_conflicts([shortcut("a", "ctrl+k"), shortcut("b", "Ctrl+K")])
        assert len(conflicts) == 1
        conflict = conflicts[0]
        assert conflict.kind is ConflictKind.DUPLICATE
        assert conflict.severity is IssueSeverity.ERROR
        assert conflict.shortcut_ids == ("a", "b")

    def test_shadowed_across_scopes(self) -> None:
        conflicts = detect_conflicts(
            [shortcut("global.one", "ctrl+k", "global"), shortcut("local.one", "ctrl+k", "dialog")]
        )
        assert len(conflicts) == 1
        assert conflicts[0].kind is ConflictKind.SHADOWED
        assert conflicts[0].severity is IssueSeverity.WARNING
        assert conflicts[0].shortcut_ids == ("global.one", "local.one")

    def test_reserved(self) -> None:
        conflicts = detect_conflicts([shortcut("close", "ctrl+w")])
        assert len(conflicts) == 1
        assert conflicts[0].kind is ConflictKind.RESERVED

    def test_no_conflicts(self) -> None:
        assert detect_conflicts(DEFAULT_SHORTCUTS) == ()
        assert detect_conflicts([shortcut("a", "ctrl+k"), shortcut("b", "ctrl+j")]) == ()

    def test_rejects(self) -> None:
        with pytest.raises(KeyboardError):
            detect_conflicts(["ctrl+k"])  # type: ignore[list-item]


class TestKeyboardMap:
    def test_defaults(self) -> None:
        keyboard = default_keyboard_map()
        assert len(keyboard) == len(DEFAULT_SHORTCUTS)
        assert keyboard.shortcuts == tuple(sorted(DEFAULT_SHORTCUTS, key=lambda item: item.id))
        assert keyboard.scopes() == ("dialog", "editor", "global")
        assert keyboard.conflicts() == ()
        assert not keyboard.has_conflicts()
        assert len(keyboard.by_scope("editor")) == 3
        assert keyboard.get("command.palette") is not None

    def test_register_and_matches(self) -> None:
        keyboard = KeyboardMap()
        keyboard.register(shortcut("global.save", "ctrl+s", "global"))
        keyboard.register(shortcut("editor.save", "ctrl+s", "editor"))
        matches = keyboard.matches("Ctrl+S")
        assert [entry.id for entry in matches] == ["editor.save", "global.save"]
        assert [entry.id for entry in keyboard.matches("ctrl+s", scope="global")] == ["global.save"]
        assert keyboard.conflicts()[0].kind is ConflictKind.SHADOWED
        keyboard.unregister("editor.save")
        assert keyboard.conflicts() == ()
        assert not keyboard.unregister("editor.save")

    def test_duplicate_conflict(self) -> None:
        keyboard = KeyboardMap([shortcut("a", "ctrl+k"), shortcut("b", "ctrl+k")])
        assert keyboard.has_conflicts()

    def test_snapshot_roundtrip(self) -> None:
        keyboard = default_keyboard_map()
        snapshot = keyboard.snapshot()
        restored = KeyboardMap()
        restored.restore(snapshot)
        assert restored.shortcuts == keyboard.shortcuts
        assert restored.snapshot() == snapshot
        described = keyboard.as_dict()
        assert described["scopes"] == ["dialog", "editor", "global"]
        assert described["conflicts"] == []

    def test_restore_rejects(self) -> None:
        keyboard = KeyboardMap()
        with pytest.raises(KeyboardError):
            keyboard.restore({"shortcuts": "nope"})
        with pytest.raises(KeyboardError):
            keyboard.restore({"shortcuts": [{"id": "x"}]})

    def test_reserved_constant(self) -> None:
        assert "ctrl+w" in RESERVED_CHORDS
