"""Structured validators for activity payloads.

Validators never raise for ordinary bad input: they accumulate
:class:`ValidationIssue` values with stable codes and dotted paths so a single
call can report every problem in a request. Services turn a failed report into
one domain error with :func:`require_valid`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from redscribe.v6.activity.types import (
    MAX_PAGE_LIMIT,
    MAX_PAYLOAD_KEYS,
    ActivityCursor,
    ActivityEvent,
    ActivityFilter,
    ActivityKind,
    RetentionPolicy,
    SummaryRecord,
    normalize_actor,
    normalize_search,
    normalize_subject,
    normalize_subject_prefix,
    parse_date_text,
)
from redscribe.v6.foundation.types import Severity, ValidationIssue
from redscribe.v6.foundation.validation import (
    ValidationReport,
    issue,
    validate_payload,
)

CODE_INVALID_TYPE = "invalid_type"
CODE_INVALID_VALUE = "invalid_value"
CODE_MISSING_FIELD = "missing_field"
CODE_UNKNOWN_FIELD = "unknown_field"
CODE_TOO_MANY = "too_many"
CODE_TOO_LONG = "too_long"
CODE_INVALID_KIND = "invalid_kind"
CODE_INVALID_ACTOR = "invalid_actor"
CODE_INVALID_SUBJECT = "invalid_subject"
CODE_INVALID_DATE = "invalid_date"
CODE_INVALID_SEQUENCE = "invalid_sequence"
CODE_DUPLICATE_SEQUENCE = "duplicate_sequence"
CODE_NON_MONOTONIC = "non_monotonic"
CODE_INVALID_CHECKSUM = "invalid_checksum"
CODE_INVALID_LIMIT = "invalid_limit"
CODE_INVALID_CURSOR = "invalid_cursor"
CODE_INVALID_FILTER = "invalid_filter"
CODE_INVALID_SEVERITY = "invalid_severity"
CODE_INVALID_SUMMARY = "invalid_summary"
CODE_CONFLICT = "sequence_conflict"

EVENT_FIELDS: frozenset[str] = frozenset(
    {"sequence", "kind", "actor", "subject", "payload", "severity", "date", "checksum"}
)
FILTER_FIELDS: frozenset[str] = frozenset(
    {"kinds", "actor", "min_severity", "subject_prefix", "search"}
)


def validate_event_payload(raw: object, path: str = "event") -> ValidationReport:
    """Validate a single event append payload."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Event must be a mapping", path)
    for name in ("kind", "actor", "subject"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}")
    for key in sorted(set(raw) - EVENT_FIELDS):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown event field: {key}", f"{path}.{key}")
    if "kind" in raw:
        try:
            ActivityKind.parse(raw["kind"])
        except (ValueError, AttributeError) as error:
            report.error(CODE_INVALID_KIND, str(error), f"{path}.kind")
    if "actor" in raw:
        try:
            normalize_actor(raw["actor"])
        except ValueError as error:
            report.error(CODE_INVALID_ACTOR, str(error), f"{path}.actor")
    if "subject" in raw:
        try:
            normalize_subject(raw["subject"])
        except ValueError as error:
            report.error(CODE_INVALID_SUBJECT, str(error), f"{path}.subject")
    if "sequence" in raw and raw["sequence"] is not None:
        sequence = raw["sequence"]
        if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 1:
            report.error(
                CODE_INVALID_SEQUENCE,
                "Sequence must be a positive integer",
                f"{path}.sequence",
            )
    if "severity" in raw and raw["severity"] is not None:
        try:
            Severity.parse(raw["severity"])
        except (ValueError, AttributeError) as error:
            report.error(CODE_INVALID_SEVERITY, str(error), f"{path}.severity")
    if "date" in raw and raw["date"] not in (None, ""):
        try:
            parse_date_text(raw["date"])
        except ValueError as error:
            report.error(CODE_INVALID_DATE, str(error), f"{path}.date")
    if "payload" in raw and raw["payload"] is not None:
        payload = raw["payload"]
        if not isinstance(payload, Mapping):
            report.error(CODE_INVALID_TYPE, "Payload must be a mapping", f"{path}.payload")
        elif len(payload) > MAX_PAYLOAD_KEYS:
            report.error(
                CODE_TOO_MANY,
                f"Payload supports at most {MAX_PAYLOAD_KEYS} keys",
                f"{path}.payload",
            )
        else:
            report.merge(validate_payload(dict(payload), path=f"{path}.payload"))
    if raw.get("checksum"):
        checksum = raw["checksum"]
        if not isinstance(checksum, str) or len(checksum) != 64:
            report.error(
                CODE_INVALID_CHECKSUM,
                "Checksum must be 64 hex characters",
                f"{path}.checksum",
            )
    return report


