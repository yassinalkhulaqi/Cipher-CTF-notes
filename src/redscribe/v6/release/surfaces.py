"""Empty states and skeleton layouts for every product surface.

An empty state explains why a screen has nothing to show and what to do next;
a skeleton layout describes the placeholder geometry shown while data loads.
Both are catalogued per surface and fully validated so the frontend can render
them from wire payloads without defensive checks.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.release.types import (
    MAX_KEY_LENGTH,
    MAX_TITLE_LENGTH,
    EmptySurface,
    IllustrationKind,
    SkeletonKind,
    as_int,
    require_int,
    require_key,
    require_ref_key,
    require_text,
)

MAX_BLOCKS = 24
MAX_EMPTY_MESSAGE = 320

ILLUSTRATION_TONES: tuple[str, ...] = (
    "accent",
    "success",
    "warning",
    "danger",
    "info",
    "neutral",
)

ACTION_TARGET_KINDS: tuple[str, ...] = ("command", "href")


@dataclass(frozen=True, slots=True)
class Illustration:
    """A deterministic descriptor of the drawing shown by an empty state."""

    name: str
    kind: IllustrationKind = IllustrationKind.GLYPH
    glyph: str = "◇"
    tone: str = "accent"

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", require_key(self.name, "illustration name"))
        object.__setattr__(self, "kind", IllustrationKind.parse(self.kind))
        glyph = require_text(self.glyph, "illustration glyph", 8)
        object.__setattr__(self, "glyph", glyph)
        tone = require_key(self.tone, "illustration tone")
        if tone not in ILLUSTRATION_TONES:
            raise ValueError(f"Unknown illustration tone: {tone}")
        object.__setattr__(self, "tone", tone)

    def describe(self) -> str:
        """Return a compact text description for accessibility labels."""
        return f"{self.kind.value}:{self.glyph} ({self.tone})"

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "kind": self.kind.value,
            "glyph": self.glyph,
            "tone": self.tone,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Illustration:
        """Build an illustration from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Illustration payload must be a mapping")
        return cls(
            name=str(raw.get("name", "")),
            kind=IllustrationKind.parse(str(raw.get("kind", IllustrationKind.GLYPH.value))),
            glyph=str(raw.get("glyph", "◇")),
            tone=str(raw.get("tone", "accent")),
        )


@dataclass(frozen=True, slots=True)
class EmptyAction:
    """The call to action offered by an empty state."""

    label: str
    command: str = ""
    href: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "label", require_text(self.label, "action label", MAX_TITLE_LENGTH)
        )
        if self.command:
            object.__setattr__(
                self,
                "command",
                require_ref_key(self.command, "action command"),
            )
        if self.href:
            href = require_text(self.href, "action href", MAX_KEY_LENGTH * 4)
            if not href.startswith(("https://", "/", "#")):
                raise ValueError("action href must be https, root-relative or an anchor")
            object.__setattr__(self, "href", href)
        if bool(self.command) == bool(self.href):
            raise ValueError("An action needs exactly one of command or href")

    @property
    def kind(self) -> str:
        """Return the target kind."""
        return "command" if self.command else "href"

    def target(self) -> str:
        """Return the command or href."""
        return self.command or self.href

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"label": self.label, "command": self.command, "href": self.href}

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> EmptyAction:
        """Build an action from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Empty action payload must be a mapping")
        return cls(
            label=str(raw.get("label", "")),
            command=str(raw.get("command", "")),
            href=str(raw.get("href", "")),
        )


@dataclass(frozen=True, slots=True)
class EmptyState:
    """A contextual empty state for one surface."""

    surface: EmptySurface
    title: str
    message: str
    illustration: Illustration
    primary: EmptyAction | None = None
    secondary: EmptyAction | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "surface", EmptySurface.parse(self.surface))
        object.__setattr__(self, "title", require_text(self.title, "empty title", MAX_TITLE_LENGTH))
        object.__setattr__(
            self,
            "message",
            require_text(self.message, "empty message", MAX_EMPTY_MESSAGE),
        )
        if not isinstance(self.illustration, Illustration):
            raise ValueError("Empty state illustration must be an Illustration")
        for name in ("primary", "secondary"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, EmptyAction):
                raise ValueError(f"Empty state {name} action must be an EmptyAction")

    @property
    def actions(self) -> tuple[EmptyAction, ...]:
        """Return the configured actions in display order."""
        return tuple(action for action in (self.primary, self.secondary) if action is not None)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "surface": self.surface.value,
            "title": self.title,
            "message": self.message,
            "illustration": self.illustration.as_dict(),
            "primary": None if self.primary is None else self.primary.as_dict(),
            "secondary": None if self.secondary is None else self.secondary.as_dict(),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> EmptyState:
        """Build an empty state from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Empty state payload must be a mapping")
        illustration = raw.get("illustration", {})
        primary = raw.get("primary")
        secondary = raw.get("secondary")
        return cls(
            surface=EmptySurface.parse(str(raw.get("surface", ""))),
            title=str(raw.get("title", "")),
            message=str(raw.get("message", "")),
            illustration=Illustration.from_dict(
                illustration if isinstance(illustration, Mapping) else {}
            ),
            primary=EmptyAction.from_dict(primary) if isinstance(primary, Mapping) else None,
            secondary=(
                EmptyAction.from_dict(secondary) if isinstance(secondary, Mapping) else None
            ),
        )


