"""Command-line adapter for the finding studio backend.

The CLI is intentionally framework-free: it parses arguments with the standard
library, calls into :class:`~redscribe.v6.findings.service.FindingService`, and
renders a typed envelope. Nothing here writes to global streams directly; a
caller supplies the input and output streams so the adapter can be embedded in
scripts and exercised in tests.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import NoReturn, TextIO

from redscribe.v6.findings.repository import DuplicateIdError, NotFoundError
from redscribe.v6.findings.service import (
    ConflictError,
    FindingService,
    ServiceError,
    ValidationError,
    build_default_service,
)
from redscribe.v6.findings.types import (
    Finding,
    FindingQuery,
    JsonValue,
    ValidationIssue,
    parse_severity,
    parse_state,
)
from redscribe.v6.findings.validation import validate_finding, validate_finding_patch

FORMATS: tuple[str, ...] = ("json", "text")

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_USAGE = 2
EXIT_CONFLICT = 3


class CliUsageError(ValueError):
    """Raised when an invocation cannot be parsed."""


class _ArgumentParser(argparse.ArgumentParser):
    """Argument parser that raises instead of exiting the interpreter."""

    def error(self, message: str) -> NoReturn:
        raise CliUsageError(message)


@dataclass(frozen=True, slots=True)
class CliEnvelope:
    """Typed result envelope shared by every command."""

    command: str
    ok: bool = True
    code: str = "ok"
    data: JsonValue = None
    error: str | None = None
    issues: tuple[dict[str, JsonValue], ...] = ()

    def as_dict(self) -> dict[str, JsonValue]:
        return {
            "command": self.command,
            "ok": self.ok,
            "code": self.code,
            "data": self.data,
            "error": self.error,
            "issues": [dict(issue) for issue in self.issues],
        }


@dataclass(frozen=True, slots=True)
class CliResult:
    """Outcome of one CLI invocation."""

    envelope: CliEnvelope
    output: str = ""

    @property
    def exit_code(self) -> int:
        if self.envelope.ok:
            return EXIT_OK
        if self.envelope.code in {"usage", "bad_request"}:
            return EXIT_USAGE
        if self.envelope.code in {"conflict", "duplicate_id"}:
            return EXIT_CONFLICT
        return EXIT_FAILURE

    def as_dict(self) -> dict[str, JsonValue]:
        return {
            "exit_code": self.exit_code,
            "output": self.output,
            "envelope": self.envelope.as_dict(),
        }


def _to_json(value: object) -> JsonValue:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Mapping):
        return {str(key): _to_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_json(item) for item in value]
    if hasattr(value, "as_dict") and callable(value.as_dict):
        return _to_json(value.as_dict())
    return str(value)


def _ok(command: str, data: object = None) -> CliEnvelope:
    return CliEnvelope(command=command, ok=True, code="ok", data=_to_json(data))


def _fail(
    command: str,
    message: str,
    *,
    code: str,
    issues: Sequence[ValidationIssue] = (),
) -> CliEnvelope:
    return CliEnvelope(
        command=command,
        ok=False,
        code=code,
        data=None,
        error=message,
        issues=tuple(issue.as_dict() for issue in issues),
    )


def _as_str(value: object, *, default: str = "") -> str:
    if value is None:
        return default
    return str(value)


def _as_optional_str(value: object) -> str | None:
    if value is None:
        return None
    return str(value)


def _as_int(value: object, *, default: int = 0) -> int:
    if isinstance(value, bool) or value is None:
        return default
    if isinstance(value, int):
        return value
    try:
        return int(str(value))
    except ValueError:
        return default


def _as_float(value: object, *, default: float = 0.0) -> float:
    if isinstance(value, bool) or value is None:
        return default
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value))
    except ValueError:
        return default


def _repeat(values: Sequence[str] | None) -> tuple[str, ...]:
    if not values:
        return ()
    return tuple(values)


def _ensure_mapping(value: object) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise CliUsageError("payload must be a JSON object")
    return value


def _load_payload(namespace: argparse.Namespace, stdin: TextIO) -> Mapping[str, object]:
    inline = getattr(namespace, "data", None)
    if isinstance(inline, str) and inline.strip():
        try:
            return _ensure_mapping(json.loads(inline))
        except json.JSONDecodeError as exc:
            raise CliUsageError(f"invalid JSON payload: {exc.msg}") from exc
    path = getattr(namespace, "input_file", None)
    if isinstance(path, str) and path:
        try:
            with open(path, encoding="utf-8") as handle:
                return _ensure_mapping(json.load(handle))
        except OSError as exc:
            raise CliUsageError(f"cannot read payload file: {exc.strerror or exc}") from exc
        except json.JSONDecodeError as exc:
            raise CliUsageError(f"invalid JSON payload file: {exc.msg}") from exc
    if bool(getattr(namespace, "use_stdin", False)):
        raw = stdin.read()
        if not raw.strip():
            raise CliUsageError("stdin payload is empty")
        try:
            return _ensure_mapping(json.loads(raw))
        except json.JSONDecodeError as exc:
            raise CliUsageError(f"invalid JSON payload on stdin: {exc.msg}") from exc
    return {}


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for the findings CLI."""
    parser = _ArgumentParser(prog="redscribe-findings", description="Finding studio backend CLI")
    parser.add_argument("--format", choices=FORMATS, default="json", help="output format")
    sub = parser.add_subparsers(dest="command", required=True)

    list_parser = sub.add_parser("list", help="list findings")
    list_parser.add_argument("--text", default="")
    list_parser.add_argument("--state", action="append")
    list_parser.add_argument("--severity", action="append")
    list_parser.add_argument("--owner", action="append")
    list_parser.add_argument("--asset", action="append")
    list_parser.add_argument("--category", action="append")
    list_parser.add_argument("--tag", action="append")
    list_parser.add_argument("--min-score", type=float)
    list_parser.add_argument("--max-score", type=float)
    list_parser.add_argument("--only-open", action="store_true")
    list_parser.add_argument("--include-duplicates", action="store_true")
    list_parser.add_argument(
        "--sort",
        default="updated_at",
        choices=[
            "updated_at",
            "created_at",
            "severity",
            "score",
            "title",
            "state",
            "owner",
            "asset",
        ],
    )
    list_parser.add_argument("--ascending", action="store_true")
    list_parser.add_argument("--limit", type=int)
    list_parser.add_argument("--offset", type=int, default=0)

    get_parser = sub.add_parser("get", help="get one finding")
    get_parser.add_argument("id")

    create_parser = sub.add_parser("create", help="create a finding")
    _add_payload_options(create_parser)
    create_parser.add_argument("--actor", default="cli")
    create_parser.add_argument("--timestamp", default="1970-01-01T00:00:00Z")

    update_parser = sub.add_parser("update", help="patch a finding")
    update_parser.add_argument("id")
    _add_payload_options(update_parser)
    update_parser.add_argument("--actor", default="cli")
    update_parser.add_argument("--timestamp", default="1970-01-01T00:00:00Z")

    delete_parser = sub.add_parser("delete", help="delete a finding")
    delete_parser.add_argument("id")

    transition_parser = sub.add_parser("transition", help="transition finding state")
    transition_parser.add_argument("id")
    transition_parser.add_argument("state")
    transition_parser.add_argument("--reason", default="")
    transition_parser.add_argument("--risk-accepted", action="store_true")
    transition_parser.add_argument("--actor", default="cli")
    transition_parser.add_argument("--timestamp", default="1970-01-01T00:00:00Z")

    cvss_parser = sub.add_parser("cvss", help="set the CVSS vector")
    cvss_parser.add_argument("id")
    cvss_parser.add_argument("vector")
    cvss_parser.add_argument("--actor", default="cli")
    cvss_parser.add_argument("--timestamp", default="1970-01-01T00:00:00Z")

    step_add_parser = sub.add_parser("step-add", help="add a remediation step")
    step_add_parser.add_argument("id")
    _add_payload_options(step_add_parser)
    step_add_parser.add_argument("--actor", default="cli")
    step_add_parser.add_argument("--timestamp", default="1970-01-01T00:00:00Z")

    step_update_parser = sub.add_parser("step-update", help="update a remediation step")
    step_update_parser.add_argument("id")
    step_update_parser.add_argument("step_id")
    step_update_parser.add_argument("state")
    step_update_parser.add_argument("--owner")
    step_update_parser.add_argument("--notes", default="")
    step_update_parser.add_argument("--blocked-reason", default="")
    step_update_parser.add_argument("--actor", default="cli")
    step_update_parser.add_argument("--timestamp", default="1970-01-01T00:00:00Z")

    progress_parser = sub.add_parser("progress", help="remediation progress")
    progress_parser.add_argument("id")

    duplicates_parser = sub.add_parser("duplicates", help="suggest duplicates")
    duplicates_parser.add_argument("id")
    duplicates_parser.add_argument("--threshold", type=float, default=0.72)
    duplicates_parser.add_argument("--limit", type=int, default=10)

    clusters_parser = sub.add_parser("clusters", help="list duplicate clusters")
    clusters_parser.add_argument("--threshold", type=float, default=0.72)

    merge_parser = sub.add_parser("merge", help="merge a duplicate into a primary")
    merge_parser.add_argument("primary_id")
    merge_parser.add_argument("--duplicate", dest="duplicate_id", required=True)
    merge_parser.add_argument("--actor", default="cli")
    merge_parser.add_argument("--timestamp", default="1970-01-01T00:00:00Z")

    revisions_parser = sub.add_parser("revisions", help="list finding revisions")
    revisions_parser.add_argument("id")

    validate_parser = sub.add_parser("validate", help="validate a finding payload")
    _add_payload_options(validate_parser)
    validate_parser.add_argument("--strict", action="store_true")

    return parser


