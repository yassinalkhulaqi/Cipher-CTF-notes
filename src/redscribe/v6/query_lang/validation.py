"""Structured validation for queries, records, vocabulary and saved searches.

Every validator is deterministic and reports :class:`QueryIssue` values with
stable codes and dotted paths instead of raising from deep helpers. The parser
is reused for query text so syntax problems surface as issues with positions.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from redscribe.v6.query_lang.parser import parse_query
from redscribe.v6.query_lang.types import (
    MAX_NAME_LENGTH,
    MAX_QUERY_LENGTH,
    MAX_RECORDS,
    MAX_VOCABULARY_FIELDS,
    MAX_VOCABULARY_VALUES,
    ApiErrorBody,
    FieldVocabulary,
    QueryIssue,
    QueryParseError,
    QueryValidationError,
    Record,
    RecordValue,
    SavedSearch,
    is_field_name,
)

CODE_INVALID_TYPE = "invalid_type"
CODE_MISSING_FIELD = "missing_field"
CODE_UNKNOWN_FIELD = "unknown_field"
CODE_INVALID_VALUE = "invalid_value"
CODE_INVALID_NAME = "invalid_name"
CODE_INVALID_QUERY = "invalid_query"
CODE_INVALID_FIELD = "invalid_field"
CODE_INVALID_RECORD = "invalid_record"
CODE_TOO_LONG = "too_long"
CODE_TOO_MANY = "too_many"

SAVED_SEARCH_FIELDS: frozenset[str] = frozenset({"id", "name", "query", "pinned"})
SAVED_SEARCH_PATCH_FIELDS: frozenset[str] = frozenset({"name", "query", "pinned"})


def issue(code: str, message: str, path: str = "", position: int = -1) -> QueryIssue:
    """Build one validation issue."""
    return QueryIssue(code=code, message=message, path=path, position=position)


@dataclass(slots=True)
class QueryValidation:
    """An accumulator of validation issues with an API error view."""

    _issues: list[QueryIssue] = field(default_factory=list)

    @classmethod
    def of(cls, issues: Iterable[QueryIssue]) -> QueryValidation:
        """Build a report from a sequence of issues."""
        return cls(_issues=list(issues))

    @property
    def issues(self) -> tuple[QueryIssue, ...]:
        """Return recorded issues in insertion order."""
        return tuple(self._issues)

    @property
    def ok(self) -> bool:
        """Return whether no issues were recorded."""
        return not self._issues

    def add(self, entry: QueryIssue) -> QueryValidation:
        """Append one issue and return this report."""
        self._issues.append(entry)
        return self

    def error(
        self,
        code: str,
        message: str,
        path: str = "",
        position: int = -1,
    ) -> QueryValidation:
        """Append one error issue."""
        return self.add(issue(code, message, path, position))

    def extend(self, issues: Iterable[QueryIssue]) -> QueryValidation:
        """Append several issues."""
        self._issues.extend(issues)
        return self

    def merge(self, other: QueryValidation) -> QueryValidation:
        """Append every issue from another report."""
        return self.extend(other.issues)

    def first(self) -> QueryIssue | None:
        """Return the first recorded issue, if any."""
        return self._issues[0] if self._issues else None

    def as_error(self, code: str = "validation_failed") -> ApiErrorBody:
        """Render the report as a structured API error body."""
        message = self._issues[0].message if self._issues else "Validation failed"
        return ApiErrorBody(
            code=code,
            message=message,
            details={"issues": [entry.as_dict() for entry in self._issues]},
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "ok": self.ok,
            "count": len(self._issues),
            "issues": [entry.as_dict() for entry in self._issues],
        }


def validate_field_name(raw: object, path: str = "field") -> tuple[QueryIssue, ...]:
    """Validate a field name without raising."""
    if not isinstance(raw, str):
        return (issue(CODE_INVALID_TYPE, "Field name must be a string", path),)
    if not is_field_name(raw.strip()):
        return (issue(CODE_INVALID_FIELD, f"Invalid field name: {raw!r}", path),)
    return ()


def validate_query_text(raw: object, path: str = "query") -> tuple[QueryIssue, ...]:
    """Validate a query expression and surface parser errors as issues."""
    if not isinstance(raw, str):
        return (issue(CODE_INVALID_TYPE, "Query must be a string", path),)
    if not raw.strip():
        return (issue(CODE_INVALID_QUERY, "Query cannot be blank", path, 0),)
    if len(raw) > MAX_QUERY_LENGTH:
        return (
            issue(
                CODE_TOO_LONG,
                f"Query exceeds {MAX_QUERY_LENGTH} characters",
                path,
                0,
            ),
        )
    try:
        parse_query(raw)
    except QueryParseError as error:
        return (
            issue(
                error.error.code,
                error.error.message,
                path,
                error.error.position,
            ),
        )
    return ()


def validate_saved_search(saved: object, path: str = "saved_search") -> tuple[QueryIssue, ...]:
    """Validate a SavedSearch instance."""
    if not isinstance(saved, SavedSearch):
        return (issue(CODE_INVALID_TYPE, "Saved search must be a SavedSearch", path),)
    issues: list[QueryIssue] = []
    if not saved.name.strip() or len(saved.name) > MAX_NAME_LENGTH:
        issues.append(
            issue(
                CODE_INVALID_NAME,
                f"Name must be 1-{MAX_NAME_LENGTH} characters",
                f"{path}.name",
            )
        )
    issues.extend(validate_query_text(saved.query, f"{path}.query"))
    if saved.id < 1:
        issues.append(issue(CODE_INVALID_VALUE, "Saved search id must be positive", f"{path}.id"))
    return tuple(issues)


def validate_saved_search_payload(
    raw: object,
    path: str = "saved_search",
) -> QueryValidation:
    """Validate a create payload for a saved search."""
    report = QueryValidation()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Saved search must be a mapping", path)
    for required in ("name", "query"):
        if required not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {required}", f"{path}.{required}")
    for key in sorted(set(raw) - SAVED_SEARCH_FIELDS):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown saved search field: {key}", f"{path}.{key}")
    name = raw.get("name")
    if name is not None:
        if not isinstance(name, str):
            report.error(CODE_INVALID_TYPE, "Name must be a string", f"{path}.name")
        elif not name.strip() or len(name.strip()) > MAX_NAME_LENGTH:
            report.error(
                CODE_INVALID_NAME,
                f"Name must be 1-{MAX_NAME_LENGTH} characters",
                f"{path}.name",
            )
    query = raw.get("query")
    if query is not None:
        report.extend(validate_query_text(query, f"{path}.query"))
    pinned = raw.get("pinned")
    if pinned is not None and not isinstance(pinned, bool):
        report.error(CODE_INVALID_TYPE, "Pinned must be a boolean", f"{path}.pinned")
    raw_id = raw.get("id")
    if raw_id is not None and (
        not isinstance(raw_id, int) or isinstance(raw_id, bool) or raw_id < 1
    ):
        report.error(CODE_INVALID_VALUE, "Id must be a positive integer", f"{path}.id")
    if report.ok:
        candidate = SavedSearch(
            id=int(raw.get("id", 1)) if isinstance(raw.get("id", 1), int) else 1,
            name=str(name),
            query=str(query),
            pinned=bool(pinned),
        )
        report.extend(validate_saved_search(candidate, path))
    return report


def validate_saved_search_patch(raw: object, path: str = "patch") -> QueryValidation:
    """Validate a partial update payload for a saved search."""
    report = QueryValidation()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Patch must be a mapping", path)
    if not raw:
        return report.error(CODE_INVALID_VALUE, "Patch cannot be empty", path)
    for key in sorted(set(raw) - SAVED_SEARCH_PATCH_FIELDS):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown patch field: {key}", f"{path}.{key}")
    if "name" in raw:
        name = raw["name"]
        if not isinstance(name, str):
            report.error(CODE_INVALID_TYPE, "Name must be a string", f"{path}.name")
        elif not name.strip() or len(name.strip()) > MAX_NAME_LENGTH:
            report.error(
                CODE_INVALID_NAME,
                f"Name must be 1-{MAX_NAME_LENGTH} characters",
                f"{path}.name",
            )
    if "query" in raw:
        report.extend(validate_query_text(raw["query"], f"{path}.query"))
    if "pinned" in raw and not isinstance(raw["pinned"], bool):
        report.error(CODE_INVALID_TYPE, "Pinned must be a boolean", f"{path}.pinned")
    return report


def validate_record(raw: object, path: str = "record") -> tuple[QueryIssue, ...]:
    """Validate one record mapping of scalar fields."""
    if not isinstance(raw, Mapping):
        return (issue(CODE_INVALID_TYPE, "Record must be a mapping", path),)
    issues: list[QueryIssue] = []
    for key, value in raw.items():
        if not isinstance(key, str) or not key:
            issues.append(
                issue(
                    CODE_INVALID_RECORD,
                    "Record keys must be non-empty strings",
                    path,
                )
            )
            continue
        child = f"{path}.{key}"
        if value is None or isinstance(value, (str, bool, int)):
            continue
        if isinstance(value, float):
            if value != value or value in (float("inf"), float("-inf")):
                issues.append(issue(CODE_INVALID_VALUE, "Number must be finite", child))
            continue
        issues.append(
            issue(
                CODE_INVALID_RECORD,
                f"Unsupported record value type: {type(value).__name__}",
                child,
            )
        )
    return tuple(issues)


def validate_records(raw: object, path: str = "records") -> tuple[QueryIssue, ...]:
    """Validate a bounded sequence of record mappings."""
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        return (issue(CODE_INVALID_TYPE, "Records must be a sequence", path),)
    if len(raw) > MAX_RECORDS:
        return (
            issue(
                CODE_TOO_MANY,
                f"At most {MAX_RECORDS} records can be evaluated at once",
                path,
            ),
        )
    issues: list[QueryIssue] = []
    for index, entry in enumerate(raw):
        issues.extend(validate_record(entry, f"{path}[{index}]"))
    return tuple(issues)


def validate_facet_fields(raw: object, path: str = "facet_fields") -> tuple[QueryIssue, ...]:
    """Validate a sequence of facet field names."""
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        return (issue(CODE_INVALID_TYPE, "Facet fields must be a sequence", path),)
    issues: list[QueryIssue] = []
    for index, entry in enumerate(raw):
        issues.extend(validate_field_name(entry, f"{path}[{index}]"))
    return tuple(issues)


def validate_vocabulary(raw: object, path: str = "vocabulary") -> QueryValidation:
    """Validate a field vocabulary payload."""
    report = QueryValidation()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Vocabulary must be a mapping", path)
    if len(raw) > MAX_VOCABULARY_FIELDS:
        report.error(
            CODE_TOO_MANY,
            f"Vocabulary supports at most {MAX_VOCABULARY_FIELDS} fields",
            path,
        )
    candidate: dict[str, tuple[str, ...]] = {}
    for key, values in raw.items():
        child = f"{path}.{key}"
        report.extend(validate_field_name(key, child))
        if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
            report.error(CODE_INVALID_TYPE, "Vocabulary values must be a sequence", child)
            continue
        if len(values) > MAX_VOCABULARY_VALUES:
            report.error(
                CODE_TOO_MANY,
                f"At most {MAX_VOCABULARY_VALUES} values per field",
                child,
            )
        rendered: list[str] = []
        for index, value in enumerate(values):
            if not isinstance(value, str) or not value.strip():
                report.error(
                    CODE_INVALID_VALUE,
                    "Vocabulary values must be non-empty strings",
                    f"{child}[{index}]",
                )
                continue
            rendered.append(value)
        candidate[str(key)] = tuple(rendered)
    if report.ok:
        try:
            FieldVocabulary(fields=candidate)
        except ValueError as error:
            report.error(CODE_INVALID_VALUE, str(error), path)
    return report


def validate_limit(
    raw: object,
    *,
    path: str = "limit",
    maximum: int,
    minimum: int = 1,
) -> tuple[QueryIssue, ...]:
    """Validate a bounded integer limit."""
    if not isinstance(raw, int) or isinstance(raw, bool):
        return (issue(CODE_INVALID_TYPE, "Limit must be an integer", path),)
    if not minimum <= raw <= maximum:
        return (
            issue(
                CODE_INVALID_VALUE,
                f"Limit must be between {minimum} and {maximum}",
                path,
            ),
        )
    return ()


def _coerce_record_value(value: object, path: str) -> RecordValue:
    """Validate and type-narrow one record value."""
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise QueryValidationError((issue(CODE_INVALID_VALUE, "Number must be finite", path),))
        return value
    raise QueryValidationError(
        (issue(CODE_INVALID_RECORD, f"Unsupported record value: {type(value).__name__}", path),)
    )


def coerce_records(raw: object, path: str = "records") -> tuple[Record, ...]:
    """Validate a record sequence and return it as typed record mappings."""
    issues = validate_records(raw, path)
    if issues:
        raise QueryValidationError(issues)
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        raise QueryValidationError((issue(CODE_INVALID_TYPE, "Records must be a sequence", path),))
    records: list[Record] = []
    for index, entry in enumerate(raw):
        if not isinstance(entry, Mapping):
            continue
        record: dict[str, RecordValue] = {}
        for key, value in entry.items():
            record[str(key)] = _coerce_record_value(value, f"{path}[{index}].{key}")
        records.append(record)
    return tuple(records)


def coerce_fields(raw: object, path: str = "fields") -> tuple[str, ...]:
    """Validate a field-name sequence and return normalized names."""
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        raise QueryValidationError((issue(CODE_INVALID_TYPE, "Fields must be a sequence", path),))
    issues = validate_facet_fields(raw, path)
    if issues:
        raise QueryValidationError(issues)
    return tuple(str(entry).strip() for entry in raw)


def first_issue_code(issues: Iterable[QueryIssue]) -> str:
    """Return the code of the first issue, if any."""
    for entry in issues:
        return entry.code
    return ""


def join_paths(*parts: str) -> str:
    """Join path segments into a stable dotted path."""
    return ".".join(part for part in parts if part)