class EmptyStateCatalog:
    """A validated catalog of empty states keyed by surface."""

    def __init__(self, states: Iterable[EmptyState] = ()) -> None:
        self._states: dict[EmptySurface, EmptyState] = {}
        for state in states:
            self.register(state)

    def __len__(self) -> int:
        """Return the number of catalogued states."""
        return len(self._states)

    def __contains__(self, surface: object) -> bool:
        """Return whether a surface has an empty state."""
        return isinstance(surface, EmptySurface) and surface in self._states

    def register(self, state: EmptyState, *, replace: bool = False) -> EmptyState:
        """Add one empty state, refusing duplicates unless explicit."""
        if not isinstance(state, EmptyState):
            raise ValueError("Empty states must be EmptyState values")
        if state.surface in self._states and not replace:
            raise ValueError(f"Surface already has an empty state: {state.surface.value}")
        self._states[state.surface] = state
        return state

    def unregister(self, surface: EmptySurface | str) -> bool:
        """Remove an empty state and report whether it existed."""
        return self._states.pop(EmptySurface.parse(surface), None) is not None

    def get(self, surface: EmptySurface | str) -> EmptyState | None:
        """Return the empty state for a surface."""
        return self._states.get(EmptySurface.parse(surface))

    def require(self, surface: EmptySurface | str) -> EmptyState:
        """Return the empty state for a surface or raise ``KeyError``."""
        state = self.get(surface)
        if state is None:
            raise KeyError(f"No empty state for surface: {surface}")
        return state

    def surfaces(self) -> tuple[EmptySurface, ...]:
        """Return covered surfaces in enum order."""
        return tuple(member for member in EmptySurface if member in self._states)

    def ordered(self) -> tuple[EmptyState, ...]:
        """Return states in surface order."""
        return tuple(self._states[surface] for surface in self.surfaces())

    def missing(
        self,
        required: Iterable[EmptySurface] = tuple(EmptySurface),
    ) -> tuple[EmptySurface, ...]:
        """Return required surfaces that have no empty state."""
        return tuple(member for member in required if member not in self._states)

    def actions(self) -> tuple[EmptyAction, ...]:
        """Return every distinct action across the catalog."""
        seen: dict[tuple[str, str], EmptyAction] = {}
        for state in self.ordered():
            for action in state.actions:
                seen.setdefault((action.kind, action.target()), action)
        return tuple(seen[key] for key in sorted(seen))

    def validate(self) -> tuple[ValidationIssue, ...]:
        """Check catalog completeness and action health."""
        issues: list[ValidationIssue] = []
        for surface in self.missing():
            issues.append(
                ValidationIssue(
                    code="release.surfaces.missing_empty_state",
                    message=f"Surface {surface.value} has no empty state",
                    path=f"empty.{surface.value}",
                )
            )
        targets: dict[str, str] = {}
        for state in self.ordered():
            for action in state.actions:
                key = f"{action.kind}:{action.target()}"
                previous = targets.get(key)
                if previous is not None and previous != state.surface.value:
                    issues.append(
                        ValidationIssue(
                            code="release.surfaces.duplicate_action",
                            message=(
                                f"Action {key} is reused by {previous} and {state.surface.value}"
                            ),
                            path=f"empty.{state.surface.value}",
                        )
                    )
                targets[key] = state.surface.value
        return tuple(issues)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"states": [state.as_dict() for state in self.ordered()]}

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> EmptyStateCatalog:
        """Build a catalog from a decoded mapping."""
        entries = raw.get("states", ()) if isinstance(raw, Mapping) else ()
        if isinstance(entries, (str, bytes)) or not isinstance(entries, Iterable):
            raise ValueError("Empty states must be a sequence")
        return cls(EmptyState.from_dict(entry) for entry in entries if isinstance(entry, Mapping))


