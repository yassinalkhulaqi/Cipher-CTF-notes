"""Deterministic validators for evidence lab requests and models.

Every validator returns a :class:`ValidationReport` instead of raising from a
deep helper, so one API call can surface every problem in a payload at once.
Codes are stable strings that the API adapter maps onto error envelopes.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TypeGuard

from redscribe.v6.evidence_lab.types import (
    MAX_BUNDLE_ITEMS,
    MAX_ENTROPY_WINDOW,
    MAX_NOTE_LENGTH,
    MAX_PREVIEW,
    MAX_ROW_WIDTH,
    MAX_STRING_MIN,
    MAX_STRINGS,
    MIN_ENTROPY_WINDOW,
    MIN_ROW_WIDTH,
    MIN_STRING_MIN,
    CustodyAction,
    EvidenceKind,
    SecretRule,
    ValidationIssue,
)

CODE_INVALID_TYPE = "invalid_type"
CODE_INVALID_VALUE = "invalid_value"
CODE_MISSING_FIELD = "missing_field"
CODE_UNKNOWN_FIELD = "unknown_field"
CODE_OUT_OF_RANGE = "out_of_range"
CODE_TOO_LONG = "too_long"
CODE_TOO_MANY = "too_many"
CODE_INVALID_DIGEST = "invalid_digest"
CODE_INVALID_ACTION = "invalid_action"
CODE_INVALID_KIND = "invalid_kind"
CODE_INVALID_PATTERN = "invalid_pattern"
CODE_DUPLICATE = "duplicate"
CODE_EMPTY = "empty"


@dataclass(slots=True)
class ValidationReport:
    """An accumulator of validation issues with convenience views."""

    _issues: list[ValidationIssue] = field(default_factory=list)

    @classmethod
    def of(cls, issues: Iterable[ValidationIssue]) -> ValidationReport:
        """Build a report from a sequence of issues."""
        return cls(_issues=list(issues))

    @property
    def issues(self) -> tuple[ValidationIssue, ...]:
        """Return every issue in insertion order."""
        return tuple(self._issues)

    @property
    def ok(self) -> bool:
        """Return whether no error was recorded."""
        return not self.errors

    @property
    def errors(self) -> tuple[ValidationIssue, ...]:
        """Return only blocking issues."""
        return tuple(issue for issue in self._issues if issue.is_error)

    @property
    def warnings(self) -> tuple[ValidationIssue, ...]:
        """Return only advisory issues."""
        return tuple(issue for issue in self._issues if not issue.is_error)

    def add(self, issue: ValidationIssue) -> ValidationReport:
        """Append one issue and return this report."""
        self._issues.append(issue)
        return self

    def error(self, code: str, message: str, path: str = "") -> ValidationReport:
        """Append a blocking issue."""
        return self.add(ValidationIssue(code=code, message=message, path=path))

    def warning(self, code: str, message: str, path: str = "") -> ValidationReport:
        """Append an advisory issue."""
        return self.add(ValidationIssue(code=code, message=message, path=path, severity="warning"))

    def check(self, condition: bool, code: str, message: str, path: str = "") -> bool:
        """Record an error when a condition fails and return the condition."""
        if not condition:
            self.error(code, message, path)
        return condition

    def extend(self, issues: Iterable[ValidationIssue]) -> ValidationReport:
        """Append several issues."""
        self._issues.extend(issues)
        return self

    def merge(self, other: ValidationReport) -> ValidationReport:
        """Append every issue from another report."""
        return self.extend(other.issues)

    def first(self) -> ValidationIssue | None:
        """Return the first recorded issue, if any."""
        return self._issues[0] if self._issues else None

    def first_error(self) -> ValidationIssue | None:
        """Return the first blocking issue, if any."""
        errors = self.errors
        return errors[0] if errors else None

    def codes(self) -> tuple[str, ...]:
        """Return the recorded codes in order."""
        return tuple(issue.code for issue in self._issues)

    def as_details(self) -> list[dict[str, str]]:
        """Return the issues as JSON-ready dictionaries."""
        return [issue.as_dict() for issue in self._issues]

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "ok": self.ok,
            "errors": len(self.errors),
            "warnings": len(self.warnings),
            "issues": self.as_details(),
        }


def issue(
    code: str,
    message: str,
    path: str = "",
    severity: str = "error",
) -> ValidationIssue:
    """Build one validation issue."""
    return ValidationIssue(code=code, message=message, path=path, severity=severity)


def _is_int(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_row_width(width: object, path: str = "width") -> ValidationReport:
    """Validate a hex dump row width."""
    report = ValidationReport()
    if not _is_int(width):
        return report.error(CODE_INVALID_TYPE, "Row width must be an integer", path)
    value = width
    if not MIN_ROW_WIDTH <= value <= MAX_ROW_WIDTH:
        report.error(
            CODE_OUT_OF_RANGE,
            f"Row width must be between {MIN_ROW_WIDTH} and {MAX_ROW_WIDTH}",
            path,
        )
    return report


def validate_byte_range(
    offset: object,
    length: object,
    total: int,
    path: str = "range",
) -> ValidationReport:
    """Validate an offset/length slice against a buffer size."""
    report = ValidationReport()
    if not _is_int(total) or total < 0:
        return report.error(CODE_INVALID_VALUE, "Total size must be a non-negative integer", path)
    if not _is_int(offset):
        report.error(CODE_INVALID_TYPE, "Offset must be an integer", f"{path}.offset")
        start = 0
    else:
        start = offset
        if start < 0:
            report.error(CODE_OUT_OF_RANGE, "Offset cannot be negative", f"{path}.offset")
        elif start > total:
            report.error(
                CODE_OUT_OF_RANGE,
                f"Offset {start} exceeds the {total}-byte buffer",
                f"{path}.offset",
            )
    if length is not None:
        if not _is_int(length):
            report.error(CODE_INVALID_TYPE, "Length must be an integer or None", f"{path}.length")
        else:
            span = length
            if span < 0:
                report.error(CODE_OUT_OF_RANGE, "Length cannot be negative", f"{path}.length")
            elif start + span > total:
                report.error(
                    CODE_OUT_OF_RANGE,
                    f"Range {start}+{span} exceeds the {total}-byte buffer",
                    f"{path}.length",
                )
    return report


def validate_strings_options(
    min_length: object = MIN_STRING_MIN,
    max_strings: object = MAX_STRINGS,
    encoding: object = "ascii",
    path: str = "strings",
) -> ValidationReport:
    """Validate strings-extraction options."""
    report = ValidationReport()
    if not _is_int(min_length):
        report.error(CODE_INVALID_TYPE, "Minimum length must be an integer", f"{path}.min_length")
    else:
        value = min_length
        if not MIN_STRING_MIN <= value <= MAX_STRING_MIN:
            report.error(
                CODE_OUT_OF_RANGE,
                f"Minimum length must be between {MIN_STRING_MIN} and {MAX_STRING_MIN}",
                f"{path}.min_length",
            )
    if not _is_int(max_strings):
        report.error(CODE_INVALID_TYPE, "Maximum strings must be an integer", f"{path}.max_strings")
    else:
        value = max_strings
        if not 1 <= value <= MAX_STRINGS:
            report.error(
                CODE_OUT_OF_RANGE,
                f"Maximum strings must be between 1 and {MAX_STRINGS}",
                f"{path}.max_strings",
            )
    if encoding not in {"ascii", "utf8"}:
        report.error(CODE_INVALID_VALUE, f"Unsupported encoding: {encoding}", f"{path}.encoding")
    return report


def validate_entropy_options(
    window_size: object = MIN_ENTROPY_WINDOW,
    path: str = "entropy",
) -> ValidationReport:
    """Validate entropy window options."""
    report = ValidationReport()
    if not _is_int(window_size):
        return report.error(CODE_INVALID_TYPE, "Window size must be an integer", f"{path}.window")
    value = window_size
    if not MIN_ENTROPY_WINDOW <= value <= MAX_ENTROPY_WINDOW:
        report.error(
            CODE_OUT_OF_RANGE,
            f"Window size must be between {MIN_ENTROPY_WINDOW} and {MAX_ENTROPY_WINDOW}",
            f"{path}.window",
        )
    return report


def validate_preview_options(limit: object = 0, path: str = "preview") -> ValidationReport:
    """Validate preview limits."""
    report = ValidationReport()
    if not _is_int(limit):
        return report.error(CODE_INVALID_TYPE, "Preview limit must be an integer", f"{path}.limit")
    value = limit
    if not 1 <= value <= MAX_PREVIEW:
        report.error(
            CODE_OUT_OF_RANGE,
            f"Preview limit must be between 1 and {MAX_PREVIEW}",
            f"{path}.limit",
        )
    return report


def validate_digest(value: object, path: str = "digest", length: int = 64) -> ValidationReport:
    """Validate a lowercase hex digest of a given length."""
    report = ValidationReport()
    if not isinstance(value, str):
        return report.error(CODE_INVALID_TYPE, "Digest must be a string", path)
    if len(value) != length:
        report.error(CODE_INVALID_DIGEST, f"Digest must be {length} hex characters", path)
    elif any(char not in "0123456789abcdef" for char in value):
        report.error(CODE_INVALID_DIGEST, "Digest must be lowercase hexadecimal", path)
    return report


def validate_actor(value: object, path: str = "actor") -> ValidationReport:
    """Validate a custody actor name."""
    report = ValidationReport()
    if not isinstance(value, str):
        return report.error(CODE_INVALID_TYPE, "Actor must be a string", path)
    if not value.strip():
        return report.error(CODE_INVALID_VALUE, "Actor cannot be blank", path)
    if len(value.strip()) > 120:
        report.error(CODE_TOO_LONG, "Actor exceeds 120 characters", path)
    if any(ord(char) < 32 for char in value):
        report.error(CODE_INVALID_VALUE, "Actor cannot contain control characters", path)
    return report


def validate_note(value: object, path: str = "note") -> ValidationReport:
    """Validate a custody note."""
    report = ValidationReport()
    if value is None:
        return report
    if not isinstance(value, str):
        return report.error(CODE_INVALID_TYPE, "Note must be a string", path)
    if len(value) > MAX_NOTE_LENGTH:
        report.error(CODE_TOO_LONG, f"Note exceeds {MAX_NOTE_LENGTH} characters", path)
    if any(ord(char) < 32 and char not in "\n\t" for char in value):
        report.error(CODE_INVALID_VALUE, "Note contains control characters", path)
    return report


def validate_action(value: object, path: str = "action") -> ValidationReport:
    """Validate a custody action."""
    report = ValidationReport()
    if isinstance(value, CustodyAction):
        return report
    if not isinstance(value, str):
        return report.error(CODE_INVALID_TYPE, "Action must be a string", path)
    try:
        CustodyAction.parse(value)
    except ValueError:
        report.error(CODE_INVALID_ACTION, f"Unknown custody action: {value}", path)
    return report


def validate_kind(value: object, path: str = "kind") -> ValidationReport:
    """Validate an evidence kind."""
    report = ValidationReport()
    if isinstance(value, EvidenceKind):
        return report
    if not isinstance(value, str):
        return report.error(CODE_INVALID_TYPE, "Kind must be a string", path)
    try:
        EvidenceKind.parse(value)
    except ValueError:
        report.error(CODE_INVALID_KIND, f"Unknown evidence kind: {value}", path)
    return report


def validate_custody_event(
    raw: object,
    path: str = "event",
) -> ValidationReport:
    """Validate a custody append payload."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Custody event must be a mapping", path)
    event: Mapping[str, object] = raw
    known = {"actor", "action", "digest", "note"}
    for key in sorted(set(event) - known):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown custody field: {key}", f"{path}.{key}")
    if "actor" not in event:
        report.error(CODE_MISSING_FIELD, "Missing field: actor", f"{path}.actor")
    else:
        report.merge(validate_actor(event["actor"], f"{path}.actor"))
    if "action" not in event:
        report.error(CODE_MISSING_FIELD, "Missing field: action", f"{path}.action")
    else:
        report.merge(validate_action(event["action"], f"{path}.action"))
    if "digest" not in event:
        report.error(CODE_MISSING_FIELD, "Missing field: digest", f"{path}.digest")
    else:
        report.merge(validate_digest(event["digest"], f"{path}.digest"))
    report.merge(validate_note(event.get("note"), f"{path}.note"))
    return report


