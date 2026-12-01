"""The interface kernel service.

This is the single entry point the host application talks to. It couples the
registries, the undoable preference state, and an ordered event stream, and it
implements the built-in commands that manipulate the interface itself.

Handlers never receive raw user input: :meth:`dispatch` resolves a validated
``CommandId`` against a :class:`CommandContext`, checks capabilities, and only
then runs a handler. Unknown ids and forbidden commands return results instead
of raising, so a stale keybinding in a saved configuration cannot crash boot.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .registry import (
    CommandRegistry,
    RegistryBundle,
    ScoredCommand,
    SurfaceRecord,
)
from .state import PreferenceState, TransactionRecord
from .types import (
    Capability,
    CommandContext,
    CommandId,
    CommandResult,
    CommandSpec,
    CommandStatus,
    Density,
    Direction,
    EventKind,
    FocusRegion,
    InterfaceEvent,
    KeyBinding,
    MotionPolicy,
    SurfaceId,
    ThemeName,
    ThemePreference,
)

__all__ = [
    "DispatchOutcome",
    "InterfaceKernel",
    "KernelSnapshot",
    "builtin_capabilities",
]


ALL_CAPABILITIES: frozenset[Capability] = frozenset(Capability)


def builtin_capabilities() -> frozenset[Capability]:
    """Return the full capability set for a local, unlocked session."""
    return ALL_CAPABILITIES


@dataclass(frozen=True, slots=True)
class KernelSnapshot:
    """Serializable view of the kernel at one revision."""

    revision: int
    preferences: ThemePreference
    surface: SurfaceId
    focus: FocusRegion
    capabilities: tuple[str, ...]
    recent_commands: tuple[str, ...]
    event_sequence: int

    def describe(self) -> str:
        """One-line summary for diagnostics."""
        return (
            f"r{self.revision} {self.surface} on {self.preferences.theme.value} "
            f"({self.preferences.density.value})"
        )


@dataclass(frozen=True, slots=True)
class DispatchOutcome:
    """A command result together with the events it produced."""

    result: CommandResult
    events: tuple[InterfaceEvent, ...]
    preference_changed: bool

    @property
    def ok(self) -> bool:
        """True when the command succeeded."""
        return self.result.ok

    @property
    def event_count(self) -> int:
        """Number of events emitted by this dispatch."""
        return len(self.events)


class InterfaceKernel:
    """Coordinates registries, preferences, command dispatch, and events."""

    def __init__(
        self,
        registries: RegistryBundle | None = None,
        state: PreferenceState | None = None,
        capabilities: frozenset[Capability] | None = None,
    ) -> None:
        self.registries = registries or RegistryBundle()
        self.state = state or PreferenceState()
        self._capabilities = capabilities if capabilities is not None else builtin_capabilities()
        self._surface = self.registries.surfaces.default().id
        self._events: list[InterfaceEvent] = []
        self._sequence = 0
        self._recents: list[CommandId] = []
        self._max_recents = 12

    @property
    def capabilities(self) -> frozenset[Capability]:
        """Capabilities available in this session."""
        return self._capabilities

    @property
    def surface(self) -> SurfaceId:
        """Currently active surface."""
        return self._surface

    @property
    def preferences(self) -> ThemePreference:
        """Current interface preferences."""
        return self.state.current

    @property
    def command_registry(self) -> CommandRegistry:
        """The command registry used for dispatch."""
        return self.registries.commands

    def set_capabilities(self, capabilities: frozenset[Capability]) -> None:
        """Replace the capability set (used when the vault locks)."""
        self._capabilities = capabilities

    def _emit(
        self,
        kind: EventKind,
        topic: str,
        fields: Sequence[tuple[str, str]] = (),
    ) -> InterfaceEvent:
        """Append one event and return it."""
        self._sequence += 1
        event = InterfaceEvent(self._sequence, kind, topic, tuple(fields))
        self._events.append(event)
        return event

    def context(
        self,
        surface: SurfaceId | None = None,
        focus: FocusRegion | None = None,
        query: str = "",
        selection: Sequence[str] = (),
        payload: Mapping[str, str] | None = None,
    ) -> CommandContext:
        """Build a context pre-filled with session state."""
        return CommandContext(
            surface=surface or self._surface,
            focus=focus if focus is not None else self.preferences.focus_region,
            capabilities=self._capabilities,
            query=query,
            selection=tuple(selection),
            payload=dict(payload or {}),
            revision=self.state.revision,
        )

    def dispatch(
        self,
        key: str | CommandId,
        context: CommandContext | None = None,
    ) -> DispatchOutcome:
        """Resolve and run one command, returning a normalized outcome."""
        command = CommandId(key) if isinstance(key, str) else key
        spec = self.command_registry.get(command)
        if spec is None:
            event = self._emit(
                EventKind.COMMAND_REJECTED,
                "command",
                (("command", str(command)), ("reason", "unknown")),
            )
            return DispatchOutcome(
                CommandResult.failure(command, CommandStatus.UNKNOWN, "unknown command"),
                (event,),
                False,
            )
        active = context or self.context()
        if not spec.allowed_for(active.capabilities):
            event = self._emit(
                EventKind.COMMAND_REJECTED,
                "command",
                (("command", str(command)), ("reason", "forbidden")),
            )
            return DispatchOutcome(
                CommandResult.failure(command, CommandStatus.FORBIDDEN, "missing capability"),
                (event,),
                False,
            )
        before = self.state.revision
        result, effects = self._run(spec, active)
        events = [
            self._emit(
                EventKind.COMMAND_INVOKED,
                "command",
                (("command", str(command)), ("status", result.status.value)),
            )
        ]
        for effect in effects:
            events.append(self._emit(EventKind.COMMAND_INVOKED, "effect", (("effect", effect),)))
        if result.ok:
            self._remember(command)
        return DispatchOutcome(result, tuple(events), self.state.revision != before)

    def _run(
        self, spec: CommandSpec, context: CommandContext
    ) -> tuple[CommandResult, tuple[str, ...]]:
        """Execute the handler for a validated spec."""
        action = str(spec.id)
        handlers = {
            "view.command-palette": self._open_palette,
            "theme.next": self._next_theme,
            "theme.density": self._next_density,
            "a11y.reduced-motion": self._reduce_motion,
            "view.focus-mode": self._toggle_focus,
            "vault.lock": self._lock_vault,
        }
        handler = handlers.get(action)
        if handler is not None:
            return handler(spec, context)
        effect = action.replace(".", "-")
        return CommandResult.success(spec.id, f"{spec.title} ready", (effect,)), (effect,)

    def _open_palette(
        self, spec: CommandSpec, context: CommandContext
    ) -> tuple[CommandResult, tuple[str, ...]]:
        """Move focus into the command surface."""
        self.set_focus(FocusRegion.COMMAND)
        return CommandResult.success(spec.id, "palette open", ("focus:command",)), (
            "focus:command",
        )

    def _next_theme(
        self, spec: CommandSpec, context: CommandContext
    ) -> tuple[CommandResult, tuple[str, ...]]:
        """Advance to the next registered palette."""
        following = self.registries.themes.cycle(self.preferences.theme)
        self.set_theme(following)
        effect = f"theme:{following.value}"
        return CommandResult.success(spec.id, following.label, (effect,)), (effect,)

    def _next_density(
        self, spec: CommandSpec, context: CommandContext
    ) -> tuple[CommandResult, tuple[str, ...]]:
        """Advance to the next density preset."""
        cycle = (Density.COMPACT, Density.DEFAULT, Density.COMFORTABLE)
        position = cycle.index(self.preferences.density)
        following = cycle[(position + 1) % len(cycle)]
        self.set_density(following)
        effect = f"density:{following.value}"
        return CommandResult.success(spec.id, f"{following.row_height}px rows", (effect,)), (
            effect,
        )

    def _reduce_motion(
        self, spec: CommandSpec, context: CommandContext
    ) -> tuple[CommandResult, tuple[str, ...]]:
        """Toggle between the full and subtle motion policies."""
        following = (
            MotionPolicy.FULL if self.preferences.motion is MotionPolicy.OFF else MotionPolicy.OFF
        )
        self.set_motion(following)
        effect = f"motion:{following.value}"
        return CommandResult.success(spec.id, effect, (effect,)), (effect,)

    def _toggle_focus(
        self, spec: CommandSpec, context: CommandContext
    ) -> tuple[CommandResult, tuple[str, ...]]:
        """Toggle distraction-free focus."""
        following = (
            FocusRegion.NONE
            if self.preferences.focus_region is FocusRegion.CONTENT
            else FocusRegion.CONTENT
        )
        self.set_focus(following)
        effect = f"focus:{following.value}"
        return CommandResult.success(spec.id, effect, (effect,)), (effect,)

    def _lock_vault(
        self, spec: CommandSpec, context: CommandContext
    ) -> tuple[CommandResult, tuple[str, ...]]:
        """Drop sensitive capabilities and move focus to the vault surface."""
        retained = self._capabilities - {
            Capability.EDIT,
            Capability.EXPORT,
            Capability.VAULT,
        }
        self.set_capabilities(retained)
        self.set_focus(FocusRegion.NAV)
        effect = "vault:locked"
        return CommandResult.success(spec.id, "vault locked", (effect,)), (effect,)

    def _remember(self, command: CommandId) -> None:
        """Track recently used commands without duplicates."""
        if command in self._recents:
            self._recents.remove(command)
        self._recents.insert(0, command)
        del self._recents[self._max_recents :]

    def resolve_binding(
        self, binding: KeyBinding, context: CommandContext | None = None
    ) -> CommandSpec | None:
        """Map a chord to the highest-priority available command."""
        return self.command_registry.match_binding(binding, context or self.context())

    def palette(
        self, query: str, context: CommandContext | None = None, limit: int = 12
    ) -> tuple[ScoredCommand, ...]:
        """Return ranked command rows for the palette."""
        return self.command_registry.search(query, context or self.context(), limit)

    def set_theme(self, theme: ThemeName) -> None:
        """Apply a theme and emit a preference event."""
        self.state.set_theme(theme)
        self._emit(
            EventKind.PREFERENCE_CHANGED,
            "preferences.theme",
            (("value", theme.value), ("revision", str(self.state.revision))),
        )

    def set_density(self, density: Density) -> None:
        """Apply a density and emit a preference event."""
        self.state.set_density(density)
        self._emit(
            EventKind.PREFERENCE_CHANGED,
            "preferences.density",
            (("value", density.value), ("row_height", str(density.row_height))),
        )

    def set_motion(self, motion: MotionPolicy) -> None:
        """Apply a motion policy and emit a preference event."""
        self.state.set_motion(motion)
        self._emit(
            EventKind.PREFERENCE_CHANGED,
            "preferences.motion",
            (("value", motion.value), ("factor", str(motion.factor))),
        )

    def set_direction(self, direction: Direction) -> None:
        """Apply a writing direction and emit a preference event."""
        self.state.set_direction(direction)
        self._emit(
            EventKind.PREFERENCE_CHANGED,
            "preferences.direction",
            (("value", direction.value),),
        )

    def set_scale(self, scale: float) -> None:
        """Apply a UI scale and emit a preference event."""
        self.state.set_scale(scale)
        self._emit(
            EventKind.PREFERENCE_CHANGED,
            "preferences.scale",
            (("value", str(scale)),),
        )

    def set_high_contrast(self, enabled: bool) -> None:
        """Apply a contrast mode and emit a preference event."""
        self.state.set_high_contrast(enabled)
        self._emit(
            EventKind.PREFERENCE_CHANGED,
            "preferences.contrast",
            (("value", "high" if enabled else "normal"),),
        )

    def set_focus(self, region: FocusRegion) -> None:
        """Apply a focus region and emit a focus event."""
        self.state.set_focus(region)
        self._emit(EventKind.FOCUS_CHANGED, "focus", (("region", region.value),))

    def apply_preset(self, name: str, preferences: ThemePreference) -> TransactionRecord:
        """Apply a preference preset as one undo step."""
        record = self.state.apply_preset(name, preferences)
        self._emit(
            EventKind.TRANSACTION_COMMITTED,
            "transaction",
            (("name", name), ("fields", ",".join(record.fields))),
        )
        return record

    def undo(self) -> bool:
        """Undo one change, emitting a rollback event on success."""
        snapshot = self.state.undo()
        if snapshot is None:
            return False
        self._emit(
            EventKind.TRANSACTION_ROLLED_BACK,
            "history.undo",
            (("revision", str(snapshot.revision)),),
        )
        return True

    def redo(self) -> bool:
        """Redo one change, emitting a commit event on success."""
        snapshot = self.state.redo()
        if snapshot is None:
            return False
        self._emit(
            EventKind.TRANSACTION_COMMITTED,
            "history.redo",
            (("revision", str(snapshot.revision)),),
        )
        return True

    def navigate(self, surface: str | SurfaceId) -> SurfaceRecord | None:
        """Move to a registered surface, emitting a navigation event."""
        record = self.registries.surfaces.get(surface)
        if record is None:
            return None
        self._surface = record.id
        self._emit(EventKind.SURFACE_CHANGED, "surface", (("id", str(record.id)),))
        return record

    def events(
        self,
        since: int = 0,
        kind: EventKind | None = None,
        limit: int = 100,
    ) -> tuple[InterfaceEvent, ...]:
        """Return a filtered slice of the ordered event stream."""
        if limit < 0:
            return ()
        matches = [
            event
            for event in self._events
            if event.sequence > since and (kind is None or event.kind is kind)
        ]
        return tuple(matches[:limit])

    def redacted_events(self, secrets: frozenset[str]) -> tuple[InterfaceEvent, ...]:
        """Return the full event stream with secret values masked."""
        return tuple(event.redacted(secrets) for event in self._events)

    def recents(self, limit: int = 5) -> tuple[str, ...]:
        """Return the most recently used command ids."""
        if limit < 1:
            return ()
        return tuple(str(command) for command in self._recents[:limit])

    def validate(self) -> tuple[str, ...]:
        """Return configuration problems, e.g. conflicting keybindings."""
        problems: list[str] = []
        for first, second in self.command_registry.conflicts():
            problems.append(f"keybinding conflict: {first} vs {second}")
        if len(self.registries.surfaces) == 0:
            problems.append("no surfaces registered")
        if len(self.command_registry) == 0:
            problems.append("no commands registered")
        return tuple(problems)

    def snapshot(self) -> KernelSnapshot:
        """Capture a serializable view of the session."""
        return KernelSnapshot(
            revision=self.state.revision,
            preferences=self.preferences,
            surface=self._surface,
            focus=self.preferences.focus_region,
            capabilities=tuple(sorted(item.value for item in self._capabilities)),
            recent_commands=self.recents(),
            event_sequence=self._sequence,
        )