@dataclass(frozen=True, slots=True)
class SkeletonBlock:
    """One placeholder rectangle inside a loading skeleton."""

    kind: SkeletonKind
    width: int = 100
    height: int = 16
    lines: int = 1
    label: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", SkeletonKind.parse(self.kind))
        object.__setattr__(
            self,
            "width",
            require_int(self.width, "block width", minimum=1, maximum=100),
        )
        object.__setattr__(
            self,
            "height",
            require_int(self.height, "block height", minimum=1, maximum=640),
        )
        object.__setattr__(
            self,
            "lines",
            require_int(self.lines, "block lines", minimum=1, maximum=12),
        )
        if self.label:
            object.__setattr__(
                self,
                "label",
                require_text(self.label, "block label", MAX_TITLE_LENGTH),
            )

    @property
    def area(self) -> int:
        """Return the relative painted area in square pixels."""
        return self.width * self.height * self.lines

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind.value,
            "width": self.width,
            "height": self.height,
            "lines": self.lines,
            "label": self.label,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> SkeletonBlock:
        """Build a block from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Skeleton block payload must be a mapping")
        return cls(
            kind=SkeletonKind.parse(str(raw.get("kind", SkeletonKind.BLOCK.value))),
            width=as_int(raw.get("width"), 100),
            height=as_int(raw.get("height"), 16),
            lines=as_int(raw.get("lines"), 1),
            label=str(raw.get("label", "")),
        )


@dataclass(frozen=True, slots=True)
class SkeletonLayout:
    """A named stack of placeholder blocks for one surface."""

    name: str
    surface: EmptySurface
    blocks: tuple[SkeletonBlock, ...]
    label: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", require_key(self.name, "skeleton name"))
        object.__setattr__(self, "surface", EmptySurface.parse(self.surface))
        blocks = tuple(self.blocks)
        if not blocks:
            raise ValueError("A skeleton layout needs at least one block")
        if len(blocks) > MAX_BLOCKS:
            raise ValueError(f"A skeleton layout supports at most {MAX_BLOCKS} blocks")
        for block in blocks:
            if not isinstance(block, SkeletonBlock):
                raise ValueError("Skeleton blocks must be SkeletonBlock values")
        object.__setattr__(self, "blocks", blocks)
        if self.label:
            object.__setattr__(
                self,
                "label",
                require_text(self.label, "skeleton label", MAX_TITLE_LENGTH),
            )

    @property
    def block_count(self) -> int:
        """Return the number of blocks."""
        return len(self.blocks)

    @property
    def height(self) -> int:
        """Return the stacked height in pixels."""
        return sum(block.height * block.lines for block in self.blocks)

    @property
    def area(self) -> int:
        """Return the total relative painted area."""
        return sum(block.area for block in self.blocks)

    def kinds(self) -> tuple[SkeletonKind, ...]:
        """Return the distinct block kinds in first-seen order."""
        seen: dict[SkeletonKind, None] = {}
        for block in self.blocks:
            seen.setdefault(block.kind, None)
        return tuple(seen)

    def describe(self) -> str:
        """Return a compact text description."""
        kinds = ", ".join(kind.value for kind in self.kinds())
        return f"{self.surface.value}: {self.block_count} blocks, {self.height}px ({kinds})"

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "surface": self.surface.value,
            "label": self.label,
            "blocks": [block.as_dict() for block in self.blocks],
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> SkeletonLayout:
        """Build a layout from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Skeleton payload must be a mapping")
        blocks = raw.get("blocks", ())
        if isinstance(blocks, (str, bytes)) or not isinstance(blocks, Iterable):
            raise ValueError("Skeleton blocks must be a sequence")
        return cls(
            name=str(raw.get("name", "")),
            surface=EmptySurface.parse(str(raw.get("surface", ""))),
            label=str(raw.get("label", "")),
            blocks=tuple(
                SkeletonBlock.from_dict(entry) for entry in blocks if isinstance(entry, Mapping)
            ),
        )


