"""Validation primitives shared by the v6 foundation modules.

All validators are deterministic and report machine-readable issues rather than
raising, so a single API call can return every problem found in a payload.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from redscribe.v6.foundation.types import (
    MAX_FIELD_KEYS,
    MAX_ID_LENGTH,
    MAX_TITLE_LENGTH,
    MAX_TOPIC_LENGTH,
    ApiError,
    Capability,
    EntityId,
    EntityKind,
    EventKind,
    Preference,
    SchemaVersion,
    Severity,
    ValidationIssue,
    canonical_json,
    canonical_topic,
    parse_version,
)

MAX_PAYLOAD_DEPTH = 12
MAX_PAYLOAD_BYTES = 1_048_576
MAX_PAYLOAD_KEYS = 256
MAX_PAYLOAD_ITEMS = 1000
MAX_TEXT_LENGTH = 4096
SENSITIVE_FIELDS: frozenset[str] = frozenset(
    {
        "password",
        "passwd",
        "secret",
        "token",
        "api_key",
        "apikey",
        "authorization",
        "cookie",
        "session",
        "credential",
        "private_key",
        "access_key",
        "refresh_token",
    }
)

CODE_INVALID_ID = "invalid_id"
CODE_INVALID_KIND = "invalid_kind"
CODE_INVALID_TOPIC = "invalid_topic"
CODE_INVALID_VERSION = "invalid_version"
CODE_INVALID_SEVERITY = "invalid_severity"
CODE_INVALID_CHECKSUM = "invalid_checksum"
CODE_INVALID_TYPE = "invalid_type"
CODE_INVALID_VALUE = "invalid_value"
CODE_MISSING_FIELD = "missing_field"
CODE_UNKNOWN_FIELD = "unknown_field"
CODE_TOO_DEEP = "too_deep"
CODE_TOO_LARGE = "too_large"
CODE_TOO_LONG = "too_long"
CODE_TOO_MANY = "too_many"
CODE_CYCLIC = "cyclic_reference"
CODE_REDACTED = "redacted_field"


@dataclass(frozen=True, slots=True)
class RedactionRule:
    """A deterministic rule for masking sensitive data in stored records."""

    field_pattern: str
    replacement: str = "[REDACTED]"
    value_pattern: str = ""

    def __post_init__(self) -> None:
        if not self.field_pattern:
            raise ValueError("Redaction field pattern cannot be blank")
        if not self.replacement:
            raise ValueError("Redaction replacement cannot be blank")
        for pattern in (self.field_pattern, self.value_pattern):
            try:
                re.compile(pattern, re.IGNORECASE)
            except re.error as error:
                raise ValueError(f"Invalid redaction pattern: {pattern}") from error

    def matches_field(self, name: str) -> bool:
        """Return whether the rule applies to a field name."""
        return re.search(self.field_pattern, name, re.IGNORECASE) is not None

    def matches_value(self, value: str) -> bool:
        """Return whether the rule applies to a string value."""
        return (
            bool(self.value_pattern)
            and re.search(
                self.value_pattern,
                value,
                re.IGNORECASE,
            )
            is not None
        )

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {
            "field_pattern": self.field_pattern,
            "replacement": self.replacement,
            "value_pattern": self.value_pattern,
        }


DEFAULT_REDACTIONS: tuple[RedactionRule, ...] = (
    RedactionRule(field_pattern=r"(?i)(password|passwd|secret|token|credential)"),
    RedactionRule(field_pattern=r"(?i)(api_?key|access_?key|private_?key)"),
    RedactionRule(field_pattern=r"(?i)(authorization|cookie|session)"),
    RedactionRule(
        field_pattern=r"^$",
        value_pattern=r"(?i)(bearer\s+\S+|akia[0-9a-z]{16})",
    ),
)


@dataclass(slots=True)
class ValidationReport:
    """An accumulator of validation issues with convenient severity views."""

    _issues: list[ValidationIssue] = field(default_factory=list)

    @classmethod
    def of(cls, issues: Iterable[ValidationIssue]) -> ValidationReport:
        """Build a report from a sequence of issues."""
        return cls(_issues=list(issues))

    @property
    def issues(self) -> tuple[ValidationIssue, ...]:
        """Return the recorded issues in insertion order."""
        return tuple(self._issues)

    @property
    def ok(self) -> bool:
        """Return whether no issues were recorded."""
        return not self._issues

    @property
    def errors(self) -> tuple[ValidationIssue, ...]:
        """Return issues coded as errors."""
        return tuple(
            issue for issue in self._issues if issue.code not in {"warning", "redacted_field"}
        )

    @property
    def warnings(self) -> tuple[ValidationIssue, ...]:
        """Return issues coded as warnings."""
        return tuple(issue for issue in self._issues if issue.code in {"warning", "redacted_field"})

    def add(self, issue: ValidationIssue) -> ValidationReport:
        """Append one issue and return this report."""
        self._issues.append(issue)
        return self

    def error(self, code: str, message: str, path: str = "") -> ValidationReport:
        """Append an error issue."""
        return self.add(ValidationIssue(code=code, message=message, path=path))

    def warning(self, message: str, path: str = "") -> ValidationReport:
        """Append a warning issue."""
        return self.add(ValidationIssue(code="warning", message=message, path=path))

    def check(self, condition: bool, code: str, message: str, path: str = "") -> bool:
        """Append an issue when a condition fails and return the condition."""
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

    def as_error(self, code: str = "validation_failed") -> ApiError:
        """Convert the report into an API error body."""
        message = self._issues[0].message if self._issues else "Validation failed"
        return ApiError(
            code=code,
            message=message,
            details={"issues": [issue.as_dict() for issue in self._issues]},
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "ok": self.ok,
            "errors": len(self.errors),
            "warnings": len(self.warnings),
            "issues": [issue.as_dict() for issue in self._issues],
        }


def issue(code: str, message: str, path: str = "") -> ValidationIssue:
    """Build one validation issue."""
    return ValidationIssue(code=code, message=message, path=path)


def validate_id_value(raw: object, path: str = "id") -> tuple[ValidationIssue, ...]:
    """Validate an identifier without raising."""
    if not isinstance(raw, str):
        return (issue(CODE_INVALID_TYPE, "Identifier must be a string", path),)
    if not raw or len(raw) > MAX_ID_LENGTH:
        return (issue(CODE_INVALID_ID, f"Identifier must be 1-{MAX_ID_LENGTH} characters", path),)
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9._-]*$", raw):
        return (issue(CODE_INVALID_ID, "Identifier contains unsupported characters", path),)
    return ()


def validate_entity_id_value(raw: object, path: str = "id") -> tuple[ValidationIssue, ...]:
    """Validate a typed ``kind:value`` identifier."""
    if isinstance(raw, EntityId):
        return ()
    if not isinstance(raw, str) or ":" not in raw:
        return (issue(CODE_INVALID_ID, "Entity id must use 'kind:value' form", path),)
    kind_text, value_text = raw.split(":", 1)
    result: list[ValidationIssue] = []
    try:
        EntityKind.parse(kind_text)
    except ValueError:
        result.append(issue(CODE_INVALID_KIND, f"Unknown entity kind: {kind_text}", f"{path}.kind"))
    result.extend(validate_id_value(value_text, f"{path}.value"))
    return tuple(result)


def validate_entity_kind(raw: object, path: str = "kind") -> tuple[ValidationIssue, ...]:
    """Validate an entity kind value."""
    if isinstance(raw, EntityKind):
        return ()
    if not isinstance(raw, str):
        return (issue(CODE_INVALID_TYPE, "Entity kind must be a string", path),)
    try:
        EntityKind.parse(raw)
    except ValueError:
        return (issue(CODE_INVALID_KIND, f"Unknown entity kind: {raw}", path),)
    return ()


def validate_event_kind(raw: object, path: str = "kind") -> tuple[ValidationIssue, ...]:
    """Validate an event kind value."""
    if isinstance(raw, EventKind):
        return ()
    if not isinstance(raw, str):
        return (issue(CODE_INVALID_TYPE, "Event kind must be a string", path),)
    try:
        EventKind.parse(raw)
    except ValueError:
        return (issue(CODE_INVALID_KIND, f"Unknown event kind: {raw}", path),)
    return ()


def validate_severity(raw: object, path: str = "severity") -> tuple[ValidationIssue, ...]:
    """Validate a severity value."""
    if isinstance(raw, Severity):
        return ()
    if not isinstance(raw, str):
        return (issue(CODE_INVALID_TYPE, "Severity must be a string", path),)
    try:
        Severity.parse(raw)
    except ValueError:
        return (issue(CODE_INVALID_SEVERITY, f"Unknown severity: {raw}", path),)
    return ()


def validate_topic_value(raw: object, path: str = "topic") -> tuple[ValidationIssue, ...]:
    """Validate and normalize an event topic."""
    if not isinstance(raw, str):
        return (issue(CODE_INVALID_TYPE, "Topic must be a string", path),)
    if not raw.strip():
        return (issue(CODE_INVALID_TOPIC, "Topic cannot be blank", path),)
    if len(raw.strip()) > MAX_TOPIC_LENGTH:
        return (issue(CODE_TOO_LONG, f"Topic exceeds {MAX_TOPIC_LENGTH} characters", path),)
    try:
        canonical_topic(raw)
    except ValueError as error:
        return (issue(CODE_INVALID_TOPIC, str(error), path),)
    return ()


def validate_version_value(raw: object, path: str = "version") -> tuple[ValidationIssue, ...]:
    """Validate a schema version value."""
    if isinstance(raw, SchemaVersion):
        return ()
    if not isinstance(raw, (str, int)) or isinstance(raw, bool):
        return (issue(CODE_INVALID_TYPE, "Version must be a string or integer", path),)
    try:
        parse_version(raw)
    except ValueError:
        return (issue(CODE_INVALID_VERSION, f"Unsupported version: {raw}", path),)
    return ()


def validate_capability_values(raw: object, path: str = "requires") -> tuple[ValidationIssue, ...]:
    """Validate a sequence of capability names."""
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        return (issue(CODE_INVALID_TYPE, "Capabilities must be a sequence", path),)
    issues: list[ValidationIssue] = []
    for position, entry in enumerate(raw):
        if isinstance(entry, Capability):
            continue
        if not isinstance(entry, str):
            issues.append(
                issue(CODE_INVALID_TYPE, "Capability must be text", f"{path}[{position}]")
            )
            continue
        try:
            Capability.parse(entry)
        except ValueError:
            issues.append(
                issue(
                    CODE_INVALID_VALUE,
                    f"Unknown capability: {entry}",
                    f"{path}[{position}]",
                )
            )
    return tuple(issues)


def compute_checksum(value: object) -> str:
    """Return a deterministic checksum for any supported value."""
    import hashlib

    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def verify_checksum(value: object, checksum: object) -> bool:
    """Compare a checksum in constant time-independent form."""
    if not isinstance(checksum, str) or len(checksum) != 64:
        return False
    expected = compute_checksum(value)
    return all(left == right for left, right in zip(expected, checksum, strict=False))


def validate_checksum(
    value: object,
    checksum: object,
    path: str = "checksum",
) -> tuple[ValidationIssue, ...]:
    """Validate that a checksum matches a value."""
    if not isinstance(checksum, str) or not re.match(r"^[0-9a-f]{64}$", checksum):
        return (issue(CODE_INVALID_CHECKSUM, "Checksum must be 64 lowercase hex characters", path),)
    if not verify_checksum(value, checksum):
        return (issue(CODE_INVALID_CHECKSUM, "Checksum does not match document body", path),)
    return ()


def validate_payload(
    value: object,
    *,
    path: str = "$",
    depth: int = 0,
    strict_scalars: bool = True,
    seen: set[int] | None = None,
) -> ValidationReport:
    """Recursively validate a JSON-like payload for storage."""
    report = ValidationReport()
    ancestors = set() if seen is None else seen
    if depth > MAX_PAYLOAD_DEPTH:
        return report.error(CODE_TOO_DEEP, f"Payload exceeds depth {MAX_PAYLOAD_DEPTH}", path)
    if isinstance(value, (str, bytes, int, bool)) or value is None:
        if isinstance(value, str) and len(value) > MAX_TEXT_LENGTH:
            report.error(CODE_TOO_LONG, f"Text exceeds {MAX_TEXT_LENGTH} characters", path)
        return report
    if isinstance(value, float):
        if strict_scalars and not math.isfinite(value):
            report.error(CODE_INVALID_VALUE, "Float values must be finite", path)
        return report
    if isinstance(value, Mapping):
        if id(value) in ancestors:
            return report.error(CODE_CYCLIC, "Payload contains a cycle", path)
        ancestors.add(id(value))
        if len(value) > MAX_PAYLOAD_KEYS:
            report.error(CODE_TOO_MANY, f"Mapping exceeds {MAX_PAYLOAD_KEYS} keys", path)
        for key, entry in value.items():
            if not isinstance(key, str) or not key:
                report.error(CODE_INVALID_TYPE, "Mapping keys must be non-empty strings", path)
                continue
            if len(key) > MAX_TITLE_LENGTH:
                report.error(CODE_TOO_LONG, "Mapping key is too long", path)
            child_path = f"{path}.{key}" if path else key
            if _is_sensitive(key) and isinstance(entry, str) and entry:
                report.warning("Sensitive field should be redacted", child_path)
            report.merge(
                validate_payload(
                    entry,
                    path=child_path,
                    depth=depth + 1,
                    strict_scalars=strict_scalars,
                    seen=ancestors,
                )
            )
        ancestors.discard(id(value))
        return report
    if isinstance(value, (list, tuple)):
        if id(value) in ancestors:
            return report.error(CODE_CYCLIC, "Payload contains a cycle", path)
        ancestors.add(id(value))
        if len(value) > MAX_PAYLOAD_ITEMS:
            report.error(CODE_TOO_MANY, f"Sequence exceeds {MAX_PAYLOAD_ITEMS} items", path)
        for position, entry in enumerate(value):
            report.merge(
                validate_payload(
                    entry,
                    path=f"{path}[{position}]",
                    depth=depth + 1,
                    strict_scalars=strict_scalars,
                    seen=ancestors,
                )
            )
        ancestors.discard(id(value))
        return report
    return report.error(
        CODE_INVALID_TYPE,
        f"Unsupported payload type: {type(value).__name__}",
        path,
    )


def validate_payload_size(value: object, path: str = "body") -> ValidationReport:
    """Validate the serialized size of a payload."""
    report = ValidationReport()
    try:
        size = len(canonical_json(value).encode("utf-8"))
    except (TypeError, ValueError) as error:
        return report.error(CODE_INVALID_TYPE, f"Payload is not serializable: {error}", path)
    if size > MAX_PAYLOAD_BYTES:
        report.error(CODE_TOO_LARGE, f"Payload exceeds {MAX_PAYLOAD_BYTES} bytes", path)
    return report


def _is_sensitive(name: str) -> bool:
    """Return whether a field name is considered sensitive."""
    lowered = name.casefold()
    return any(token in lowered for token in SENSITIVE_FIELDS)


def redact_value(
    value: object,
    rules: Iterable[RedactionRule] = DEFAULT_REDACTIONS,
) -> object:
    """Return a deep copy of a value with sensitive content masked."""
    active = tuple(rules)
    return _redact(value, active)


def _redact(value: object, rules: tuple[RedactionRule, ...]) -> object:
    """Recursively apply redaction rules."""
    if isinstance(value, Mapping):
        result: dict[str, object] = {}
        for key, entry in value.items():
            name = str(key)
            rule = next((item for item in rules if item.matches_field(name)), None)
            if rule is not None:
                result[name] = rule.replacement
            else:
                result[name] = _redact(entry, rules)
        return result
    if isinstance(value, (list, tuple)):
        return [_redact(entry, rules) for entry in value]
    if isinstance(value, str):
        for rule in rules:
            if rule.matches_value(value):
                return rule.replacement
        return value
    return value


def redact_fields(
    fields: Mapping[str, object],
    rules: Iterable[RedactionRule] = DEFAULT_REDACTIONS,
) -> dict[str, object]:
    """Return a redacted copy of an event field mapping."""
    rendered = redact_value(dict(fields), rules)
    if not isinstance(rendered, dict):
        return {}
    return rendered


def validate_redaction_rules(raw: object, path: str = "rules") -> ValidationReport:
    """Validate a collection of redaction rule definitions."""
    report = ValidationReport()
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        return report.error(CODE_INVALID_TYPE, "Redaction rules must be a sequence", path)
    for position, entry in enumerate(raw):
        child_path = f"{path}[{position}]"
        if not isinstance(entry, Mapping):
            report.error(CODE_INVALID_TYPE, "Rule must be a mapping", child_path)
            continue
        pattern = entry.get("field_pattern")
        if not isinstance(pattern, str) or not pattern:
            report.error(
                CODE_MISSING_FIELD,
                "Rule requires field_pattern",
                f"{child_path}.field_pattern",
            )
            continue
        try:
            RedactionRule(
                field_pattern=pattern,
                replacement=str(entry.get("replacement", "[REDACTED]")),
                value_pattern=str(entry.get("value_pattern", "")),
            )
        except ValueError as error:
            report.error(CODE_INVALID_VALUE, str(error), child_path)
    return report


def validate_preference_payload(raw: object, path: str = "preferences") -> ValidationReport:
    """Validate a preference update payload with partial semantics."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Preferences must be a mapping", path)
    known = {"theme", "density", "motion", "locale", "reduced_motion"}
    for key in raw:
        if key not in known:
            report.error(CODE_UNKNOWN_FIELD, f"Unknown preference: {key}", f"{path}.{key}")
    try:
        candidate = {
            "theme": raw.get("theme", "dark"),
            "density": raw.get("density", "comfortable"),
            "motion": raw.get("motion", "normal"),
            "locale": raw.get("locale", "en"),
            "reduced_motion": raw.get("reduced_motion", False),
        }
        Preference.from_dict(candidate)
    except (ValueError, TypeError) as error:
        report.error(CODE_INVALID_VALUE, str(error), path)
    return report


