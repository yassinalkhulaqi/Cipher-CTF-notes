"""The command-center service facade.

The service owns the command registry, the invocation history, the macro
registry, the revisioned store and the active platform. It validates payloads
before mutating state, records every invocation with a monotonic id and returns
immutable outcomes. Nothing here executes a handler: descriptors are data.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.commands.history import HistoryLog
from redscribe.v6.commands.keybindings import BindingConflict
from redscribe.v6.commands.macros import MacroError, MacroRegistry, ResolvedStep
from redscribe.v6.commands.registry import (
    CommandRegistry,
    RegistryError,
    ShortcutGroup,
)
from redscribe.v6.commands.search import SearchMatch
from redscribe.v6.commands.storage import CommandCenterStore, StoredState
from redscribe.v6.commands.types import (
    API_VERSION,
    CommandArgument,
    CommandDefinition,
    HandlerDescriptor,
    InvocationRecord,
    InvocationStatus,
    KeyChord,
    MacroDefinition,
    MacroStep,
    Platform,
)
from redscribe.v6.commands.validation import (
    validate_center_snapshot,
    validate_command_payload,
    validate_macro_payload,
)
from redscribe.v6.commands.when import evaluate_when, validate_when
from redscribe.v6.foundation.types import ApiError, ValidationIssue
from redscribe.v6.foundation.validation import ValidationReport

CODE_UNKNOWN_COMMAND = "unknown_command"
CODE_COMMAND_DISABLED = "command_disabled"
CODE_WHEN_BLOCKED = "when_blocked"
CODE_INVALID_ARGUMENTS = "invalid_arguments"
CODE_INVALID_COMMAND = "invalid_command"
CODE_INVALID_MACRO = "invalid_macro"
CODE_MACRO_CYCLE = "macro_cycle"
CODE_INVALID_SNAPSHOT = "invalid_snapshot"


class CommandCenterError(RuntimeError):
    """Raised for invalid command-center operations."""

    def __init__(
        self,
        code: str,
        message: str,
        issues: Iterable[ValidationIssue] = (),
    ) -> None:
        super().__init__(message)
        if not code or not message:
            raise ValueError("Error code and message cannot be blank")
        self.code = code
        self.issues = tuple(issues)

    def as_api_error(self) -> ApiError:
        """Render the failure as a foundation API error body."""
        return ApiError(
            code=self.code,
            message=str(self),
            details={"issues": [issue.as_dict() for issue in self.issues]},
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "code": self.code,
            "message": str(self),
            "issues": [issue.as_dict() for issue in self.issues],
        }


@dataclass(frozen=True, slots=True)
class InvocationOutcome:
    """The immutable result of resolving one command invocation."""

    command_id: str
    status: InvocationStatus
    handler: HandlerDescriptor
    arguments: Mapping[str, object] = field(default_factory=dict)
    sequence: int = 0
    macro_steps: tuple[ResolvedStep, ...] = ()
    reason: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "arguments", dict(self.arguments))
        object.__setattr__(self, "macro_steps", tuple(self.macro_steps))

    @property
    def ok(self) -> bool:
        """Return whether the invocation resolved successfully."""
        return self.status is InvocationStatus.OK

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "command_id": self.command_id,
            "status": self.status.value,
            "handler": self.handler.as_dict(),
            "arguments": dict(self.arguments),
            "sequence": self.sequence,
            "macro_steps": [step.as_dict() for step in self.macro_steps],
            "reason": self.reason,
        }


class CommandCenterService:
    """Facade coordinating the registry, macros, history and store."""

    def __init__(
        self,
        *,
        registry: CommandRegistry | None = None,
        history: HistoryLog | None = None,
        macros: MacroRegistry | None = None,
        store: CommandCenterStore | None = None,
        platform: Platform | str = Platform.LINUX,
    ) -> None:
        self.registry = CommandRegistry() if registry is None else registry
        self.history = HistoryLog() if history is None else history
        self.macros = MacroRegistry() if macros is None else macros
        self.store = CommandCenterStore() if store is None else store
        self.platform = Platform.parse(platform)

    def register_command(self, command: CommandDefinition | Mapping[str, Any]) -> CommandDefinition:
        """Validate and register a command."""
        candidate = self._coerce_command(command)
        try:
            return self.registry.add(candidate)
        except RegistryError as error:
            raise CommandCenterError(CODE_INVALID_COMMAND, str(error)) from error

    def replace_command(self, command: CommandDefinition | Mapping[str, Any]) -> CommandDefinition:
        """Validate and register a command, replacing an existing id."""
        candidate = self._coerce_command(command)
        try:
            return self.registry.register(candidate, replace=True)
        except RegistryError as error:
            raise CommandCenterError(CODE_INVALID_COMMAND, str(error)) from error

    def _coerce_command(self, command: CommandDefinition | Mapping[str, Any]) -> CommandDefinition:
        """Validate a command input into a definition."""
        if isinstance(command, CommandDefinition):
            return command
        if isinstance(command, Mapping):
            payload: Mapping[str, Any] = command
        else:
            raise CommandCenterError(
                CODE_INVALID_COMMAND,
                "Command must be a definition or a mapping",
            )
        report = validate_command_payload(payload)
        if not report.ok:
            first = report.first()
            raise CommandCenterError(
                CODE_INVALID_COMMAND,
                first.message if first is not None else "Invalid command",
                report.issues,
            )
        try:
            return CommandDefinition.from_dict(payload)
        except (TypeError, ValueError) as error:
            raise CommandCenterError(CODE_INVALID_COMMAND, str(error)) from error

    def unregister_command(self, command_id: str) -> bool:
        """Remove a command by id."""
        return self.registry.remove(command_id)

    def set_enabled(self, command_id: str, enabled: bool) -> CommandDefinition:
        """Toggle a command's enabled state."""
        try:
            return self.registry.update_enabled(command_id, enabled)
        except RegistryError as error:
            raise CommandCenterError(CODE_UNKNOWN_COMMAND, str(error)) from error

    def set_when(self, command_id: str, when: str) -> CommandDefinition:
        """Replace a command's when clause after validation."""
        issues = validate_when(when, f"{command_id}.when")
        if issues:
            raise CommandCenterError(CODE_INVALID_COMMAND, issues[0].message, issues)
        try:
            return self.registry.update_when(command_id, when)
        except RegistryError as error:
            raise CommandCenterError(CODE_UNKNOWN_COMMAND, str(error)) from error

    def set_bindings(
        self,
        command_id: str,
        bindings: Iterable[KeyChord | str],
    ) -> CommandDefinition:
        """Replace a command's key bindings."""
        try:
            return self.registry.update_bindings(command_id, bindings)
        except RegistryError as error:
            raise CommandCenterError(CODE_UNKNOWN_COMMAND, str(error)) from error

    def command(self, command_id: str) -> CommandDefinition:
        """Return a command or raise a structured error."""
        command = self.registry.get(command_id)
        if command is None:
            raise CommandCenterError(CODE_UNKNOWN_COMMAND, f"Unknown command: {command_id}")
        return command

    def search(
        self,
        query: str,
        *,
        context: Mapping[str, object] | None = None,
        limit: int | None = 20,
    ) -> tuple[SearchMatch, ...]:
        """Rank commands for a query using history recency."""
        return self.registry.search(
            query,
            context=context,
            recency=self.history.recency_weights(),
            limit=limit,
        )

    def palette(
        self,
        query: str = "",
        *,
        context: Mapping[str, object] | None = None,
        limit: int = 20,
    ) -> dict[str, object]:
        """Return ranked matches grouped by category with key hints."""
        matches = self.search(query, context=context, limit=limit)
        groups: dict[str, list[dict[str, object]]] = {}
        for match in matches:
            command = self.registry.get(match.command_id)
            if command is None:
                continue
            binding = command.bindings[0].label(self.platform) if command.bindings else ""
            groups.setdefault(command.category, []).append(
                {
                    **match.as_dict(),
                    "binding": binding,
                    "category": command.category,
                    "when": command.when,
                    "enabled": command.enabled,
                }
            )
        return {
            "query": query,
            "platform": self.platform.value,
            "matches": [match.as_dict() for match in matches],
            "groups": [
                {"category": category, "items": items} for category, items in groups.items()
            ],
            "total": len(matches),
        }

    def resolve_binding(self, binding: str | KeyChord) -> CommandDefinition | None:
        """Return the first command bound to a chord on the active platform."""
        return self.registry.resolve_binding(binding, self.platform)

    def conflicts(self) -> tuple[BindingConflict, ...]:
        """Return keybinding conflicts for the active platform."""
        return self.registry.conflicts(self.platform)

    def shortcut_map(self) -> tuple[ShortcutGroup, ...]:
        """Return grouped shortcut documentation for the active platform."""
        return self.registry.shortcut_map(self.platform)

    def render_shortcuts(self, style: str = "markdown") -> str:
        """Render shortcut documentation for the active platform."""
        return self.registry.render_shortcuts(self.platform, style=style)

    def register_macro(self, macro: MacroDefinition | Mapping[str, Any]) -> MacroDefinition:
        """Validate and register a macro, rejecting cycles."""
        candidate = self._coerce_macro(macro)
        issues = self.macros.validate(candidate, self._command_map())
        if issues:
            raise CommandCenterError(
                CODE_INVALID_MACRO,
                issues[0].message,
                issues,
            )
        try:
            registered = self.macros.add(candidate)
        except MacroError as error:
            raise CommandCenterError(CODE_INVALID_MACRO, str(error)) from error
        cycles = self.macros.cycles(self._command_map())
        if cycles:
            self.macros.remove(candidate.name)
            chain = " -> ".join(cycles[0])
            raise CommandCenterError(CODE_MACRO_CYCLE, f"Macro cycle detected: {chain}")
        return registered

    def _coerce_macro(self, macro: MacroDefinition | Mapping[str, Any]) -> MacroDefinition:
        """Validate a macro input into a definition."""
        payload: Mapping[str, Any]
        if isinstance(macro, MacroDefinition):
            payload = macro.as_dict()
        elif isinstance(macro, Mapping):
            payload = macro
        else:
            raise CommandCenterError(CODE_INVALID_MACRO, "Macro must be a definition or mapping")
        report = validate_macro_payload(payload)
        if not report.ok:
            first = report.first()
            raise CommandCenterError(
                CODE_INVALID_MACRO,
                first.message if first is not None else "Invalid macro",
                report.issues,
            )
        try:
            return MacroDefinition.from_dict(payload)
        except (TypeError, ValueError) as error:
            raise CommandCenterError(CODE_INVALID_MACRO, str(error)) from error

    def _command_map(self) -> dict[str, CommandDefinition]:
        """Return registered commands keyed by id."""
        return {command.id: command for command in self.registry.all()}

    def expand_macro(
        self,
        name: str,
        inputs: Mapping[str, str] | None = None,
    ) -> tuple[ResolvedStep, ...]:
        """Expand a registered macro into concrete steps."""
        try:
            return self.macros.expand(name, inputs, self._command_map())
        except MacroError as error:
            code = CODE_INVALID_MACRO
            if error.code == "macro_cycle":
                code = CODE_MACRO_CYCLE
            raise CommandCenterError(code, str(error), (error.as_issue(),)) from error

    def invoke(
        self,
        command_id: str,
        arguments: Mapping[str, object] | None = None,
        *,
        context: Mapping[str, object] | None = None,
        source: str = "palette",
    ) -> InvocationOutcome:
        """Resolve one invocation, recording it in history."""
        command = self.command(command_id)
        values = dict(arguments or {})
        if not command.enabled:
            return self._record(
                command,
                InvocationStatus.DENIED,
                values,
                source,
                reason="Command is disabled",
            )
        if command.when and not evaluate_when(command.when, context or {}):
            return self._record(
                command,
                InvocationStatus.DENIED,
                values,
                source,
                reason=f"When clause is false: {command.when}",
            )
        try:
            bound = command.bind_arguments(values)
        except ValueError as error:
            raise CommandCenterError(
                CODE_INVALID_ARGUMENTS,
                str(error),
                (ValidationIssue(code=CODE_INVALID_ARGUMENTS, message=str(error)),),
            ) from error
        macro_steps: tuple[ResolvedStep, ...] = ()
        if command.handler.kind == "macro":
            macro_steps = self.expand_macro(
                command.handler.target,
                {key: str(value) for key, value in bound.items()},
            )
        return self._record(
            command,
            InvocationStatus.OK,
            bound,
            source,
            macro=command.handler.target if command.handler.kind == "macro" else "",
            macro_steps=macro_steps,
        )

    def _record(
        self,
        command: CommandDefinition,
        status: InvocationStatus,
        arguments: Mapping[str, object],
        source: str,
        *,
        reason: str = "",
        macro: str = "",
        macro_steps: tuple[ResolvedStep, ...] = (),
    ) -> InvocationOutcome:
        """Append an invocation to history and build its outcome."""
        record = self.history.record(
            command.id,
            arguments=arguments,
            status=status,
            source=source,
            macro=macro,
        )
        return InvocationOutcome(
            command_id=command.id,
            status=status,
            handler=command.handler,
            arguments=arguments,
            sequence=record.sequence,
            macro_steps=macro_steps,
            reason=reason,
        )

    def record_invocation(
        self,
        command_id: str,
        *,
        arguments: Mapping[str, object] | None = None,
        status: InvocationStatus | str = InvocationStatus.OK,
        source: str = "api",
    ) -> InvocationRecord:
        """Record an externally executed invocation."""
        self.command(command_id)
        return self.history.record(
            command_id,
            arguments=arguments,
            status=status,
            source=source,
        )

    def history_entries(self, limit: int | None = None) -> tuple[InvocationRecord, ...]:
        """Return the invocation log, newest last, optionally limited."""
        entries = self.history.entries()
        if limit is None:
            return entries
        if limit < 0:
            raise CommandCenterError("invalid_limit", "Limit cannot be negative")
        return entries[-limit:] if limit else ()

    def recent_commands(self, limit: int = 10) -> tuple[str, ...]:
        """Return recently used commands, newest first."""
        return self.history.recent_commands(limit)

    def validate(self) -> ValidationReport:
        """Validate commands, bindings, macros and cycles."""
        report = ValidationReport()
        for issue in self.registry.validate():
            report.add(issue)
        commands = self._command_map()
        for macro in self.macros.all():
            report.extend(self.macros.validate(macro, commands))
        for cycle in self.macros.cycles(commands):
            report.error(
                CODE_MACRO_CYCLE,
                f"Macro cycle detected: {' -> '.join(cycle)}",
                "macros",
            )
        for problem in self.history.validate():
            report.error("invalid_history", problem, "history")
        return report

    def health_report(self) -> dict[str, object]:
        """Return a deterministic health summary."""
        report = self.validate()
        conflicts = self.conflicts()
        latest = self.history.latest()
        return {
            "status": "ok" if report.ok and not conflicts else "degraded",
            "version": API_VERSION,
            "platform": self.platform.value,
            "counts": {
                "commands": len(self.registry),
                "enabled": len(self.registry.enabled()),
                "macros": len(self.macros),
                "history": len(self.history),
                "categories": len(self.registry.categories()),
                "stored_revisions": len(self.store),
            },
            "conflicts": [conflict.as_dict() for conflict in conflicts],
            "cycles": [list(cycle) for cycle in self.macros.cycles(self._command_map())],
            "issues": [issue.as_dict() for issue in report.issues],
            "history_head": latest.sequence if latest is not None else 0,
            "store_revision": self.store.head_revision,
        }

    def snapshot(self) -> dict[str, object]:
        """Return a complete, serializable service snapshot."""
        return {
            "version": API_VERSION,
            "platform": self.platform.value,
            "commands": [command.as_dict() for command in self.registry.all()],
            "macros": [macro.as_dict() for macro in self.macros.all()],
            "history": self.history.snapshot(),
        }

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Validate and restore a full service snapshot."""
        report = validate_center_snapshot(payload)
        if not report.ok:
            first = report.first()
            raise CommandCenterError(
                CODE_INVALID_SNAPSHOT,
                first.message if first is not None else "Invalid snapshot",
                report.issues,
            )
        self.registry.restore({"commands": payload.get("commands", ())})
        self.macros.restore({"macros": payload.get("macros", ())})
        history_payload = payload.get("history", {})
        if not isinstance(history_payload, Mapping):
            raise CommandCenterError(CODE_INVALID_SNAPSHOT, "History section must be a mapping")
        self.history.restore(history_payload)
        if "platform" in payload:
            self.platform = Platform.parse(str(payload["platform"]))

    def save_state(self) -> StoredState:
        """Persist the current snapshot into the revisioned store."""
        return self.store.save(self.snapshot())

    def load_state(self, revision: int | None = None) -> StoredState | None:
        """Load a stored revision, or the head when no revision is given."""
        state = self.store.load() if revision is None else self.store.at(revision)
        if state is None:
            return None
        if revision is not None:
            self.store.rollback(revision)
        self.restore(state.payload)
        return state

    def set_platform(self, platform: Platform | str) -> Platform:
        """Switch the active platform used for binding resolution."""
        self.platform = Platform.parse(platform)
        return self.platform


DEFAULT_COMMANDS: tuple[CommandDefinition, ...] = (
    CommandDefinition(
        id="palette.open",
        title="Open command palette",
        category="Navigation",
        keywords=("command", "search", "launcher"),
        bindings=(KeyChord.parse("Mod+K"),),
        handler=HandlerDescriptor(kind="route", target="palette.open"),
        description="Show every available command with fuzzy search.",
        priority=10,
    ),
    CommandDefinition(
        id="note.create",
        title="Create note",
        category="Notes",
        keywords=("new", "note", "write"),
        bindings=(KeyChord.parse("Mod+N"),),
        handler=HandlerDescriptor(kind="route", target="note.create"),
        arguments=(
            CommandArgument(
                name="title",
                required=True,
                description="Note title",
            ),
        ),
        description="Create a new note in the active engagement.",
        priority=8,
    ),
    CommandDefinition(
        id="note.search",
        title="Search notes",
        category="Notes",
        keywords=("find", "query", "filter"),
        bindings=(KeyChord.parse("Mod+Shift+F"),),
        handler=HandlerDescriptor(kind="route", target="note.search"),
        arguments=(
            CommandArgument(
                name="query",
                required=True,
                description="Search query",
            ),
        ),
        description="Fuzzy search across note titles and bodies.",
        priority=7,
    ),
    CommandDefinition(
        id="finding.create",
        title="Create finding",
        category="Findings",
        keywords=("bug", "vulnerability", "issue"),
        when="engagement.active",
        handler=HandlerDescriptor(kind="route", target="finding.create"),
        arguments=(
            CommandArgument(
                name="title",
                required=True,
                description="Finding title",
            ),
        ),
        description="Record a new finding for the active engagement.",
        priority=6,
    ),
    CommandDefinition(
        id="editor.toggle_focus",
        title="Toggle focus mode",
        category="Editor",
        keywords=("zen", "distraction", "focus"),
        bindings=(KeyChord.parse("Mod+Shift+E"),),
        handler=HandlerDescriptor(kind="service", target="editor.toggle_focus"),
        description="Hide chrome and focus the editor surface.",
    ),
    CommandDefinition(
        id="vault.lock",
        title="Lock vault",
        category="Security",
        keywords=("lock", "secure", "session"),
        bindings=(KeyChord.parse("Mod+Shift+L"),),
        handler=HandlerDescriptor(kind="service", target="vault.lock"),
        description="Lock the vault and clear sensitive state.",
        priority=4,
    ),
    CommandDefinition(
        id="help.shortcuts",
        title="Show shortcut map",
        category="Help",
        keywords=("keys", "keyboard", "cheatsheet"),
        bindings=(KeyChord.parse("Mod+/"),),
        handler=HandlerDescriptor(kind="route", target="help.shortcuts"),
        description="Open the grouped shortcut reference.",
    ),
)


def _default_macro() -> MacroDefinition:
    """Build the demo macro shipped with the default center."""
    return MacroDefinition(
        name="triage",
        title="Triage finding",
        description="Create a finding, search similar notes and focus the editor.",
        inputs=("title",),
        steps=(
            MacroStep(
                command_id="finding.create",
                arguments={"title": "$input.title"},
                label="Create finding",
            ),
            MacroStep(
                command_id="note.search",
                arguments={"query": "$input.title"},
                label="Search related notes",
            ),
            MacroStep(
                command_id="editor.toggle_focus",
                label="Focus editor",
            ),
        ),
    )


def default_center(platform: Platform | str = Platform.LINUX) -> CommandCenterService:
    """Build a service with the demo command set and one macro."""
    service = CommandCenterService(platform=platform)
    for command in DEFAULT_COMMANDS:
        service.register_command(command)
    service.macros.add(_default_macro())
    return service
