"""Structured validation for search documents, queries and options.

Validators never raise from deep helpers: they accumulate
:class:`~redscribe.v6.foundation.types.ValidationIssue` values with stable
codes and dotted paths inside a
:class:`~redscribe.v6.foundation.validation.ValidationReport`. Callers that
need hard failures use the ``parse_*`` helpers, which raise
:class:`SearchValidationError` carrying the full issue tuple.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.search.types import (
    MAX_BODY_LENGTH,
    MAX_FACET_VALUES,
    MAX_FIELD_KEYS,
    MAX_FIELD_VALUE,
    MAX_ID_LENGTH,
    MAX_LIMIT,
    MAX_SNIPPET_LENGTH,
    MAX_TAG_LENGTH,
    MAX_TAGS,
    MAX_TITLE_LENGTH,
    AnalyzerConfig,
    DocumentInput,
    FacetKind,
    IndexSnapshot,
    RankingConfig,
    SearchDocument,
    normalize_field_name,
    normalize_tag,
    summarize_issues,
)

CODE_INVALID_TYPE = "invalid_type"
CODE_INVALID_ID = "invalid_id"
CODE_INVALID_VALUE = "invalid_value"
CODE_INVALID_TAG = "invalid_tag"
CODE_INVALID_FIELD = "invalid_field"
CODE_INVALID_QUERY = "invalid_query"
CODE_INVALID_RANKING = "invalid_ranking"
CODE_INVALID_ANALYZER = "invalid_analyzer"
CODE_INVALID_OPTIONS = "invalid_options"
CODE_INVALID_REVISION = "invalid_revision"
CODE_INVALID_CHECKSUM = "invalid_checksum"
CODE_MISSING_FIELD = "missing_field"
CODE_UNKNOWN_FIELD = "unknown_field"
CODE_TOO_LONG = "too_long"
CODE_TOO_MANY = "too_many"

_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_CHECKSUM_PATTERN = re.compile(r"^[0-9a-f]{64}$")

DOCUMENT_KEYS: frozenset[str] = frozenset({"id", "title", "body", "tags", "fields"})
DOCUMENT_METADATA_KEYS: frozenset[str] = frozenset({"revision", "sequence"})
RANKING_KEYS: frozenset[str] = frozenset(
    {"mode", "k1", "b", "title_boost", "tag_boost", "field_boost"}
)
ANALYZER_KEYS: frozenset[str] = frozenset(
    {"stop_words", "min_length", "max_length", "stem", "split_camel"}
)
OPTION_KEYS: frozenset[str] = frozenset(
    {"limit", "ranking", "facet_kinds", "snippet_length", "snippet_field"}
)


class SearchValidationError(ValueError):
    """Raised when a payload fails structured validation."""

    def __init__(self, issues: Sequence[ValidationIssue]) -> None:
        self.issues = tuple(issues)
        super().__init__(summarize_issues(self.issues))

    @property
    def codes(self) -> tuple[str, ...]:
        """Return the issue codes in order."""
        return tuple(issue.code for issue in self.issues)

    def as_issue_dicts(self) -> list[dict[str, str]]:
        """Return JSON-safe issue mappings."""
        return [issue.as_dict() for issue in self.issues]


def _issue(code: str, message: str, path: str) -> ValidationIssue:
    """Build one validation issue."""
    return ValidationIssue(code=code, message=message, path=path)


def _require_mapping(
    raw: object,
    report: ValidationReport,
    path: str,
    label: str,
) -> Mapping[str, object] | None:
    """Return a mapping or record an issue."""
    if not isinstance(raw, Mapping):
        report.add(_issue(CODE_INVALID_TYPE, f"{label} must be a mapping", path))
        return None
    return {str(key): value for key, value in raw.items()}


def _check_unknown_keys(
    raw: Mapping[str, object],
    allowed: frozenset[str],
    report: ValidationReport,
    path: str,
) -> None:
    """Record an issue for every key outside an allowlist."""
    for key in sorted(set(raw) - allowed):
        report.add(_issue(CODE_UNKNOWN_FIELD, f"Unknown field: {key}", f"{path}.{key}"))


def validate_document_payload(
    raw: object,
    path: str = "document",
    *,
    allow_metadata: bool = False,
) -> ValidationReport:
    """Validate a document ingestion payload without raising.

    ``allow_metadata`` accepts the ``revision``/``sequence`` counters that a
    stored document carries in snapshots; ingestion routes reject them because
    the journal assigns both.
    """
    report = ValidationReport()
    values = _require_mapping(raw, report, path, "Document")
    if values is None:
        return report
    allowed = DOCUMENT_KEYS | DOCUMENT_METADATA_KEYS if allow_metadata else DOCUMENT_KEYS
    _check_unknown_keys(values, allowed, report, path)
    if allow_metadata:
        for name in sorted(DOCUMENT_METADATA_KEYS & set(values)):
            counter = values[name]
            if not isinstance(counter, int) or isinstance(counter, bool) or counter < 1:
                report.add(
                    _issue(
                        CODE_INVALID_REVISION,
                        f"{name} must be a positive integer",
                        f"{path}.{name}",
                    )
                )
    if "id" not in values:
        report.add(_issue(CODE_MISSING_FIELD, "Document requires an id", f"{path}.id"))
    else:
        identifier = values["id"]
        if not isinstance(identifier, str):
            report.add(_issue(CODE_INVALID_TYPE, "Document id must be a string", f"{path}.id"))
        elif not identifier.strip() or len(identifier.strip()) > MAX_ID_LENGTH:
            report.add(
                _issue(
                    CODE_INVALID_ID,
                    f"Document id must be 1-{MAX_ID_LENGTH} characters",
                    f"{path}.id",
                )
            )
        elif not _ID_PATTERN.match(identifier.strip()):
            report.add(
                _issue(
                    CODE_INVALID_ID,
                    "Document id contains unsupported characters",
                    f"{path}.id",
                )
            )
    if "title" not in values:
        report.add(_issue(CODE_MISSING_FIELD, "Document requires a title", f"{path}.title"))
    else:
        title = values["title"]
        if not isinstance(title, str):
            report.add(
                _issue(CODE_INVALID_TYPE, "Document title must be a string", f"{path}.title")
            )
        elif not title.strip():
            report.add(
                _issue(CODE_INVALID_VALUE, "Document title cannot be blank", f"{path}.title")
            )
        elif len(title.strip()) > MAX_TITLE_LENGTH:
            report.add(
                _issue(
                    CODE_TOO_LONG,
                    f"Document title exceeds {MAX_TITLE_LENGTH} characters",
                    f"{path}.title",
                )
            )
    body = values.get("body", "")
    if not isinstance(body, str):
        report.add(_issue(CODE_INVALID_TYPE, "Document body must be a string", f"{path}.body"))
    elif len(body) > MAX_BODY_LENGTH:
        report.add(
            _issue(
                CODE_TOO_LONG,
                f"Document body exceeds {MAX_BODY_LENGTH} characters",
                f"{path}.body",
            )
        )
    tags = values.get("tags", ())
    if isinstance(tags, (str, bytes)) or not isinstance(tags, Sequence):
        report.add(_issue(CODE_INVALID_TYPE, "Document tags must be a sequence", f"{path}.tags"))
    else:
        if len(tags) > MAX_TAGS:
            report.add(
                _issue(CODE_TOO_MANY, f"Document supports at most {MAX_TAGS} tags", f"{path}.tags")
            )
        for position, tag in enumerate(tags):
            child = f"{path}.tags[{position}]"
            if not isinstance(tag, str):
                report.add(_issue(CODE_INVALID_TYPE, "Tag must be a string", child))
                continue
            try:
                normalize_tag(tag)
            except ValueError as error:
                report.add(_issue(CODE_INVALID_TAG, str(error), child))
            if len(tag.strip()) > MAX_TAG_LENGTH:
                report.add(_issue(CODE_TOO_LONG, f"Tag exceeds {MAX_TAG_LENGTH} characters", child))
    fields = values.get("fields", {})
    if not isinstance(fields, Mapping):
        report.add(_issue(CODE_INVALID_TYPE, "Document fields must be a mapping", f"{path}.fields"))
    else:
        if len(fields) > MAX_FIELD_KEYS:
            report.add(
                _issue(
                    CODE_TOO_MANY,
                    f"Document supports at most {MAX_FIELD_KEYS} custom fields",
                    f"{path}.fields",
                )
            )
        for key, value in fields.items():
            child = f"{path}.fields.{key}"
            if not isinstance(key, str):
                report.add(_issue(CODE_INVALID_TYPE, "Field names must be strings", child))
                continue
            try:
                normalize_field_name(key)
            except ValueError as error:
                report.add(_issue(CODE_INVALID_FIELD, str(error), child))
            if not isinstance(value, str):
                report.add(_issue(CODE_INVALID_TYPE, "Field values must be text", child))
            elif len(value) > MAX_FIELD_VALUE:
                report.add(
                    _issue(
                        CODE_TOO_LONG,
                        f"Field value exceeds {MAX_FIELD_VALUE} characters",
                        child,
                    )
                )
    if report.ok:
        try:
            DocumentInput.from_dict(values)
        except ValueError as error:
            report.add(_issue(CODE_INVALID_VALUE, str(error), path))
    return report


def validate_document(document: object, path: str = "document") -> ValidationReport:
    """Validate a stored document including its revision counters."""
    report = ValidationReport()
    if not isinstance(document, SearchDocument):
        return report.add(_issue(CODE_INVALID_TYPE, "Document must be a SearchDocument", path))
    content = {
        "id": document.id,
        "title": document.title,
        "body": document.body,
        "tags": list(document.tags),
        "fields": dict(document.fields),
    }
    report.merge(validate_document_payload(content, path))
    if document.revision < 1:
        report.add(_issue(CODE_INVALID_REVISION, "Revision must be positive", f"{path}.revision"))
    if document.sequence < 1:
        report.add(_issue(CODE_INVALID_REVISION, "Sequence must be positive", f"{path}.sequence"))
    return report


def validate_query_text(raw: object, path: str = "query") -> ValidationReport:
    """Validate query text structurally (length, quotes and parentheses)."""
    report = ValidationReport()
    if not isinstance(raw, str):
        return report.add(_issue(CODE_INVALID_TYPE, "Query must be a string", path))
    from redscribe.v6.search.types import MAX_QUERY_LENGTH

    if len(raw) > MAX_QUERY_LENGTH:
        report.add(_issue(CODE_TOO_LONG, f"Query exceeds {MAX_QUERY_LENGTH} characters", path))
    depth = 0
    in_phrase = False
    for character in raw:
        if character == '"':
            in_phrase = not in_phrase
        elif not in_phrase and character == "(":
            depth += 1
        elif not in_phrase and character == ")":
            depth -= 1
            if depth < 0:
                report.add(_issue(CODE_INVALID_QUERY, "Unbalanced closing parenthesis", path))
                depth = 0
    if in_phrase:
        report.add(_issue(CODE_INVALID_QUERY, "Unterminated phrase quote", path))
    if depth:
        report.add(_issue(CODE_INVALID_QUERY, "Unbalanced opening parenthesis", path))
    return report


def validate_ranking_payload(raw: object, path: str = "ranking") -> ValidationReport:
    """Validate a ranking configuration payload."""
    report = ValidationReport()
    values = _require_mapping(raw, report, path, "Ranking")
    if values is None:
        return report
    _check_unknown_keys(values, RANKING_KEYS, report, path)
    for name in ("k1", "b", "title_boost", "tag_boost", "field_boost"):
        if name in values and (
            not isinstance(values[name], (int, float)) or isinstance(values[name], bool)
        ):
            report.add(
                _issue(CODE_INVALID_TYPE, f"Ranking {name} must be numeric", f"{path}.{name}")
            )
    if report.ok:
        try:
            RankingConfig.from_dict(values)
        except (ValueError, TypeError) as error:
            report.add(_issue(CODE_INVALID_RANKING, str(error), path))
    return report


def validate_analyzer_payload(raw: object, path: str = "analyzer") -> ValidationReport:
    """Validate an analyzer configuration payload."""
    report = ValidationReport()
    values = _require_mapping(raw, report, path, "Analyzer")
    if values is None:
        return report
    _check_unknown_keys(values, ANALYZER_KEYS, report, path)
    if report.ok:
        try:
            AnalyzerConfig.from_dict(values)
        except (ValueError, TypeError) as error:
            report.add(_issue(CODE_INVALID_ANALYZER, str(error), path))
    return report


def validate_search_options(raw: object, path: str = "options") -> ValidationReport:
    """Validate query execution options."""
    report = ValidationReport()
    values = _require_mapping(raw, report, path, "Search options")
    if values is None:
        return report
    _check_unknown_keys(values, OPTION_KEYS, report, path)
    limit = values.get("limit", 1)
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= MAX_LIMIT:
        report.add(
            _issue(
                CODE_INVALID_OPTIONS,
                f"Limit must be an integer between 1 and {MAX_LIMIT}",
                f"{path}.limit",
            )
        )
    snippet_length = values.get("snippet_length", 16)
    if (
        not isinstance(snippet_length, int)
        or isinstance(snippet_length, bool)
        or not 16 <= snippet_length <= MAX_SNIPPET_LENGTH
    ):
        report.add(
            _issue(
                CODE_INVALID_OPTIONS,
                f"Snippet length must be between 16 and {MAX_SNIPPET_LENGTH}",
                f"{path}.snippet_length",
            )
        )
    snippet_field = values.get("snippet_field", "body")
    if not isinstance(snippet_field, str) or not snippet_field:
        report.add(
            _issue(CODE_INVALID_OPTIONS, "Snippet field must be a name", f"{path}.snippet_field")
        )
    facet_kinds = values.get("facet_kinds", ())
    if isinstance(facet_kinds, (str, bytes)) or not isinstance(facet_kinds, Sequence):
        report.add(
            _issue(CODE_INVALID_TYPE, "Facet kinds must be a sequence", f"{path}.facet_kinds")
        )
    else:
        if len(facet_kinds) > MAX_FACET_VALUES:
            report.add(
                _issue(
                    CODE_TOO_MANY,
                    "Too many facet kinds requested",
                    f"{path}.facet_kinds",
                )
            )
        for position, kind in enumerate(facet_kinds):
            try:
                FacetKind.parse(kind)
            except (ValueError, TypeError):
                report.add(
                    _issue(
                        CODE_INVALID_OPTIONS,
                        f"Unknown facet kind: {kind}",
                        f"{path}.facet_kinds[{position}]",
                    )
                )
    if "ranking" in values:
        report.merge(validate_ranking_payload(values["ranking"], f"{path}.ranking"))
    return report


def validate_snapshot_payload(raw: object, path: str = "snapshot") -> ValidationReport:
    """Validate a serialized index snapshot before restore."""
    report = ValidationReport()
    values = _require_mapping(raw, report, path, "Snapshot")
    if values is None:
        return report
    if "revision" not in values:
        report.add(_issue(CODE_MISSING_FIELD, "Snapshot requires a revision", f"{path}.revision"))
    else:
        revision = values["revision"]
        if not isinstance(revision, int) or isinstance(revision, bool) or revision < 0:
            report.add(
                _issue(
                    CODE_INVALID_REVISION,
                    "Snapshot revision must be a non-negative integer",
                    f"{path}.revision",
                )
            )
    documents = values.get("documents", ())
    if isinstance(documents, (str, bytes)) or not isinstance(documents, Sequence):
        report.add(
            _issue(CODE_INVALID_TYPE, "Snapshot documents must be a sequence", f"{path}.documents")
        )
    else:
        seen: set[str] = set()
        for position, entry in enumerate(documents):
            child = f"{path}.documents[{position}]"
            report.merge(validate_document_payload(entry, child, allow_metadata=True))
            if isinstance(entry, Mapping):
                identifier = entry.get("id")
                if isinstance(identifier, str):
                    if identifier in seen:
                        report.add(
                            _issue(
                                CODE_INVALID_ID,
                                f"Duplicate document id: {identifier}",
                                f"{child}.id",
                            )
                        )
                    seen.add(identifier)
    checksum = values.get("checksum", "")
    if checksum and (not isinstance(checksum, str) or not _CHECKSUM_PATTERN.match(checksum)):
        report.add(
            _issue(
                CODE_INVALID_CHECKSUM,
                "Checksum must be 64 lowercase hex characters",
                f"{path}.checksum",
            )
        )
    return report


def parse_document_input(raw: object) -> DocumentInput:
    """Validate and convert a payload into a :class:`DocumentInput`."""
    report = validate_document_payload(raw)
    if not report.ok:
        raise SearchValidationError(report.issues)
    if not isinstance(raw, Mapping):
        raise SearchValidationError(report.issues)
    return DocumentInput.from_dict({str(key): value for key, value in raw.items()})


def parse_ranking_config(raw: object | None) -> RankingConfig:
    """Validate and convert a ranking payload, defaulting when absent."""
    if raw is None:
        return RankingConfig()
    report = validate_ranking_payload(raw)
    if not report.ok or not isinstance(raw, Mapping):
        raise SearchValidationError(report.issues)
    return RankingConfig.from_dict({str(key): value for key, value in raw.items()})


def parse_analyzer_config(raw: object | None) -> AnalyzerConfig:
    """Validate and convert an analyzer payload, defaulting when absent."""
    if raw is None:
        return AnalyzerConfig()
    report = validate_analyzer_payload(raw)
    if not report.ok or not isinstance(raw, Mapping):
        raise SearchValidationError(report.issues)
    return AnalyzerConfig.from_dict({str(key): value for key, value in raw.items()})


def parse_snapshot(raw: object) -> IndexSnapshot:
    """Validate and convert a snapshot payload."""
    report = validate_snapshot_payload(raw)
    if not report.ok or not isinstance(raw, Mapping):
        raise SearchValidationError(report.issues)
    documents_raw = raw.get("documents", ())
    documents: list[SearchDocument] = []
    if isinstance(documents_raw, Sequence) and not isinstance(documents_raw, (str, bytes)):
        for entry in documents_raw:
            if isinstance(entry, Mapping):
                documents.append(SearchDocument.from_dict({str(k): v for k, v in entry.items()}))
    try:
        return IndexSnapshot(
            revision=int(raw.get("revision", 0)),
            documents=tuple(documents),
            checksum=str(raw.get("checksum", "")),
        )
    except (ValueError, TypeError) as error:
        raise SearchValidationError(
            (_issue(CODE_INVALID_VALUE, str(error), "snapshot"),)
        ) from error


def document_issues(raw: object) -> tuple[ValidationIssue, ...]:
    """Return the issues of a document payload as a tuple."""
    return validate_document_payload(raw).issues
