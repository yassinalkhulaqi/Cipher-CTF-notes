"""Structured validation for capture inbox payloads.

Every validator is deterministic and reports machine-readable
:class:`ValidationIssue` values with stable codes and dotted paths instead of
raising from deep helpers. The service converts a failed report into a domain
error, and the API adapter converts that into an error envelope.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from redscribe.v6.capture_inbox.types import (
    MAX_BATCH,
    MAX_REASON_LENGTH,
    MAX_TAGS,
    MAX_TEXT_LENGTH,
    ApiError,
    CaptureKind,
    TriageAction,
    TriageState,
    ValidationIssue,
    normalize_tag,
)

CODE_INVALID_TYPE = "invalid_type"
CODE_INVALID_VALUE = "invalid_value"
CODE_MISSING_FIELD = "missing_field"
CODE_UNKNOWN_FIELD = "unknown_field"
CODE_TOO_LONG = "too_long"
CODE_TOO_MANY = "too_many"
CODE_EMPTY_TEXT = "empty_text"
CODE_INVALID_KIND = "invalid_kind"
CODE_INVALID_STATE = "invalid_state"
CODE_INVALID_ACTION = "invalid_action"
CODE_INVALID_TAG = "invalid_tag"
CODE_INVALID_FINGERPRINT = "invalid_fingerprint"
CODE_INVALID_SEQUENCE = "invalid_sequence"
CODE_INVALID_TEMPLATE = "invalid_template"
CODE_INVALID_ID = "invalid_id"
CODE_INVALID_CHECKSUM = "invalid_checksum"
CODE_INVALID_SNAPSHOT = "invalid_snapshot"
CODE_INVALID_REASON = "invalid_reason"
CODE_BATCH_EMPTY = "batch_empty"
CODE_BATCH_TOO_LARGE = "batch_too_large"
CODE_UNKNOWN_PLACEHOLDER = "unknown_placeholder"

_ITEM_ID = re.compile(r"^[a-z]+-[0-9]{6}$")
_FINGERPRINT = re.compile(r"^[0-9a-f]{64}$")


@dataclass(slots=True)
class ValidationReport:
    """An accumulator of validation issues with convenient views."""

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

    def add(self, entry: ValidationIssue) -> ValidationReport:
        """Append one issue and return this report."""
        self._issues.append(entry)
        return self

    def error(self, code: str, message: str, path: str = "") -> ValidationReport:
        """Append an error issue."""
        return self.add(ValidationIssue(code=code, message=message, path=path))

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

    def codes(self) -> tuple[str, ...]:
        """Return every recorded issue code."""
        return tuple(entry.code for entry in self._issues)

    def as_error(self, code: str = "validation_failed") -> ApiError:
        """Convert the report into an API error body."""
        first = self.first()
        return ApiError(
            code=code,
            message=first.message if first is not None else "Validation failed",
            details={"issues": [entry.as_dict() for entry in self._issues]},
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"ok": self.ok, "issues": [entry.as_dict() for entry in self._issues]}


def issue(code: str, message: str, path: str = "") -> ValidationIssue:
    """Build one validation issue."""
    return ValidationIssue(code=code, message=message, path=path)


def validate_capture_text(raw: object, path: str = "text") -> ValidationReport:
    """Validate raw capture text before parsing."""
    report = ValidationReport()
    if not isinstance(raw, str):
        return report.error(CODE_INVALID_TYPE, "Capture text must be a string", path)
    if not raw.strip():
        return report.error(CODE_EMPTY_TEXT, "Capture text cannot be blank", path)
    if len(raw) > MAX_TEXT_LENGTH:
        report.error(CODE_TOO_LONG, f"Capture text exceeds {MAX_TEXT_LENGTH} characters", path)
    return report


def validate_kind_value(raw: object, path: str = "kind") -> ValidationReport:
    """Validate a capture kind value."""
    report = ValidationReport()
    if isinstance(raw, CaptureKind):
        return report
    if not isinstance(raw, str):
        return report.error(CODE_INVALID_TYPE, "Capture kind must be a string", path)
    try:
        CaptureKind.parse(raw)
    except ValueError:
        report.error(CODE_INVALID_KIND, f"Unknown capture kind: {raw}", path)
    return report


def validate_state_value(raw: object, path: str = "state") -> ValidationReport:
    """Validate a triage state value."""
    report = ValidationReport()
    if isinstance(raw, TriageState):
        return report
    if not isinstance(raw, str):
        return report.error(CODE_INVALID_TYPE, "Triage state must be a string", path)
    try:
        TriageState.parse(raw)
    except ValueError:
        report.error(CODE_INVALID_STATE, f"Unknown triage state: {raw}", path)
    return report


def validate_action_value(raw: object, path: str = "action") -> ValidationReport:
    """Validate a triage action value."""
    report = ValidationReport()
    if isinstance(raw, TriageAction):
        return report
    if not isinstance(raw, str):
        return report.error(CODE_INVALID_TYPE, "Triage action must be a string", path)
    try:
        TriageAction.parse(raw)
    except ValueError:
        report.error(CODE_INVALID_ACTION, f"Unknown triage action: {raw}", path)
    return report


def validate_tag_value(raw: object, path: str = "tag") -> ValidationReport:
    """Validate one tag."""
    report = ValidationReport()
    if not isinstance(raw, str):
        return report.error(CODE_INVALID_TYPE, "Tag must be a string", path)
    try:
        normalize_tag(raw)
    except ValueError as error:
        report.error(CODE_INVALID_TAG, str(error), path)
    return report


def validate_tags(raw: object, path: str = "tags") -> ValidationReport:
    """Validate a sequence of tags."""
    report = ValidationReport()
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        return report.error(CODE_INVALID_TYPE, "Tags must be a sequence", path)
    if len(raw) > MAX_TAGS:
        report.error(CODE_TOO_MANY, f"At most {MAX_TAGS} tags are supported", path)
    for position, entry in enumerate(raw):
        report.merge(validate_tag_value(entry, f"{path}[{position}]"))
    return report


def validate_fingerprint_value(raw: object, path: str = "fingerprint") -> ValidationReport:
    """Validate a fingerprint digest."""
    report = ValidationReport()
    if not isinstance(raw, str):
        return report.error(CODE_INVALID_TYPE, "Fingerprint must be a string", path)
    if not _FINGERPRINT.match(raw):
        report.error(CODE_INVALID_FINGERPRINT, "Fingerprint must be 64 lowercase hex", path)
    return report


def validate_reason_value(raw: object, path: str = "reason") -> ValidationReport:
    """Validate an optional triage reason."""
    report = ValidationReport()
    if raw is None:
        return report
    if not isinstance(raw, str):
        return report.error(CODE_INVALID_TYPE, "Reason must be a string", path)
    if len(raw) > MAX_REASON_LENGTH:
        report.error(CODE_INVALID_REASON, f"Reason exceeds {MAX_REASON_LENGTH} characters", path)
    return report


def validate_item_id_value(raw: object, path: str = "id") -> ValidationReport:
    """Validate an inbox item identifier."""
    report = ValidationReport()
    if not isinstance(raw, str):
        return report.error(CODE_INVALID_TYPE, "Item id must be a string", path)
    if not _ITEM_ID.match(raw):
        report.error(CODE_INVALID_ID, "Item id must look like 'cap-000001'", path)
    return report


def validate_item_payload(raw: object, path: str = "item") -> ValidationReport:
    """Validate a stored item payload, for example during a restore."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Item must be a mapping", path)
    for name in ("id", "kind", "text", "sequence"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}")
    allowed = {
        "id",
        "kind",
        "text",
        "sequence",
        "score",
        "confidence",
        "fingerprint",
        "state",
        "source",
        "tags",
        "evidence",
        "metadata",
        "revision",
        "snooze_count",
    }
    for key in sorted(set(raw) - allowed):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown item field: {key}", f"{path}.{key}")
    if "id" in raw:
        report.merge(validate_item_id_value(raw["id"], f"{path}.id"))
    if "kind" in raw:
        report.merge(validate_kind_value(raw["kind"], f"{path}.kind"))
    if "state" in raw:
        report.merge(validate_state_value(raw["state"], f"{path}.state"))
    text = raw.get("text")
    if text is not None:
        if not isinstance(text, str) or not text.strip():
            report.error(CODE_EMPTY_TEXT, "Item text cannot be blank", f"{path}.text")
        elif len(text) > MAX_TEXT_LENGTH:
            report.error(CODE_TOO_LONG, "Item text is too long", f"{path}.text")
    sequence = raw.get("sequence")
    if sequence is not None and (
        not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 1
    ):
        report.error(
            CODE_INVALID_SEQUENCE, "Sequence must be a positive integer", f"{path}.sequence"
        )
    score = raw.get("score")
    if score is not None and (
        not isinstance(score, int) or isinstance(score, bool) or not 0 <= score <= 100
    ):
        report.error(CODE_INVALID_VALUE, "Score must be 0-100", f"{path}.score")
    if raw.get("fingerprint"):
        report.merge(validate_fingerprint_value(raw["fingerprint"], f"{path}.fingerprint"))
    if "tags" in raw:
        report.merge(validate_tags(raw["tags"], f"{path}.tags"))
    metadata = raw.get("metadata")
    if metadata is not None:
        if not isinstance(metadata, Mapping):
            report.error(CODE_INVALID_TYPE, "Metadata must be a mapping", f"{path}.metadata")
        else:
            for key, value in metadata.items():
                if not isinstance(key, str) or not isinstance(value, str):
                    report.error(
                        CODE_INVALID_TYPE,
                        "Metadata keys and values must be strings",
                        f"{path}.metadata.{key}",
                    )
    revision = raw.get("revision")
    if revision is not None and (
        not isinstance(revision, int) or isinstance(revision, bool) or revision < 1
    ):
        report.error(CODE_INVALID_VALUE, "Revision must be a positive integer", f"{path}.revision")
    return report