class SkeletonLibrary:
    """A validated collection of skeleton layouts keyed by name."""

    def __init__(self, layouts: Iterable[SkeletonLayout] = ()) -> None:
        self._layouts: dict[str, SkeletonLayout] = {}
        for layout in layouts:
            self.register(layout)

    def __len__(self) -> int:
        """Return the number of layouts."""
        return len(self._layouts)

    def __contains__(self, name: object) -> bool:
        """Return whether a layout name exists."""
        return isinstance(name, str) and name in self._layouts

    def register(self, layout: SkeletonLayout, *, replace: bool = False) -> SkeletonLayout:
        """Add one layout, refusing duplicates unless explicit."""
        if not isinstance(layout, SkeletonLayout):
            raise ValueError("Skeletons must be SkeletonLayout values")
        if layout.name in self._layouts and not replace:
            raise ValueError(f"Duplicate skeleton: {layout.name}")
        self._layouts[layout.name] = layout
        return layout

    def unregister(self, name: str) -> bool:
        """Remove a layout and report whether it existed."""
        return self._layouts.pop(name, None) is not None

    def get(self, name: str) -> SkeletonLayout | None:
        """Return a layout by name."""
        return self._layouts.get(name)

    def require(self, name: str) -> SkeletonLayout:
        """Return a layout by name or raise ``KeyError``."""
        layout = self.get(name)
        if layout is None:
            raise KeyError(f"Unknown skeleton: {name}")
        return layout

    def names(self) -> tuple[str, ...]:
        """Return layout names in stable order."""
        return tuple(sorted(self._layouts))

    def ordered(self) -> tuple[SkeletonLayout, ...]:
        """Return layouts in name order."""
        return tuple(self._layouts[name] for name in self.names())

    def by_surface(self, surface: EmptySurface | str) -> tuple[SkeletonLayout, ...]:
        """Return layouts for one surface."""
        resolved = EmptySurface.parse(surface)
        return tuple(layout for layout in self.ordered() if layout.surface is resolved)

    def surfaces_without(self) -> tuple[EmptySurface, ...]:
        """Return surfaces that have no skeleton layout."""
        covered = {layout.surface for layout in self._layouts.values()}
        return tuple(member for member in EmptySurface if member not in covered)

    def validate(self) -> tuple[ValidationIssue, ...]:
        """Check layout health across the library."""
        issues: list[ValidationIssue] = []
        for layout in self.ordered():
            widths = {block.width for block in layout.blocks if block.kind is SkeletonKind.TEXT}
            if len(widths) > 3:
                issues.append(
                    ValidationIssue(
                        code="release.surfaces.skeleton_too_varied",
                        message="Text blocks should use at most three widths",
                        path=layout.name,
                    )
                )
            if layout.block_count > MAX_BLOCKS:
                issues.append(
                    ValidationIssue(
                        code="release.surfaces.skeleton_too_large",
                        message=f"Layout exceeds {MAX_BLOCKS} blocks",
                        path=layout.name,
                    )
                )
        return tuple(issues)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"layouts": [layout.as_dict() for layout in self.ordered()]}

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> SkeletonLibrary:
        """Build a library from a decoded mapping."""
        entries = raw.get("layouts", ()) if isinstance(raw, Mapping) else ()
        if isinstance(entries, (str, bytes)) or not isinstance(entries, Iterable):
            raise ValueError("Skeleton layouts must be a sequence")
        return cls(
            SkeletonLayout.from_dict(entry) for entry in entries if isinstance(entry, Mapping)
        )


def _action(label: str, command: str) -> EmptyAction:
    """Build a command action for the shipped catalog."""
    return EmptyAction(label=label, command=command)


DEFAULT_EMPTY_STATES: tuple[EmptyState, ...] = (
    EmptyState(
        surface=EmptySurface.NOTES,
        title="No notes yet",
        message="Start a note for your next engagement, CTF challenge or idea.",
        illustration=Illustration(name="notebook", glyph="✎"),
        primary=_action("New note", "note.create"),
        secondary=EmptyAction(label="Read the guide", href="#docs"),
    ),
    EmptyState(
        surface=EmptySurface.FINDINGS,
        title="No findings recorded",
        message="Findings capture impact, severity and the evidence behind a bug.",
        illustration=Illustration(name="shield", glyph="⚑", tone="warning"),
        primary=_action("Add finding", "finding.create"),
    ),
    EmptyState(
        surface=EmptySurface.EVIDENCE,
        title="No evidence attached",
        message="Attach screenshots, payloads and logs to back your findings.",
        illustration=Illustration(name="paperclip", glyph="⌘", tone="info"),
        primary=_action("Attach evidence", "evidence.attach"),
    ),
    EmptyState(
        surface=EmptySurface.GRAPH,
        title="The graph is empty",
        message="Link entities to see how notes, findings and evidence connect.",
        illustration=Illustration(name="nodes", kind=IllustrationKind.OUTLINE, glyph="◎"),
        primary=_action("Create a link", "graph.link"),
    ),
    EmptyState(
        surface=EmptySurface.SEARCH,
        title="No matches",
        message="Try a broader query, or clear filters to search everything.",
        illustration=Illustration(name="magnifier", glyph="⌕", tone="neutral"),
        primary=_action("Clear filters", "search.clear"),
    ),
    EmptyState(
        surface=EmptySurface.REPORTS,
        title="No reports drafted",
        message="Assemble findings into a report and export it in one step.",
        illustration=Illustration(name="document", glyph="▤"),
        primary=_action("New report", "report.create"),
    ),
    EmptyState(
        surface=EmptySurface.ACTIVITY,
        title="Nothing happened yet",
        message="Every change in RedScribe lands here as a replayable event.",
        illustration=Illustration(name="pulse", glyph="∿", tone="neutral"),
        primary=_action("Open the vault", "vault.open"),
    ),
    EmptyState(
        surface=EmptySurface.PLAYBOOKS,
        title="No playbooks installed",
        message="Playbooks turn a checklist into a repeatable, recorded workflow.",
        illustration=Illustration(name="route", glyph="⇢", tone="success"),
        primary=_action("Browse playbooks", "playbook.browse"),
    ),
    EmptyState(
        surface=EmptySurface.FLAGS,
        title="No feature flags",
        message="Define a flag to roll a feature out gradually and reversibly.",
        illustration=Illustration(name="toggle", glyph="◐", tone="accent"),
        primary=_action("Define a flag", "flag.create"),
    ),
    EmptyState(
        surface=EmptySurface.TOURS,
        title="All caught up",
        message="You have finished every onboarding tour available right now.",
        illustration=Illustration(name="checklist", glyph="✓", tone="success"),
        primary=_action("Replay a tour", "tour.replay"),
    ),
)


