"""A pure command-line front end for the automation toolkit.

:func:`run_cli` accepts an argv list and a service and returns a
:class:`CliOutput` with rendered text and an exit code. It never prints, reads
files or touches the network, so the caller decides how to display the result.
Scripts can be piped in through :func:`run_script_text`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from redscribe.v6.automation_cli.formatting import format_key_values, format_table
from redscribe.v6.automation_cli.service import AutomationService
from redscribe.v6.automation_cli.tokenize import render_argv
from redscribe.v6.automation_cli.types import DispatchResult

HELP_NAMES: frozenset[str] = frozenset({"help", "--help", "-h", "?"})
COMPLETE_NAME = "complete"


@dataclass(frozen=True, slots=True)
class CliOutput:
    """The rendered result of one CLI invocation."""

    stdout: str
    exit_code: int = 0
    results: tuple[DispatchResult, ...] = field(default_factory=tuple)

    @property
    def ok(self) -> bool:
        """Return whether the invocation succeeded."""
        return self.exit_code == 0

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "stdout": self.stdout,
            "exit_code": self.exit_code,
            "ok": self.ok,
            "results": [result.as_dict() for result in self.results],
        }


def _render_payload(payload: Mapping[str, object]) -> str:
    """Render a dispatch payload as text."""
    text = payload.get("text")
    if isinstance(text, str):
        return text
    items = payload.get("items")
    if isinstance(items, Sequence) and not isinstance(items, str):
        records = [item for item in items if isinstance(item, Mapping)]
        if not records:
            return f"({len(items)} items)"
        headers = tuple(sorted({str(key) for record in records for key in record}))
        rows = [tuple(str(record.get(header, "")) for header in headers) for record in records]
        return format_table(headers, rows)
    results = payload.get("results")
    if isinstance(results, Sequence) and not isinstance(results, str):
        rendered = [_render_result_dict(entry) for entry in results if isinstance(entry, Mapping)]
        return "\n".join(entry for entry in rendered if entry)
    return format_key_values(payload)


def _render_result_dict(entry: Mapping[str, object]) -> str:
    """Render one nested dispatch result mapping."""
    command = str(entry.get("command", ""))
    status = str(entry.get("status", ""))
    payload = entry.get("payload")
    body = _render_payload(payload) if isinstance(payload, Mapping) else ""
    header = f"[{status}] {command}".rstrip()
    return f"{header}\n{body}".rstrip() if body else header


def render_result(result: DispatchResult) -> str:
    """Render one dispatch result, including structured issues."""
    lines = [_render_result_dict(result.as_dict())]
    for issue in result.issues:
        path = f" ({issue.path})" if issue.path else ""
        lines.append(f"error: {issue.code}: {issue.message}{path}")
    return "\n".join(line for line in lines if line)


def render_results(results: Sequence[DispatchResult]) -> str:
    """Render a sequence of dispatch results."""
    return "\n".join(render_result(result) for result in results)


def run_cli(
    argv: Sequence[str],
    service: AutomationService,
    *,
    dry_run: bool = True,
) -> CliOutput:
    """Run one argv vector against a service and return rendered output."""
    if not isinstance(argv, Sequence) or isinstance(argv, str):
        raise ValueError("argv must be a sequence of strings")
    words = [str(word) for word in argv]
    if not words or words[0] in HELP_NAMES:
        topic = words[1] if len(words) > 1 else ""
        return CliOutput(stdout=service.help(topic))
    if words[0] == COMPLETE_NAME:
        prefix = " ".join(words[1:])
        suggestions = service.complete(prefix)
        text = "\n".join(f"{entry.value}\t{entry.detail}".rstrip() for entry in suggestions)
        return CliOutput(stdout=text)
    result = service.dispatch(render_argv(words), dry_run=dry_run)
    return CliOutput(
        stdout=render_result(result),
        exit_code=0 if result.ok else 1,
        results=(result,),
    )


def run_script_text(
    text: str,
    service: AutomationService,
    *,
    dry_run: bool = True,
) -> CliOutput:
    """Run a multi-line script and return rendered output."""
    results = service.run_script(text, dry_run=dry_run)
    return CliOutput(
        stdout=render_results(results),
        exit_code=0 if all(result.ok for result in results) else 1,
        results=results,
    )