def validate_template_payload(raw: object, path: str = "template") -> ValidationReport:
    """Validate a note-template definition."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Template must be a mapping", path)
    for name in ("id", "name", "title", "sections"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}")
    sections = raw.get("sections")
    if sections is not None:
        if isinstance(sections, (str, bytes)) or not isinstance(sections, Sequence):
            report.error(CODE_INVALID_TYPE, "Sections must be a sequence", f"{path}.sections")
        elif not sections:
            report.error(CODE_INVALID_VALUE, "Template needs a section", f"{path}.sections")
        else:
            for position, entry in enumerate(sections):
                child = f"{path}.sections[{position}]"
                if not isinstance(entry, Mapping):
                    report.error(CODE_INVALID_TYPE, "Section must be a mapping", child)
                    continue
                if not isinstance(entry.get("label"), str) or not entry.get("label"):
                    report.error(CODE_MISSING_FIELD, "Missing label", f"{child}.label")
                if not isinstance(entry.get("field"), str) or not entry.get("field"):
                    report.error(CODE_MISSING_FIELD, "Missing field", f"{child}.field")
    if raw.get("kind") is not None:
        report.merge(validate_kind_value(raw["kind"], f"{path}.kind"))
    if "tags" in raw:
        report.merge(validate_tags(raw["tags"], f"{path}.tags"))
    try:
        from redscribe.v6.capture_inbox.templates import template_from_payload

        template_from_payload(raw)
    except (ImportError, KeyError, TypeError, ValueError) as error:
        report.error(CODE_INVALID_TEMPLATE, f"Invalid template: {error}", path)
    return report


def validate_batch_ids(raw: object, path: str = "ids") -> ValidationReport:
    """Validate the identifier list of a batch triage request."""
    report = ValidationReport()
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        return report.error(CODE_INVALID_TYPE, "Batch ids must be a sequence", path)
    if not raw:
        return report.error(CODE_BATCH_EMPTY, "Batch requires at least one item id", path)
    if len(raw) > MAX_BATCH:
        report.error(CODE_BATCH_TOO_LARGE, f"Batch supports at most {MAX_BATCH} ids", path)
    seen: set[str] = set()
    for position, entry in enumerate(raw):
        child = f"{path}[{position}]"
        if not isinstance(entry, str):
            report.error(CODE_INVALID_TYPE, "Batch id must be a string", child)
            continue
        if entry in seen:
            report.error(CODE_INVALID_VALUE, f"Duplicate batch id: {entry}", child)
        seen.add(entry)
        report.merge(validate_item_id_value(entry, child))
    return report


def validate_audit_entry(raw: object, path: str = "audit") -> ValidationReport:
    """Validate an audit-trail entry payload."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Audit entry must be a mapping", path)
    for name in ("sequence", "action"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}")
    sequence = raw.get("sequence")
    if sequence is not None and (
        not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 1
    ):
        report.error(CODE_INVALID_SEQUENCE, "Audit sequence must be positive", f"{path}.sequence")
    if "from_state" in raw and raw["from_state"] is not None:
        report.merge(validate_state_value(raw["from_state"], f"{path}.from_state"))
    if "to_state" in raw and raw["to_state"] is not None:
        report.merge(validate_state_value(raw["to_state"], f"{path}.to_state"))
    if "reason" in raw:
        report.merge(validate_reason_value(raw["reason"], f"{path}.reason"))
    return report