def validate_bundle_item(raw: object, path: str = "item") -> ValidationReport:
    """Validate a bundle item payload."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Bundle item must be a mapping", path)
    known = {"name", "digest", "size", "kind"}
    for key in sorted(set(raw) - known):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown item field: {key}", f"{path}.{key}")
    for required in ("name", "digest", "size"):
        if required not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {required}", f"{path}.{required}")
    name = raw.get("name")
    if name is not None:
        if not isinstance(name, str) or not name.strip():
            report.error(CODE_INVALID_VALUE, "Item name cannot be blank", f"{path}.name")
        elif len(name.strip()) > 200:
            report.error(CODE_TOO_LONG, "Item name exceeds 200 characters", f"{path}.name")
    if "digest" in raw:
        report.merge(validate_digest(raw["digest"], f"{path}.digest"))
    size = raw.get("size")
    if size is not None and (not _is_int(size) or size < 0):
        report.error(
            CODE_INVALID_VALUE,
            "Item size must be a non-negative integer",
            f"{path}.size",
        )
    if "kind" in raw:
        report.merge(validate_kind(raw["kind"], f"{path}.kind"))
    return report


def validate_bundle(raw: object, path: str = "bundle") -> ValidationReport:
    """Validate a bundle payload."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Bundle must be a mapping", path)
    known = {"name", "items"}
    for key in sorted(set(raw) - known):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown bundle field: {key}", f"{path}.{key}")
    name = raw.get("name")
    if name is None:
        report.error(CODE_MISSING_FIELD, "Missing field: name", f"{path}.name")
    elif not isinstance(name, str) or not name.strip():
        report.error(CODE_INVALID_VALUE, "Bundle name cannot be blank", f"{path}.name")
    elif len(name.strip()) > 120:
        report.error(CODE_TOO_LONG, "Bundle name exceeds 120 characters", f"{path}.name")
    items = raw.get("items", [])
    if isinstance(items, (str, bytes)) or not isinstance(items, Sequence):
        report.error(CODE_INVALID_TYPE, "Bundle items must be a sequence", f"{path}.items")
    else:
        if len(items) > MAX_BUNDLE_ITEMS:
            report.error(
                CODE_TOO_MANY,
                f"Bundle supports at most {MAX_BUNDLE_ITEMS} items",
                f"{path}.items",
            )
        seen: set[str] = set()
        for position, entry in enumerate(items):
            child = f"{path}.items[{position}]"
            report.merge(validate_bundle_item(entry, child))
            if isinstance(entry, Mapping) and isinstance(entry.get("name"), str):
                label = str(entry["name"]).strip()
                if label in seen:
                    report.error(CODE_DUPLICATE, f"Duplicate item: {label}", f"{child}.name")
                seen.add(label)
    return report


