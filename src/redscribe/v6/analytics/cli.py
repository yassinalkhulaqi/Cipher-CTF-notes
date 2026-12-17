"""Text rendering and argv parsing for analytics commands.

The CLI never prints: :meth:`AnalyticsCli.execute` returns a string so callers
can decide where to write it. Parsing is deliberately small and deterministic:
positional arguments keep their order and ``--name=value`` options become a
sorted mapping.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from redscribe.v6.analytics.api import (
    ROUTE_DASHBOARD_VIEW,
    ROUTE_HEALTH,
    ROUTE_SERIES_AGGREGATE,
    ROUTE_SERIES_BUCKET,
    ROUTE_SERIES_EXPORT,
    ROUTE_SERIES_GROUP,
    ROUTE_SERIES_LIST,
    ROUTE_SERIES_STATS,
    ROUTE_SNAPSHOT,
    ROUTE_VALIDATE,
    AnalyticsApi,
)

COMMANDS: tuple[str, ...] = (
    "health",
    "series",
    "stats",
    "aggregate",
    "group",
    "bucket",
    "export",
    "dashboard",
    "validate",
    "snapshot",
)


@dataclass(frozen=True, slots=True)
class CliInvocation:
    """A parsed command line."""

    command: str
    args: tuple[str, ...] = ()
    options: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.command not in COMMANDS:
            raise ValueError(f"Unknown command: {self.command}")
        object.__setattr__(self, "options", dict(self.options))

    def option(self, name: str, default: str = "") -> str:
        """Return one option value."""
        return self.options.get(name, default)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "command": self.command,
            "args": list(self.args),
            "options": dict(self.options),
        }


def parse_argv(argv: Sequence[str]) -> CliInvocation:
    """Parse a command line into a command, positionals and options."""
    tokens = [str(token) for token in argv]
    if not tokens:
        raise ValueError("Missing command")
    command = tokens[0].strip().casefold()
    args: list[str] = []
    options: dict[str, str] = {}
    index = 1
    while index < len(tokens):
        token = tokens[index]
        if token.startswith("--"):
            body = token[2:]
            if "=" in body:
                key, value = body.split("=", 1)
                options[key] = value
            elif index + 1 < len(tokens) and not tokens[index + 1].startswith("--"):
                options[body] = tokens[index + 1]
                index += 1
            else:
                options[body] = "true"
        else:
            args.append(token)
        index += 1
    return CliInvocation(command=command, args=tuple(args), options=options)


def render_help() -> str:
    """Return the CLI help text."""
    lines = [
        "analytics commands:",
        "  health",
        "  series [--unit=count]",
        "  stats <series>",
        "  aggregate <series> [--kind=mean] [--window=3]",
        "  group <series> <dimension>",
        "  bucket <series> [--granularity=day] [--start=YYYY-MM-DD] [--end=YYYY-MM-DD]",
        "  export <series> [--format=csv|json]",
        "  dashboard <id>",
        "  validate",
        "  snapshot",
    ]
    return "\n".join(lines)


def render_rows(rows: Sequence[Mapping[str, object]]) -> str:
    """Render a mapping sequence as aligned key blocks."""
    lines: list[str] = []
    for position, row in enumerate(rows):
        if position:
            lines.append("")
        for key in sorted(row):
            lines.append(f"{key}: {row[key]}")
    return "\n".join(lines)


class AnalyticsCli:
    """Dispatch parsed analytics commands through the API facade."""

    def __init__(self, api: AnalyticsApi) -> None:
        self.api = api

    def execute(self, argv: Sequence[str]) -> str:
        """Run one command and return rendered text."""
        invocation = parse_argv(argv)
        if invocation.command == "health":
            return render_rows([self._data(self.api.handle(ROUTE_HEALTH))])
        if invocation.command == "series":
            payload: dict[str, object] = {}
            if invocation.option("unit"):
                payload["unit"] = invocation.option("unit")
            return render_rows(self._items(self.api.handle(ROUTE_SERIES_LIST, payload)))
        if invocation.command == "stats":
            reply = self.api.handle(ROUTE_SERIES_STATS, self._named(invocation))
            return render_rows([self._data(reply)])
        if invocation.command == "aggregate":
            payload = self._named(invocation)
            payload["kind"] = invocation.option("kind", "mean")
            payload["window"] = int(invocation.option("window", "3"))
            return render_rows([self._data(self.api.handle(ROUTE_SERIES_AGGREGATE, payload))])
        if invocation.command == "group":
            payload = self._named(invocation)
            if len(invocation.args) < 2:
                raise ValueError("group requires a dimension")
            payload["dimension"] = invocation.args[1]
            return render_rows([self._data(self.api.handle(ROUTE_SERIES_GROUP, payload))])
        if invocation.command == "bucket":
            payload = self._named(invocation)
            payload["granularity"] = invocation.option("granularity", "day")
            payload["start"] = invocation.option("start")
            payload["end"] = invocation.option("end")
            return render_rows([self._data(self.api.handle(ROUTE_SERIES_BUCKET, payload))])
        if invocation.command == "export":
            payload = self._named(invocation)
            payload["format"] = invocation.option("format", "json")
            data = self._data(self.api.handle(ROUTE_SERIES_EXPORT, payload))
            return str(data.get("content", ""))
        if invocation.command == "dashboard":
            if not invocation.args:
                raise ValueError("dashboard requires an id")
            return render_rows(
                [self._data(self.api.handle(ROUTE_DASHBOARD_VIEW, {"id": invocation.args[0]}))]
            )
        if invocation.command == "validate":
            return render_rows([self._data(self.api.handle(ROUTE_VALIDATE))])
        return render_rows([self._data(self.api.handle(ROUTE_SNAPSHOT))])

    def _named(self, invocation: CliInvocation) -> dict[str, object]:
        """Build a payload carrying the first positional as a series name."""
        if not invocation.args:
            raise ValueError(f"{invocation.command} requires a series name")
        return {"name": invocation.args[0]}

    def _data(self, reply: object) -> Mapping[str, object]:
        """Return the success data of a reply, raising on failure."""
        from redscribe.v6.analytics.api import ApiReply

        if not isinstance(reply, ApiReply):
            raise ValueError("CLI received an invalid reply")
        if not reply.ok:
            error = reply.error()
            raise ValueError(str(error.get("message", "Request failed")))
        data = reply.data()
        return data if isinstance(data, Mapping) else {"data": data}

    def _items(self, reply: object) -> list[Mapping[str, object]]:
        """Return a paginated reply's items."""
        data = self._data(reply)
        items = data.get("items", ())
        if not isinstance(items, Sequence) or isinstance(items, (str, bytes)):
            return []
        return [entry for entry in items if isinstance(entry, Mapping)]


def create_cli(api: AnalyticsApi) -> AnalyticsCli:
    """Build a CLI around an API facade."""
    return AnalyticsCli(api)
