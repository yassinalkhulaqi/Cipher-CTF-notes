"""Command-line surface for the v6 engagement lifecycle.

The CLI is a pure adapter: it parses argv into a value, dispatches to the
service, and returns a :class:`CliResult` holding the lines it *would* print.
Nothing writes to stdout, which makes commands easy to test and lets a desktop
shell render the same result in a panel. Tables are deterministic and the
``--json`` flag switches to a stable serialized representation.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

from .query import QueryEngine
from .repository import RepositoryError
from .service import EngagementService
from .state import TransitionError
from .types import (
    DEFAULT_PER_PAGE,
    Engagement,
    EngagementKind,
    EngagementQuery,
    EngagementState,
    coerce_kind,
    coerce_state,
    format_tick,
    normalize_token,
    read_int,
    read_map,
    read_str,
    read_str_tuple,
)
from .validation import EngagementValidationError

__all__ = [
    "COMMANDS",
    "CliResult",
    "CliRunner",
    "ParsedCommand",
    "format_table",
    "parse_argv",
    "render_help",
]

COMMANDS: Final[tuple[str, ...]] = (
    "list",
    "create",
    "transition",
    "show",
    "scope",
    "objectives",
    "milestones",
    "activity",
    "digest",
    "validate",
    "help",
)

OPTIONS: Final[tuple[str, ...]] = (
    "--id",
    "--owner",
    "--kind",
    "--state",
    "--tag",
    "--tags",
    "--title",
    "--description",
    "--actor",
    "--reason",
    "--force",
    "--limit",
    "--offset",
    "--sort",
    "--search",
    "--asc",
    "--json",
    "--include-archived",
    "--reminder-ticks",
)


@dataclass(frozen=True, slots=True)
class ParsedCommand:
    """A normalized command line."""

    command: str
    positionals: tuple[str, ...] = ()
    options: Mapping[str, str] = field(default_factory=dict)
    flags: frozenset[str] = frozenset()
    raw: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "command", normalize_token(self.command) or "help")
        object.__setattr__(self, "options", dict(self.options))
        object.__setattr__(self, "flags", frozenset(self.flags))

    @property
    def help_requested(self) -> bool:
        """Return whether help was requested."""
        return "help" in self.flags or self.command == "help"

    @property
    def json_requested(self) -> bool:
        """Return whether JSON output was requested."""
        return "json" in self.flags

    @property
    def force_requested(self) -> bool:
        """Return whether a forced transition was requested."""
        return "force" in self.flags

    def option(self, name: str, default: str = "") -> str:
        """Return an option value by name."""
        return self.options.get(name, default)

    def positional(self, index: int, default: str = "") -> str:
        """Return a positional argument, or a default."""
        if index < len(self.positionals):
            return self.positionals[index]
        return default

    def to_dict(self) -> dict[str, object]:
        """Serialize this command to a dictionary."""
        return {
            "command": self.command,
            "positionals": list(self.positionals),
            "options": dict(self.options),
            "flags": sorted(self.flags),
            "raw": list(self.raw),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ParsedCommand:
        """Rebuild a parsed command from a dictionary."""
        return cls(
            command=read_str(raw.get("command"), "help"),
            positionals=read_str_tuple(raw.get("positionals")),
            options=read_map(raw.get("options")),
            flags=frozenset(read_str_tuple(raw.get("flags"))),
            raw=read_str_tuple(raw.get("raw")),
        )


def parse_argv(argv: Sequence[str]) -> ParsedCommand:
    """Parse a command line into a structured command value."""
    tokens = [str(item) for item in argv]
    if not tokens:
        return ParsedCommand("help", (), {}, frozenset(), ())
    if tokens[0] in {"-h", "--help"}:
        return ParsedCommand("help", (), {}, frozenset({"help"}), tuple(tokens))
    command = normalize_token(tokens[0]) or "help"
    positionals: list[str] = []
    options: dict[str, str] = {}
    flags: set[str] = set()
    index = 1
    while index < len(tokens):
        token = tokens[index]
        if token in {"-h", "--help"}:
            flags.add("help")
        elif token.startswith("--"):
            name, separator, inline = token[2:].partition("=")
            key = normalize_token(name)
            boolean_flags = {"json", "force", "asc", "include-archived", "help"}
            if key in boolean_flags and not separator:
                flags.add(key)
            elif separator:
                options[key] = inline
            elif index + 1 < len(tokens) and not tokens[index + 1].startswith("--"):
                index += 1
                options[key] = tokens[index]
            else:
                flags.add(key)
        elif token.startswith("-") and len(token) > 1:
            flags.add(normalize_token(token[1:]))
        else:
            positionals.append(token)
        index += 1
    return ParsedCommand(command, tuple(positionals), options, frozenset(flags), tuple(tokens))


@dataclass(frozen=True, slots=True)
class CliResult:
    """The rendered result of a CLI command."""

    lines: tuple[str, ...] = ()
    exit_code: int = 0
    error: str = ""
    data: object = None

    @property
    def ok(self) -> bool:
        """Return whether the command succeeded."""
        return self.exit_code == 0 and not self.error

    @property
    def text(self) -> str:
        """Return the rendered lines joined by newlines."""
        return "\n".join(self.lines)

    @property
    def line_count(self) -> int:
        """Return the number of rendered lines."""
        return len(self.lines)

    def with_line(self, line: str) -> CliResult:
        """Return a copy with one more line."""
        return CliResult((*self.lines, line), self.exit_code, self.error, self.data)

    def to_dict(self) -> dict[str, object]:
        """Serialize this result to a dictionary."""
        return {
            "lines": list(self.lines),
            "exit_code": self.exit_code,
            "error": self.error,
            "data": self.data,
            "ok": self.ok,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> CliResult:
        """Rebuild a result from a dictionary."""
        return cls(
            lines=read_str_tuple(raw.get("lines")),
            exit_code=read_int(raw.get("exit_code")),
            error=read_str(raw.get("error")),
            data=raw.get("data"),
        )


def render_help() -> str:
    """Return the full CLI help text."""
    lines = [
        "RedScribe engagement lifecycle CLI",
        "",
        "Usage: <command> [arguments] [options]",
        "",
        "Commands:",
        "  list                 List engagements with optional filters",
        "  create <kind> <title> Create a draft engagement",
        "  transition <id> <state> Move an engagement through the lifecycle",
        "  show <id>             Show one engagement in detail",
        "  scope <id>            Show scope entries for an engagement",
        "  objectives <id>       Show objective status summary",
        "  milestones <id>       Show the milestone board",
        "  activity <id>         Show recent activity lines",
        "  digest <id>           Show a computed digest",
        "  validate <id>         Show validation issues",
        "  help                  Show this help text",
        "",
        "Options:",
    ]
    lines.extend(f"  {option}" for option in OPTIONS)
    lines.extend(
        [
            "",
            "States: " + ", ".join(item.value for item in EngagementState),
            "Kinds: " + ", ".join(item.value for item in EngagementKind),
            "",
            "Examples:",
            "  create pentest 'ACME web' --owner alice --id eng-acme",
            "  list --state active --limit 10 --sort title",
            "  transition eng-acme active --actor alice --reason 'scope signed'",
        ]
    )
    return "\n".join(lines)


def _truncate(value: str, width: int) -> str:
    if len(value) <= width:
        return value
    if width <= 1:
        return value[:width]
    return f"{value[: width - 1]}\u2026"


def _cell(value: str, width: int) -> str:
    return f" {_truncate(value, width):<{width}} "


def format_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    max_width: int = 48,
    min_width: int = 4,
) -> str:
    """Render a fixed-width text table without any side effects."""
    columns = len(headers)
    if columns == 0:
        return ""
    normalized_headers = [_truncate(str(item), max_width) for item in headers]
    widths = [max(min_width, len(item)) for item in normalized_headers]
    for row in rows:
        for index in range(columns):
            value = _truncate(str(row[index]) if index < len(row) else "", max_width)
            widths[index] = max(widths[index], len(value))
    separator = "+" + "+".join("-" * (width + 2) for width in widths) + "+"
    header_line = (
        "|"
        + "|".join(f" {normalized_headers[index]:<{widths[index]}} " for index in range(columns))
        + "|"
    )
    body: list[str] = [separator, header_line, separator]
    for row in rows:
        cells = [
            _cell(str(row[index]) if index < len(row) else "", widths[index])
            for index in range(columns)
        ]
        body.append("|" + "|".join(cells) + "|")
    body.append(separator)
    return "\n".join(body)


def _json(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=True)


def _option_int(parsed: ParsedCommand, name: str, default: int = 0) -> int:
    raw = parsed.option(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _option_bool(parsed: ParsedCommand, name: str, default: bool = False) -> bool:
    raw = parsed.option(name).lower()
    if raw in {"1", "true", "yes"}:
        return True
    if raw in {"0", "false", "no"}:
        return False
    return default


@dataclass(slots=True)
class CliRunner:
    """Dispatcher turning parsed commands into rendered results."""

    service: EngagementService = field(default_factory=EngagementService)
    query_engine: QueryEngine = field(default_factory=QueryEngine)

    def run(self, argv: Sequence[str]) -> CliResult:
        """Parse and execute an argv sequence."""
        parsed = parse_argv(argv)
        if parsed.help_requested:
            return CliResult((render_help(),))
        try:
            return self.execute(parsed)
        except EngagementValidationError as error:
            return CliResult((error.report.summary_line, *error.report.lines()), 2, str(error))
        except TransitionError as error:
            return CliResult((error.detail or str(error),), 3, str(error))
        except (RepositoryError, KeyError, ValueError) as error:
            return CliResult((str(error),), 1, str(error))

    def execute(self, parsed: ParsedCommand) -> CliResult:
        """Execute a parsed command."""
        handlers: Mapping[str, Callable[[ParsedCommand], CliResult]] = {
            "list": self.list_engagements,
            "create": self.create_engagement,
            "transition": self.transition_engagement,
            "show": self.show_engagement,
            "scope": self.show_scope,
            "objectives": self.show_objectives,
            "milestones": self.show_milestones,
            "activity": self.show_activity,
            "digest": self.show_digest,
            "validate": self.validate_engagement,
        }
        handler = handlers.get(parsed.command)
        if handler is None:
            return CliResult(
                (f"unknown command: {parsed.command}", "Run 'help' for usage."),
                1,
                f"unknown command: {parsed.command}",
            )
        return handler(parsed)

    def list_engagements(self, parsed: ParsedCommand) -> CliResult:
        """Render a filtered engagement table."""
        query = EngagementQuery(
            states=(coerce_state(parsed.option("state")),) if parsed.option("state") else (),
            kinds=(coerce_kind(parsed.option("kind")),) if parsed.option("kind") else (),
            tags=tuple(parsed.option("tag").split(",")) if parsed.option("tag") else (),
            owners=(parsed.option("owner"),) if parsed.option("owner") else (),
            search=parsed.option("search"),
            sort_by=parsed.option("sort", "updated_tick"),
            descending="asc" not in parsed.flags,
            limit=_option_int(parsed, "limit", DEFAULT_PER_PAGE),
            offset=_option_int(parsed, "offset"),
            include_archived="include-archived" in parsed.flags or not parsed.option("state"),
        )
        result = self.query_engine.apply(query, self.service.list_all())
        if parsed.json_requested:
            return CliResult((_json(result.to_dict()),), 0, "", result.to_dict())
        rows = [
            (
                item.id,
                item.title,
                item.state.value,
                item.kind.value,
                item.owner,
                format_tick(item.updated_tick),
            )
            for item in result.items
        ]
        table = format_table(("ID", "TITLE", "STATE", "KIND", "OWNER", "UPDATED"), rows)
        return CliResult(
            (table, result.range_label),
            0,
            "",
            {"ids": list(result.ids), "total": result.total},
        )

    def create_engagement(self, parsed: ParsedCommand) -> CliResult:
        """Create an engagement from positional arguments."""
        kind = parsed.positional(0)
        title = parsed.positional(1)
        if not kind or not title:
            return CliResult(("usage: create <kind> <title>",), 1, "kind and title are required")
        tags = tuple(parsed.option("tags").split(",")) if parsed.option("tags") else ()
        engagement = self.service.create(
            coerce_kind(kind),
            title,
            parsed.option("owner"),
            parsed.option("description"),
            tags,
            parsed.option("id") or None,
            parsed.option("actor", "system"),
        )
        if parsed.json_requested:
            return CliResult((_json(engagement.to_dict()),), 0, "", engagement.to_dict())
        return CliResult(
            (
                f"created {engagement.id} [{engagement.kind.value}/{engagement.state.value}] "
                f"{engagement.title}",
                f"owner: {engagement.owner or 'unassigned'} @ "
                f"{format_tick(engagement.updated_tick)}",
            ),
            0,
            "",
            {"id": engagement.id},
        )

    def transition_engagement(self, parsed: ParsedCommand) -> CliResult:
        """Transition an engagement to a new state."""
        engagement_id = parsed.positional(0)
        target = parsed.positional(1)
        if not engagement_id or not target:
            return CliResult(("usage: transition <id> <state>",), 1, "id and state are required")
        result = self.service.transition(
            engagement_id,
            coerce_state(target),
            parsed.option("actor", "system"),
            parsed.option("reason"),
            parsed.force_requested,
        )
        if parsed.json_requested:
            payload = {
                "engagement": result.engagement.to_dict(),
                "transition": result.transition.to_dict(),
            }
            return CliResult((_json(payload),), 0, "", payload)
        lines = [
            f"{result.transition.label} by {result.transition.actor} "
            f"@ {format_tick(result.transition.tick)}",
            f"revision: {result.engagement.revision}",
        ]
        if result.forced:
            lines.append("forced transition: post-hoc review required")
        return CliResult(tuple(lines), 0, "", {"id": result.engagement.id})

    def show_engagement(self, parsed: ParsedCommand) -> CliResult:
        """Render one engagement in detail."""
        engagement = self.service.get(parsed.positional(0))
        if parsed.json_requested:
            return CliResult((_json(engagement.to_dict()),), 0, "", engagement.to_dict())
        digest = self.service.digest(engagement.id)
        rows = (
            ("ID", engagement.id),
            ("Title", engagement.title),
            ("Kind", engagement.kind.label),
            ("State", engagement.state.label),
            ("Owner", engagement.owner or "unassigned"),
            ("Created", format_tick(engagement.created_tick)),
            ("Updated", format_tick(engagement.updated_tick)),
            ("Revision", str(engagement.revision)),
            ("Scope", str(engagement.scope_count)),
            ("Objectives", f"{digest.objectives_done}/{digest.objective_count}"),
            ("Milestones", str(digest.milestone_count)),
            ("Findings", str(digest.findings_count)),
            ("Risk", str(digest.risk_score)),
        )
        table = format_table(("FIELD", "VALUE"), rows)
        description = engagement.description or "No description recorded."
        return CliResult((table, "", description), 0, "", {"id": engagement.id})

    def show_scope(self, parsed: ParsedCommand) -> CliResult:
        """Render scope entries for an engagement."""
        registry = self.service.scope_registry(parsed.positional(0))
        if parsed.json_requested:
            return CliResult((_json(registry.to_dict()),), 0, "", registry.to_dict())
        rows = tuple(
            (entry.id, entry.kind.value, entry.value, entry.priority.value)
            for entry in registry.list()
        )
        return CliResult(
            (
                format_table(("ID", "KIND", "VALUE", "PRIORITY"), rows),
                registry.summary()["entries"],
            ),
            0,
            "",
            {"count": registry.count},
        )

    def show_objectives(self, parsed: ParsedCommand) -> CliResult:
        """Render objective status for an engagement."""
        store = self.service.objective_store(parsed.positional(0))
        if parsed.json_requested:
            return CliResult((_json(store.to_dict()),), 0, "", store.to_dict())
        rows = tuple(
            (
                objective.id,
                objective.title,
                objective.status.value,
                objective.priority.value,
                str(objective.dependency_count),
            )
            for objective in store.objectives
        )
        progress = store.progress()
        return CliResult(
            (
                format_table(("ID", "TITLE", "STATUS", "PRIORITY", "DEPS"), rows),
                progress.label,
            ),
            0,
            "",
            {"total": progress.total, "ready": progress.ready},
        )

    def show_milestones(self, parsed: ParsedCommand) -> CliResult:
        """Render the milestone board for an engagement."""
        tracker = self.service.milestone_tracker(parsed.positional(0))
        if parsed.json_requested:
            return CliResult((_json(tracker.to_dict()),), 0, "", tracker.to_dict())
        rows = tuple(
            (
                milestone.id,
                milestone.title,
                format_tick(milestone.due_tick),
                milestone.state.value,
            )
            for milestone in tracker.milestones
        )
        digest = tracker.digest()
        return CliResult(
            (
                format_table(("ID", "TITLE", "DUE", "STATE"), rows),
                digest.label,
            ),
            0,
            "",
            {"total": digest.total},
        )

    def show_activity(self, parsed: ParsedCommand) -> CliResult:
        """Render recent activity lines."""
        engagement = self.service.get(parsed.positional(0))
        if parsed.json_requested:
            data = [item.to_dict() for item in engagement.activity]
            return CliResult((_json(data),), 0, "", data)
        rows = tuple(
            (format_tick(item.tick), item.actor, item.action, item.detail)
            for item in engagement.activity
        )
        return CliResult(
            (format_table(("TICK", "ACTOR", "ACTION", "DETAIL"), rows),),
            0,
            "",
            {"count": len(rows)},
        )

    def show_digest(self, parsed: ParsedCommand) -> CliResult:
        """Render a computed engagement digest."""
        digest = self.service.digest(parsed.positional(0))
        if parsed.json_requested:
            return CliResult((_json(digest.to_dict()),), 0, "", digest.to_dict())
        rows = (
            ("Engagement", digest.engagement_id),
            ("State", digest.state_label),
            ("Kind", digest.kind_label),
            ("Objectives", f"{digest.objectives_done}/{digest.objective_count}"),
            ("Blocked", str(digest.objectives_blocked)),
            ("Milestones", str(digest.milestone_count)),
            ("Missed", str(digest.milestones_missed)),
            ("Findings", str(digest.findings_count)),
            ("High severity", str(digest.high_severity_count)),
            ("Evidence", str(digest.evidence_count)),
            ("Reports", str(digest.reports_count)),
            ("Progress", f"{digest.progress_percent}%"),
            ("Risk", str(digest.risk_score)),
        )
        return CliResult((format_table(("FIELD", "VALUE"), rows),), 0, "", digest.to_dict())

    def validate_engagement(self, parsed: ParsedCommand) -> CliResult:
        """Render validation issues for an engagement."""
        report = self.service.validation_report(parsed.positional(0))
        if parsed.json_requested:
            return CliResult((_json(report.to_dict()),), 0, "", report.to_dict())
        if report.is_empty:
            return CliResult((f"{report.subject}: no issues",), 0, "", {"ok": True})
        rows = tuple((item.severity, item.path, item.code, item.message) for item in report.issues)
        return CliResult(
            (format_table(("SEVERITY", "PATH", "CODE", "MESSAGE"), rows), report.summary_line),
            0 if report.ok else 2,
            "" if report.ok else "validation errors present",
            {"ok": report.ok, "errors": len(report.errors)},
        )

    def require_engagement(self, engagement_id: str) -> Engagement:
        """Return an engagement by id or raise a user-facing error."""
        return self.service.get(engagement_id)

    def render_query_lines(self, parsed: ParsedCommand) -> tuple[str, ...]:
        """Explain the query implied by CLI options."""
        query = EngagementQuery(
            states=(coerce_state(parsed.option("state")),) if parsed.option("state") else (),
            kinds=(coerce_kind(parsed.option("kind")),) if parsed.option("kind") else (),
            search=parsed.option("search"),
            sort_by=parsed.option("sort", "updated_tick"),
        )
        return self.query_engine.explain(query)

    def command_names(self) -> tuple[str, ...]:
        """Return all recognized commands."""
        return COMMANDS

    def option_names(self) -> tuple[str, ...]:
        """Return all recognized long options."""
        return OPTIONS

    def summary(self) -> Mapping[str, str]:
        """Return a compact runner summary."""
        return {
            "commands": str(len(COMMANDS)),
            "engagements": str(len(self.service.list_all())),
            "tick": format_tick(self.service.tick),
            "sort_fields": str(len(self.query_engine.sort_fields)),
        }

    def render_error(self, message: str, code: int = 1) -> CliResult:
        """Build a standardized error result."""
        return CliResult((f"error: {message}",), code, message)

    def parse_bool_option(self, parsed: ParsedCommand, name: str, default: bool = False) -> bool:
        """Read a textual boolean option."""
        return _option_bool(parsed, name, default)

    def parse_int_option(self, parsed: ParsedCommand, name: str, default: int = 0) -> int:
        """Read an integer option."""
        return _option_int(parsed, name, default)

    def bulk_show(self, engagement_ids: Sequence[str]) -> tuple[CliResult, ...]:
        """Render several engagements in order."""
        results: list[CliResult] = []
        for engagement_id in engagement_ids:
            parsed = ParsedCommand("show", (engagement_id,))
            results.append(self.execute(parsed))
        return tuple(results)

    def table_widths(
        self, headers: Sequence[str], rows: Sequence[Sequence[str]]
    ) -> tuple[int, ...]:
        """Return computed column widths for a table."""
        widths = [max(4, len(str(item))) for item in headers]
        for row in rows:
            for index, value in enumerate(row):
                if index < len(widths):
                    widths[index] = max(widths[index], len(str(value)))
        return tuple(widths)

    def replay(self, commands: Sequence[Sequence[str]]) -> tuple[CliResult, ...]:
        """Run a sequence of command lines and return each result."""
        return tuple(self.run(command) for command in commands)
