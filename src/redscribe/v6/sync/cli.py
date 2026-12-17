"""A small deterministic command runner for the sync engine.

The CLI is intentionally transport-free: :meth:`SyncCli.run` takes an argv
sequence and returns a :class:`CliResult` with a JSON-safe payload. A caller
(front-end, script, test) decides how to print it, which keeps the command
logic testable without capturing stdout.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from redscribe.v6.foundation.types import canonical_json
from redscribe.v6.sync.service import SyncEngine, SyncError
from redscribe.v6.sync.storage import BackupIntegrityError, ChangeLogError
from redscribe.v6.sync.types import (
    ChangeKind,
    ResolutionStrategy,
    clamp_limit,
)

HELP_TEXT = """\
usage: redscribe-sync <command> [arguments] [--flag value]

commands:
  status                              engine health and vectors
  replica list                        list replicas
  replica add <id> [--strategy name]   register a replica
  append <replica> <entity> [json]     record a put (json object payload)
  delete <replica> <entity>            record a delete
  log [--replica r] [--entity e]       list the change log
  plan <replica>                      changes a replica still needs
  pull <replica>                      apply pending changes
  sync <source> <target>              bring target up to date
  conflicts <replica> [--open]        list conflict records
  resolve <replica> <conflict> <strategy>
  checkpoint <replica> [label]        create a backup
  backups                             list backups
  restore <replica> <checkpoint>      restore a backup
  compact                             compact the change log
  validate                            run the integrity checks
