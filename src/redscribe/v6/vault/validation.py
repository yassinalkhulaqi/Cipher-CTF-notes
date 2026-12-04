from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .types import (
    MAX_DOCUMENT_BYTES,
    MAX_ID_VALUE_LENGTH,
    MAX_NOTE_LENGTH,
    MAX_SNAPSHOT_LABEL_LENGTH,
    MAX_TAG_LENGTH,
    MAX_TAGS,
    MAX_TITLE_LENGTH,
    DocumentId,
    RetentionPolicy,
    is_safe_relative_path,
    normalize_tags,
    validate_kind,
)


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    field: str
    code: str
    message: str
    severity: str = "error"

    def as_dict(self) -> dict[str, str]:
        return {
            "field": self.field,
            "code": self.code,
            "message": self.message,
            "severity": self.severity,
        }


@dataclass(slots=True)
class ValidationReport:
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(issue.severity in {"error", "critical"} for issue in self.issues)

    @property
    def errors(self) -> list[ValidationIssue]:
        return [issue for issue in self.issues if issue.severity in {"error", "critical"}]

    @property
    def warnings(self) -> list[ValidationIssue]:
        return [issue for issue in self.issues if issue.severity == "warning"]

    def add(self, field: str, code: str, message: str, severity: str = "error") -> None:
        self.issues.append(
            ValidationIssue(field=field, code=code, message=message, severity=severity)
        )

    def extend(self, other: ValidationReport) -> None:
        self.issues.extend(other.issues)

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "issues": [issue.as_dict() for issue in self.issues],
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
        }


def validate_path(path: object, *, field: str = "path") -> ValidationReport:
    report = ValidationReport()
    if not isinstance(path, str):
        report.add(field, "type", "path must be a string")
        return report
    if not path.strip():
        report.add(field, "empty", "path must not be empty")
        return report
    if "\\" in path:
        report.add(field, "separator", "backslashes are not allowed in paths", severity="warning")
    if not is_safe_relative_path(path):
        report.add(field, "traversal", "path traversal or invalid path detected")
    if path.startswith("/"):
        report.add(field, "absolute", "absolute paths are not allowed")
    return report


def validate_document_id(kind: str, value: object) -> ValidationReport:
    report = ValidationReport()
    try:
        validate_kind(kind)
    except Exception as exc:
        report.add("kind", "invalid_kind", str(exc))
    if not isinstance(value, str):
        report.add("value", "type", "document id value must be a string")
        return report
    stripped = value.strip()
    if not stripped:
        report.add("value", "empty", "document id value must not be empty")
        return report
    if len(stripped) > MAX_ID_VALUE_LENGTH:
        report.add("value", "too_long", f"document id exceeds {MAX_ID_VALUE_LENGTH}")
    for char in stripped:
        if not (char.isalnum() or char in {"-", "_", ".", ":"}):
            report.add("value", "invalid_char", f"invalid id character: {char!r}")
            break
    if report.ok:
        try:
            DocumentId.parse(f"{kind.strip().lower()}:{stripped}")
        except Exception as exc:
            report.add("id", "invalid", str(exc))
    return report


def validate_title(title: object) -> ValidationReport:
    report = ValidationReport()
    if not isinstance(title, str):
        report.add("title", "type", "title must be a string")
        return report
    stripped = title.strip()
    if not stripped:
        report.add("title", "empty", "title must not be empty")
    if len(stripped) > MAX_TITLE_LENGTH:
        report.add("title", "too_long", f"title exceeds {MAX_TITLE_LENGTH}")
    return report


def validate_body(body: object) -> ValidationReport:
    report = ValidationReport()
    if not isinstance(body, str):
        report.add("body", "type", "body must be a string")
        return report
    size = len(body.encode("utf-8"))
    if size > MAX_DOCUMENT_BYTES:
        report.add("body", "too_large", f"body exceeds {MAX_DOCUMENT_BYTES} bytes")
    return report