def _add_payload_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--data", help="inline JSON object")
    parser.add_argument("--file", dest="input_file", help="path to a JSON object file")
    parser.add_argument(
        "--stdin", dest="use_stdin", action="store_true", help="read JSON from stdin"
    )


def _query_from(namespace: argparse.Namespace) -> FindingQuery:
    limit_raw = getattr(namespace, "limit", None)
    limit = _as_int(limit_raw) if limit_raw is not None else None
    return FindingQuery(
        text=_as_str(getattr(namespace, "text", "")),
        states=tuple(parse_state(value) for value in _repeat(getattr(namespace, "state", None))),
        severities=tuple(
            parse_severity(value) for value in _repeat(getattr(namespace, "severity", None))
        ),
        owners=_repeat(getattr(namespace, "owner", None)),
        assets=_repeat(getattr(namespace, "asset", None)),
        categories=_repeat(getattr(namespace, "category", None)),
        tags=_repeat(getattr(namespace, "tag", None)),
        min_score=getattr(namespace, "min_score", None),
        max_score=getattr(namespace, "max_score", None),
        include_duplicates=bool(getattr(namespace, "include_duplicates", False)),
        only_open=bool(getattr(namespace, "only_open", False)),
        sort_by=_as_str(getattr(namespace, "sort", "updated_at")),
        descending=not bool(getattr(namespace, "ascending", False)),
        limit=limit if limit and limit > 0 else None,
        offset=_as_int(getattr(namespace, "offset", 0)),
    )