def validate_cursor_payload(raw: object, path: str = "cursor") -> ValidationReport:
    """Validate a cursor payload."""
    report = ValidationReport()
    if raw is None:
        return report
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Cursor must be a mapping", path)
    for key in sorted(set(raw) - {"after", "before", "limit"}):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown cursor field: {key}", f"{path}.{key}")
    for name in ("after", "before", "limit"):
        if name in raw and raw[name] is not None:
            value = raw[name]
            if not isinstance(value, int) or isinstance(value, bool):
                report.error(
                    CODE_INVALID_TYPE,
                    f"Cursor {name} must be an integer",
                    f"{path}.{name}",
                )
    try:
        after = raw.get("after", 0)
        limit = raw.get("limit", 50)
        ActivityCursor(
            after=int(0 if after is None else after),
            before=None if raw.get("before") is None else int(raw["before"]),
            limit=int(50 if limit is None else limit),
        )
    except (ValueError, TypeError) as error:
        report.error(CODE_INVALID_CURSOR, str(error), path)
    limit = raw.get("limit")
    if isinstance(limit, int) and not isinstance(limit, bool) and limit > MAX_PAGE_LIMIT:
        report.error(
            CODE_INVALID_LIMIT,
            f"Limit must be at most {MAX_PAGE_LIMIT}",
            f"{path}.limit",
        )
    return report


def validate_filter_payload(raw: object, path: str = "filter") -> ValidationReport:
    """Validate an activity filter payload."""
    report = ValidationReport()
    if raw is None:
        return report
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Filter must be a mapping", path)
    for key in sorted(set(raw) - FILTER_FIELDS):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown filter field: {key}", f"{path}.{key}")
    kinds = raw.get("kinds")
    if kinds is not None:
        if isinstance(kinds, (str, bytes)) or not isinstance(kinds, Sequence):
            report.error(CODE_INVALID_TYPE, "Kinds must be a sequence", f"{path}.kinds")
        else:
            for position, entry in enumerate(kinds):
                try:
                    ActivityKind.parse(entry)
                except (ValueError, AttributeError) as error:
                    report.error(
                        CODE_INVALID_KIND,
                        str(error),
                        f"{path}.kinds[{position}]",
                    )
    if raw.get("actor") not in (None, ""):
        try:
            normalize_actor(raw["actor"])
        except ValueError as error:
            report.error(CODE_INVALID_ACTOR, str(error), f"{path}.actor")
    if raw.get("min_severity") is not None:
        try:
            Severity.parse(raw["min_severity"])
        except ValueError as error:
            report.error(CODE_INVALID_SEVERITY, str(error), f"{path}.min_severity")
    if raw.get("subject_prefix") not in (None, ""):
        try:
            normalize_subject_prefix(raw["subject_prefix"])
        except ValueError as error:
            report.error(CODE_INVALID_SUBJECT, str(error), f"{path}.subject_prefix")
    if raw.get("search") not in (None, ""):
        try:
            normalize_search(raw["search"])
        except ValueError as error:
            report.error(CODE_INVALID_VALUE, str(error), f"{path}.search")
    if report.ok:
        try:
            ActivityFilter.from_mapping(raw)
        except (ValueError, TypeError, AttributeError) as error:
            report.error(CODE_INVALID_FILTER, str(error), path)
    return report


