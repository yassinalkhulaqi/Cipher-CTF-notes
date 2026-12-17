"""Deterministic command-line facade over the theme API.

Commands are plain word lists (``["derive", "#ff8800", "--mode", "light"]``)
so the CLI is testable without a terminal. Output is either an aligned text
table or canonical JSON; nothing reads the environment or the clock.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from redscribe.v6.foundation.types import canonical_json
from redscribe.v6.theme.api import ThemeApi, ThemeReply, default_api

CLI_COMMANDS: tuple[str, ...] = (
    "contrast",
    "css",
    "density",
    "derive",
    "diff",
    "health",
    "help",
    "manifest",
    "motion",
    "show",
    "themes",
)


@dataclass(frozen=True, slots=True)
class CliResult:
    """The outcome of one CLI invocation."""

    command: str
    ok: bool
    text: str
    data: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "data", dict(self.data))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "command": self.command,
            "ok": self.ok,
            "text": self.text,
            "data": dict(self.data),
        }


def format_table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    """Render a simple aligned text table."""
    header_cells = [str(header) for header in headers]
    body = [[str(cell) for cell in row] for row in rows]
    widths = [len(cell) for cell in header_cells]
    for row in body:
        for index, cell in enumerate(row[: len(widths)]):
            widths[index] = max(widths[index], len(cell))
    lines = ["  ".join(cell.ljust(widths[index]) for index, cell in enumerate(header_cells))]
    lines.append("  ".join("-" * width for width in widths))
    for row in body:
        lines.append("  ".join(cell.ljust(widths[index]) for index, cell in enumerate(row)))
    return "\n".join(lines)


def parse_options(argv: Sequence[str]) -> tuple[list[str], dict[str, str]]:
    """Split positional arguments from ``--key value`` options."""
    positionals: list[str] = []
    options: dict[str, str] = {}
    index = 0
    while index < len(argv):
        item = argv[index]
        if item.startswith("--"):
            key = item[2:]
            if not key:
                raise ValueError("Empty option name")
            if index + 1 < len(argv):
                options[key] = argv[index + 1]
                index += 2
                continue
            options[key] = "true"
            index += 1
            continue
        positionals.append(item)
        index += 1
    return positionals, options


HELP_TEXT = """usage: theme <command> [args] [--options]

