"""Deterministic command line for the accessibility and internationalization layer.

Commands render either human-readable text or canonical JSON (``--json``) and
never print directly: :meth:`A11yCli.run` returns a :class:`CliResult` so tests
and embedding callers can decide where output goes.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from redscribe.v6.a11y.api import A11yApi, A11yReply, default_api
from redscribe.v6.a11y.keyboard import shortcut_rows

CLI_COMMANDS: tuple[str, ...] = (
    "audit",
    "conflicts",
    "contrast",
    "help",
    "keys",
    "locales",
    "modes",
    "rules",
    "translate",
)


@dataclass(frozen=True, slots=True)
class CliResult:
    """The exit code and rendered output of one command."""

    exit_code: int
    output: str

    def __post_init__(self) -> None:
        if not isinstance(self.exit_code, int) or isinstance(self.exit_code, bool):
            raise ValueError("Exit code must be an integer")
        if not isinstance(self.output, str):
            raise ValueError("CLI output must be text")

    @property
    def ok(self) -> bool:
        """Return whether the command succeeded."""
        return self.exit_code == 0


class A11yCli:
    """Runs accessibility commands against an API facade."""

    def __init__(self, api: A11yApi | None = None) -> None:
        self.api = default_api() if api is None else api

    def run(self, argv: Sequence[str]) -> CliResult:
        """Execute one command line and return its result."""
        args = [str(item) for item in argv]
        if not args or args[0] in {"help", "--help", "-h"}:
            return self.help()
        command, rest = args[0], args[1:]
        as_json = "--json" in rest
        rest = [item for item in rest if item != "--json"]
        handlers = {
            "audit": self._audit,
            "conflicts": self._conflicts,
            "contrast": self._contrast,
            "keys": self._keys,
            "locales": self._locales,
            "modes": self._modes,
            "rules": self._rules,
            "translate": self._translate,
        }
        handler = handlers.get(command)
        if handler is None:
            return CliResult(2, f"Unknown command: {command}\n{self.help_text()}")
        return handler(rest, as_json)

    def help(self) -> CliResult:
        """Return the help text."""
        return CliResult(0, self.help_text())

    def help_text(self) -> str:
        """Render the command reference."""
        lines = [
            "RedScribe a11y/i18n commands:",
            "  audit                     Audit the current declarative tree",
            "  rules                     List audit rules",
            "  contrast <fg> <bg>        Measure a contrast pair (--large)",
            "  locales                   List catalogs and the active locale",
            "  modes                     List reading modes and tokens",
            "  translate <key>           Resolve a message (--locale, --count)",
            "  keys                      List keyboard shortcuts",
            "  conflicts                 List keyboard conflicts",
            "  help                      Show this text",
            "Add --json to any command for canonical JSON output.",
        ]
        return "\n".join(lines)

    def _render(self, reply: A11yReply, as_json: bool, text: str) -> CliResult:
        """Turn a reply into a CLI result."""
        if not reply.ok:
            error = reply.error()
            message = str(error.get("message", "Request failed"))
            return CliResult(1, message)
        if as_json:
            return CliResult(0, json.dumps(reply.data(), ensure_ascii=True, sort_keys=True))
        return CliResult(0, text)

    def _audit(self, args: Sequence[str], as_json: bool) -> CliResult:
        reply = self.api.audit()
        if not reply.ok:
            return self._render(reply, as_json, "")
        data = _mapping(reply.data())
        lines = [
            f"score {data.get('score', 0)} · {data.get('node_count', 0)} nodes · "
            f"{'passed' if data.get('passed') else 'failed'}"
        ]
        counts = _mapping(data.get("counts"))
        lines.append(
            "errors {error} · warnings {warning} · info {info}".format(
                error=counts.get("error", 0),
                warning=counts.get("warning", 0),
                info=counts.get("info", 0),
            )
        )
        for issue in _sequence(data.get("issues")):
            entry = _mapping(issue)
            lines.append(
                f"[{entry.get('severity', 'info')}] {entry.get('rule', '')} "
                f"at {entry.get('path', '')}: {entry.get('message', '')}"
            )
            lines.append(f"    fix: {entry.get('hint', '')}")
        return self._render(reply, as_json, "\n".join(lines))

    def _rules(self, args: Sequence[str], as_json: bool) -> CliResult:
        reply = self.api.handle("a11y.rules")
        if not reply.ok:
            return self._render(reply, as_json, "")
        rules = _sequence(_mapping(reply.data()).get("rules"))
        lines = [
            f"{_mapping(entry).get('rule', '')!s:34} "
            f"{_mapping(entry).get('severity', '')!s:8} "
            f"{_mapping(entry).get('title', '')}"
            for entry in rules
        ]
        return self._render(reply, as_json, "\n".join(lines))

    def _contrast(self, args: Sequence[str], as_json: bool) -> CliResult:
        large = "--large" in args
        positional = [item for item in args if not item.startswith("--")]
        if len(positional) < 2:
            return CliResult(2, "usage: contrast <foreground> <background> [--large]")
        reply = self.api.contrast(positional[0], positional[1], large=large)
        if not reply.ok:
            return self._render(reply, as_json, "")
        data = _mapping(reply.data())
        text = (
            f"{data.get('label', '')}: {data.get('ratio', 0):.2f}:1 "
            f"{data.get('level', '')} ({'pass' if data.get('passes') else 'fail'})"
        )
        return self._render(reply, as_json, text)

    def _locales(self, args: Sequence[str], as_json: bool) -> CliResult:
        reply = self.api.handle("a11y.locales")
        if not reply.ok:
            return self._render(reply, as_json, "")
        data = _mapping(reply.data())
        lines = [f"active: {data.get('active', '')}"]
        for entry in _sequence(data.get("locales")):
            catalog = _mapping(entry)
            lines.append(
                f"{catalog.get('locale', '')!s:8} {catalog.get('direction', '')!s:4} "
                f"{catalog.get('message_count', 0):3} messages  {catalog.get('label', '')}"
            )
        return self._render(reply, as_json, "\n".join(lines))

    def _modes(self, args: Sequence[str], as_json: bool) -> CliResult:
        reply = self.api.reading_modes()
        if not reply.ok:
            return self._render(reply, as_json, "")
        data = _mapping(reply.data())
        lines = [f"active: {data.get('active', '')}"]
        for entry in _sequence(data.get("modes")):
            mode = _mapping(entry)
            tokens = _mapping(mode.get("tokens"))
            lines.append(
                f"{mode.get('mode', '')!s:14} {mode.get('label', ''):18} "
                f"{tokens.get('font_size', '')}px / {tokens.get('line_height', '')} line height"
            )
        return self._render(reply, as_json, "\n".join(lines))

    def _translate(self, args: Sequence[str], as_json: bool) -> CliResult:
        positional = [item for item in args if not item.startswith("--")]
        if not positional:
            return CliResult(2, "usage: translate <key> [--locale <tag>] [--count <n>]")
        key = positional[0]
        locale = _option(args, "--locale")
        count = _option(args, "--count")
        params: dict[str, object] = {}
        if count is not None:
            try:
                params["count"] = int(count)
            except ValueError:
                return CliResult(2, f"invalid count: {count}")
        reply = self.api.translate(
            key,
            locale=locale,
            params=params,
            count=None if count is None else int(str(params["count"])),
        )
        if not reply.ok:
            return self._render(reply, as_json, "")
        data = _mapping(reply.data())
        text = f"{data.get('text', '')}  [{data.get('locale', '')}:{data.get('key_used', '')}]"
        return self._render(reply, as_json, text)

    def _keys(self, args: Sequence[str], as_json: bool) -> CliResult:
        reply = self.api.shortcuts()
        if not reply.ok:
            return self._render(reply, as_json, "")
        data = _mapping(reply.data())
        rows = []
        for entry in _sequence(data.get("shortcuts")):
            shortcut = _mapping(entry)
            chord = _mapping(shortcut.get("chord"))
            rows.append(
                f"{shortcut.get('scope', '')!s:8} {chord.get('canonical', '')!s:16} "
                f"{shortcut.get('title', '')}"
            )
        return self._render(reply, as_json, "\n".join(rows))

    def _conflicts(self, args: Sequence[str], as_json: bool) -> CliResult:
        reply = self.api.conflicts()
        if not reply.ok:
            return self._render(reply, as_json, "")
        conflicts = _sequence(_mapping(reply.data()).get("conflicts"))
        if not conflicts:
            return self._render(reply, as_json, "no conflicts")
        lines = []
        for entry in conflicts:
            conflict = _mapping(entry)
            chord = _mapping(conflict.get("chord"))
            ids = ", ".join(str(item) for item in _sequence(conflict.get("shortcut_ids")))
            lines.append(f"{conflict.get('kind', '')!s:9} {chord.get('canonical', '')!s:16} {ids}")
        return self._render(reply, as_json, "\n".join(lines))


def _mapping(value: object) -> Mapping[str, Any]:
    """Return a mapping value or an empty mapping."""
    return value if isinstance(value, Mapping) else {}


def _sequence(value: object) -> tuple[object, ...]:
    """Return a sequence value as a tuple, rejecting text."""
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
        return ()
    return tuple(value)


def _option(args: Sequence[str], name: str) -> str | None:
    """Return the value following an option flag, if present."""
    items = list(args)
    if name not in items:
        return None
    index = items.index(name)
    if index + 1 >= len(items):
        return None
    return items[index + 1]


def default_cli() -> A11yCli:
    """Build a CLI over a default API."""
    return A11yCli()


def shortcut_table_text(api: A11yApi) -> str:
    """Render the registered shortcuts as a fixed-width table."""
    rows = shortcut_rows(api.service.shortcuts())
    return "\n".join(f"{row[0]:24} {row[1]:14} {row[3]:8} {row[2]}" for row in rows)
