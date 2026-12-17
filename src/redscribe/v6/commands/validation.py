"""Deterministic validators for command-center payloads.

Every validator returns a :class:`ValidationReport` (never raises) so one API
call can surface all problems in a payload. Codes are stable strings shared by
the API facade and the TypeScript client.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from redscribe.v6.commands.keybindings import validate_binding
from redscribe.v6.commands.types import (
    MAX_ARGUMENTS,
    MAX_BINDINGS,
    MAX_HISTORY,
    MAX_KEYWORDS,
    MAX_MACRO_STEPS,
    MAX_MACROS,
    ArgumentKind,
    CommandDefinition,
    InvocationStatus,
    MacroDefinition,
    Platform,
    is_command_id,
)
from redscribe.v6.commands.when import validate_when
from redscribe.v6.foundation.validation import (
    CODE_INVALID_TYPE,
    CODE_INVALID_VALUE,
    CODE_MISSING_FIELD,
    CODE_TOO_MANY,
    CODE_UNKNOWN_FIELD,
    ValidationReport,
)

CODE_INVALID_ID = "invalid_id"
CODE_INVALID_PLATFORM = "invalid_platform"
CODE_INVALID_STATUS = "invalid_status"
CODE_INVALID_ARGUMENTS = "invalid_arguments"
CODE_UNKNOWN_COMMAND = "unknown_command"
CODE_EMPTY = "empty"

COMMAND_FIELDS: frozenset[str] = frozenset(
    {
        "id",
        "title",
        "category",
        "keywords",
        "bindings",
        "when",
        "enabled",
        "handler",
        "arguments",
        "description",
        "hidden",
        "priority",
    }
)
MACRO_FIELDS: frozenset[str] = frozenset({"name", "title", "steps", "description", "inputs"})
INVOCATION_FIELDS: frozenset[str] = frozenset(
    {"sequence", "command_id", "arguments", "status", "source", "macro"}
)


def validate_command_payload(raw: object, path: str = "command") -> ValidationReport:
    """Validate a command registration payload."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Command must be a mapping", path)
    for name in ("id", "title"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}")
    for key in sorted(set(raw) - COMMAND_FIELDS):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown command field: {key}", f"{path}.{key}")
    if "keywords" in raw:
        keywords = raw["keywords"]
        if isinstance(keywords, (str, bytes)) or not isinstance(keywords, Sequence):
            report.error(CODE_INVALID_TYPE, "Keywords must be a sequence", f"{path}.keywords")
        elif len(keywords) > MAX_KEYWORDS:
            report.error(
                CODE_TOO_MANY,
                f"Command supports at most {MAX_KEYWORDS} keywords",
                f"{path}.keywords",
            )
    if "bindings" in raw:
        bindings = raw["bindings"]
        if isinstance(bindings, (str, bytes)) or not isinstance(bindings, Sequence):
            report.error(CODE_INVALID_TYPE, "Bindings must be a sequence", f"{path}.bindings")
        elif len(bindings) > MAX_BINDINGS:
            report.error(
                CODE_TOO_MANY,
                f"Command supports at most {MAX_BINDINGS} bindings",
                f"{path}.bindings",
            )
        else:
            for position, entry in enumerate(bindings):
                child = f"{path}.bindings[{position}]"
                if isinstance(entry, Mapping):
                    text = entry.get("text")
                    if isinstance(text, str):
                        for issue in validate_binding(text, child):
                            report.add(issue)
                    else:
                        strokes = entry.get("strokes", ())
                        if not isinstance(strokes, Sequence) or isinstance(strokes, (str, bytes)):
                            report.error(
                                CODE_INVALID_TYPE,
                                "Binding strokes must be a sequence",
                                child,
                            )
                    continue
                if not isinstance(entry, str):
                    report.error(CODE_INVALID_TYPE, "Binding entries must be text", child)
                    continue
                for issue in validate_binding(entry, child):
                    report.add(issue)
    if "when" in raw:
        for issue in validate_when(raw["when"], f"{path}.when"):
            report.add(issue)
    if "arguments" in raw:
        arguments = raw["arguments"]
        if isinstance(arguments, (str, bytes)) or not isinstance(arguments, Sequence):
            report.error(CODE_INVALID_TYPE, "Arguments must be a sequence", f"{path}.arguments")
        elif len(arguments) > MAX_ARGUMENTS:
            report.error(
                CODE_TOO_MANY,
                f"Command supports at most {MAX_ARGUMENTS} arguments",
                f"{path}.arguments",
            )
        else:
            for position, entry in enumerate(arguments):
                if not isinstance(entry, Mapping):
                    report.error(
                        CODE_INVALID_TYPE,
                        "Arguments must be mappings",
                        f"{path}.arguments[{position}]",
                    )
    try:
        CommandDefinition.from_dict(raw)
    except (TypeError, ValueError) as error:
        report.error(CODE_INVALID_VALUE, str(error), path)
    return report