def validate_sequence_stream(
    events: Iterable[object],
    path: str = "events",
    *,
    require_monotonic: bool = True,
) -> ValidationReport:
    """Validate ordering, uniqueness and checksums of an event collection."""
    report = ValidationReport()
    seen: set[int] = set()
    previous = 0
    for position, event in enumerate(events):
        if not isinstance(event, ActivityEvent):
            report.error(
                CODE_INVALID_TYPE,
                "Entries must be ActivityEvent values",
                f"{path}[{position}]",
            )
            continue
        if event.sequence in seen:
            report.error(
                CODE_DUPLICATE_SEQUENCE,
                f"Duplicate sequence: {event.sequence}",
                f"{path}[{position}].sequence",
            )
        seen.add(event.sequence)
        if require_monotonic and event.sequence <= previous:
            report.error(
                CODE_NON_MONOTONIC,
                "Sequences must be strictly increasing",
                f"{path}[{position}].sequence",
            )
        previous = event.sequence
        if not event.verify():
            report.error(
                CODE_INVALID_CHECKSUM,
                f"Checksum mismatch for event #{event.sequence}",
                f"{path}[{position}].checksum",
            )
    return report


def validate_summary_payload(raw: object, path: str = "summary") -> ValidationReport:
    """Validate one compaction summary payload."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Summary must be a mapping", path)
    for name in ("first_sequence", "last_sequence", "count"):
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}")
    if report.ok:
        try:
            summary = SummaryRecord.from_dict(raw)
        except (KeyError, TypeError, ValueError) as error:
            code = (
                CODE_INVALID_CHECKSUM
                if "checksum" in str(error).casefold()
                else CODE_INVALID_SUMMARY
            )
            report.error(code, str(error), path)
            return report
        if raw.get("checksum") and not summary.verify():
            report.error(CODE_INVALID_CHECKSUM, "Summary checksum mismatch", path)
    return report


def validate_compaction_payload(raw: object, path: str = "compaction") -> ValidationReport:
    """Validate compaction options."""
    report = ValidationReport()
    if raw is None:
        return report
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Compaction options must be a mapping", path)
    allowed = {"keep_last", "segment_size", "max_summaries"}
    for key in sorted(set(raw) - allowed):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown compaction field: {key}", f"{path}.{key}")
    for name in ("keep_last", "segment_size", "max_summaries"):
        if name in raw and raw[name] is not None:
            value = raw[name]
            if not isinstance(value, int) or isinstance(value, bool):
                report.error(
                    CODE_INVALID_TYPE,
                    f"{name} must be an integer",
                    f"{path}.{name}",
                )
            elif name == "segment_size" and value < 1:
                report.error(
                    CODE_INVALID_VALUE,
                    "segment_size must be positive",
                    f"{path}.{name}",
                )
            elif name == "keep_last" and value < 0:
                report.error(
                    CODE_INVALID_VALUE,
                    "keep_last must be non-negative",
                    f"{path}.{name}",
                )
    return report


def validate_retention_payload(raw: object, path: str = "retention") -> ValidationReport:
    """Validate a retention policy payload."""
    report = ValidationReport()
    if raw is None:
        return report
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Retention must be a mapping", path)
    allowed = {"keep_last", "max_events", "segment_size", "max_summaries"}
    for key in sorted(set(raw) - allowed):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown retention field: {key}", f"{path}.{key}")
    if report.ok:
        try:
            RetentionPolicy(
                keep_last=int(raw.get("keep_last", RetentionPolicy().keep_last)),
                max_events=(None if raw.get("max_events") is None else int(raw["max_events"])),
                segment_size=int(raw.get("segment_size", RetentionPolicy().segment_size)),
                max_summaries=(
                    None if raw.get("max_summaries") is None else int(raw["max_summaries"])
                ),
            )
        except (ValueError, TypeError) as error:
            report.error(CODE_INVALID_VALUE, str(error), path)
    return report


def validate_snapshot_payload(raw: object, path: str = "snapshot") -> ValidationReport:
    """Validate an activity store snapshot before restore."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Snapshot must be a mapping", path)
    for name in ("events", "summaries"):
        if name not in raw:
            report.error(
                CODE_MISSING_FIELD,
                f"Missing snapshot section: {name}",
                f"{path}.{name}",
            )
        elif not isinstance(raw[name], Sequence) or isinstance(raw[name], (str, bytes)):
            report.error(
                CODE_INVALID_TYPE,
                f"{name} must be a sequence",
                f"{path}.{name}",
            )
    events = raw.get("events", ())
    if isinstance(events, Sequence) and not isinstance(events, (str, bytes)):
        parsed: list[ActivityEvent] = []
        for position, entry in enumerate(events):
            if not isinstance(entry, Mapping):
                report.error(
                    CODE_INVALID_TYPE,
                    "Event entries must be mappings",
                    f"{path}.events[{position}]",
                )
                continue
            try:
                parsed.append(ActivityEvent.from_dict(entry))
            except (KeyError, TypeError, ValueError) as error:
                report.error(
                    CODE_INVALID_VALUE,
                    str(error),
                    f"{path}.events[{position}]",
                )
        if len(parsed) == len(events):
            report.merge(validate_sequence_stream(parsed, f"{path}.events"))
    summaries = raw.get("summaries", ())
    if isinstance(summaries, Sequence) and not isinstance(summaries, (str, bytes)):
        for position, entry in enumerate(summaries):
            report.merge(validate_summary_payload(entry, f"{path}.summaries[{position}]"))
    return report