def _dispatch(
    namespace: argparse.Namespace,
    service: FindingService,
    stdin: TextIO,
) -> CliEnvelope:
    command = _as_str(getattr(namespace, "command", ""))
    if command == "list":
        query = _query_from(namespace)
        result = service.query(query)
        return _ok(command, result.as_dict())
    if command == "get":
        finding = service.get_finding(_as_str(getattr(namespace, "id", "")))
        return _ok(command, finding.as_dict())
    if command == "create":
        payload = _load_payload(namespace, stdin)
        finding = service.create_finding(
            payload,
            actor=_as_str(getattr(namespace, "actor", "cli")),
            timestamp=_as_str(getattr(namespace, "timestamp", "1970-01-01T00:00:00Z")),
        )
        return _ok(command, finding.as_dict())
    if command == "update":
        payload = _load_payload(namespace, stdin)
        finding = service.update_finding(
            _as_str(getattr(namespace, "id", "")),
            payload,
            actor=_as_str(getattr(namespace, "actor", "cli")),
            timestamp=_as_str(getattr(namespace, "timestamp", "1970-01-01T00:00:00Z")),
        )
        return _ok(command, finding.as_dict())
    if command == "delete":
        deleted = service.delete_finding(_as_str(getattr(namespace, "id", "")))
        if not deleted:
            return _fail(command, "finding not found", code="not_found")
        return _ok(command, {"deleted": True, "id": _as_str(getattr(namespace, "id", ""))})
    if command == "transition":
        context: dict[str, object] = {
            "risk_accepted": bool(getattr(namespace, "risk_accepted", False)),
            "risk_acceptance_reason": _as_str(getattr(namespace, "reason", "")),
        }
        finding = service.transition_finding(
            _as_str(getattr(namespace, "id", "")),
            parse_state(_as_str(getattr(namespace, "state", ""))),
            actor=_as_str(getattr(namespace, "actor", "cli")),
            timestamp=_as_str(getattr(namespace, "timestamp", "1970-01-01T00:00:00Z")),
            context=context,
        )
        return _ok(command, finding.as_dict())
    if command == "cvss":
        finding = service.set_cvss(
            _as_str(getattr(namespace, "id", "")),
            _as_str(getattr(namespace, "vector", "")),
            actor=_as_str(getattr(namespace, "actor", "cli")),
            timestamp=_as_str(getattr(namespace, "timestamp", "1970-01-01T00:00:00Z")),
        )
        return _ok(command, finding.as_dict())
    if command == "step-add":
        payload = _load_payload(namespace, stdin)
        finding = service.add_remediation_step(
            _as_str(getattr(namespace, "id", "")),
            payload,
            actor=_as_str(getattr(namespace, "actor", "cli")),
            timestamp=_as_str(getattr(namespace, "timestamp", "1970-01-01T00:00:00Z")),
        )
        return _ok(command, finding.as_dict())
    if command == "step-update":
        finding = service.update_remediation_step(
            _as_str(getattr(namespace, "id", "")),
            _as_str(getattr(namespace, "step_id", "")),
            state=_as_str(getattr(namespace, "state", "")),
            actor=_as_str(getattr(namespace, "actor", "cli")),
            timestamp=_as_str(getattr(namespace, "timestamp", "1970-01-01T00:00:00Z")),
            owner=_as_optional_str(getattr(namespace, "owner", None)),
            notes=_as_str(getattr(namespace, "notes", "")),
            blocked_reason=_as_str(getattr(namespace, "blocked_reason", "")),
        )
        return _ok(command, finding.as_dict())
    if command == "progress":
        progress = service.remediation_progress(_as_str(getattr(namespace, "id", "")))
        return _ok(command, progress)
    if command == "duplicates":
        suggestions = service.suggest_duplicates(
            _as_str(getattr(namespace, "id", "")),
            threshold=_as_float(getattr(namespace, "threshold", 0.72), default=0.72),
            limit=_as_int(getattr(namespace, "limit", 10), default=10),
        )
        return _ok(command, [item.as_dict() for item in suggestions])
    if command == "clusters":
        clusters = service.duplicate_clusters(
            threshold=_as_float(getattr(namespace, "threshold", 0.72), default=0.72)
        )
        return _ok(command, [cluster.as_dict() for cluster in clusters])
    if command == "merge":
        finding = service.merge_duplicates(
            _as_str(getattr(namespace, "primary_id", "")),
            _as_str(getattr(namespace, "duplicate_id", "")),
            actor=_as_str(getattr(namespace, "actor", "cli")),
            timestamp=_as_str(getattr(namespace, "timestamp", "1970-01-01T00:00:00Z")),
        )
        return _ok(command, finding.as_dict())
    if command == "revisions":
        revisions = service.list_revisions(_as_str(getattr(namespace, "id", "")))
        return _ok(command, [revision.as_dict() for revision in revisions])
    if command == "validate":
        return _validate(namespace, stdin)
    return _fail(command, f"unknown command: {command}", code="usage")