def validate_bundle_pair(raw: object, path: str = "bundles") -> ValidationReport:
    """Validate a two-bundle diff payload."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Bundle pair must be a mapping", path)
    for key in ("before", "after"):
        if key not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {key}", f"{path}.{key}")
        else:
            report.merge(validate_bundle(raw[key], f"{path}.{key}"))
    return report


def validate_secret_rule(raw: object, path: str = "rule") -> ValidationReport:
    """Validate one secret redaction rule."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Secret rule must be a mapping", path)
    name = raw.get("name")
    pattern = raw.get("pattern")
    if not isinstance(name, str) or not name:
        report.error(CODE_MISSING_FIELD, "Secret rule requires a name", f"{path}.name")
    if not isinstance(pattern, str) or not pattern:
        report.error(CODE_MISSING_FIELD, "Secret rule requires a pattern", f"{path}.pattern")
    if isinstance(name, str) and isinstance(pattern, str) and name and pattern:
        try:
            SecretRule(
                name=name,
                pattern=pattern,
                replacement=str(raw.get("replacement", "[redacted]")),
            )
        except ValueError as error:
            report.error(CODE_INVALID_PATTERN, str(error), path)
    return report


def validate_secret_rules(raw: object, path: str = "rules") -> ValidationReport:
    """Validate a collection of secret redaction rules."""
    report = ValidationReport()
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        return report.error(CODE_INVALID_TYPE, "Secret rules must be a sequence", path)
    names: set[str] = set()
    for position, entry in enumerate(raw):
        child = f"{path}[{position}]"
        report.merge(validate_secret_rule(entry, child))
        if isinstance(entry, Mapping) and isinstance(entry.get("name"), str):
            label = str(entry["name"])
            if label in names:
                report.error(CODE_DUPLICATE, f"Duplicate rule: {label}", f"{child}.name")
            names.add(label)
    return report


