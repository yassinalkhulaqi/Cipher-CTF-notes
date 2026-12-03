"""Deterministic argument parsing and rendering for the foundation CLI."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.foundation.api import (
    ROUTE_COMMAND_DISPATCH,
    ROUTE_COMMAND_SEARCH,
    ROUTE_ENTITY_CREATE,
    ROUTE_ENTITY_GET,
    ROUTE_ENTITY_LIST,
    ROUTE_ENTITY_SEARCH,
    ROUTE_EVENTS_QUERY,
    ROUTE_HEALTH,
    ROUTE_PREFERENCES_GET,
    ROUTE_PREFERENCES_SET,
    ROUTE_SNAPSHOT,
    ROUTE_VALIDATE,
    ROUTE_VAULT_GET,
    ROUTE_VAULT_PUT,
    ApiReply,
    FoundationApi,
)
from redscribe.v6.foundation.types import Capability, canonical_json

GLOBAL_FLAGS: frozenset[str] = frozenset({"--json", "--pretty", "--help", "-h", "--version"})
GLOBAL_ALIASES: dict[str, str] = {"-h": "--help"}
INTEGER_OPTIONS: frozenset[str] = frozenset(
    {"sequence", "limit", "page", "per_page", "priority", "version"}
)
BOOLEAN_OPTIONS: frozenset[str] = frozenset({"reduced_motion"})


@dataclass(frozen=True, slots=True)
class CliOptionSpec:
    """A documented command-line option."""

    name: str
    summary: str
    required: bool = False
    default: str = ""

    def __post_init__(self) -> None:
        if not self.name or not self.name.strip():
            raise ValueError("Option name cannot be blank")
        if self.name.startswith("--"):
            object.__setattr__(self, "name", self.name[2:])

    def render(self) -> str:
        """Render one option line."""
        marker = "required" if self.required else "optional"
        suffix = f" (default: {self.default})" if self.default else ""
        return f"  --{self.name:<16} {self.summary} [{marker}]{suffix}"


@dataclass(frozen=True, slots=True)
class CliCommandSpec:
    """Metadata for one CLI command."""

    name: str
    summary: str
    usage: str = ""
    options: tuple[CliOptionSpec, ...] = ()
    aliases: tuple[str, ...] = ()
    requires: tuple[Capability, ...] = ()

    def __post_init__(self) -> None:
        if not self.name or not self.name.strip():
            raise ValueError("Command name cannot be blank")
        if len(set(self.options)) != len(self.options):
            raise ValueError("Command options must be unique")
        object.__setattr__(
            self,
            "requires",
            tuple(sorted(Capability.parse(cap) for cap in self.requires)),
        )

    @property
    def option_names(self) -> tuple[str, ...]:
        """Return documented option names."""
        return tuple(option.name for option in self.options)

    def usage_line(self) -> str:
        """Render a compact usage line."""
        return self.usage or f"redscribe-v6 {self.name} [options]"

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "summary": self.summary,
            "usage": self.usage_line(),
            "options": [option.name for option in self.options],
            "aliases": list(self.aliases),
            "requires": [cap.value for cap in self.requires],
        }


@dataclass(frozen=True, slots=True)
class CliInvocation:
    """A parsed command line ready for dispatch."""

    command: str
    options: Mapping[str, str] = field(default_factory=dict)
    flags: frozenset[str] = frozenset()
    json_output: bool = False
    pretty: bool = False
    help_requested: bool = False
    version_requested: bool = False

    def option(self, name: str, default: str = "") -> str:
        """Return one option value."""
        return self.options.get(name, default)

    def integer(self, name: str, default: int) -> int:
        """Return one option parsed as an integer."""
        if name not in self.options:
            return default
        try:
            return int(self.options[name])
        except ValueError as error:
            raise ValueError(f"Option --{name} must be an integer") from error

    def boolean(self, name: str, default: bool) -> bool:
        """Return one option parsed as a boolean."""
        if name not in self.options:
            return default
        value = self.options[name].casefold()
        if value in {"true", "1", "yes", "on"}:
            return True
        if value in {"false", "0", "no", "off"}:
            return False
        raise ValueError(f"Option --{name} must be true or false")

    def has(self, name: str) -> bool:
        """Return whether an option was supplied."""
        return name in self.options

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "command": self.command,
            "options": dict(self.options),
            "flags": sorted(self.flags),
            "json_output": self.json_output,
            "pretty": self.pretty,
            "help_requested": self.help_requested,
            "version_requested": self.version_requested,
        }


@dataclass(frozen=True, slots=True)
class CliResult:
    """The rendered and structured outcome of a CLI invocation."""

    command: str
    status: int
    text: str
    data: object
    request_id: str = ""

    @property
    def ok(self) -> bool:
        """Return whether the command succeeded."""
        return 200 <= self.status < 300

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "command": self.command,
            "status": self.status,
            "text": self.text,
            "data": self.data,
            "request_id": self.request_id,
        }


def parse_argv(argv: Sequence[str]) -> CliInvocation:
    """Parse a command line into a validated invocation."""
    if isinstance(argv, (str, bytes)):
        raise ValueError("argv must be a sequence of arguments")
    tokens = [str(token) for token in argv]
    command = ""
    options: dict[str, str] = {}
    flags: set[str] = set()
    json_output = False
    pretty = False
    help_requested = False
    version_requested = False
    position = 0
    literal = False
    while position < len(tokens):
        token = tokens[position]
        if literal:
            if not command:
                command = token.casefold()
            else:
                raise ValueError(f"Unexpected argument: {token}")
            position += 1
            continue
        if token == "--":
            literal = True
            position += 1
            continue
        normalized = GLOBAL_ALIASES.get(token, token)
        if normalized in GLOBAL_FLAGS:
            if normalized == "--json":
                json_output = True
            elif normalized == "--pretty":
                pretty = True
            elif normalized == "--help":
                help_requested = True
            elif normalized == "--version":
                version_requested = True
            position += 1
            continue
        if not token.startswith("--"):
            if command:
                raise ValueError(f"Unexpected argument: {token}")
            command = token.casefold()
            position += 1
            continue
        name, separator, inline = token[2:].partition("=")
        if not name:
            raise ValueError("Option name cannot be empty")
        if name in options or name in flags:
            raise ValueError(f"Duplicate option: --{name}")
        if separator:
            options[name] = inline
            position += 1
            continue
        if position + 1 < len(tokens) and not tokens[position + 1].startswith("--"):
            options[name] = tokens[position + 1]
            position += 2
            continue
        flags.add(name)
        position += 1
    if not command and not (help_requested or version_requested):
        raise ValueError("A command is required")
    return CliInvocation(
        command=command,
        options=dict(options),
        flags=frozenset(flags),
        json_output=json_output,
        pretty=pretty,
        help_requested=help_requested,
        version_requested=version_requested,
    )


def render_help(
    specs: Iterable[CliCommandSpec],
    *,
    title: str = "RedScribe v6 foundation",
) -> str:
    """Render a stable help screen for command specifications."""
    ordered = sorted(specs, key=lambda spec: spec.name)
    lines = [
        title,
        "=" * len(title),
        "",
        "Usage: redscribe-v6 <command> [options]",
        "",
        "Commands:",
    ]
    for spec in ordered:
        aliases = f" (aliases: {', '.join(spec.aliases)})" if spec.aliases else ""
        lines.append(f"  {spec.name:<22}{spec.summary}{aliases}")
        for option in spec.options:
            lines.append(option.render())
        lines.append(f"    {spec.usage_line()}")
        lines.append("")
    lines.extend(
        [
            "Global options:",
            "  --json                Emit structured JSON",
            "  --pretty              Indent rendered JSON",
            "  --help                Show this help",
            "  --version             Print the API version",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def format_table(
    headers: Sequence[str],
    rows: Iterable[Sequence[object]],
    *,
    separator: str = " | ",
) -> str:
    """Render rows as a fixed-width text table."""
    header = [str(value) for value in headers]
    body = [[str(value) for value in row] for row in rows]
    widths = [len(value) for value in header]
    for row in body:
        for position, value in enumerate(row):
            if position < len(widths):
                widths[position] = max(widths[position], len(value))
            else:
                widths.append(len(value))

    def render_row(values: Sequence[str]) -> str:
        cells = [value.ljust(widths[position]) for position, value in enumerate(values)]
        return separator.join(cells).rstrip()

    lines = [render_row(header), "-+-".join("-" * width for width in widths)]
    lines.extend(render_row(row) for row in body)
    return "\n".join(lines)


DEFAULT_CLI_SPECS: tuple[CliCommandSpec, ...] = (
    CliCommandSpec(
        name="health",
        summary="Report subsystem health",
        requires=(Capability.READ,),
    ),
    CliCommandSpec(
        name="entity-list",
        summary="List entities",
        options=(
            CliOptionSpec("page", "Page number", default="1"),
            CliOptionSpec("per-page", "Page size", default="50"),
            CliOptionSpec("kind", "Filter by entity kind"),
        ),
        requires=(Capability.READ,),
    ),
    CliCommandSpec(
        name="entity-get",
        summary="Read one entity",
        options=(CliOptionSpec("id", "Entity id", required=True),),
        requires=(Capability.READ,),
    ),
    CliCommandSpec(
        name="entity-create",
        summary="Create an entity",
        options=(
            CliOptionSpec("id", "Entity id", required=True),
            CliOptionSpec("title", "Entity title", required=True),
            CliOptionSpec("kind", "Entity kind", default="note"),
        ),
        requires=(Capability.WRITE,),
    ),
    CliCommandSpec(
        name="entity-search",
        summary="Search entities",
        options=(
            CliOptionSpec("query", "Search query", required=True),
            CliOptionSpec("limit", "Maximum results", default="20"),
        ),
        requires=(Capability.READ,),
    ),
    CliCommandSpec(
        name="event-query",
        summary="Query the event log",
        options=(
            CliOptionSpec("sequence", "Starting sequence", default="0"),
            CliOptionSpec("limit", "Maximum results", default="50"),
        ),
        requires=(Capability.READ,),
    ),
    CliCommandSpec(
        name="command-search",
        summary="Search commands",
        options=(CliOptionSpec("query", "Search query", required=True),),
        requires=(Capability.READ,),
    ),
    CliCommandSpec(
        name="command-dispatch",
        summary="Run a registered command",
        options=(CliOptionSpec("query", "Command query", required=True),),
        requires=(Capability.READ,),
    ),
    CliCommandSpec(
        name="preferences-get",
        summary="Show preferences",
        requires=(Capability.READ,),
    ),
    CliCommandSpec(
        name="preferences-set",
        summary="Update preferences",
        options=(
            CliOptionSpec("theme", "Color theme"),
            CliOptionSpec("density", "Layout density"),
            CliOptionSpec("reduced-motion", "Reduce motion"),
        ),
        requires=(Capability.WRITE,),
    ),
    CliCommandSpec(
        name="vault-get",
        summary="Read a vault document",
        options=(CliOptionSpec("id", "Document id", required=True),),
        requires=(Capability.VAULT,),
    ),
    CliCommandSpec(
        name="vault-put",
        summary="Store a vault document",
        options=(
            CliOptionSpec("id", "Document id", required=True),
            CliOptionSpec("body", "JSON body", required=True),
        ),
        requires=(Capability.VAULT,),
    ),
    CliCommandSpec(
        name="snapshot",
        summary="Export a service snapshot",
        requires=(Capability.READ,),
    ),
    CliCommandSpec(
        name="validate",
        summary="Validate every subsystem",
        requires=(Capability.READ,),
    ),
    CliCommandSpec(
        name="help",
        summary="Show command help",
        aliases=("-h", "--help"),
    ),
)

CLI_ALIASES: dict[str, str] = {
    "entities": "entity-list",
    "events": "event-query",
    "prefs": "preferences-get",
    "status": "health",
}


class CliRunner:
    """Dispatch parsed invocations through the typed API."""

    def __init__(
        self,
        api: FoundationApi,
        *,
        specs: Iterable[CliCommandSpec] = DEFAULT_CLI_SPECS,
        version: str = "6.0",
    ) -> None:
        self.api = api
        self.specs: dict[str, CliCommandSpec] = {spec.name: spec for spec in specs}
        self.version = version

    def spec_for(self, command: str) -> CliCommandSpec | None:
        """Resolve a command name or alias to a specification."""
        name = CLI_ALIASES.get(command, command)
        if name in self.specs:
            return self.specs[name]
        for spec in self.specs.values():
            if command in spec.aliases:
                return spec
        return None

    def execute(self, argv: Sequence[str]) -> CliResult:
        """Parse, dispatch and render one command line."""
        if not argv:
            text = render_help(self.specs.values())
            return self._text_result(CliInvocation(command=""), text, {"help": text})
        try:
            invocation = parse_argv(argv)
        except ValueError as error:
            payload: dict[str, object] = {
                "code": "invalid_arguments",
                "message": str(error),
            }
            text = f"error: {error}"
            if "--json" in argv:
                text = json.dumps(
                    {"status": 400, "body": {"data": payload}},
                    sort_keys=True,
                )
            return CliResult(command="", status=400, text=text, data=payload)
        if invocation.version_requested:
            return self._text_result(invocation, self.version, {"version": self.version})
        if invocation.help_requested or invocation.command in {"", "help"}:
            text = render_help(self.specs.values())
            return self._text_result(invocation, text, {"help": text})
        spec = self.spec_for(invocation.command)
        if spec is None:
            payload = {
                "code": "unknown_command",
                "command": invocation.command,
            }
            text = f"error: unknown command {invocation.command}"
            if invocation.json_output:
                text = json.dumps(
                    {"status": 404, "body": {"data": payload}},
                    sort_keys=True,
                )
            return CliResult(
                command=invocation.command,
                status=404,
                text=text,
                data=payload,
            )
        missing = [
            option.name
            for option in spec.options
            if option.required and not invocation.has(option.name)
        ]
        if missing:
            message = f"missing required option(s): {', '.join(missing)}"
            payload = {"code": "missing_options", "options": missing}
            text = f"error: {message}"
            if invocation.json_output:
                text = json.dumps(
                    {"status": 400, "body": {"data": payload}},
                    sort_keys=True,
                )
            return CliResult(
                command=spec.name,
                status=400,
                text=text,
                data=payload,
            )
        try:
            reply = self.dispatch(invocation, spec)
        except ValueError as error:
            payload = {"code": "invalid_options", "message": str(error)}
            text = f"error: {error}"
            if invocation.json_output:
                text = json.dumps(
                    {"status": 400, "body": {"data": payload}},
                    sort_keys=True,
                )
            return CliResult(command=spec.name, status=400, text=text, data=payload)
        payload = reply.data()
        text = self.render(reply, payload, invocation, spec)
        return CliResult(
            command=spec.name,
            status=reply.status,
            text=text,
            data=reply.as_dict(),
            request_id=reply.request_id,
        )

    def dispatch(self, invocation: CliInvocation, spec: CliCommandSpec) -> ApiReply:
        """Build a route payload and call the API."""
        payload = self.payload_for(invocation)
        route = self.route_for(spec.name)
        if not route:
            return self.api.error_reply(
                code="unknown_command",
                message=f"No route for command: {spec.name}",
                status=404,
            )
        return self.api.handle(route, payload)

    def route_for(self, command: str) -> str:
        """Map a CLI command to an API route."""
        routes = {
            "health": ROUTE_HEALTH,
            "entity-list": ROUTE_ENTITY_LIST,
            "entity-get": ROUTE_ENTITY_GET,
            "entity-create": ROUTE_ENTITY_CREATE,
            "entity-search": ROUTE_ENTITY_SEARCH,
            "event-query": ROUTE_EVENTS_QUERY,
            "command-search": ROUTE_COMMAND_SEARCH,
            "command-dispatch": ROUTE_COMMAND_DISPATCH,
            "preferences-get": ROUTE_PREFERENCES_GET,
            "preferences-set": ROUTE_PREFERENCES_SET,
            "vault-get": ROUTE_VAULT_GET,
            "vault-put": ROUTE_VAULT_PUT,
            "snapshot": ROUTE_SNAPSHOT,
            "validate": ROUTE_VALIDATE,
        }
        return routes.get(CLI_ALIASES.get(command, command), "")

    def payload_for(self, invocation: CliInvocation) -> dict[str, Any]:
        """Convert parsed options into an API payload."""
        payload: dict[str, Any] = {}
        for name, value in invocation.options.items():
            key = name.replace("-", "_")
            if key in INTEGER_OPTIONS:
                payload[key] = invocation.integer(name, 0)
            elif key in BOOLEAN_OPTIONS:
                payload[key] = invocation.boolean(name, False)
            else:
                payload[key] = value
        for name in invocation.flags:
            payload[name.replace("-", "_")] = True
        if invocation.command == "vault-put" or invocation.command == "vault":
            body_text = payload.pop("body", "{}")
            try:
                decoded = json.loads(body_text)
            except json.JSONDecodeError as error:
                raise ValueError(f"Invalid JSON body: {error.msg}") from error
            else:
                if not isinstance(decoded, dict):
                    raise ValueError("Vault body must be a JSON object")
                payload["body"] = decoded
        return payload

    def render(
        self,
        reply: ApiReply,
        payload: object,
        invocation: CliInvocation,
        spec: CliCommandSpec,
    ) -> str:
        """Render a reply as text or JSON."""
        if invocation.json_output:
            return json.dumps(
                reply.as_dict(),
                sort_keys=True,
                indent=2 if invocation.pretty else None,
            )
        if not reply.ok:
            error = reply.error()
            return f"error: {error.get('code', 'request_failed')}: {error.get('message', '')}"
        if isinstance(payload, dict) and isinstance(payload.get("items"), list):
            rows = [[str(value) for value in _flatten(value)] for value in payload["items"]]
            return format_table(["value"], rows)
        if isinstance(payload, dict):
            return format_table(
                ["field", "value"],
                [[key, _compact(value)] for key, value in sorted(payload.items())],
            )
        return _compact(payload)

    def _text_result(
        self,
        invocation: CliInvocation,
        text: str,
        data: object,
    ) -> CliResult:
        """Wrap an already-rendered result."""
        if invocation.json_output:
            text = json.dumps(data, sort_keys=True, indent=2 if invocation.pretty else None)
        return CliResult(command="help", status=200, text=text, data=data)


def _compact(value: object) -> str:
    """Render a value as one compact line."""
    if isinstance(value, (dict, list, tuple)):
        return canonical_json(value)
    return str(value)


def _flatten(value: object) -> tuple[object, ...]:
    """Render one list item as table cells."""
    if isinstance(value, Mapping):
        return tuple(_compact(value.get(key, "")) for key in sorted(value))
    if isinstance(value, (list, tuple)):
        return tuple(_compact(item) for item in value)
    return (value,)


def cli_spec_names(specs: Iterable[CliCommandSpec]) -> tuple[str, ...]:
    """Return sorted CLI command names."""
    return tuple(sorted(spec.name for spec in specs))


def render_command_json(spec: CliCommandSpec) -> str:
    """Render one command specification as JSON."""
    return json.dumps(spec.as_dict(), sort_keys=True)