def _validate(namespace: argparse.Namespace, stdin: TextIO) -> CliEnvelope:
    payload = _load_payload(namespace, stdin)
    strict = bool(getattr(namespace, "strict", False))
    patch_issues = validate_finding_patch(payload, partial=False)
    finding_issues: list[ValidationIssue] = []
    if not any(issue.is_error for issue in patch_issues):
        try:
            finding = Finding.from_dict(payload)
        except (TypeError, ValueError) as exc:
            finding_issues.append(ValidationIssue(path="$", message=str(exc), code="invalid"))
        else:
            finding_issues = validate_finding(finding, strict=strict)
    issues = [*patch_issues, *finding_issues]
    errors = [issue for issue in issues if issue.is_error]
    envelope = _ok(
        "validate",
        {
            "valid": not errors,
            "errors": len(errors),
            "warnings": len(issues) - len(errors),
            "issues": [issue.as_dict() for issue in issues],
        },
    )
    if errors:
        return CliEnvelope(
            command="validate",
            ok=False,
            code="validation_failed",
            data=envelope.data,
            error="validation failed",
            issues=tuple(issue.as_dict() for issue in issues),
        )
    return envelope


def _execute(
    namespace: argparse.Namespace,
    service: FindingService,
    stdin: TextIO,
) -> CliEnvelope:
    command = _as_str(getattr(namespace, "command", ""))
    try:
        return _dispatch(namespace, service, stdin)
    except NotFoundError as exc:
        return _fail(command, str(exc), code="not_found")
    except DuplicateIdError as exc:
        return _fail(command, str(exc), code="duplicate_id")
    except ValidationError as exc:
        return _fail(command, str(exc), code="validation_failed", issues=exc.issues)
    except ConflictError as exc:
        return _fail(command, str(exc), code="conflict")
    except ServiceError as exc:
        return _fail(command, str(exc), code="service_error")
    except CliUsageError as exc:
        return _fail(command, str(exc), code="bad_request")
    except ValueError as exc:
        return _fail(command, str(exc), code="bad_request")