def first_error(report: ValidationReport) -> ValidationIssue | None:
    """Return the first error issue of a report."""
    errors = report.errors
    return errors[0] if errors else None


def require_valid(report: ValidationReport, label: str = "Invalid activity payload") -> None:
    """Raise a single ValueError when a report contains errors."""
    if report.ok:
        return
    first = first_error(report)
    message = first.message if first is not None else label
    raise ValueError(f"{label}: {message}")


def describe_issues(report: ValidationReport) -> str:
    """Render every issue of a report as one deterministic line."""
    return "; ".join(
        f"{entry.path or '$'}: {entry.code} ({entry.message})" for entry in report.issues
    )


def issues_as_dicts(report: ValidationReport) -> list[dict[str, Any]]:
    """Render a report's issues as JSON-safe dictionaries."""
    return [entry.as_dict() for entry in report.issues]


def validate_event_mapping_list(
    raw: object,
    path: str = "events",
) -> tuple[ValidationReport, tuple[ActivityEvent, ...]]:
    """Validate a list of event mappings and parse the valid entries."""
    report = ValidationReport()
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        report.error(CODE_INVALID_TYPE, "Events must be a sequence", path)
        return report, ()
    parsed: list[ActivityEvent] = []
    for position, entry in enumerate(raw):
        child = f"{path}[{position}]"
        entry_report = validate_event_payload(entry, child)
        report.merge(entry_report)
        if not entry_report.ok or not isinstance(entry, Mapping):
            continue
        if entry.get("sequence") is None:
            report.error(CODE_MISSING_FIELD, "Missing field: sequence", f"{child}.sequence")
            continue
        try:
            parsed.append(ActivityEvent.from_dict(entry))
        except (KeyError, TypeError, ValueError) as error:
            report.error(CODE_INVALID_VALUE, str(error), child)
    return report, tuple(parsed)


def issue_at(code: str, message: str, path: str) -> ValidationIssue:
    """Build one namespaced validation issue."""
    return issue(code, message, path)