def validate_inspect_request(raw: object, path: str = "request") -> ValidationReport:
    """Validate the option mapping accepted by the inspect route."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Inspect request must be a mapping", path)
    known = {
        "name",
        "data",
        "hex",
        "text",
        "base64",
        "offset",
        "length",
        "width",
        "string_min",
        "entropy_window",
        "preview_limit",
        "max_strings",
        "encoding",
    }
    for key in sorted(set(raw) - known):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown inspect field: {key}", f"{path}.{key}")
    name = raw.get("name")
    if name is not None and (not isinstance(name, str) or not name.strip()):
        report.error(CODE_INVALID_VALUE, "Evidence name cannot be blank", f"{path}.name")
    sources = [key for key in ("data", "hex", "text", "base64") if raw.get(key) is not None]
    if not sources:
        report.error(CODE_MISSING_FIELD, "Inspect requires a data source", f"{path}.data")
    elif len(sources) > 1:
        report.error(
            CODE_INVALID_VALUE,
            f"Inspect accepts exactly one data source, got: {', '.join(sorted(sources))}",
            f"{path}.data",
        )
    if "width" in raw:
        report.merge(validate_row_width(raw["width"], f"{path}.width"))
    if "offset" in raw or "length" in raw:
        offset = raw.get("offset", 0)
        length = raw.get("length")
        if not _is_int(offset):
            report.error(CODE_INVALID_TYPE, "Offset must be an integer", f"{path}.offset")
        if length is not None and not _is_int(length):
            report.error(CODE_INVALID_TYPE, "Length must be an integer", f"{path}.length")
    if "string_min" in raw or "max_strings" in raw or "encoding" in raw:
        report.merge(
            validate_strings_options(
                raw.get("string_min", MIN_STRING_MIN),
                raw.get("max_strings", MAX_STRINGS),
                raw.get("encoding", "ascii"),
                f"{path}.strings",
            )
        )
    if "entropy_window" in raw:
        report.merge(validate_entropy_options(raw["entropy_window"], f"{path}.entropy"))
    if "preview_limit" in raw:
        report.merge(validate_preview_options(raw["preview_limit"], f"{path}.preview"))
    return report


def validate_custody_log(raw: object, path: str = "custody") -> ValidationReport:
    """Validate a decoded custody log payload."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Custody log must be a mapping", path)
    events = raw.get("events")
    if isinstance(events, (str, bytes)) or not isinstance(events, Sequence):
        return report.error(
            CODE_INVALID_TYPE, "Custody events must be a sequence", f"{path}.events"
        )
    for position, entry in enumerate(events):
        child = f"{path}.events[{position}]"
        if not isinstance(entry, Mapping):
            report.error(CODE_INVALID_TYPE, "Custody event must be a mapping", child)
            continue
        for required in ("sequence", "actor", "action", "digest", "previous", "chain"):
            if required not in entry:
                report.error(
                    CODE_MISSING_FIELD,
                    f"Missing field: {required}",
                    f"{child}.{required}",
                )
        sequence = entry.get("sequence")
        if not _is_int(sequence) or sequence < 1:
            report.error(CODE_INVALID_VALUE, "Sequence must be positive", f"{child}.sequence")
        report.merge(validate_actor(entry.get("actor"), f"{child}.actor"))
        report.merge(validate_action(entry.get("action"), f"{child}.action"))
        report.merge(validate_digest(entry.get("digest"), f"{child}.digest"))
        report.merge(validate_digest(entry.get("previous"), f"{child}.previous"))
        report.merge(validate_digest(entry.get("chain"), f"{child}.chain"))
        report.merge(validate_note(entry.get("note"), f"{child}.note"))
    return report