def validate_binding_payload(raw: object, path: str = "binding") -> ValidationReport:
    """Validate a binding resolution request."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Binding request must be a mapping", path)
    if "binding" not in raw:
        report.error(CODE_MISSING_FIELD, "Missing field: binding", f"{path}.binding")
    elif isinstance(raw["binding"], str):
        for issue in validate_binding(raw["binding"], f"{path}.binding"):
            report.add(issue)
    else:
        report.error(CODE_INVALID_TYPE, "Binding must be text", f"{path}.binding")
    report.merge(validate_platform(raw.get("platform", "linux"), f"{path}.platform"))
    return report


def validate_platform(raw: object, path: str = "platform") -> ValidationReport:
    """Validate a platform name."""
    report = ValidationReport()
    if not isinstance(raw, str):
        return report.error(CODE_INVALID_TYPE, "Platform must be text", path)
    try:
        Platform.parse(raw)
    except ValueError as error:
        report.error(CODE_INVALID_PLATFORM, str(error), path)
    return report


def validate_macro_payload(raw: object, path: str = "macro") -> ValidationReport:
    """Validate a macro registration payload."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Macro must be a mapping", path)
    for name in ("name", "title", "steps"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}")
    for key in sorted(set(raw) - MACRO_FIELDS):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown macro field: {key}", f"{path}.{key}")
    steps = raw.get("steps")
    if steps is not None:
        if isinstance(steps, (str, bytes)) or not isinstance(steps, Sequence):
            report.error(CODE_INVALID_TYPE, "Macro steps must be a sequence", f"{path}.steps")
        elif not steps:
            report.error(CODE_EMPTY, "Macro needs at least one step", f"{path}.steps")
        elif len(steps) > MAX_MACRO_STEPS:
            report.error(
                CODE_TOO_MANY,
                f"A macro supports at most {MAX_MACRO_STEPS} steps",
                f"{path}.steps",
            )
        else:
            for position, entry in enumerate(steps):
                if not isinstance(entry, Mapping):
                    report.error(
                        CODE_INVALID_TYPE,
                        "Macro steps must be mappings",
                        f"{path}.steps[{position}]",
                    )
    try:
        MacroDefinition.from_dict(raw)
    except (TypeError, ValueError) as error:
        report.error(CODE_INVALID_VALUE, str(error), path)
    return report


def validate_invocation_payload(raw: object, path: str = "invocation") -> ValidationReport:
    """Validate a history record request."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Invocation must be a mapping", path)
    if "command_id" not in raw:
        report.error(CODE_MISSING_FIELD, "Missing field: command_id", f"{path}.command_id")
    elif not is_command_id(raw["command_id"]):
        report.error(
            CODE_INVALID_ID,
            "Command id must be lowercase dotted text",
            f"{path}.command_id",
        )
    for key in sorted(set(raw) - INVOCATION_FIELDS):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown invocation field: {key}", f"{path}.{key}")
    arguments = raw.get("arguments", {})
    if not isinstance(arguments, Mapping):
        report.error(CODE_INVALID_ARGUMENTS, "Arguments must be a mapping", f"{path}.arguments")
    status = raw.get("status", "ok")
    try:
        InvocationStatus.parse(str(status))
    except ValueError as error:
        report.error(CODE_INVALID_STATUS, str(error), f"{path}.status")
    return report


def validate_history_payload(raw: object, path: str = "history") -> ValidationReport:
    """Validate a history snapshot before restore."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "History must be a mapping", path)
    limit = raw.get("limit", MAX_HISTORY)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_HISTORY:
        report.error(
            CODE_INVALID_VALUE,
            f"History limit must be between 1 and {MAX_HISTORY}",
            f"{path}.limit",
        )
    records = raw.get("records", ())
    if not isinstance(records, Sequence) or isinstance(records, (str, bytes)):
        report.error(CODE_INVALID_TYPE, "History records must be a sequence", f"{path}.records")
    else:
        previous = 0
        for position, entry in enumerate(records):
            child = f"{path}.records[{position}]"
            if not isinstance(entry, Mapping):
                report.error(CODE_INVALID_TYPE, "History records must be mappings", child)
                continue
            sequence = entry.get("sequence")
            if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence <= previous:
                report.error(
                    CODE_INVALID_VALUE,
                    "History sequence must be strictly increasing",
                    f"{child}.sequence",
                )
            else:
                previous = sequence
            report.merge(validate_invocation_payload(entry, child))
    return report


