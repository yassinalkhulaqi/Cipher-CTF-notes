"""Deterministic command-line adapter for the activity API.

``parse_argv`` turns a token list into a :class:`CliInvocation` without ever
touching ``sys.argv`` or the environment. ``ActivityCli.execute`` dispatches
through :class:`ActivityApi` and returns text: it never prints, so the same
runner is usable from a terminal, a test or a loopback server.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from redscribe.v6.activity.api import ActivityApi, ActivityReply, create_api
from redscribe.v6.activity.types import DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT

COMMANDS: tuple[str, ...] = (
    "append",
    "digest",
    "gaps",
    "group",
    "health",
    "heatmap",
    "page",
    "retention",
    "snapshot",
    "stats",
    "validate",
)


@dataclass(frozen=True, slots=True)
class CliOption:
    """One parsed ``--name value`` or ``--flag`` token pair."""

    name: str
    value: str = ""

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("Option name cannot be blank")


@dataclass(frozen=True, slots=True)
class CliInvocation:
    """A parsed command line: one command plus ordered options."""

    command: str = "health"
    options: tuple[CliOption, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        object.__setattr__(self, "options", tuple(self.options))
        if self.command not in COMMANDS:
            raise ValueError(f"Unknown command: {self.command}")

    def value(self, name: str, default: str = "") -> str:
        """Return the last value for an option, or a default."""
        found = default
        for option in self.options:
            if option.name == name and option.value:
                found = option.value
        return found

    def values(self, name: str) -> tuple[str, ...]:
        """Return every value for a repeated option."""
        return tuple(
            option.value for option in self.options if option.name == name and option.value
        )

    def flag(self, name: str) -> bool:
        """Return whether a boolean flag was present."""
        return any(option.name == name for option in self.options)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "command": self.command,
            "options": [{"name": option.name, "value": option.value} for option in self.options],
        }


def parse_argv(argv: Sequence[str]) -> CliInvocation:
    """Parse tokens into a command and options.

    ``--name value`` pairs and ``--name=value`` assignments are supported; a
    lone ``--flag`` is recorded with an empty value.
    """
    tokens = [str(token) for token in argv]
    command = "health"
    if tokens and not tokens[0].startswith("--"):
        command = tokens[0]
        tokens = tokens[1:]
    options: list[CliOption] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if not token.startswith("--") or token == "--":
            raise ValueError(f"Unexpected token: {token}")
        body = token[2:]
        if "=" in body:
            name, value = body.split("=", 1)
            options.append(CliOption(name=name, value=value))
        elif index + 1 < len(tokens) and not tokens[index + 1].startswith("--"):
            options.append(CliOption(name=body, value=tokens[index + 1]))
            index += 1
        else:
            options.append(CliOption(name=body))
        index += 1
    return CliInvocation(command=command, options=tuple(options))


def _payload_from_fields(fields: Iterable[str]) -> dict[str, str]:
    """Parse repeated ``key=value`` payload fields."""
    payload: dict[str, str] = {}
    for entry in fields:
        if "=" not in entry:
            raise ValueError(f"Payload field must be key=value: {entry}")
        key, value = entry.split("=", 1)
        if not key.strip():
            raise ValueError("Payload field key cannot be blank")
        payload[key.strip()] = value
    return payload


def _limit(raw: str) -> int:
    """Parse and bound a page limit."""
    value = int(raw) if raw else DEFAULT_PAGE_LIMIT
    return max(1, min(MAX_PAGE_LIMIT, value))


def render_rows(rows: Sequence[tuple[str, object]]) -> str:
    """Render aligned key/value rows."""
    if not rows:
        return ""
    width = max(len(key) for key, _ in rows)
    return "\n".join(f"{key.ljust(width)}  {value}" for key, value in rows)


class ActivityCli:
    """Executes activity commands through the API facade."""

    def __init__(self, api: ActivityApi | None = None) -> None:
        self.api = create_api() if api is None else api

    def execute(self, argv: Sequence[str]) -> str:
        """Run one command and return rendered text."""
        invocation = parse_argv(argv)
        reply = self._dispatch(invocation)
        if invocation.flag("json"):
            return json.dumps(reply.body, sort_keys=True, separators=(",", ":"))
        if not reply.ok:
            error = reply.error()
            code = error.get("code", "")
            message = error.get("message", "")
            return f"error {reply.status}: {code} {message}".strip()
        return self._render(invocation.command, reply)

    def _dispatch(self, invocation: CliInvocation) -> ActivityReply:
        """Map an invocation onto one API call."""
        if invocation.command == "append":
            return self.api.append(
                kind=invocation.value("kind", "created"),
                actor=invocation.value("actor", "cli"),
                subject=invocation.value("subject", "system:cli"),
                payload=_payload_from_fields(invocation.values("field")),
                severity=invocation.value("severity", "info"),
                date=invocation.value("date"),
            )
        if invocation.command == "page":
            filter_payload = {
                "kinds": [invocation.value("kind")] if invocation.value("kind") else [],
                "actor": invocation.value("actor"),
                "min_severity": invocation.value("severity") or None,
                "subject_prefix": invocation.value("subject-prefix"),
                "search": invocation.value("search"),
            }
            return self.api.page(
                after=int(invocation.value("after", "0")),
                limit=_limit(invocation.value("limit")),
                criteria=filter_payload,
            )
        if invocation.command == "digest":
            return self.api.digest(
                period=invocation.value("period", "all"),
                since=invocation.value("since"),
                until=invocation.value("until"),
                top=int(invocation.value("top", "5")),
            )
        if invocation.command == "heatmap":
            return self.api.heatmap()
        if invocation.command == "group":
            return self.api.group(invocation.value("field", "actor"))
        if invocation.command == "stats":
            return self.api.stats()
        if invocation.command == "gaps":
            start = invocation.value("start")
            end = invocation.value("end")
            return self.api.gaps(
                start=int(start) if start else None,
                end=int(end) if end else None,
            )
        if invocation.command == "validate":
            return self.api.validate()
        if invocation.command == "snapshot":
            return self.api.snapshot()
        if invocation.command == "retention":
            policy = {
                key: int(value)
                for key, value in (
                    ("keep_last", invocation.value("keep-last")),
                    ("max_events", invocation.value("max-events")),
                    ("segment_size", invocation.value("segment-size")),
                    ("max_summaries", invocation.value("max-summaries")),
                )
                if value
            }
            return self.api.retention(policy)
        return self.api.health()

    def _render(self, command: str, reply: ActivityReply) -> str:
        """Render a successful reply as text."""
        data = reply.data()
        if command == "digest" and isinstance(data, dict):
            return str(data.get("text", ""))
        if command == "page" and isinstance(data, dict):
            items = data.get("items", [])
            lines = [
                f"#{entry.get('sequence')} {entry.get('date') or 'undated'} "
                f"{entry.get('severity')}/{entry.get('kind')} {entry.get('actor')} "
                f"-> {entry.get('subject')}: {entry.get('summary')}"
                for entry in items
                if isinstance(entry, dict)
            ]
            lines.append(
                f"returned={data.get('returned')} total={data.get('total')} "
                f"has_more={data.get('has_more')}"
            )
            return "\n".join(lines)
        if command == "group" and isinstance(data, dict):
            groups = data.get("groups", [])
            return "\n".join(
                f"{entry.get('key')}: {entry.get('count')}"
                for entry in groups
                if isinstance(entry, dict)
            )
        if command == "heatmap" and isinstance(data, dict):
            cells = data.get("cells", [])
            lines = [
                f"{entry.get('date')} {'#' * int(entry.get('level', 0))} ({entry.get('count')})"
                for entry in cells
                if isinstance(entry, dict)
            ]
            lines.append(f"peak={data.get('peak_date')} days={data.get('days')}")
            return "\n".join(lines)
        if command == "gaps" and isinstance(data, dict):
            gaps = data.get("gaps", [])
            if not gaps:
                return "no gaps"
            return "\n".join(
                f"missing #{entry.get('start')}..#{entry.get('end')} ({entry.get('count')})"
                for entry in gaps
                if isinstance(entry, dict)
            )
        if isinstance(data, dict):
            return render_rows(
                [(str(key), _render_value(value)) for key, value in sorted(data.items())]
            )
        return _render_value(data)


def _render_value(value: object) -> str:
    """Render one value for the text table."""
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, sort_keys=True, separators=(",", ":"))
    return str(value)