def default_empty_catalog() -> EmptyStateCatalog:
    """Build the empty-state catalog shipped with RedScribe."""
    return EmptyStateCatalog(DEFAULT_EMPTY_STATES)


DEFAULT_SKELETONS: tuple[SkeletonLayout, ...] = (
    SkeletonLayout(
        name="notes_list",
        surface=EmptySurface.NOTES,
        label="Loading notes",
        blocks=(
            SkeletonBlock(kind=SkeletonKind.CARD, width=100, height=72),
            SkeletonBlock(kind=SkeletonKind.TEXT, width=90, height=12, lines=2),
            SkeletonBlock(kind=SkeletonKind.TEXT, width=60, height=12),
        ),
    ),
    SkeletonLayout(
        name="findings_table",
        surface=EmptySurface.FINDINGS,
        label="Loading findings",
        blocks=(
            SkeletonBlock(kind=SkeletonKind.TABLE, width=100, height=28, lines=5),
            SkeletonBlock(kind=SkeletonKind.TEXT, width=40, height=12),
        ),
    ),
    SkeletonLayout(
        name="graph_canvas",
        surface=EmptySurface.GRAPH,
        label="Laying out the graph",
        blocks=(
            SkeletonBlock(kind=SkeletonKind.CHART, width=100, height=220),
            SkeletonBlock(kind=SkeletonKind.TEXT, width=50, height=12),
        ),
    ),
    SkeletonLayout(
        name="search_results",
        surface=EmptySurface.SEARCH,
        label="Searching",
        blocks=(
            SkeletonBlock(kind=SkeletonKind.TEXT, width=70, height=14, lines=3),
            SkeletonBlock(kind=SkeletonKind.LIST, width=100, height=20, lines=4),
        ),
    ),
    SkeletonLayout(
        name="activity_feed",
        surface=EmptySurface.ACTIVITY,
        label="Loading activity",
        blocks=(
            SkeletonBlock(kind=SkeletonKind.AVATAR, width=12, height=12),
            SkeletonBlock(kind=SkeletonKind.TEXT, width=80, height=12, lines=3),
            SkeletonBlock(kind=SkeletonKind.BLOCK, width=100, height=8),
            SkeletonBlock(kind=SkeletonKind.LIST, width=100, height=18, lines=3),
        ),
    ),
)


def default_skeleton_library() -> SkeletonLibrary:
    """Build the skeleton library shipped with RedScribe."""
    return SkeletonLibrary(DEFAULT_SKELETONS)


def describe_empty_state(state: EmptyState) -> str:
    """Render one empty state as a compact line."""
    action = state.primary.target() if state.primary is not None else "-"
    return f"[{state.surface.value}] {state.title} -> {action}"


def group_states_by_tone(
    states: Iterable[EmptyState],
) -> dict[str, tuple[EmptyState, ...]]:
    """Group empty states by illustration tone."""
    groups: dict[str, list[EmptyState]] = {}
    for state in states:
        groups.setdefault(state.illustration.tone, []).append(state)
    return {
        tone: tuple(sorted(entries, key=lambda item: item.surface.value))
        for tone, entries in sorted(groups.items())
    }
