"""Keyboard chord parsing, shortcut registry and conflict detection.

Chords are normalized into a :class:`KeyChord` (a modifier set plus one key),
so ``"Shift+Ctrl+K"`` and ``"ctrl+shift+k"`` are the same binding. The registry
keeps shortcuts sorted by id and reports three conflict classes:

- ``duplicate``: two shortcuts share a chord inside the same scope (error).
- ``shadowed``: a local scope binds a chord already used globally (warning).
- ``reserved``: the chord belongs to the browser or operating system (warning).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from redscribe.v6.a11y.types import (
    MAX_SHORTCUTS,
    ConflictKind,
    IssueSeverity,
    KeyboardConflict,
    KeyChord,
    ShortcutSpec,
)

MODIFIER_ORDER: tuple[str, ...] = ("ctrl", "alt", "shift", "meta")

MODIFIER_ALIASES: Mapping[str, str] = {
    "ctrl": "ctrl",
    "control": "ctrl",
    "ctl": "ctrl",
    "alt": "alt",
    "opt": "alt",
    "option": "alt",
    "shift": "shift",
    "meta": "meta",
    "cmd": "meta",
    "command": "meta",
    "super": "meta",
    "win": "meta",
    "windows": "meta",
}

KEY_ALIASES: Mapping[str, str] = {
    " ": "space",
    "spacebar": "space",
    "esc": "escape",
    "del": "delete",
    "ins": "insert",
    "return": "enter",
    "up": "arrowup",
    "down": "arrowdown",
    "left": "arrowleft",
    "right": "arrowright",
    "pgup": "pageup",
    "pgdn": "pagedown",
}

KEY_LABELS: Mapping[str, str] = {
    "arrowup": "Up",
    "arrowdown": "Down",
    "arrowleft": "Left",
    "arrowright": "Right",
    "backspace": "Backspace",
    "delete": "Delete",
    "enter": "Enter",
    "escape": "Esc",
    "home": "Home",
    "end": "End",
    "insert": "Insert",
    "pageup": "Page Up",
    "pagedown": "Page Down",
    "space": "Space",
    "tab": "Tab",
}

MODIFIER_LABELS: Mapping[str, str] = {
    "ctrl": "Ctrl",
    "alt": "Alt",
    "shift": "Shift",
    "meta": "Meta",
}

MAC_MODIFIER_SYMBOLS: Mapping[str, str] = {
    "ctrl": "⌃",
    "alt": "⌥",
    "shift": "⇧",
    "meta": "⌘",
}

RESERVED_CHORDS: frozenset[str] = frozenset(
    {
        "alt+f4",
        "ctrl+n",
        "ctrl+r",
        "ctrl+t",
        "ctrl+w",
        "ctrl+shift+w",
        "f5",
        "meta+n",
        "meta+q",
        "meta+r",
        "meta+t",
        "meta+w",
    }
)


class KeyboardError(ValueError):
    """Raised for malformed chords or registry operations."""


def is_modifier(token: str) -> bool:
    """Return whether a token names a modifier."""
    return token.strip().casefold() in MODIFIER_ALIASES


def normalize_key(raw: str) -> str:
    """Normalize one key token into its canonical lowercase name."""
    if not isinstance(raw, str):
        raise KeyboardError(f"Invalid key: {raw}")
    token = raw.strip().casefold()
    if not token:
        raise KeyboardError("Key cannot be blank")
    return KEY_ALIASES.get(token, token)


def parse_chord(value: str | KeyChord) -> KeyChord:
    """Parse a chord such as ``Ctrl+Shift+K`` into a normalized value."""
    if isinstance(value, KeyChord):
        return value
    if not isinstance(value, str) or not value.strip():
        raise KeyboardError(f"Invalid chord: {value}")
    parts = [part for part in value.split("+") if part.strip()]
    if not parts:
        raise KeyboardError(f"Invalid chord: {value}")
    modifiers: set[str] = set()
    key = ""
    for token in parts:
        normalized = token.strip().casefold()
        if normalized in MODIFIER_ALIASES:
            modifiers.add(MODIFIER_ALIASES[normalized])
        elif key:
            raise KeyboardError(f"Chord has more than one key: {value}")
        else:
            key = normalize_key(token)
    if not key:
        raise KeyboardError(f"Chord has no key: {value}")
    return KeyChord(modifiers=frozenset(modifiers), key=key)


def chord_from_payload(value: object) -> KeyChord:
    """Rebuild a chord from a string or a decoded ``as_dict`` mapping."""
    if isinstance(value, KeyChord):
        return value
    if isinstance(value, str):
        return parse_chord(value)
    if isinstance(value, Mapping):
        modifiers = value.get("modifiers", ())
        if isinstance(modifiers, (str, bytes)) or not isinstance(modifiers, Iterable):
            raise KeyboardError("Chord modifiers must be a sequence")
        return KeyChord(
            modifiers=frozenset(str(item) for item in modifiers),
            key=str(value.get("key", "")),
        )
    raise KeyboardError(f"Invalid chord payload: {value}")


def key_label(key: str) -> str:
    """Return a display label for a key token."""
    normalized = normalize_key(key)
    if normalized in KEY_LABELS:
        return KEY_LABELS[normalized]
    if len(normalized) == 1:
        return normalized.upper()
    return normalized[:1].upper() + normalized[1:]


def format_chord(chord: KeyChord, *, platform: str = "generic") -> str:
    """Render a chord for display, using symbols on the ``mac`` platform."""
    normalized_platform = platform.strip().casefold()
    if normalized_platform == "mac":
        symbols = "".join(
            MAC_MODIFIER_SYMBOLS[name] for name in MODIFIER_ORDER if name in chord.modifiers
        )
        return f"{symbols}{key_label(chord.key)}"
    labels = [MODIFIER_LABELS[name] for name in MODIFIER_ORDER if name in chord.modifiers]
    return "+".join([*labels, key_label(chord.key)])


def chord_id(chord: KeyChord) -> str:
    """Return the canonical lowercase chord identifier."""
    return chord.canonical


def parse_chords(values: Iterable[str]) -> tuple[KeyChord, ...]:
    """Parse several chord strings in order."""
    return tuple(parse_chord(value) for value in values)


def detect_conflicts(
    shortcuts: Iterable[ShortcutSpec],
    *,
    reserved: Iterable[str] = RESERVED_CHORDS,
) -> tuple[KeyboardConflict, ...]:
    """Return conflicts for a collection of shortcuts, sorted by chord."""
    entries = tuple(shortcuts)
    for entry in entries:
        if not isinstance(entry, ShortcutSpec):
            raise KeyboardError("Conflicts are computed over ShortcutSpec values")
    reserved_ids = frozenset(str(item).strip().casefold() for item in reserved)
    grouped: dict[str, list[ShortcutSpec]] = {}
    for entry in entries:
        grouped.setdefault(entry.chord.canonical, []).append(entry)
    conflicts: list[KeyboardConflict] = []
    for canonical in sorted(grouped):
        group = sorted(grouped[canonical], key=lambda item: item.id)
        scopes = sorted({item.scope for item in group})
        ids = tuple(item.id for item in group)
        chord = group[0].chord
        label = format_chord(chord)
        if len(group) > 1 and len(scopes) == 1:
            conflicts.append(
                KeyboardConflict(
                    chord=chord,
                    shortcut_ids=ids,
                    kind=ConflictKind.DUPLICATE,
                    severity=IssueSeverity.ERROR,
                    hint=(
                        f"{label} is bound {len(group)} times in scope '{scopes[0]}'; "
                        "keep one shortcut or move one to another scope."
                    ),
                )
            )
        elif len(scopes) > 1:
            conflicts.append(
                KeyboardConflict(
                    chord=chord,
                    shortcut_ids=ids,
                    kind=ConflictKind.SHADOWED,
                    severity=IssueSeverity.WARNING,
                    hint=(
                        f"{label} is bound in several scopes ({', '.join(scopes)}); "
                        "the most specific scope wins while a dialog is open."
                    ),
                )
            )
        if canonical in reserved_ids:
            conflicts.append(
                KeyboardConflict(
                    chord=chord,
                    shortcut_ids=ids,
                    kind=ConflictKind.RESERVED,
                    severity=IssueSeverity.WARNING,
                    hint=f"{label} is reserved by the browser or operating system.",
                )
            )
    return tuple(conflicts)


DEFAULT_SHORTCUTS: tuple[ShortcutSpec, ...] = (
    ShortcutSpec(
        id="command.palette",
        title="Open command palette",
        chord=KeyChord(modifiers=frozenset({"ctrl"}), key="k"),
        scope="global",
        description="Search and run any registered command.",
    ),
    ShortcutSpec(
        id="search.global",
        title="Search the vault",
        chord=KeyChord(modifiers=frozenset({"ctrl", "shift"}), key="f"),
        scope="global",
        description="Focus the global search field.",
    ),
    ShortcutSpec(
        id="sidebar.toggle",
        title="Toggle sidebar",
        chord=KeyChord(modifiers=frozenset({"ctrl"}), key="b"),
        scope="global",
        description="Show or hide the navigator dock.",
    ),
    ShortcutSpec(
        id="help.shortcuts",
        title="Show shortcuts",
        chord=KeyChord(key="?"),
        scope="global",
        description="Open the keyboard shortcut reference.",
    ),
    ShortcutSpec(
        id="locale.next",
        title="Next locale",
        chord=KeyChord(modifiers=frozenset({"ctrl", "alt"}), key="l"),
        scope="global",
        description="Cycle through the available locales.",
    ),
    ShortcutSpec(
        id="reading.cycle",
        title="Cycle reading mode",
        chord=KeyChord(modifiers=frozenset({"ctrl", "alt"}), key="r"),
        scope="global",
        description="Switch between standard, dyslexia and high-contrast reading.",
    ),
    ShortcutSpec(
        id="editor.save",
        title="Save document",
        chord=KeyChord(modifiers=frozenset({"ctrl"}), key="s"),
        scope="editor",
        description="Persist the active document.",
        allow_in_editable=True,
    ),
    ShortcutSpec(
        id="history.undo",
        title="Undo",
        chord=KeyChord(modifiers=frozenset({"ctrl"}), key="z"),
        scope="editor",
        description="Undo the last edit.",
        allow_in_editable=True,
    ),
    ShortcutSpec(
        id="history.redo",
        title="Redo",
        chord=KeyChord(modifiers=frozenset({"ctrl", "shift"}), key="z"),
        scope="editor",
        description="Redo the last undone edit.",
        allow_in_editable=True,
    ),
    ShortcutSpec(
        id="dialog.close",
        title="Close dialog",
        chord=KeyChord(key="escape"),
        scope="dialog",
        description="Dismiss the focused dialog or menu.",
    ),
)


class KeyboardMap:
    """An ordered registry of shortcuts with deterministic conflict reports."""

    def __init__(self, shortcuts: Iterable[ShortcutSpec] = ()) -> None:
        self._shortcuts: dict[str, ShortcutSpec] = {}
        for entry in shortcuts:
            self.register(entry)

    def __len__(self) -> int:
        """Return the number of registered shortcuts."""
        return len(self._shortcuts)

    @property
    def shortcuts(self) -> tuple[ShortcutSpec, ...]:
        """Return shortcuts sorted by id."""
        return tuple(self._shortcuts[key] for key in sorted(self._shortcuts))

    def get(self, shortcut_id: str) -> ShortcutSpec | None:
        """Return one shortcut by id."""
        return self._shortcuts.get(shortcut_id)

    def register(self, spec: ShortcutSpec) -> ShortcutSpec:
        """Register or replace a shortcut, enforcing the registry bound."""
        if not isinstance(spec, ShortcutSpec):
            raise KeyboardError("Shortcuts must be ShortcutSpec values")
        if spec.id not in self._shortcuts and len(self._shortcuts) >= MAX_SHORTCUTS:
            raise KeyboardError(f"Keyboard map supports at most {MAX_SHORTCUTS} shortcuts")
        self._shortcuts[spec.id] = spec
        return spec

    def unregister(self, shortcut_id: str) -> bool:
        """Remove a shortcut and report whether it existed."""
        return self._shortcuts.pop(shortcut_id, None) is not None

    def by_scope(self, scope: str) -> tuple[ShortcutSpec, ...]:
        """Return shortcuts in one scope, sorted by id."""
        return tuple(entry for entry in self.shortcuts if entry.scope == scope)

    def scopes(self) -> tuple[str, ...]:
        """Return the used scopes in sorted order."""
        return tuple(sorted({entry.scope for entry in self._shortcuts.values()}))

    def matches(
        self,
        chord: KeyChord | str,
        *,
        scope: str | None = None,
    ) -> tuple[ShortcutSpec, ...]:
        """Return shortcuts bound to a chord, most specific scope first."""
        wanted = parse_chord(chord)
        found = [
            entry
            for entry in self._shortcuts.values()
            if entry.chord.matches(wanted) and (scope is None or entry.scope == scope)
        ]
        return tuple(sorted(found, key=lambda entry: (entry.scope == "global", entry.id)))

    def conflicts(self) -> tuple[KeyboardConflict, ...]:
        """Return conflicts across all registered shortcuts."""
        return detect_conflicts(self._shortcuts.values())

    def has_conflicts(self) -> bool:
        """Return whether any error-level conflict exists."""
        return any(conflict.severity is IssueSeverity.ERROR for conflict in self.conflicts())

    def snapshot(self) -> dict[str, object]:
        """Return a JSON-safe snapshot of the registry."""
        return {"shortcuts": [entry.as_dict() for entry in self.shortcuts]}

    def restore(self, payload: Mapping[str, object]) -> None:
        """Replace the registry from a snapshot produced by :meth:`snapshot`."""
        if not isinstance(payload, Mapping):
            raise KeyboardError("Keyboard snapshot must be a mapping")
        raw = payload.get("shortcuts", ())
        if isinstance(raw, (str, bytes)) or not isinstance(raw, Iterable):
            raise KeyboardError("Keyboard snapshot shortcuts must be a sequence")
        restored: dict[str, ShortcutSpec] = {}
        for entry in raw:
            if not isinstance(entry, Mapping):
                raise KeyboardError("Shortcut entries must be mappings")
            try:
                spec = ShortcutSpec(
                    id=str(entry["id"]),
                    title=str(entry["title"]),
                    chord=chord_from_payload(entry["chord"]),
                    scope=str(entry.get("scope", "global")),
                    description=str(entry.get("description", "")),
                    allow_in_editable=bool(entry.get("allow_in_editable", False)),
                )
            except (KeyError, ValueError) as error:
                raise KeyboardError(f"Invalid shortcut entry: {error}") from error
            restored[spec.id] = spec
        self._shortcuts = restored

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe description of the registry and its conflicts."""
        return {
            "shortcuts": [entry.as_dict() for entry in self.shortcuts],
            "scopes": list(self.scopes()),
            "conflicts": [conflict.as_dict() for conflict in self.conflicts()],
        }


def default_keyboard_map() -> KeyboardMap:
    """Build the registry with the shipped default shortcuts."""
    return KeyboardMap(DEFAULT_SHORTCUTS)


def shortcut_rows(shortcuts: Iterable[ShortcutSpec]) -> tuple[tuple[str, str, str, str], ...]:
    """Return ``(id, chord, title, scope)`` rows for tables."""
    return tuple(
        (entry.id, format_chord(entry.chord), entry.title, entry.scope)
        for entry in sorted(shortcuts, key=lambda item: item.id)
    )