def validate_entity_payload(raw: object, path: str = "entity") -> ValidationReport:
    """Validate an entity write payload."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Entity must be a mapping", path)
    required = {"id", "title"}
    for name in sorted(required - set(raw)):
        report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}")
    allowed = {"id", "title", "kind", "summary", "tags", "metadata", "revision"}
    for key in sorted(set(raw) - allowed):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown entity field: {key}", f"{path}.{key}")
    if "id" in raw:
        report.extend(validate_entity_id_value(raw["id"], f"{path}.id"))
    if "kind" in raw:
        report.extend(validate_entity_kind(raw["kind"], f"{path}.kind"))
    title = raw.get("title")
    if title is not None:
        if not isinstance(title, str) or not title.strip():
            report.error(CODE_INVALID_VALUE, "Title cannot be blank", f"{path}.title")
        elif len(title) > MAX_TITLE_LENGTH:
            report.error(
                CODE_TOO_LONG,
                f"Title exceeds {MAX_TITLE_LENGTH} characters",
                f"{path}.title",
            )
    if "fields" in raw:
        report.error(CODE_UNKNOWN_FIELD, "Entity payload does not accept fields", f"{path}.fields")
    return report


def validate_event_payload(raw: object, path: str = "event") -> ValidationReport:
    """Validate an event append payload."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Event must be a mapping", path)
    for name in ("kind", "topic", "severity"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}")
    if "kind" in raw:
        report.extend(validate_event_kind(raw["kind"], f"{path}.kind"))
    if "topic" in raw:
        report.extend(validate_topic_value(raw["topic"], f"{path}.topic"))
    if "severity" in raw:
        report.extend(validate_severity(raw["severity"], f"{path}.severity"))
    if "entity" in raw and raw["entity"] is not None:
        report.extend(validate_entity_id_value(raw["entity"], f"{path}.entity"))
    field_values = raw.get("fields", {})
    if not isinstance(field_values, Mapping):
        report.error(CODE_INVALID_TYPE, "Event fields must be a mapping", f"{path}.fields")
    elif len(field_values) > MAX_FIELD_KEYS:
        report.error(
            CODE_TOO_MANY,
            f"Event supports at most {MAX_FIELD_KEYS} fields",
            f"{path}.fields",
        )
    else:
        report.merge(validate_payload(dict(field_values), path=f"{path}.fields"))
    return report