"""

Handler = Callable[["SyncCli", Sequence[str], Mapping[str, str]], Mapping[str, Any]]


@dataclass(frozen=True, slots=True)
class CliResult:
    """The outcome of one CLI invocation."""

    command: str
    ok: bool
    payload: Mapping[str, Any] = field(default_factory=dict)
    message: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "payload", dict(self.payload))

    @property
    def data(self) -> Mapping[str, Any]:
        """Return the payload regardless of outcome."""
        return self.payload

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        body: dict[str, object] = {
            "command": self.command,
            "ok": self.ok,
            "data": dict(self.payload),
        }
        if self.message:
            body["message"] = self.message
        return body

    def to_json(self) -> str:
        """Render the result as canonical JSON."""
        return canonical_json(self.as_dict())

    def to_text(self) -> str:
        """Render the result as a short human-readable block."""
        lines = [f"{self.command}: {'ok' if self.ok else 'failed'}"]
        if self.message:
            lines.append(f"  {self.message}")
        for key in sorted(self.payload):
            value = self.payload[key]
            rendered = value if isinstance(value, str) else canonical_json(value)
            lines.append(f"  {key}: {rendered}")
        return "\n".join(lines)


def parse_argv(
    argv: Sequence[str],
) -> tuple[tuple[str, ...], tuple[str, ...], dict[str, str]]:
    """Split argv into command words, positional arguments and flags."""
    words: list[str] = []
    positionals: list[str] = []
    flags: dict[str, str] = {}
    index = 0
    while index < len(argv):
        token = str(argv[index])
        if token.startswith("--"):
            name = token[2:]
            if "=" in name:
                name, value = name.split("=", 1)
                flags[name] = value
            elif index + 1 < len(argv) and not str(argv[index + 1]).startswith("--"):
                flags[name] = str(argv[index + 1])
                index += 1
            else:
                flags[name] = "true"
        elif not words:
            words.append(token)
        else:
            positionals.append(token)
        index += 1
    return tuple(words), tuple(positionals), flags


def parse_payload(text: str | None) -> dict[str, Any]:
    """Parse an optional JSON object payload."""
    if text is None or not text.strip():
        return {}
    try:
        decoded = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError(f"Invalid JSON payload: {error.msg}") from error
    if not isinstance(decoded, dict):
        raise ValueError("Payload must be a JSON object")
    return {str(key): value for key, value in decoded.items()}


def _one(positionals: Sequence[str], name: str) -> str:
    """Require one positional argument."""
    if not positionals:
        raise ValueError(f"Missing argument: {name}")
    return positionals[0]


def _flag_strategy(flags: Mapping[str, str]) -> ResolutionStrategy | None:
    """Parse an optional strategy flag."""
    raw = flags.get("strategy")
    return None if raw is None else ResolutionStrategy.parse(raw)


class SyncCli:
    """Runs sync engine commands from an argv sequence."""

    def __init__(self, engine: SyncEngine) -> None:
        self.engine = engine
        self._handlers: dict[str, Handler] = {
            "status": _cmd_status,
            "replica": _cmd_replica,
            "append": _cmd_append,
            "delete": _cmd_delete,
            "log": _cmd_log,
            "plan": _cmd_plan,
            "pull": _cmd_pull,
            "sync": _cmd_sync,
            "conflicts": _cmd_conflicts,
            "resolve": _cmd_resolve,
            "checkpoint": _cmd_checkpoint,
            "backups": _cmd_backups,
            "restore": _cmd_restore,
            "compact": _cmd_compact,
            "validate": _cmd_validate,
        }

    def commands(self) -> tuple[str, ...]:
        """Return supported command names."""
        return tuple(sorted(self._handlers))

    def run(self, argv: Sequence[str]) -> CliResult:
        """Parse and execute one command, capturing failures as results."""
        words, positionals, flags = parse_argv(argv)
        if not words or words[0] in {"help", "--help", "-h"}:
            return CliResult(
                command="help",
                ok=True,
                payload={"commands": list(self.commands())},
                message=HELP_TEXT.splitlines()[0],
            )
        command = words[0]
        handler = self._handlers.get(command)
        if handler is None:
            return CliResult(
                command=command,
                ok=False,
                message=f"Unknown command: {command}",
            )
        try:
            payload = handler(self, positionals, flags)
        except (SyncError, ChangeLogError, BackupIntegrityError, ValueError, KeyError) as error:
            return CliResult(
                command=command,
                ok=False,
                message=f"{type(error).__name__}: {error}",
            )
        return CliResult(command=command, ok=True, payload=payload)

    def render(self, result: CliResult, *, as_json: bool = False) -> str:
        """Render a result as JSON or text."""
        return result.to_json() if as_json else result.to_text()


def _cmd_status(
    cli: SyncCli,
    positionals: Sequence[str],
    flags: Mapping[str, str],
) -> Mapping[str, Any]:
    return cli.engine.health_report()


def _cmd_replica(
    cli: SyncCli,
    positionals: Sequence[str],
    flags: Mapping[str, str],
) -> Mapping[str, Any]:
    action = positionals[0] if positionals else "list"
    if action == "list":
        return {"replicas": [cli.engine.summary(key).as_dict() for key in cli.engine.replica_ids()]}
    if action == "add":
        replica_id = _one(positionals[1:], "replica id")
        strategy = _flag_strategy(flags)
        replica = cli.engine.add_replica(
            replica_id,
            strategy=strategy or ResolutionStrategy.LAMPORT_LAST_WRITER,
        )
        return {"replica": replica.id.value, "strategy": replica.strategy.value}
    raise ValueError(f"Unknown replica action: {action}")


def _cmd_append(
    cli: SyncCli,
    positionals: Sequence[str],
    flags: Mapping[str, str],
) -> Mapping[str, Any]:
    replica = _one(positionals, "replica")
    entity = _one(positionals[1:], "entity")
    payload = parse_payload(positionals[2] if len(positionals) > 2 else None)
    entry = cli.engine.record(replica, entity, payload)
    return entry.as_dict()


def _cmd_delete(
    cli: SyncCli,
    positionals: Sequence[str],
    flags: Mapping[str, str],
) -> Mapping[str, Any]:
    replica = _one(positionals, "replica")
    entity = _one(positionals[1:], "entity")
    entry = cli.engine.record(replica, entity, kind=ChangeKind.DELETE)
    return entry.as_dict()


def _cmd_log(
    cli: SyncCli,
    positionals: Sequence[str],
    flags: Mapping[str, str],
) -> Mapping[str, Any]:
    entries = cli.engine.changes(
        replica_id=flags.get("replica"),
        entity_id=flags.get("entity"),
        limit=clamp_limit(int(flags["limit"])) if flags.get("limit", "").isdigit() else None,
    )
    return {
        "count": len(entries),
        "entries": [entry.as_dict() for entry in entries],
    }


def _cmd_plan(
    cli: SyncCli,
    positionals: Sequence[str],
    flags: Mapping[str, str],
) -> Mapping[str, Any]:
    plan = cli.engine.plan_catch_up(_one(positionals, "replica"))
    return plan.as_dict()


def _cmd_pull(
    cli: SyncCli,
    positionals: Sequence[str],
    flags: Mapping[str, str],
) -> Mapping[str, Any]:
    results = cli.engine.pull(_one(positionals, "replica"))
    return {"applied": [result.as_dict() for result in results]}


def _cmd_sync(
    cli: SyncCli,
    positionals: Sequence[str],
    flags: Mapping[str, str],
) -> Mapping[str, Any]:
    source = _one(positionals, "source")
    target = _one(positionals[1:], "target")
    report = cli.engine.sync(source, target, strategy=_flag_strategy(flags))
    return report.as_dict()


def _cmd_conflicts(
    cli: SyncCli,
    positionals: Sequence[str],
    flags: Mapping[str, str],
) -> Mapping[str, Any]:
    replica = _one(positionals, "replica")
    records = cli.engine.conflicts(replica, open_only=flags.get("open") == "true")
    return {"conflicts": [record.as_dict() for record in records]}


def _cmd_resolve(
    cli: SyncCli,
    positionals: Sequence[str],
    flags: Mapping[str, str],
) -> Mapping[str, Any]:
    replica = _one(positionals, "replica")
    conflict = _one(positionals[1:], "conflict")
    strategy = _one(positionals[2:], "strategy")
    return cli.engine.resolve_conflict(replica, conflict, strategy).as_dict()


def _cmd_checkpoint(
    cli: SyncCli,
    positionals: Sequence[str],
    flags: Mapping[str, str],
) -> Mapping[str, Any]:
    replica = _one(positionals, "replica")
    label = positionals[1] if len(positionals) > 1 else ""
    return cli.engine.checkpoint(replica, label).as_dict()


def _cmd_backups(
    cli: SyncCli,
    positionals: Sequence[str],
    flags: Mapping[str, str],
) -> Mapping[str, Any]:
    return {"checkpoints": [record.as_dict() for record in cli.engine.checkpoints()]}


def _cmd_restore(
    cli: SyncCli,
    positionals: Sequence[str],
    flags: Mapping[str, str],
) -> Mapping[str, Any]:
    replica = _one(positionals, "replica")
    checkpoint = _one(positionals[1:], "checkpoint")
    return cli.engine.restore_checkpoint(replica, checkpoint).as_dict()


def _cmd_compact(
    cli: SyncCli,
    positionals: Sequence[str],
    flags: Mapping[str, str],
) -> Mapping[str, Any]:
    return cli.engine.compact().as_dict()


def _cmd_validate(
    cli: SyncCli,
    positionals: Sequence[str],
    flags: Mapping[str, str],
) -> Mapping[str, Any]:
    report = cli.engine.validate()
    return {
        "ok": report.ok,
        "issues": [issue.as_dict() for issue in report.issues],
    }


def run_cli(engine: SyncEngine, argv: Sequence[str]) -> CliResult:
    """Convenience wrapper building a CLI and running one command."""
    return SyncCli(engine).run(argv)