def validate_tags(tags: object) -> ValidationReport:
    report = ValidationReport()
    if tags is None:
        return report
    if not isinstance(tags, (list, tuple)):
        report.add("tags", "type", "tags must be a list of strings")
        return report
    if len(tags) > MAX_TAGS:
        report.add("tags", "too_many", f"too many tags: {len(tags)} > {MAX_TAGS}")
    for tag in tags:
        if not isinstance(tag, str):
            report.add("tags", "type", "tag must be a string")
            continue
        cleaned = tag.strip().lower()
        if not cleaned:
            report.add("tags", "empty", "tag must not be empty")
            continue
        if len(cleaned) > MAX_TAG_LENGTH:
            report.add("tags", "too_long", f"tag exceeds {MAX_TAG_LENGTH}: {cleaned!r}")
        for char in cleaned:
            if not (char.isalnum() or char in {"-", "_", ":"}):
                report.add("tags", "invalid_char", f"invalid tag char: {char!r}")
                break
    if report.ok:
        try:
            normalize_tags(tuple(tags))
        except Exception as exc:
            report.add("tags", "invalid", str(exc))
    return report


def validate_note(note: object, *, field: str = "note") -> ValidationReport:
    report = ValidationReport()
    if not isinstance(note, str):
        report.add(field, "type", "note must be a string")
        return report
    if len(note.strip()) > MAX_NOTE_LENGTH:
        report.add(field, "too_long", f"note exceeds {MAX_NOTE_LENGTH}")
    return report


def validate_snapshot_label(label: object) -> ValidationReport:
    report = ValidationReport()
    if not isinstance(label, str):
        report.add("label", "type", "label must be a string")
        return report
    if len(label.strip()) > MAX_SNAPSHOT_LABEL_LENGTH:
        report.add("label", "too_long", f"label exceeds {MAX_SNAPSHOT_LABEL_LENGTH}")
    return report


def validate_retention_policy(policy: RetentionPolicy | dict[str, Any]) -> ValidationReport:
    report = ValidationReport()
    if isinstance(policy, dict):
        required = {"max_revisions", "max_snapshot_age_ticks", "keep_snapshots", "max_bytes"}
        missing = sorted(required - set(policy.keys()))
        for key in missing:
            report.add(key, "missing", f"missing retention policy field: {key}")
        if missing:
            return report
        values = {key: policy[key] for key in required}
        for key, value in values.items():
            if not isinstance(value, int) or isinstance(value, bool):
                report.add(key, "type", f"{key} must be an int")
        if not report.ok:
            return report
        try:
            policy = RetentionPolicy(**values)
        except Exception as exc:
            report.add("policy", "invalid", str(exc))
            return report
    if policy.max_revisions < 1:
        report.add("max_revisions", "range", "max_revisions must be >= 1")
    if policy.keep_snapshots < 1:
        report.add("keep_snapshots", "range", "keep_snapshots must be >= 1")
    if policy.max_bytes < 1:
        report.add("max_bytes", "range", "max_bytes must be >= 1")
    if policy.max_snapshot_age_ticks < 0:
        report.add("max_snapshot_age_ticks", "range", "max_snapshot_age_ticks must be >= 0")
    return report


def validate_document_payload(payload: dict[str, Any]) -> ValidationReport:
    report = ValidationReport()
    kind = payload.get("kind")
    value = payload.get("value") or payload.get("id")
    title = payload.get("title")
    body = payload.get("body")
    tags = payload.get("tags")
    if not isinstance(kind, str):
        report.add("kind", "type", "kind must be a string")
    if not isinstance(value, str):
        report.add("value", "type", "value/id must be a string")
    if isinstance(kind, str) and isinstance(value, str):
        report.extend(validate_document_id(kind, value))
    if title is not None:
        if isinstance(title, str):
            report.extend(validate_title(title))
        else:
            report.add("title", "type", "title must be a string")
    else:
        report.add("title", "missing", "title is required")
    if body is not None:
        report.extend(validate_body(body if isinstance(body, str) else ""))
    else:
        report.add("body", "missing", "body is required")
    if tags is not None:
        report.extend(validate_tags(tags if isinstance(tags, (list, tuple)) else []))
    return report


def validate_tick(value: Any, *, field: str = "tick") -> ValidationReport:
    report = ValidationReport()
    if not isinstance(value, int) or isinstance(value, bool):
        report.add(field, "type", f"{field} must be an int")
        return report
    if value < 0:
        report.add(field, "range", f"{field} must be non-negative")
    return report
