"""Deterministic command-line front end for the v6 query language.

The CLI never prints: it returns a :class:`CliResult` with a process status and
a rendered JSON or table string so it can be embedded in the desktop shell, a
test harness, or an agent tool without capturing stdout.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from redscribe.v6.query_lang.api import QueryApi
from redscribe.v6.query_lang.service import QueryService
from redscribe.v6.query_lang.storage import QueryStoreError
from redscribe.v6.query_lang.types import (
    ApiReply,
    QueryParseError,
    QueryValidationError,
    RecordValue,
    SavedSearch,
    canonical_json,
)

CLI_COMMANDS: tuple[str, ...] = (
    "parse",
    "validate",
    "run",
    "facets",
    "cluster",
    "suggest",
    "save",
    "update",
    "delete",
    "pin",
    "list",
    "vocab",
    "history",
    "health",
    "help",
)

CLI_SUMMARIES: dict[str, str] = {
    "parse": "Parse an expression and print its AST",
    "validate": "Validate an expression and print structured issues",
    "run": "Evaluate an expression over --record values",
    "facets": "Aggregate facet counts for --facet fields",
    "cluster": "Cluster matches by --field",
    "suggest": "Suggest fields and values for a prefix",
    "save": "Create a saved search from --name/--query",
    "update": "Patch a saved search by --id",
    "delete": "Delete a saved search by --id",
    "pin": "Toggle or set the pinned flag of a saved search",
    "list": "List saved searches",
    "vocab": "Replace vocabulary values for --field",
    "history": "Show the bounded query history",
    "health": "Show service health",
    "help": "Show this command list",
}


class CliError(ValueError):
    """Raised for malformed command lines."""


def parse_scalar(text: str) -> RecordValue:
    """Parse a CLI scalar: booleans, null, numbers, then plain text."""
    stripped = text.strip()
    lowered = stripped.casefold()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    if lowered in {"null", "none"}:
        return None
    try:
        return int(stripped)
    except ValueError:
        pass
    try:
        return float(stripped)
    except ValueError:
        pass
    return stripped


def parse_assignment(text: str) -> tuple[str, RecordValue]:
    """Parse one ``key=value`` record assignment."""
    if "=" not in text:
        raise CliError(f"Record assignment must use key=value: {text}")
    key, value = text.split("=", 1)
    key = key.strip()
    if not key:
        raise CliError("Record assignment key cannot be blank")
    return key, parse_scalar(value)


class CliInvocation:
    """A parsed argv: command, positional words and ordered options."""

    __slots__ = ("command", "options", "positionals")

    def __init__(
        self,
        command: str,
        positionals: Sequence[str] = (),
        options: Sequence[tuple[str, str | bool]] = (),
    ) -> None:
        self.command = command
        self.positionals = tuple(positionals)
        self.options = tuple(options)

    def values(self, name: str) -> tuple[str, ...]:
        """Return every value given for an option."""
        return tuple(value for key, value in self.options if key == name and isinstance(value, str))

    def value(self, name: str, default: str = "") -> str:
        """Return the last value given for an option."""
        values = self.values(name)
        return values[-1] if values else default

    def flag(self, name: str) -> bool:
        """Return whether an option was given as a flag or truthy value."""
        for key, value in self.options:
            if key != name:
                continue
            if value is True:
                return True
            if isinstance(value, str) and value.strip().casefold() not in {"", "false", "0", "no"}:
                return True
        return False

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "command": self.command,
            "positionals": list(self.positionals),
            "options": [[key, value] for key, value in self.options],
        }


def parse_argv(argv: Sequence[str]) -> CliInvocation:
    """Split argv into a command, positional words and ``--options``."""
    if not argv:
        raise CliError("Missing command; try 'help'")
    command = argv[0].strip().casefold()
    positionals: list[str] = []
    options: list[tuple[str, str | bool]] = []
    index = 1
    while index < len(argv):
        token = argv[index]
        if token.startswith("--"):
            name = token[2:].strip()
            if not name:
                raise CliError("Option name cannot be blank")
            following = argv[index + 1] if index + 1 < len(argv) else None
            if following is not None and not following.startswith("--"):
                options.append((name, following))
                index += 2
            else:
                options.append((name, True))
                index += 1
            continue
        positionals.append(token)
        index += 1
    return CliInvocation(command=command, positionals=positionals, options=options)


def render_help() -> str:
    """Render the command table."""
    width = max(len(name) for name in CLI_COMMANDS)
    lines = ["Query language commands:", ""]
    for name in CLI_COMMANDS:
        lines.append(f"  {name.ljust(width)}  {CLI_SUMMARIES[name]}")
    return "\n".join(lines)


class CliResult:
    """A process status paired with rendered output."""

    __slots__ = ("output", "status")

    def __init__(self, status: int, output: str) -> None:
        self.status = status
        self.output = output

    @property
    def ok(self) -> bool:
        """Return whether the command succeeded."""
        return self.status == 0

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"status": self.status, "output": self.output}


class QueryCli:
    """Execute query-language commands against a service."""

    def __init__(self, service: QueryService | None = None) -> None:
        self.service = QueryService() if service is None else service
        self.api = QueryApi(self.service)
        self._handlers: dict[str, Callable[[CliInvocation], CliResult]] = {
            "parse": self._command_parse,
            "validate": self._command_validate,
            "run": self._command_run,
            "facets": self._command_facets,
            "cluster": self._command_cluster,
            "suggest": self._command_suggest,
            "save": self._command_save,
            "update": self._command_update,
            "delete": self._command_delete,
            "pin": self._command_pin,
            "list": self._command_list,
            "vocab": self._command_vocab,
            "history": self._command_history,
            "health": self._command_health,
            "help": self._command_help,
        }

    def run(self, argv: Sequence[str]) -> CliResult:
        """Parse and execute one command line, capturing failures."""
        try:
            invocation = parse_argv(argv)
        except CliError as error:
            return self._failure("usage_error", str(error), status=2)
        handler = self._handlers.get(invocation.command)
        if handler is None:
            return self._failure(
                "unknown_command",
                f"Unknown command: {invocation.command}",
                status=2,
            )
        try:
            return handler(invocation)
        except CliError as error:
            return self._failure("usage_error", str(error), status=2)
        except QueryParseError as error:
            return self._failure(error.code, str(error), status=1)
        except (QueryValidationError, QueryStoreError, KeyError, ValueError) as error:
            return self._failure(type(error).__name__, str(error), status=1)

    def _failure(self, code: str, message: str, *, status: int) -> CliResult:
        """Build a failed result."""
        return CliResult(status, canonical_json({"ok": False, "code": code, "message": message}))

    def _success(self, payload: object) -> CliResult:
        """Build a successful JSON result."""
        return CliResult(0, canonical_json({"ok": True, "data": payload}))

    def _reply(self, reply: ApiReply) -> CliResult:
        """Convert an API reply into a CLI result."""
        if reply.ok:
            return CliResult(0, canonical_json({"ok": True, "data": reply.data()}))
        return CliResult(
            1,
            canonical_json({"ok": False, "error": reply.error()}),
        )

    def _query_text(self, invocation: CliInvocation) -> str:
        """Read the expression from positionals or --query."""
        if invocation.positionals:
            return " ".join(invocation.positionals)
        return invocation.value("query")

    def _merged_records(self, invocation: CliInvocation) -> tuple[dict[str, RecordValue], ...]:
        """Parse --record assignments, merging repeated keys into one record set."""
        records: list[dict[str, RecordValue]] = []
        current: dict[str, RecordValue] = {}
        for text in invocation.values("record"):
            key, value = parse_assignment(text)
            current[key] = value
        if current:
            records.append(current)
        return tuple(records)

    def _command_help(self, invocation: CliInvocation) -> CliResult:
        """Render help."""
        return CliResult(0, render_help())

    def _command_parse(self, invocation: CliInvocation) -> CliResult:
        """Parse an expression."""
        return self._success(self.service.parse(self._query_text(invocation)).as_dict())

    def _command_validate(self, invocation: CliInvocation) -> CliResult:
        """Validate an expression."""
        return self._success(self.service.validate_query(self._query_text(invocation)).as_dict())

    def _command_run(self, invocation: CliInvocation) -> CliResult:
        """Evaluate an expression over records."""
        query = self._query_text(invocation)
        execution = self.service.execute(
            query,
            self._merged_records(invocation),
            facet_fields=invocation.values("facet") or None,
            cluster_field=invocation.value("cluster") or None,
        )
        self.service.record_query(query)
        return self._success(execution.as_dict())

    def _command_facets(self, invocation: CliInvocation) -> CliResult:
        """Aggregate facets."""
        facets = self.service.facets(
            self._query_text(invocation),
            self._merged_records(invocation),
            invocation.values("facet"),
        )
        return self._success([facet.as_dict() for facet in facets])

    def _command_cluster(self, invocation: CliInvocation) -> CliResult:
        """Cluster matches."""
        field_name = invocation.value("field")
        if not field_name:
            raise CliError("cluster requires --field")
        report = self.service.clusters(
            self._query_text(invocation),
            self._merged_records(invocation),
            field_name,
        )
        return self._success(report.as_dict())

    def _command_suggest(self, invocation: CliInvocation) -> CliResult:
        """Suggest completions."""
        prefix = invocation.positionals[0] if invocation.positionals else invocation.value("prefix")
        limit_text = invocation.value("limit", "10")
        if not limit_text.isdigit():
            raise CliError("--limit must be an integer")
        suggestions = self.service.suggest(prefix, limit=int(limit_text))
        return self._success([entry.as_dict() for entry in suggestions])

    def _command_save(self, invocation: CliInvocation) -> CliResult:
        """Create a saved search."""
        name = invocation.value("name")
        if not name:
            raise CliError("save requires --name")
        saved = self.service.save_search(
            name,
            self._query_text(invocation),
            pinned=invocation.flag("pin"),
        )
        return self._success(saved.as_dict())

    def _command_update(self, invocation: CliInvocation) -> CliResult:
        """Patch a saved search."""
        saved_id = self._saved_id(invocation)
        patch: dict[str, object] = {}
        if invocation.values("name"):
            patch["name"] = invocation.value("name")
        if invocation.values("query"):
            patch["query"] = invocation.value("query")
        if invocation.flag("pin"):
            patch["pinned"] = True
        if invocation.flag("unpin"):
            patch["pinned"] = False
        updated = self.service.update_search(saved_id, patch)
        return self._success(updated.as_dict())

    def _command_delete(self, invocation: CliInvocation) -> CliResult:
        """Delete a saved search."""
        saved_id = self._saved_id(invocation)
        deleted = self.service.delete_search(saved_id)
        if not deleted:
            raise KeyError(f"Unknown saved search: {saved_id}")
        return self._success({"id": saved_id, "deleted": True})

    def _command_pin(self, invocation: CliInvocation) -> CliResult:
        """Pin, unpin or toggle a saved search."""
        saved_id = self._saved_id(invocation)
        pinned: bool | None = None
        if invocation.flag("pin"):
            pinned = True
        if invocation.flag("unpin"):
            pinned = False
        return self._success(self.service.pin_search(saved_id, pinned).as_dict())

    def _command_list(self, invocation: CliInvocation) -> CliResult:
        """List saved searches."""
        entries: tuple[SavedSearch, ...] = self.service.saved_searches(
            pinned_first=not invocation.flag("by-id")
        )
        return self._success([entry.as_dict() for entry in entries])

    def _command_vocab(self, invocation: CliInvocation) -> CliResult:
        """Replace one field's vocabulary values."""
        field_name = invocation.value("field")
        if not field_name:
            raise CliError("vocab requires --field")
        stored = self.service.set_vocabulary(field_name, invocation.positionals)
        return self._success({"field": field_name, "values": list(stored)})

    def _command_history(self, invocation: CliInvocation) -> CliResult:
        """Show query history."""
        limit_text = invocation.value("limit", "10")
        if not limit_text.isdigit():
            raise CliError("--limit must be an integer")
        return self._success(
            {
                "history": list(self.service.history()),
                "recent": list(self.service.recent(int(limit_text))),
            }
        )

    def _command_health(self, invocation: CliInvocation) -> CliResult:
        """Show service health."""
        return self._success(self.service.health())

    def _saved_id(self, invocation: CliInvocation) -> int:
        """Read a required positive --id option."""
        text = invocation.value("id")
        if not text.isdigit() or int(text) < 1:
            raise CliError("--id must be a positive integer")
        return int(text)


def format_field_table(rows: Sequence[Mapping[str, object]], columns: Sequence[str]) -> str:
    """Render a simple fixed-width table for mappings."""
    widths = {name: len(name) for name in columns}
    for row in rows:
        for name in columns:
            widths[name] = max(widths[name], len(str(row.get(name, ""))))
    header = "  ".join(name.ljust(widths[name]) for name in columns)
    rule = "  ".join("-" * widths[name] for name in columns)
    lines = [header, rule]
    for row in rows:
        lines.append("  ".join(str(row.get(name, "")).ljust(widths[name]) for name in columns))
    return "\n".join(lines)


__all__ = [
    "CLI_COMMANDS",
    "CLI_SUMMARIES",
    "CliError",
    "CliInvocation",
    "CliResult",
    "QueryCli",
    "format_field_table",
    "parse_argv",
    "parse_assignment",
    "parse_scalar",
    "render_help",
]