def validate_snapshot_payload(raw: object, path: str = "snapshot") -> ValidationReport:
    """Validate an inbox snapshot before restore."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Snapshot must be a mapping", path)
    for name in ("sequence", "items", "duplicates", "audit"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing snapshot section: {name}", f"{path}.{name}")
    sequence = raw.get("sequence")
    if sequence is not None and (
        not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 0
    ):
        report.error(
            CODE_INVALID_SEQUENCE, "Snapshot sequence must be non-negative", f"{path}.sequence"
        )
    items = raw.get("items")
    if items is not None:
        if isinstance(items, (str, bytes)) or not isinstance(items, Sequence):
            report.error(CODE_INVALID_TYPE, "Snapshot items must be a sequence", f"{path}.items")
        else:
            for position, entry in enumerate(items):
                report.merge(validate_item_payload(entry, f"{path}.items[{position}]"))
    duplicates = raw.get("duplicates")
    if duplicates is not None and (
        isinstance(duplicates, (str, bytes)) or not isinstance(duplicates, Sequence)
    ):
        report.error(
            CODE_INVALID_TYPE, "Snapshot duplicates must be a sequence", f"{path}.duplicates"
        )
    audit = raw.get("audit")
    if audit is not None:
        if not isinstance(audit, Mapping):
            report.error(CODE_INVALID_TYPE, "Snapshot audit must be a mapping", f"{path}.audit")
        else:
            entries = audit.get("entries", ())
            if isinstance(entries, (str, bytes)) or not isinstance(entries, Sequence):
                report.error(CODE_INVALID_TYPE, "Audit entries must be a sequence", f"{path}.audit")
            else:
                for position, entry in enumerate(entries):
                    report.merge(validate_audit_entry(entry, f"{path}.audit[{position}]"))
    return report


def first_issue_code(issues: Iterable[ValidationIssue]) -> str:
    """Return the code of the first issue, if present."""
    for entry in issues:
        return entry.code
    return ""