def validate_macro_catalog(raw: object, path: str = "macros") -> ValidationReport:
    """Validate a sequence of macro payloads."""
    report = ValidationReport()
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        return report.error(CODE_INVALID_TYPE, "Macros must be a sequence", path)
    if len(raw) > MAX_MACROS:
        report.error(CODE_TOO_MANY, f"At most {MAX_MACROS} macros are supported", path)
    for position, entry in enumerate(raw):
        report.merge(validate_macro_payload(entry, f"{path}[{position}]"))
    return report


def validate_argument_value(
    kind: ArgumentKind | str,
    raw: object,
    path: str = "value",
) -> ValidationReport:
    """Validate one argument value against a kind without a command."""
    report = ValidationReport()
    try:
        resolved = ArgumentKind.parse(kind)
    except ValueError as error:
        return report.error(CODE_INVALID_VALUE, str(error), path)
    if raw is None:
        return report
    if resolved is ArgumentKind.STRING and not isinstance(raw, str):
        report.error(CODE_INVALID_TYPE, "Value must be a string", path)
    elif resolved is ArgumentKind.NUMBER and (
        isinstance(raw, bool) or not isinstance(raw, (int, float))
    ):
        report.error(CODE_INVALID_TYPE, "Value must be a number", path)
    elif resolved is ArgumentKind.BOOLEAN and not isinstance(raw, bool):
        report.error(CODE_INVALID_TYPE, "Value must be a boolean", path)
    elif resolved is ArgumentKind.ENTITY and (not isinstance(raw, str) or ":" not in raw):
        report.error(CODE_INVALID_VALUE, "Value must be a kind:value entity id", path)
    return report


def validate_command_catalog(raw: object, path: str = "commands") -> ValidationReport:
    """Validate a sequence of command payloads."""
    report = ValidationReport()
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        return report.error(CODE_INVALID_TYPE, "Commands must be a sequence", path)
    seen: set[str] = set()
    for position, entry in enumerate(raw):
        child = f"{path}[{position}]"
        report.merge(validate_command_payload(entry, child))
        if isinstance(entry, Mapping):
            identifier = entry.get("id")
            if isinstance(identifier, str):
                if identifier in seen:
                    report.error(
                        CODE_INVALID_VALUE,
                        f"Duplicate command id: {identifier}",
                        f"{child}.id",
                    )
                seen.add(identifier)
    return report


def validate_center_snapshot(raw: object, path: str = "snapshot") -> ValidationReport:
    """Validate a full command-center snapshot."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Snapshot must be a mapping", path)
    for section in ("commands", "macros", "history"):
        if section not in raw:
            report.error(
                CODE_MISSING_FIELD,
                f"Missing snapshot section: {section}",
                f"{path}.{section}",
            )
    if "commands" in raw:
        report.merge(validate_command_catalog(raw["commands"], f"{path}.commands"))
    if "macros" in raw:
        report.merge(validate_macro_catalog(raw["macros"], f"{path}.macros"))
    if "history" in raw:
        report.merge(validate_history_payload(raw["history"], f"{path}.history"))
    platform = raw.get("platform")
    if platform is not None:
        report.merge(validate_platform(platform, f"{path}.platform"))
    return report