commands:
  themes                     list registered themes
  show <theme>               show one theme as JSON
  derive <seed> [--mode]     derive and register a theme
  contrast [theme]           audit contrast pairs
  css [theme] [--selector]   render custom properties
  manifest [theme]          export the JSON manifest
  diff <base> <target>      diff two themes
  density <mode>            switch density
  motion <policy>           switch motion policy
  health                    service health report
  help                      this text"""


class ThemeCli:
    """Dispatch CLI words through a :class:`ThemeApi`."""

    def __init__(self, api: ThemeApi | None = None) -> None:
        self.api = api if api is not None else default_api()
        self._handlers: dict[str, Callable[[list[str], Mapping[str, str]], CliResult]] = {
            "themes": self._themes,
            "show": self._show,
            "derive": self._derive,
            "contrast": self._contrast,
            "css": self._css,
            "manifest": self._manifest,
            "diff": self._diff,
            "density": self._density,
            "motion": self._motion,
            "health": self._health,
            "help": self._help,
        }

    def commands(self) -> tuple[str, ...]:
        """Return supported command names in sorted order."""
        return tuple(sorted(self._handlers))

    @staticmethod
    def _reply_text(reply: ThemeReply) -> str:
        """Render a reply body as canonical JSON."""
        return canonical_json(dict(reply.body))

    @staticmethod
    def _data(reply: ThemeReply) -> Mapping[str, object]:
        """Return the reply payload as a mapping when possible."""
        payload = reply.data()
        if isinstance(payload, Mapping):
            return dict(payload)
        return {}

    def run(self, argv: Sequence[str]) -> CliResult:
        """Run one command word list."""
        words = [str(word) for word in argv]
        if not words:
            return self._help([], {})
        command, rest = words[0], words[1:]
        handler = self._handlers.get(command)
        if handler is None:
            return CliResult(
                command=command,
                ok=False,
                text=f"Unknown command: {command}\n\n{HELP_TEXT}",
            )
        try:
            positionals, options = parse_options(rest)
        except ValueError as error:
            return CliResult(command=command, ok=False, text=str(error))
        return handler(positionals, options)

    def _from_reply(self, command: str, reply: ThemeReply) -> CliResult:
        """Convert an API reply into a CLI result."""
        if not reply.ok:
            error = reply.error()
            return CliResult(
                command=command,
                ok=False,
                text=str(error.get("message", "request failed")),
                data=error,
            )
        return CliResult(
            command=command,
            ok=True,
            text=self._reply_text(reply),
            data=self._data(reply),
        )

    def _themes(self, args: list[str], options: Mapping[str, str]) -> CliResult:
        reply = self.api.list_themes()
        if not reply.ok:
            return self._from_reply("themes", reply)
        themes = reply.data()
        entries = themes.get("themes", []) if isinstance(themes, Mapping) else []
        rows = [
            (
                str(entry.get("id", "")),
                str(entry.get("name", "")),
                str(entry.get("mode", "")),
                str(entry.get("token_count", "")),
                str(entry.get("version", "")),
            )
            for entry in entries
            if isinstance(entry, Mapping)
        ]
        text = format_table(("id", "name", "mode", "tokens", "rev"), rows)
        return CliResult(command="themes", ok=True, text=text, data=self._data(reply))

    def _show(self, args: list[str], options: Mapping[str, str]) -> CliResult:
        theme_id = args[0] if args else ""
        if not theme_id:
            return CliResult(command="show", ok=False, text="show requires a theme id")
        return self._from_reply("show", self.api.get(theme_id))

    def _derive(self, args: list[str], options: Mapping[str, str]) -> CliResult:
        if not args:
            return CliResult(command="derive", ok=False, text="derive requires a seed color")
        return self._from_reply(
            "derive",
            self.api.derive(args[0], options.get("mode", "dark"), options.get("name", "")),
        )

    def _contrast(self, args: list[str], options: Mapping[str, str]) -> CliResult:
        return self._from_reply("contrast", self.api.contrast(args[0] if args else None))

    def _css(self, args: list[str], options: Mapping[str, str]) -> CliResult:
        reply = self.api.css(args[0] if args else None, options.get("selector", ":root"))
        if not reply.ok:
            return self._from_reply("css", reply)
        data = self._data(reply)
        return CliResult(command="css", ok=True, text=str(data.get("css", "")), data=data)

    def _manifest(self, args: list[str], options: Mapping[str, str]) -> CliResult:
        return self._from_reply("manifest", self.api.manifest(args[0] if args else None))

    def _diff(self, args: list[str], options: Mapping[str, str]) -> CliResult:
        if len(args) < 2:
            return CliResult(
                command="diff", ok=False, text="diff requires a base and a target theme"
            )
        reply = self.api.diff(args[0], args[1])
        if not reply.ok:
            return self._from_reply("diff", reply)
        data = self._data(reply)
        counts = data.get("counts", {})
        raw_changes = data.get("changes", [])
        changes = raw_changes if isinstance(raw_changes, list) else []
        rows = [
            (
                str(entry.get("kind", "")),
                str(entry.get("name", "")),
                str(entry.get("before", "")),
                str(entry.get("after", "")),
            )
            for entry in changes
            if isinstance(entry, Mapping)
        ]
        summary = counts if isinstance(counts, Mapping) else {}
        text = (
            f"+{summary.get('added', 0)} -{summary.get('removed', 0)} "
            f"~{summary.get('changed', 0)}\n"
            + format_table(("kind", "token", "before", "after"), rows)
        )
        return CliResult(command="diff", ok=True, text=text, data=data)

    def _density(self, args: list[str], options: Mapping[str, str]) -> CliResult:
        if not args:
            return CliResult(command="density", ok=False, text="density requires a mode")
        reply = self.api.set_density(args[0])
        if not reply.ok:
            return self._from_reply("density", reply)
        profile = self._data(reply).get("profile", {})
        text = canonical_json(profile) if isinstance(profile, Mapping) else str(profile)
        return CliResult(command="density", ok=True, text=text, data=self._data(reply))

    def _motion(self, args: list[str], options: Mapping[str, str]) -> CliResult:
        if not args:
            return self._from_reply("motion", self.api.resolve_motion())
        reply = self.api.set_motion(args[0])
        if not reply.ok:
            return self._from_reply("motion", reply)
        plan = self._data(reply).get("plan", {})
        text = canonical_json(plan) if isinstance(plan, Mapping) else str(plan)
        return CliResult(command="motion", ok=True, text=text, data=self._data(reply))

    def _health(self, args: list[str], options: Mapping[str, str]) -> CliResult:
        reply = self.api.health()
        if not reply.ok:
            return self._from_reply("health", reply)
        data = self._data(reply)
        text = "\n".join(f"{key}: {value}" for key, value in sorted(data.items()))
        return CliResult(command="health", ok=True, text=text, data=data)

    def _help(self, args: list[str], options: Mapping[str, str]) -> CliResult:
        return CliResult(command="help", ok=True, text=HELP_TEXT)


def default_cli() -> ThemeCli:
    """Return a CLI over a fresh default API."""
    return ThemeCli(default_api())


def run_cli(argv: Sequence[str]) -> CliResult:
    """Run one command against a fresh default CLI."""
    return default_cli().run(argv)


__all__: tuple[str, ...] = (
    "CLI_COMMANDS",
    "HELP_TEXT",
    "CliResult",
    "ThemeCli",
    "default_cli",
    "format_table",
    "parse_options",
    "run_cli",
)