def render(envelope: CliEnvelope, output_format: str = "json") -> str:
    """Render an envelope as JSON or a compact text block."""
    if output_format not in FORMATS:
        raise CliUsageError(f"unsupported format: {output_format}")
    if output_format == "json":
        return json.dumps(envelope.as_dict(), indent=2, sort_keys=True)
    return _render_text(envelope)


def _render_text(envelope: CliEnvelope) -> str:
    lines = [f"{envelope.command}: {'ok' if envelope.ok else envelope.code}"]
    if envelope.error:
        lines.append(f"error: {envelope.error}")
    data = envelope.data
    if isinstance(data, Mapping):
        items = data.get("items")
        if isinstance(items, list) and "total" in data:
            lines.append(f"total: {_as_int(data.get('total'))}")
            for item in items:
                if isinstance(item, Mapping):
                    lines.append(_render_row(item))
        else:
            for key in sorted(data):
                if key in {"items", "issues"}:
                    continue
                lines.append(f"{key}: {_render_scalar(data[key])}")
    elif isinstance(data, list):
        for item in data:
            if isinstance(item, Mapping):
                lines.append(_render_row(item))
    elif data is not None:
        lines.append(_render_scalar(data))
    for issue in envelope.issues:
        lines.append(
            f"- {_as_str(issue.get('severity'))}: {_as_str(issue.get('path'))} "
            f"{_as_str(issue.get('message'))}"
        )
    return "\n".join(lines)


def _render_row(item: Mapping[str, JsonValue]) -> str:
    identifier = _as_str(item.get("id") or item.get("primary_id") or "-")
    state = _as_str(item.get("state") or item.get("severity") or "")
    score = _as_float(item.get("score") or item.get("average_score"), default=0.0)
    title = _as_str(item.get("title") or item.get("reason") or "")
    return f"{identifier}\t{state}\t{score:.1f}\t{title}".rstrip()


def _render_scalar(value: JsonValue) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "-"
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True)
    return str(value)


def run(
    argv: Sequence[str],
    *,
    service: FindingService | None = None,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
) -> CliResult:
    """Run the CLI with explicit streams, returning a structured result."""
    parser = build_parser()
    input_stream = stdin if stdin is not None else sys.stdin
    output_stream = stdout if stdout is not None else sys.stdout
    try:
        namespace = parser.parse_args(list(argv))
    except CliUsageError as exc:
        envelope = _fail("cli", str(exc), code="usage")
        output = render(envelope, "json")
        output_stream.write(output)
        return CliResult(envelope=envelope, output=output)
    resolved_service = service if service is not None else build_default_service()
    envelope = _execute(namespace, resolved_service, input_stream)
    output = render(envelope, _as_str(getattr(namespace, "format", "json"), default="json"))
    output_stream.write(output)
    return CliResult(envelope=envelope, output=output)


def main(argv: Sequence[str] | None = None) -> int:
    """Console entry point."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    result = run(arguments)
    return result.exit_code


COMMANDS: tuple[str, ...] = (
    "list",
    "get",
    "create",
    "update",
    "delete",
    "transition",
    "cvss",
    "step-add",
    "step-update",
    "progress",
    "duplicates",
    "clusters",
    "merge",
    "revisions",
    "validate",
)

CommandHandler = Callable[[argparse.Namespace, FindingService, TextIO], CliEnvelope]

__all__ = [
    "COMMANDS",
    "FORMATS",
    "CliEnvelope",
    "CliResult",
    "CliUsageError",
    "CommandHandler",
    "build_parser",
    "main",
    "render",
    "run",
]
