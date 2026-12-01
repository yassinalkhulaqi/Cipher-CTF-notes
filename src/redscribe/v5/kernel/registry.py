"""Additive registries for commands, surfaces, and themes.

Registries are intentionally independent of the service layer. They validate at
registration time, never at lookup time, so a malformed command can never reach
the palette. Lookups are pure reads and return immutable tuples, which makes it
safe for the frontend to mirror them without locks.

The fuzzy matcher is a small, dependency-free scorer. It rewards, in order:
exact ids, title prefixes, word prefixes, and finally ordered subsequence
matches. It never throws on unusual input — an empty query simply returns the
highest-priority commands.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from .types import (
    Capability,
    CommandContext,
    CommandId,
    CommandSpec,
    KeyBinding,
    SurfaceId,
    ThemeName,
    surface_id,
    validate_command_spec,
)

__all__ = [
    "BUILTIN_COMMANDS",
    "BUILTIN_SURFACES",
    "CommandRegistry",
    "DuplicateRegistrationError",
    "RegistryBundle",
    "ScoredCommand",
    "SurfaceRegistry",
    "ThemeRegistry",
    "UnknownRegistrationError",
    "builtin_commands",
    "fuzzy_score",
]


class DuplicateRegistrationError(ValueError):
    """Raised when a registry key is registered twice."""


class UnknownRegistrationError(KeyError):
    """Raised when a lookup references an unregistered key."""


@dataclass(frozen=True, slots=True)
class ScoredCommand:
    """A command plus its relevance for one query."""

    spec: CommandSpec
    score: int
    matched: tuple[str, ...] = ()

    @property
    def label(self) -> str:
        """Display label for the palette row."""
        return self.spec.title

    def sort_key(self) -> tuple[int, int, str]:
        """Stable ordering key: score, priority, then id."""
        return (-self.score, -self.spec.priority, str(self.spec.id))


def fuzzy_score(query: str, text: str) -> tuple[int, tuple[str, ...]]:
    """Score ``query`` against ``text`` using four increasingly loose tiers.

    Returns ``(0, ())`` when there is no ordered subsequence match. Scores are
    bounded so that no single tier overwhelms the others.
    """
    needle = query.strip().lower()
    haystack = text.strip().lower()
    if not needle:
        return (1, ())
    if needle == haystack:
        return (100, (haystack,))
    if haystack.startswith(needle):
        return (80, (haystack[: len(needle)],))
    words = tuple(word for word in haystack.replace(".", " ").split() if word)
    prefix_hits = tuple(word for word in words if word.startswith(needle))
    if prefix_hits:
        return (60, prefix_hits)
    if needle in haystack:
        return (40, (needle,))
    position = 0
    ordered: list[str] = []
    for char in needle:
        found = haystack.find(char, position)
        if found < 0:
            return (0, ())
        ordered.append(char)
        position = found + 1
    return (10, tuple(ordered))


def _spec(
    key: str,
    title: str,
    category: str,
    summary: str,
    binding: str,
    keywords: Sequence[str],
    requires: frozenset[Capability] = frozenset(),
    icon: str = "circle",
    priority: int = 0,
    danger: bool = False,
) -> CommandSpec:
    """Build a validated command spec from compact arguments."""
    return CommandSpec(
        id=CommandId(key),
        title=title,
        category=category,
        summary=summary,
        binding=KeyBinding.parse(binding),
        keywords=tuple(keywords),
        requires=requires,
        icon=icon,
        priority=priority,
        danger=danger,
    )


BUILTIN_COMMANDS: Final[tuple[CommandSpec, ...]] = (
    _spec(
        "file.new",
        "New note",
        "File",
        "Create a blank note",
        "Ctrl+N",
        ("create", "blank"),
        icon="plus",
        priority=20,
    ),
    _spec(
        "file.open",
        "Open note",
        "File",
        "Open a note by title",
        "Ctrl+O",
        ("find", "load"),
        icon="folder",
    ),
    _spec(
        "file.save",
        "Save note",
        "File",
        "Persist the active note",
        "Ctrl+S",
        ("write", "persist"),
        requires=frozenset({Capability.EDIT}),
        icon="save",
        priority=30,
    ),
    _spec(
        "file.export",
        "Export workspace",
        "File",
        "Export notes as portable JSON",
        "Ctrl+Shift+E",
        ("download", "backup"),
        requires=frozenset({Capability.EXPORT}),
        icon="download",
    ),
    _spec(
        "edit.undo",
        "Undo",
        "Edit",
        "Reverse the last edit",
        "Ctrl+Z",
        ("revert",),
        requires=frozenset({Capability.EDIT}),
        icon="undo",
    ),
    _spec(
        "edit.redo",
        "Redo",
        "Edit",
        "Reapply the last undone edit",
        "Ctrl+Shift+Z",
        ("repeat",),
        requires=frozenset({Capability.EDIT}),
        icon="redo",
    ),
    _spec(
        "edit.find",
        "Find in note",
        "Edit",
        "Search inside the active note",
        "Ctrl+F",
        ("search", "locate"),
        icon="search",
    ),
    _spec(
        "view.command-palette",
        "Command palette",
        "View",
        "Open the universal command surface",
        "Ctrl+Shift+P",
        ("commands", "actions"),
        icon="terminal",
        priority=40,
    ),
    _spec(
        "view.focus-mode",
        "Toggle focus mode",
        "View",
        "Hide peripheral chrome",
        "Ctrl+Shift+F",
        ("zen", "distraction"),
        icon="focus",
    ),
    _spec(
        "view.sidebar",
        "Toggle sidebar",
        "View",
        "Show or hide the navigation rail",
        "Ctrl+B",
        ("panel", "rail"),
        icon="panel-left",
    ),
    _spec(
        "view.inspector",
        "Toggle inspector",
        "View",
        "Show or hide the detail inspector",
        "Ctrl+I",
        ("details", "metadata"),
        icon="panel-right",
    ),
    _spec(
        "search.global",
        "Search everything",
        "Search",
        "Full-text search across the vault",
        "Ctrl+Shift+F",
        ("query", "find"),
        requires=frozenset({Capability.SEARCH}),
        icon="search",
        priority=10,
    ),
    _spec(
        "search.filters",
        "Edit filters",
        "Search",
        "Add facets to the current search",
        "Ctrl+Shift+D",
        ("facet", "filter"),
        requires=frozenset({Capability.SEARCH}),
        icon="filter",
    ),
    _spec(
        "theme.next",
        "Cycle theme",
        "Appearance",
        "Switch to the next palette",
        "Ctrl+Shift+T",
        ("color", "dark", "light"),
        icon="palette",
    ),
    _spec(
        "theme.density",
        "Cycle density",
        "Appearance",
        "Change row height and spacing",
        "Ctrl+Shift+D",
        ("compact", "comfortable"),
        icon="rows",
    ),
    _spec(
        "a11y.reduced-motion",
        "Reduce motion",
        "Appearance",
        "Limit animation to opacity only",
        "Ctrl+Shift+M",
        ("animation", "accessibility"),
        icon="motion",
    ),
    _spec(
        "vault.lock",
        "Lock vault",
        "Security",
        "Lock all sensitive content",
        "Ctrl+Shift+L",
        ("privacy", "secure"),
        requires=frozenset({Capability.VAULT}),
        icon="lock",
        danger=True,
    ),
    _spec(
        "automation.run",
        "Run playbook",
        "Automation",
        "Execute the selected playbook",
        "Ctrl+Shift+R",
        ("dag", "workflow"),
        requires=frozenset({Capability.AUTOMATION}),
        icon="play",
        danger=True,
    ),
    _spec(
        "graph.recenter",
        "Recenter graph",
        "Graph",
        "Fit the entity graph to the viewport",
        "Ctrl+0",
        ("fit", "view"),
        requires=frozenset({Capability.GRAPH}),
        icon="network",
    ),
    _spec(
        "settings.open",
        "Open settings",
        "Settings",
        "Edit interface preferences",
        "Ctrl+Comma",
        ("preferences", "options"),
        requires=frozenset({Capability.SETTINGS}),
        icon="settings",
    ),
)


BUILTIN_SURFACES: Final[tuple[tuple[str, str, str, int], ...]] = (
    ("workbench.main", "Workbench", "layout", 0),
    ("workbench.notes", "Notes", "file-text", 10),
    ("workbench.findings", "Findings", "shield", 20),
    ("workbench.evidence", "Evidence", "microscope", 30),
    ("workbench.graph", "Graph", "network", 40),
    ("workbench.reports", "Reports", "file-chart", 50),
    ("palette.root", "Command palette", "terminal", 90),
    ("inspector.root", "Inspector", "panel-right", 95),
)


def builtin_commands() -> tuple[CommandSpec, ...]:
    """Return a fresh tuple of the built-in command specs."""
    return BUILTIN_COMMANDS


class CommandRegistry:
    """Mutable registration store with pure query methods."""

    def __init__(self, specs: Iterable[CommandSpec] = ()) -> None:
        self._specs: dict[str, CommandSpec] = {}
        for spec in specs:
            self.register(spec)

    def register(self, spec: CommandSpec) -> CommandSpec:
        """Validate and add a spec; return it on success."""
        key = str(spec.id)
        problems = validate_command_spec(spec)
        if problems:
            raise ValueError(f"invalid command {key}: {'; '.join(problems)}")
        if key in self._specs:
            raise DuplicateRegistrationError(f"command already registered: {key}")
        self._specs[key] = spec
        return spec

    def unregister(self, key: str | CommandId) -> CommandSpec | None:
        """Remove and return a spec, or ``None`` when absent."""
        return self._specs.pop(str(key), None)

    def get(self, key: str | CommandId) -> CommandSpec | None:
        """Look up one spec by id."""
        return self._specs.get(str(key))

    def require(self, key: str | CommandId) -> CommandSpec:
        """Look up one spec, raising when it does not exist."""
        spec = self.get(key)
        if spec is None:
            raise UnknownRegistrationError(f"unknown command: {key}")
        return spec

    def all(self) -> tuple[CommandSpec, ...]:
        """Return every spec in deterministic id order."""
        return tuple(self._specs[key] for key in sorted(self._specs))

    def by_group(self) -> dict[str, tuple[CommandSpec, ...]]:
        """Group specs by their first id segment."""
        groups: dict[str, list[CommandSpec]] = {}
        for spec in self.all():
            groups.setdefault(spec.id.group, []).append(spec)
        return {name: tuple(items) for name, items in sorted(groups.items())}

    def match_binding(self, binding: KeyBinding, context: CommandContext) -> CommandSpec | None:
        """Return the highest-priority visible command bound to a chord."""
        candidates = [
            spec
            for spec in self.all()
            if spec.binding is not None
            and spec.binding.matches(binding)
            and not spec.hidden
            and spec.allowed_for(context.capabilities)
        ]
        if not candidates:
            return None
        return sorted(candidates, key=lambda spec: (-spec.priority, str(spec.id)))[0]

    def search(
        self, query: str, context: CommandContext, limit: int = 12
    ) -> tuple[ScoredCommand, ...]:
        """Rank visible, permitted commands for a palette query."""
        if limit < 1:
            return ()
        results: list[ScoredCommand] = []
        for spec in self.all():
            if spec.hidden or not spec.allowed_for(context.capabilities):
                continue
            score, matched = fuzzy_score(query, spec.search_text())
            if score and query.strip():
                score += 1 if fuzzy_score(query, spec.title)[0] >= 60 else 0
            if score or not query.strip():
                if query.strip() and score == 0:
                    continue
                results.append(ScoredCommand(spec=spec, score=score, matched=matched))
        results.sort(key=ScoredCommand.sort_key)
        return tuple(results[:limit])

    def conflicts(self) -> tuple[tuple[CommandId, CommandId], ...]:
        """Return pairs of visible commands sharing a keybinding and capability set."""
        seen: dict[tuple[str, str], CommandId] = {}
        pairs: list[tuple[CommandId, CommandId]] = []
        for spec in self.all():
            if spec.binding is None or spec.hidden:
                continue
            key = (str(spec.binding), ",".join(sorted(item.value for item in spec.requires)))
            previous = seen.get(key)
            if previous is not None:
                pairs.append((previous, spec.id))
            else:
                seen[key] = spec.id
        return tuple(pairs)

    def __len__(self) -> int:
        return len(self._specs)

    def __contains__(self, key: object) -> bool:
        return isinstance(key, str) and key in self._specs


@dataclass(frozen=True, slots=True)
class SurfaceRecord:
    """A registered navigation surface."""

    id: SurfaceId
    title: str
    icon: str
    order: int

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise ValueError("surface title must not be blank")


class SurfaceRegistry:
    """Ordered registry of named application surfaces."""

    def __init__(self, records: Iterable[SurfaceRecord] = ()) -> None:
        self._records: dict[str, SurfaceRecord] = {}
        for record in records:
            self.register(record)

    @classmethod
    def from_definitions(cls, definitions: Iterable[tuple[str, str, str, int]]) -> SurfaceRegistry:
        """Build a registry from ``(id, title, icon, order)`` tuples."""
        return cls(
            SurfaceRecord(SurfaceId(key), title, icon, order)
            for key, title, icon, order in definitions
        )

    def register(self, record: SurfaceRecord) -> SurfaceRecord:
        """Add a surface, rejecting duplicate ids."""
        key = str(record.id)
        if key in self._records:
            raise DuplicateRegistrationError(f"surface already registered: {key}")
        self._records[key] = record
        return record

    def get(self, key: str | SurfaceId) -> SurfaceRecord | None:
        """Look up a surface by id."""
        return self._records.get(str(key))

    def all(self) -> tuple[SurfaceRecord, ...]:
        """Return surfaces in navigation order."""
        return tuple(sorted(self._records.values(), key=lambda item: (item.order, str(item.id))))

    def titles(self) -> Mapping[str, str]:
        """Map surface ids to their display titles."""
        return {str(record.id): record.title for record in self.all()}

    def default(self) -> SurfaceRecord:
        """Return the lowest-order surface."""
        records = self.all()
        if not records:
            raise UnknownRegistrationError("no surfaces registered")
        return records[0]

    def namespace(self, name: str) -> tuple[SurfaceRecord, ...]:
        """Return surfaces whose id starts with ``name``."""
        prefix = surface_id(name) + "."
        return tuple(record for record in self.all() if str(record.id).startswith(prefix))

    def __len__(self) -> int:
        return len(self._records)


class ThemeRegistry:
    """Registry of selectable palettes with stable ordering."""

    def __init__(self, themes: Iterable[ThemeName] = ()) -> None:
        self._themes: dict[ThemeName, str] = {}
        for theme in themes:
            self.register(theme)

    def register(self, theme: ThemeName, label: str | None = None) -> ThemeName:
        """Add a theme, rejecting duplicates."""
        if theme in self._themes:
            raise DuplicateRegistrationError(f"theme already registered: {theme.value}")
        self._themes[theme] = label or theme.label
        return theme

    def resolve(self, value: str) -> ThemeName:
        """Resolve a persisted theme string, falling back to ``LIGHT``."""
        for theme in ThemeName:
            if theme.value == value.strip().lower():
                return theme
        return ThemeName.LIGHT

    def labels(self) -> Mapping[str, str]:
        """Map theme values to labels."""
        return {theme.value: label for theme, label in self._themes.items()}

    def all(self) -> tuple[ThemeName, ...]:
        """Return registered themes in declaration order."""
        return tuple(self._themes)

    def cycle(self, current: ThemeName, step: int = 1) -> ThemeName:
        """Move forward or backward through registered themes."""
        themes = self.all()
        if not themes:
            return current
        position = themes.index(current) if current in themes else 0
        return themes[(position + step) % len(themes)]

    def __len__(self) -> int:
        return len(self._themes)


class RegistryBundle:
    """Convenience container that seeds all three registries."""

    def __init__(self, with_defaults: bool = True) -> None:
        self.commands = CommandRegistry()
        self.surfaces = SurfaceRegistry.from_definitions(BUILTIN_SURFACES)
        self.themes = ThemeRegistry()
        if with_defaults:
            self.seed_defaults()

    def seed_defaults(self) -> int:
        """Register built-in commands and themes; return the command count."""
        for spec in builtin_commands():
            if self.commands.get(spec.id) is None:
                self.commands.register(spec)
        for theme in ThemeName:
            if theme not in self.themes.all():
                self.themes.register(theme)
        return len(self.commands)

    def command_keys(self) -> tuple[str, ...]:
        """Sorted command ids for diagnostics."""
        return tuple(str(spec.id) for spec in self.commands.all())

    def surface_keys(self) -> tuple[str, ...]:
        """Sorted surface ids for diagnostics."""
        return tuple(sorted(str(record.id) for record in self.surfaces.all()))