def validate_command_payload(raw: object, path: str = "command") -> ValidationReport:
    """Validate a command registration payload."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Command must be a mapping", path)
    for name in ("id", "title", "category", "summary"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}")
    report.extend(validate_id_value(raw.get("id"), f"{path}.id"))
    for name in ("title", "category", "summary"):
        value = raw.get(name)
        if value is not None and (not isinstance(value, str) or not value.strip()):
            report.error(CODE_INVALID_VALUE, f"{name} cannot be blank", f"{path}.{name}")
    if "requires" in raw:
        report.extend(validate_capability_values(raw["requires"], f"{path}.requires"))
    if "priority" in raw:
        priority = raw["priority"]
        if not isinstance(priority, int) or isinstance(priority, bool):
            report.error(CODE_INVALID_TYPE, "Priority must be an integer", f"{path}.priority")
    return report


def validate_snapshot_payload(raw: object, path: str = "snapshot") -> ValidationReport:
    """Validate a foundation snapshot before restore."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Snapshot must be a mapping", path)
    for name in ("version", "entities", "documents", "preferences", "events"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing snapshot section: {name}", f"{path}.{name}")
    if "version" in raw:
        report.extend(validate_version_value(raw["version"], f"{path}.version"))
    for name in ("entities", "documents", "events"):
        if name in raw and not isinstance(raw[name], (list, tuple, Mapping)):
            report.error(
                CODE_INVALID_TYPE,
                f"{name} must be a sequence or mapping",
                f"{path}.{name}",
            )
    if "preferences" in raw:
        report.merge(validate_preference_payload(raw["preferences"], f"{path}.preferences"))
    return report


def first_issue_code(issues: Iterable[ValidationIssue]) -> str:
    """Return the code of the first issue, if present."""
    for entry in issues:
        return entry.code
    return ""


def join_paths(*parts: str) -> str:
    """Join path segments into a stable dotted path."""
    return ".".join(part for part in parts if part)
