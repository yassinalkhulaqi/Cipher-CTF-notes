"""Command registry, shortcut maps and documentation rendering.

The registry is the authoritative in-memory catalogue: it enforces unique
command ids, validates when clauses, resolves bindings per platform, detects
binding conflicts and produces grouped shortcut documentation. All ordering is
deterministic (sorted by category, title and command id).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from redscribe.v6.commands.keybindings import (
    BindingConflict,
    BoundBinding,
    detect_conflicts,
    format_binding,
)
from redscribe.v6.commands.search import SearchMatch, rank_commands
from redscribe.v6.commands.types import CommandDefinition, KeyChord, Platform
from redscribe.v6.commands.when import evaluate_when, validate_when
from redscribe.v6.foundation.types import ValidationIssue

CODE_COMMAND_DUPLICATE = "command_duplicate"
CODE_COMMAND_UNKNOWN = "command_unknown"


class RegistryError(ValueError):
    """Raised when a command cannot be registered or resolved."""


@dataclass(frozen=True, slots=True)
class ShortcutEntry:
    """One row of the shortcut documentation."""

    command_id: str
    title: str
    category: str
    binding: str
    when: str = ""
    description: str = ""
    enabled: bool = True

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "command_id": self.command_id,
            "title": self.title,
            "category": self.category,
            "binding": self.binding,
            "when": self.when,
            "description": self.description,
            "enabled": self.enabled,
        }


@dataclass(frozen=True, slots=True)
class ShortcutGroup:
    """Shortcut entries grouped under one category."""

    category: str
    entries: tuple[ShortcutEntry, ...]

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "category": self.category,
            "entries": [entry.as_dict() for entry in self.entries],
        }


@dataclass(slots=True)
class CommandRegistry:
    """An ordered, validated catalogue of command definitions."""

    _commands: dict[str, CommandDefinition] = field(default_factory=dict)

    def __len__(self) -> int:
        """Return the number of registered commands."""
        return len(self._commands)

    def __contains__(self, command_id: object) -> bool:
        """Return whether an id is registered."""
        return isinstance(command_id, str) and command_id in self._commands

    def ids(self) -> tuple[str, ...]:
        """Return registered ids in sorted order."""
        return tuple(sorted(self._commands))

    def all(self) -> tuple[CommandDefinition, ...]:
        """Return registered commands sorted by id."""
        return tuple(self._commands[command_id] for command_id in self.ids())

    def get(self, command_id: str) -> CommandDefinition | None:
        """Return a command by id, if registered."""
        return self._commands.get(command_id)

    def require(self, command_id: str) -> CommandDefinition:
        """Return a command by id or raise a structured error."""
        command = self.get(command_id)
        if command is None:
            raise RegistryError(f"Unknown command: {command_id}")
        return command

    def add(self, command: CommandDefinition) -> CommandDefinition:
        """Register a command without replacement."""
        return self.register(command, replace=False)

    def register(
        self,
        command: CommandDefinition,
        *,
        replace: bool = False,
    ) -> CommandDefinition:
        """Register or replace a validated command definition."""
        if not isinstance(command, CommandDefinition):
            raise RegistryError("Only CommandDefinition values can be registered")
        if command.id in self._commands and not replace:
            raise RegistryError(f"Command already registered: {command.id}")
        if command.when:
            issues = validate_when(command.when, f"{command.id}.when")
            if issues:
                raise RegistryError(issues[0].message)
        self._commands[command.id] = command
        return command

    def register_many(
        self,
        commands: Iterable[CommandDefinition],
        *,
        replace: bool = False,
    ) -> tuple[CommandDefinition, ...]:
        """Register several commands, returning the stored values."""
        return tuple(self.register(command, replace=replace) for command in commands)

    def remove(self, command_id: str) -> bool:
        """Remove a command by id."""
        return self._commands.pop(command_id, None) is not None

    def _replace(self, command: CommandDefinition) -> CommandDefinition:
        """Store a validated replacement."""
        self._commands[command.id] = command
        return command

    def update_enabled(self, command_id: str, enabled: bool) -> CommandDefinition:
        """Toggle a command's enabled state."""
        if not isinstance(enabled, bool):
            raise RegistryError("Enabled flag must be a boolean")
        return self._replace(self.require(command_id).with_enabled(enabled))

    def update_when(self, command_id: str, when: str) -> CommandDefinition:
        """Replace a command's when clause after validation."""
        issues = validate_when(when, f"{command_id}.when")
        if issues:
            raise RegistryError(issues[0].message)
        return self._replace(self.require(command_id).with_when(when))

    def update_bindings(
        self,
        command_id: str,
        bindings: Iterable[KeyChord | str],
    ) -> CommandDefinition:
        """Replace a command's bindings after parsing."""
        parsed = tuple(
            KeyChord.parse(entry) if isinstance(entry, str) else entry for entry in bindings
        )
        return self._replace(self.require(command_id).with_bindings(parsed))

    def by_category(self) -> dict[str, tuple[CommandDefinition, ...]]:
        """Return commands grouped by category, sorted within each group."""
        groups: dict[str, list[CommandDefinition]] = {}
        for command in self.all():
            groups.setdefault(command.category, []).append(command)
        return {
            category: tuple(sorted(entries, key=lambda item: (item.title.casefold(), item.id)))
            for category, entries in sorted(groups.items(), key=lambda pair: pair[0].casefold())
        }

    def categories(self) -> tuple[str, ...]:
        """Return category names in stable order."""
        return tuple(self.by_category())

    def enabled(self) -> tuple[CommandDefinition, ...]:
        """Return enabled commands in id order."""
        return tuple(command for command in self.all() if command.enabled)

    def available(
        self,
        context: Mapping[str, object] | None = None,
    ) -> tuple[CommandDefinition, ...]:
        """Return enabled commands whose when clause holds for a context."""
        values = context or {}
        return tuple(
            command
            for command in self.enabled()
            if not command.when or evaluate_when(command.when, values)
        )

    def is_available(
        self,
        command_id: str,
        context: Mapping[str, object] | None = None,
    ) -> bool:
        """Return whether a command is enabled and its when clause holds."""
        command = self.require(command_id)
        if not command.enabled:
            return False
        if not command.when:
            return True
        return evaluate_when(command.when, context or {})

    def bound_bindings(self, platform: Platform | str = Platform.LINUX) -> tuple[BoundBinding, ...]:
        """Return every binding attached to a command."""
        return tuple(
            BoundBinding(command_id=command.id, chord=chord, when=command.when)
            for command in self.all()
            for chord in command.bindings
        )

    def conflicts(self, platform: Platform | str = Platform.LINUX) -> tuple[BindingConflict, ...]:
        """Return keybinding conflicts for a platform."""
        return detect_conflicts(self.bound_bindings(platform), platform)

    def resolve_binding(
        self,
        binding: str | KeyChord,
        platform: Platform | str = Platform.LINUX,
    ) -> CommandDefinition | None:
        """Return the first command bound to a chord on a platform."""
        chord = KeyChord.parse(binding) if isinstance(binding, str) else binding
        target = chord.canonical(platform)
        for command in self.all():
            if any(candidate.canonical(platform) == target for candidate in command.bindings):
                return command
        return None

    def search(
        self,
        query: str,
        *,
        context: Mapping[str, object] | None = None,
        recency: Mapping[str, int] | None = None,
        limit: int | None = 20,
        include_hidden: bool = False,
    ) -> tuple[SearchMatch, ...]:
        """Rank commands for a palette query."""
        pool: Iterable[CommandDefinition]
        pool = self.available(context) if context is not None else self.enabled()
        return rank_commands(
            query,
            pool,
            recency=recency,
            limit=limit,
            include_hidden=include_hidden,
        )

    def shortcut_map(
        self,
        platform: Platform | str = Platform.LINUX,
    ) -> tuple[ShortcutGroup, ...]:
        """Build grouped shortcut documentation for a platform."""
        target = Platform.parse(platform)
        groups: dict[str, list[ShortcutEntry]] = {}
        for command in self.all():
            for chord in command.bindings:
                entry = ShortcutEntry(
                    command_id=command.id,
                    title=command.title,
                    category=command.category,
                    binding=format_binding(chord, target),
                    when=command.when,
                    description=command.description,
                    enabled=command.enabled,
                )
                groups.setdefault(command.category, []).append(entry)
        return tuple(
            ShortcutGroup(
                category=category,
                entries=tuple(sorted(entries, key=lambda item: (item.binding, item.command_id))),
            )
            for category, entries in sorted(groups.items(), key=lambda pair: pair[0].casefold())
        )

    def render_shortcuts(
        self,
        platform: Platform | str = Platform.LINUX,
        *,
        style: str = "markdown",
    ) -> str:
        """Render shortcut documentation as markdown or plain text."""
        target = Platform.parse(platform)
        groups = self.shortcut_map(target)
        normalized = style.strip().casefold()
        if normalized not in {"markdown", "text"}:
            raise RegistryError(f"Unsupported documentation style: {style}")
        if not groups:
            return "No keybindings are registered."
        lines: list[str] = []
        if normalized == "markdown":
            lines.append(f"# Keyboard shortcuts ({target.label})")
            for group in groups:
                lines.append("")
                lines.append(f"## {group.category}")
                lines.append("")
                lines.append("| Shortcut | Command | When |")
                lines.append("| --- | --- | --- |")
                for entry in group.entries:
                    flag = "" if entry.enabled else " (disabled)"
                    when = entry.when.replace("|", "\\|") if entry.when else "-"
                    lines.append(f"| `{entry.binding}` | {entry.title}{flag} | {when} |")
            return "\n".join(lines)
        lines.append(f"Keyboard shortcuts ({target.label})")
        for group in groups:
            lines.append("")
            lines.append(group.category)
            for entry in group.entries:
                flag = "" if entry.enabled else " (disabled)"
                when = f" [{entry.when}]" if entry.when else ""
                lines.append(f"  {entry.binding:<14} {entry.title}{flag}{when}")
        return "\n".join(lines)

    def validate(self) -> tuple[ValidationIssue, ...]:
        """Validate when clauses and binding conflicts."""
        issues: list[ValidationIssue] = []
        for command in self.all():
            issues.extend(validate_when(command.when, f"{command.id}.when") if command.when else ())
        for conflict in self.conflicts():
            issues.append(
                ValidationIssue(
                    code="binding_conflict",
                    message=(
                        f"Binding {conflict.binding} is claimed by: "
                        f"{', '.join(conflict.command_ids)}"
                    ),
                    path=f"bindings.{conflict.binding}",
                )
            )
        return tuple(issues)

    def snapshot(self) -> dict[str, object]:
        """Return a JSON-safe snapshot of every command."""
        return {"commands": [command.as_dict() for command in self.all()]}

    def restore(self, payload: Mapping[str, object]) -> None:
        """Replace the registry from a snapshot."""
        if not isinstance(payload, Mapping):
            raise RegistryError("Command snapshot must be a mapping")
        raw = payload.get("commands", ())
        if not isinstance(raw, (list, tuple)):
            raise RegistryError("Command snapshot entries must be a sequence")
        commands: dict[str, CommandDefinition] = {}
        for entry in raw:
            if not isinstance(entry, Mapping):
                raise RegistryError("Command entries must be mappings")
            command = CommandDefinition.from_dict(entry)
            if command.id in commands:
                raise RegistryError(f"Duplicate command: {command.id}")
            commands[command.id] = command
        self._commands = commands
