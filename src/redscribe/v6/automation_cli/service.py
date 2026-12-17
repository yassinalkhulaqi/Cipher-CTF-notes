"""The automation CLI service facade.

:class:`AutomationService` ties the command registry, tokenizer/parser, output
formatters, macro store, help renderer, completion engine and dry-run
dispatcher into one object. Every mutating operation is deterministic: macros
are revisioned with integer counters and the simulated context only advances
when a non-dry-run dispatch succeeds.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from redscribe.v6.automation_cli.completion import complete_line
from redscribe.v6.automation_cli.dispatch import (
    DEFAULT_COMMANDS,
    ContextSnapshot,
    Dispatcher,
    SimulatedContext,
    context_from_snapshot,
    seed_context,
)
from redscribe.v6.automation_cli.formatting import format_output
from redscribe.v6.automation_cli.help import (
    command_help_page,
    overview_help_page,
    render_command_help,
    render_overview,
)
from redscribe.v6.automation_cli.macros import expand_macro
from redscribe.v6.automation_cli.parse import parse_argv, parse_script
from redscribe.v6.automation_cli.registry import CommandMatch, CommandRegistry
from redscribe.v6.automation_cli.storage import MacroRevision, MacroStore, macro_from_dict
from redscribe.v6.automation_cli.tokenize import tokenize
from redscribe.v6.automation_cli.types import (
    API_VERSION,
    Alignment,
    CommandSpec,
    Completion,
    DispatchResult,
    HelpPage,
    Invocation,
    MacroDefinition,
    MacroExpansion,
    OutputFormat,
    ParseResult,
    Token,
    ValidationIssue,
    checksum,
)
from redscribe.v6.automation_cli.validation import (
    ValidationReport,
    validate_command_spec,
    validate_context,
    validate_macro,
    validate_macros,
    validate_script,
)


class AutomationError(RuntimeError):
    """Raised for invalid service-level operations."""


@dataclass(frozen=True, slots=True)
class DispatchReport:
    """A batch of dispatch results plus the resulting context snapshot."""

    results: tuple[DispatchResult, ...]
    context: ContextSnapshot

    @property
    def ok(self) -> bool:
        """Return whether every dispatch succeeded."""
        return all(result.ok for result in self.results)

    def issues(self) -> tuple[ValidationIssue, ...]:
        """Return every issue from every result in order."""
        return tuple(entry for result in self.results for entry in result.issues)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "ok": self.ok,
            "results": [result.as_dict() for result in self.results],
            "context": self.context.as_dict(),
        }


class AutomationService:
    """Facade for the automation command language toolkit."""

    def __init__(
        self,
        *,
        registry: CommandRegistry | None = None,
        macros: Mapping[str, MacroDefinition] | None = None,
        context: SimulatedContext | None = None,
        prog: str = "redscribe",
    ) -> None:
        self.registry = registry if registry is not None else CommandRegistry()
        self.store = MacroStore(macros)
        self.prog = prog
        for spec in DEFAULT_COMMANDS:
            if self.registry.resolve(spec.name) is None:
                self.registry.register(spec)
        self.context = context if context is not None else seed_context()
        self.dispatcher = Dispatcher(
            self.registry,
            macros=self.store.as_mapping(),
            context=self.context,
            prog=prog,
        )

    @property
    def macros(self) -> tuple[MacroDefinition, ...]:
        """Return every stored macro sorted by name."""
        return self.store.all()

    def commands(self) -> tuple[CommandSpec, ...]:
        """Return every registered command sorted by name."""
        return self.registry.all()

    def command(self, name: str) -> CommandSpec:
        """Return a command by name or alias, or raise."""
        spec = self.registry.resolve(name)
        if spec is None:
            raise AutomationError(f"Unknown command: {name}")
        return spec

    def search_commands(self, query: str, *, limit: int = 20) -> tuple[CommandMatch, ...]:
        """Search the registry for commands matching a query."""
        return self.registry.search(query, limit=limit)

    def tokenize(self, text: str) -> tuple[Token, ...]:
        """Tokenize an argument string."""
        return tokenize(text)

    def parse(self, text: str) -> ParseResult:
        """Parse one command line into a validated invocation."""
        return parse_argv(text, self.registry)

    def parse_script(self, text: str) -> tuple[ParseResult, ...]:
        """Parse every command in a script."""
        return parse_script(text, self.registry)

    def format(
        self,
        headers: Sequence[str],
        rows: Sequence[Sequence[object] | Mapping[str, object]],
        output_format: OutputFormat | str = OutputFormat.TABLE,
        *,
        align: Sequence[Alignment | str] = (),
        max_width: int = 0,
    ) -> str:
        """Render rows in one of the supported output formats."""
        return format_output(
            headers,
            rows,
            output_format,
            align=align,
            max_width=max_width,
        )

    def help_page(self, command: str = "") -> HelpPage:
        """Return the structured help page for one command or the overview."""
        if not command:
            return overview_help_page(self.registry.visible(), prog=self.prog)
        return command_help_page(self.command(command), prog=self.prog)

    def help(self, command: str = "", *, width: int = 80) -> str:
        """Render help text for one command or the overview."""
        if not command:
            return render_overview(self.registry.visible(), prog=self.prog)
        return render_command_help(self.command(command), prog=self.prog, width=width)

    def complete(self, text: str) -> tuple[Completion, ...]:
        """Suggest completions for a partial command line."""
        return complete_line(text, self.registry)

    def define_macro(self, macro: MacroDefinition | Mapping[str, object]) -> MacroRevision:
        """Store or replace a macro definition and return its revision."""
        candidate = macro if isinstance(macro, MacroDefinition) else macro_from_dict(macro)
        report = validate_macros({**self.store.as_mapping(), candidate.name: candidate})
        for entry in validate_macro(candidate, self.registry).issues:
            if entry not in report.issues:
                report.add(entry)
        if not report.ok:
            first = report.first()
            raise AutomationError(first.message if first is not None else "Invalid macro")
        revision = self.store.put(candidate)
        self.dispatcher.set_macros(self.store.as_mapping())
        return revision

    def delete_macro(self, name: str) -> MacroRevision | None:
        """Delete a macro by name."""
        revision = self.store.delete(name)
        self.dispatcher.set_macros(self.store.as_mapping())
        return revision

    def macro(self, name: str) -> MacroDefinition:
        """Return a macro by name or raise."""
        return self.store.require(name)

    def expand_macro(
        self,
        name: str,
        bindings: Mapping[str, str] | None = None,
    ) -> MacroExpansion:
        """Expand a stored macro into invocations."""
        return expand_macro(
            self.macro(name),
            dict(bindings or {}),
            self.registry,
            macros=self.store.as_mapping(),
        )

    def dispatch(self, source: str | Invocation, *, dry_run: bool = True) -> DispatchResult:
        """Dispatch a command line or a prepared invocation."""
        if isinstance(source, Invocation):
            return self.dispatcher.dispatch(source, dry_run=dry_run)
        if isinstance(source, str):
            return self.dispatcher.dispatch_line(source, dry_run=dry_run)
        raise AutomationError("Dispatch source must be a command line or an Invocation")

    def run_script(self, text: str, *, dry_run: bool = True) -> tuple[DispatchResult, ...]:
        """Parse and dispatch every command in a script."""
        return self.dispatcher.dispatch_script(text, dry_run=dry_run)

    def dispatch_report(self, text: str, *, dry_run: bool = True) -> DispatchReport:
        """Dispatch a script and return the batch plus the resulting context."""
        results = self.run_script(text, dry_run=dry_run)
        return DispatchReport(results=results, context=self.context.snapshot())

    def context_snapshot(self) -> ContextSnapshot:
        """Return the current simulated context."""
        return self.context.snapshot()

    def reset_context(self, context: SimulatedContext | None = None) -> ContextSnapshot:
        """Replace the simulated context and return the new snapshot."""
        self.context = context if context is not None else seed_context()
        self.dispatcher = Dispatcher(
            self.registry,
            macros=self.store.as_mapping(),
            context=self.context,
            prog=self.prog,
        )
        return self.context.snapshot()

    def validate(self) -> ValidationReport:
        """Validate the registry, command specs, macros, script grammar and context."""
        report = ValidationReport()
        report.extend(self.registry.validate())
        for spec in self.registry.all():
            report.merge(validate_command_spec(spec, self.registry))
        report.merge(validate_macros(self.store.as_mapping()))
        report.merge(validate_context(self.context.snapshot()))
        for macro in self.store.all():
            report.merge(validate_macro(macro, self.registry))
        return report

    def validate_script(self, text: str) -> ValidationReport:
        """Validate every command in a script."""
        return validate_script(text, self.registry)

    def health(self) -> dict[str, object]:
        """Return a deterministic subsystem report."""
        context = self.context.snapshot()
        report = self.validate()
        return {
            "status": "ok" if report.ok else "degraded",
            "commands": len(self.registry),
            "macros": len(self.store),
            "notes": len(context.notes),
            "findings": len(context.findings),
            "revision": self.store.revision,
            "issues": len(report.issues),
            "version": API_VERSION,
        }

    def snapshot(self) -> dict[str, object]:
        """Return a checksummed snapshot of macros and context."""
        payload: dict[str, object] = {
            "version": API_VERSION,
            "macros": self.store.snapshot(),
            "context": self.context.snapshot().as_dict(),
        }
        return {**payload, "checksum": checksum(payload)}

    def restore(self, snapshot: object) -> int:
        """Restore macros and context from a snapshot, returning the macro count."""
        if not isinstance(snapshot, Mapping):
            raise AutomationError("Snapshot must be a mapping")
        payload = {
            "version": snapshot.get("version", ""),
            "macros": snapshot.get("macros", {}),
            "context": snapshot.get("context", {}),
        }
        if snapshot.get("checksum", "") != checksum(payload):
            raise AutomationError("Snapshot checksum mismatch")
        context = payload["context"]
        if not isinstance(context, Mapping):
            raise AutomationError("Snapshot context must be a mapping")
        restored = self.store.restore(payload["macros"])
        self.context = context_from_snapshot(context)
        self.dispatcher = Dispatcher(
            self.registry,
            macros=self.store.as_mapping(),
            context=self.context,
            prog=self.prog,
        )
        return restored

    def describe(self) -> dict[str, object]:
        """Return a manifest of the service surface for clients."""
        return {
            "version": API_VERSION,
            "prog": self.prog,
            "commands": [spec.name for spec in self.commands()],
            "formats": [output.value for output in OutputFormat],
            "macros": list(self.store.names()),
            "context": "simulated",
        }

    def __len__(self) -> int:
        """Return the number of registered commands."""
        return len(self.registry)


def create_service(
    *,
    role: str = "analyst",
    prog: str = "redscribe",
) -> AutomationService:
    """Build a service with the default commands and a seeded context."""
    if not isinstance(role, str) or not role.strip():
        raise AutomationError("role must be a non-blank string")
    return AutomationService(prog=prog)
