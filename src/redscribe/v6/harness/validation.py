"""Structured validation for v6 testing-harness payloads.

Every validator is deterministic and reports machine-readable issues instead of
raising from deep helpers, so one API call can surface every problem in a
declarative fixture, generator, property, suite, report or coverage budget.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.foundation.validation import ValidationReport, validate_payload
from redscribe.v6.harness.types import (
    API_VERSION,
    DEFAULT_EXAMPLES,
    DEFAULT_SEED,
    DEFAULT_SHRINK_LIMIT,
    MAX_ALPHABET,
    MAX_CHOICE_OPTIONS,
    MAX_EXAMPLES,
    MAX_FIXTURE_COUNT,
    MAX_GENERATOR_DEPTH,
    MAX_LIST_SIZE,
    MAX_MAPPING_FIELDS,
    MAX_SEED,
    MAX_SHRINK_STEPS,
    MAX_SUITE_CASES,
    MAX_TAGS,
    MAX_TEXT_LENGTH,
    CaseKind,
    CaseStatus,
    FixtureKind,
    GeneratorKind,
    ReportFormat,
    normalize_relative_path,
)

CODE_MISSING_FIELD = "missing_field"
CODE_UNKNOWN_FIELD = "unknown_field"
CODE_INVALID_TYPE = "invalid_type"
CODE_INVALID_VALUE = "invalid_value"
CODE_INVALID_KIND = "invalid_kind"
CODE_INVALID_NAME = "invalid_name"
CODE_INVALID_PATH = "invalid_path"
CODE_INVALID_SEED = "invalid_seed"
CODE_INVALID_RANGE = "invalid_range"
CODE_INVALID_STATUS = "invalid_status"
CODE_INVALID_FORMAT = "invalid_format"
CODE_DUPLICATE = "duplicate_entry"
CODE_TOO_LONG = "too_long"
CODE_TOO_MANY = "too_many"
CODE_TOO_DEEP = "too_deep"

_NAME = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$")
_MODULE = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$")
_PRINTABLE = re.compile(r"^[\x20-\x7e]+$")


class HarnessValidationError(ValueError):
    """Raised when a payload fails structured validation.

    The error carries the full issue tuple so callers can render every problem
    rather than only the first message.
    """

    def __init__(self, issues: tuple[ValidationIssue, ...], code: str = ""):
        message = issues[0].message if issues else "Validation failed"
        super().__init__(message)
        self.code = code or (issues[0].code if issues else "validation_failed")
        self.issues = issues

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "code": self.code,
            "message": str(self),
            "issues": [issue.as_dict() for issue in self.issues],
        }


def raise_for_report(report: ValidationReport, code: str = "") -> None:
    """Raise :class:`HarnessValidationError` when a report has issues."""
    if not report.ok:
        raise HarnessValidationError(report.issues, code)


def _issue(code: str, message: str, path: str) -> ValidationIssue:
    return ValidationIssue(code=code, message=message, path=path)


def _join(path: str, key: str | int) -> str:
    if isinstance(key, int):
        return f"{path}[{key}]"
    return f"{path}.{key}" if path else key


def validate_name(raw: object, path: str = "name") -> tuple[ValidationIssue, ...]:
    """Validate a lowercase dotted harness name."""
    if not isinstance(raw, str):
        return (_issue(CODE_INVALID_TYPE, "Name must be a string", path),)
    if not raw or len(raw) > 96:
        return (_issue(CODE_INVALID_NAME, "Name must be 1-96 characters", path),)
    if not _NAME.match(raw):
        return (
            _issue(
                CODE_INVALID_NAME,
                "Name must start with a letter and use lowercase segments",
                path,
            ),
        )
    return ()


def validate_seed(raw: object, path: str = "seed") -> tuple[ValidationIssue, ...]:
    """Validate an explicit 64-bit PRNG seed."""
    if not isinstance(raw, int) or isinstance(raw, bool):
        return (_issue(CODE_INVALID_TYPE, "Seed must be an integer", path),)
    if not 0 <= raw <= MAX_SEED:
        return (_issue(CODE_INVALID_SEED, f"Seed must be between 0 and {MAX_SEED}", path),)
    return ()


def validate_path(raw: object, path: str = "path") -> tuple[ValidationIssue, ...]:
    """Validate a relative golden or snapshot path."""
    if not isinstance(raw, str):
        return (_issue(CODE_INVALID_TYPE, "Path must be a string", path),)
    try:
        normalize_relative_path(raw)
    except ValueError as error:
        return (_issue(CODE_INVALID_PATH, str(error), path),)
    return ()


def validate_status(raw: object, path: str = "status") -> tuple[ValidationIssue, ...]:
    """Validate a case status."""
    if isinstance(raw, CaseStatus):
        return ()
    if not isinstance(raw, str):
        return (_issue(CODE_INVALID_TYPE, "Status must be a string", path),)
    try:
        CaseStatus.parse(raw)
    except ValueError:
        return (_issue(CODE_INVALID_STATUS, f"Unknown case status: {raw}", path),)
    return ()


def validate_format(raw: object, path: str = "format") -> tuple[ValidationIssue, ...]:
    """Validate a report format."""
    if isinstance(raw, ReportFormat):
        return ()
    if not isinstance(raw, str):
        return (_issue(CODE_INVALID_TYPE, "Format must be a string", path),)
    try:
        ReportFormat.parse(raw)
    except ValueError:
        return (_issue(CODE_INVALID_FORMAT, f"Unknown report format: {raw}", path),)
    return ()


def _int_field(
    report: ValidationReport,
    raw: Mapping[str, Any],
    key: str,
    path: str,
    *,
    default: int | None = None,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int | None:
    value = raw.get(key, default)
    child = _join(path, key)
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool):
        report.error(CODE_INVALID_TYPE, f"{key} must be an integer", child)
        return None
    if minimum is not None and value < minimum:
        report.error(CODE_INVALID_RANGE, f"{key} must be at least {minimum}", child)
    if maximum is not None and value > maximum:
        report.error(CODE_INVALID_RANGE, f"{key} must be at most {maximum}", child)
    return value


def _text_field(
    report: ValidationReport,
    raw: Mapping[str, Any],
    key: str,
    path: str,
    *,
    default: str | None = None,
    required: bool = False,
) -> str | None:
    value = raw.get(key, default)
    child = _join(path, key)
    if value is None:
        if required:
            report.error(CODE_MISSING_FIELD, f"Missing field: {key}", child)
        return None
    if not isinstance(value, str):
        report.error(CODE_INVALID_TYPE, f"{key} must be a string", child)
        return None
    return value


def _unknown_keys(
    report: ValidationReport,
    raw: Mapping[str, Any],
    allowed: frozenset[str],
    path: str,
) -> None:
    for key in sorted(set(raw) - allowed):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown field: {key}", _join(path, key))


def validate_generator(
    raw: object,
    path: str = "generator",
    *,
    depth: int = 0,
) -> ValidationReport:
    """Recursively validate one declarative generator mapping."""
    report = ValidationReport()
    if depth > MAX_GENERATOR_DEPTH:
        return report.error(
            CODE_TOO_DEEP,
            f"Generator nesting exceeds {MAX_GENERATOR_DEPTH}",
            path,
        )
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Generator must be a mapping", path)
    kind_text = raw.get("kind")
    if kind_text is None:
        return report.error(CODE_MISSING_FIELD, "Missing field: kind", _join(path, "kind"))
    try:
        kind = GeneratorKind.parse(str(kind_text))
    except ValueError:
        return report.error(
            CODE_INVALID_KIND, f"Unknown generator kind: {kind_text}", _join(path, "kind")
        )
    if kind is GeneratorKind.INT_RANGE:
        _unknown_keys(report, raw, frozenset({"kind", "minimum", "maximum"}), path)
        minimum = _int_field(report, raw, "minimum", path, default=0)
        maximum = _int_field(report, raw, "maximum", path, default=100)
        if minimum is not None and maximum is not None and minimum > maximum:
            report.error(CODE_INVALID_RANGE, "minimum cannot exceed maximum", path)
    elif kind is GeneratorKind.TEXT:
        _unknown_keys(
            report,
            raw,
            frozenset({"kind", "alphabet", "min_length", "max_length"}),
            path,
        )
        alphabet = _text_field(report, raw, "alphabet", path, default="abcdefghijklmnopqrstuvwxyz")
        if alphabet is not None:
            if not _PRINTABLE.match(alphabet):
                report.error(
                    CODE_INVALID_VALUE, "Alphabet must be printable ASCII", _join(path, "alphabet")
                )
            elif len(set(alphabet)) != len(alphabet):
                report.error(
                    CODE_INVALID_VALUE,
                    "Alphabet characters must be unique",
                    _join(path, "alphabet"),
                )
            elif len(alphabet) > MAX_ALPHABET:
                report.error(
                    CODE_TOO_MANY,
                    f"Alphabet supports at most {MAX_ALPHABET}",
                    _join(path, "alphabet"),
                )
        minimum = _int_field(report, raw, "min_length", path, default=0, minimum=0)
        maximum = _int_field(
            report,
            raw,
            "max_length",
            path,
            default=12,
            minimum=0,
            maximum=MAX_TEXT_LENGTH,
        )
        if minimum is not None and maximum is not None and minimum > maximum:
            report.error(CODE_INVALID_RANGE, "min_length cannot exceed max_length", path)
    elif kind is GeneratorKind.CHOICE:
        _unknown_keys(report, raw, frozenset({"kind", "options"}), path)
        options = raw.get("options", ())
        if isinstance(options, (str, bytes)) or not isinstance(options, Sequence):
            report.error(CODE_INVALID_TYPE, "options must be a sequence", _join(path, "options"))
        else:
            if not options:
                report.error(
                    CODE_INVALID_VALUE, "Choice needs at least one option", _join(path, "options")
                )
            if len(options) > MAX_CHOICE_OPTIONS:
                report.error(
                    CODE_TOO_MANY,
                    f"Choice supports at most {MAX_CHOICE_OPTIONS}",
                    _join(path, "options"),
                )
            seen: set[str] = set()
            for position, option in enumerate(options):
                child = f"{_join(path, 'options')}[{position}]"
                if not isinstance(option, str) or not option:
                    report.error(CODE_INVALID_VALUE, "Option must be non-empty text", child)
                elif option in seen:
                    report.error(CODE_DUPLICATE, f"Duplicate option: {option}", child)
                else:
                    seen.add(option)
    elif kind is GeneratorKind.CONSTANT:
        _unknown_keys(report, raw, frozenset({"kind", "value"}), path)
        _text_field(report, raw, "value", path, default="")
    elif kind is GeneratorKind.LIST:
        _unknown_keys(
            report,
            raw,
            frozenset({"kind", "element", "min_size", "max_size"}),
            path,
        )
        element = raw.get("element")
        if not isinstance(element, Mapping):
            report.error(
                CODE_MISSING_FIELD, "List requires an element generator", _join(path, "element")
            )
        else:
            report.merge(validate_generator(element, _join(path, "element"), depth=depth + 1))
        minimum = _int_field(
            report, raw, "min_size", path, default=0, minimum=0, maximum=MAX_LIST_SIZE
        )
        maximum = _int_field(
            report, raw, "max_size", path, default=5, minimum=0, maximum=MAX_LIST_SIZE
        )
        if minimum is not None and maximum is not None and minimum > maximum:
            report.error(CODE_INVALID_RANGE, "min_size cannot exceed max_size", path)
    else:
        _unknown_keys(report, raw, frozenset({"kind", "fields"}), path)
        fields = raw.get("fields")
        if not isinstance(fields, Mapping) or not fields:
            report.error(CODE_MISSING_FIELD, "Mapping requires fields", _join(path, "fields"))
        else:
            if len(fields) > MAX_MAPPING_FIELDS:
                report.error(
                    CODE_TOO_MANY,
                    f"Mapping supports at most {MAX_MAPPING_FIELDS}",
                    _join(path, "fields"),
                )
            for name in sorted(fields):
                child = _join(_join(path, "fields"), str(name))
                for problem in validate_name(name, child):
                    report.add(problem)
                entry = fields[name]
                if not isinstance(entry, Mapping):
                    report.error(CODE_INVALID_TYPE, "Field generator must be a mapping", child)
                else:
                    report.merge(validate_generator(entry, child, depth=depth + 1))
    return report


def validate_generator_set(raw: object, path: str = "generators") -> ValidationReport:
    """Validate a named collection of generators."""
    report = ValidationReport()
    if not isinstance(raw, Mapping) or not raw:
        return report.error(CODE_INVALID_TYPE, "Generators must be a non-empty mapping", path)
    for name in sorted(raw):
        child = _join(path, str(name))
        for problem in validate_name(name, child):
            report.add(problem)
        report.merge(validate_generator(raw[name], child))
    return report


def validate_fixture_spec(raw: object, path: str = "fixture") -> ValidationReport:
    """Validate a declarative fixture spec."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Fixture spec must be a mapping", path)
    _unknown_keys(
        report,
        raw,
        frozenset({"name", "kind", "count", "start", "template", "overrides", "pinned"}),
        path,
    )
    name = _text_field(report, raw, "name", path, required=True)
    if name is not None:
        for problem in validate_name(name, _join(path, "name")):
            report.add(problem)
    kind_text = raw.get("kind", FixtureKind.ENTITY.value)
    try:
        FixtureKind.parse(str(kind_text))
    except ValueError:
        report.error(CODE_INVALID_KIND, f"Unknown fixture kind: {kind_text}", _join(path, "kind"))
    count = _int_field(
        report,
        raw,
        "count",
        path,
        default=1,
        minimum=1,
        maximum=MAX_FIXTURE_COUNT,
    )
    start = _int_field(report, raw, "start", path, default=1, minimum=1)
    for key in ("template", "overrides"):
        value = raw.get(key, {})
        child = _join(path, key)
        if not isinstance(value, Mapping):
            report.error(CODE_INVALID_TYPE, f"{key} must be a mapping", child)
            continue
        report.merge(validate_payload(dict(value), path=child))
    pinned = raw.get("pinned", ())
    if isinstance(pinned, (str, bytes)) or not isinstance(pinned, Sequence):
        report.error(CODE_INVALID_TYPE, "pinned must be a sequence", _join(path, "pinned"))
    else:
        seen: set[int] = set()
        for position, entry in enumerate(pinned):
            child = f"{_join(path, 'pinned')}[{position}]"
            if not isinstance(entry, Mapping):
                report.error(CODE_INVALID_TYPE, "Pinned override must be a mapping", child)
                continue
            index = entry.get("index")
            if not isinstance(index, int) or isinstance(index, bool):
                report.error(
                    CODE_INVALID_TYPE, "Pinned index must be an integer", _join(child, "index")
                )
                continue
            if start is not None and count is not None and not start <= index < start + count:
                report.error(
                    CODE_INVALID_RANGE,
                    "Pinned index is outside the fixture range",
                    _join(child, "index"),
                )
            if index in seen:
                report.error(
                    CODE_DUPLICATE, f"Duplicate pinned index: {index}", _join(child, "index")
                )
            seen.add(index)
            updates = entry.get("overrides", {})
            if not isinstance(updates, Mapping):
                report.error(
                    CODE_INVALID_TYPE,
                    "Pinned overrides must be a mapping",
                    _join(child, "overrides"),
                )
            else:
                report.merge(validate_payload(dict(updates), path=_join(child, "overrides")))
    return report


def validate_property_spec(raw: object, path: str = "property") -> ValidationReport:
    """Validate a declarative property spec."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Property spec must be a mapping", path)
    _unknown_keys(
        report,
        raw,
        frozenset({"name", "target", "generators", "max_examples", "seed", "shrink_limit", "tags"}),
        path,
    )
    for key in ("name", "target"):
        value = _text_field(report, raw, key, path, required=True)
        if value is not None:
            for problem in validate_name(value, _join(path, key)):
                report.add(problem)
    generators = raw.get("generators")
    if generators is None:
        report.error(CODE_MISSING_FIELD, "Missing field: generators", _join(path, "generators"))
    else:
        report.merge(validate_generator_set(generators, _join(path, "generators")))
    _int_field(
        report,
        raw,
        "max_examples",
        path,
        default=DEFAULT_EXAMPLES,
        minimum=1,
        maximum=MAX_EXAMPLES,
    )
    seed = raw.get("seed", DEFAULT_SEED)
    for problem in validate_seed(seed, _join(path, "seed")):
        report.add(problem)
    _int_field(
        report,
        raw,
        "shrink_limit",
        path,
        default=DEFAULT_SHRINK_LIMIT,
        minimum=0,
        maximum=MAX_SHRINK_STEPS,
    )
    tags = raw.get("tags", ())
    if isinstance(tags, (str, bytes)) or not isinstance(tags, Sequence):
        report.error(CODE_INVALID_TYPE, "tags must be a sequence", _join(path, "tags"))
    else:
        if len(tags) > MAX_TAGS:
            report.error(
                CODE_TOO_MANY, f"At most {MAX_TAGS} tags are supported", _join(path, "tags")
            )
        seen: set[str] = set()
        for position, tag in enumerate(tags):
            child = f"{_join(path, 'tags')}[{position}]"
            if not isinstance(tag, str) or not tag:
                report.error(CODE_INVALID_VALUE, "Tag must be non-empty text", child)
            elif tag in seen:
                report.error(CODE_DUPLICATE, f"Duplicate tag: {tag}", child)
            else:
                seen.add(tag)
    return report


def validate_case_spec(raw: object, path: str = "case") -> ValidationReport:
    """Validate one suite case spec."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Case spec must be a mapping", path)
    _unknown_keys(
        report,
        raw,
        frozenset({"name", "target", "mode", "fixture", "property", "ticks", "skip", "expected"}),
        path,
    )
    for key in ("name", "target"):
        value = _text_field(report, raw, key, path, required=True)
        if value is not None:
            for problem in validate_name(value, _join(path, key)):
                report.add(problem)
    mode_text = raw.get("mode", CaseKind.ASSERTION.value)
    try:
        mode = CaseKind.parse(str(mode_text))
    except ValueError:
        report.error(CODE_INVALID_KIND, f"Unknown case mode: {mode_text}", _join(path, "mode"))
        mode = CaseKind.ASSERTION
    _int_field(report, raw, "ticks", path, default=1, minimum=1)
    skip = raw.get("skip", False)
    if not isinstance(skip, bool):
        report.error(CODE_INVALID_TYPE, "skip must be a boolean", _join(path, "skip"))
    expected = raw.get("expected", "")
    if not isinstance(expected, str):
        report.error(CODE_INVALID_TYPE, "expected must be a string", _join(path, "expected"))
    fixture = raw.get("fixture", "")
    property_name = raw.get("property", "")
    if not isinstance(fixture, str) or not isinstance(property_name, str):
        report.error(CODE_INVALID_TYPE, "fixture and property must be strings", path)
        return report
    if mode is CaseKind.FIXTURE and not fixture:
        report.error(
            CODE_MISSING_FIELD, "Fixture cases require a fixture name", _join(path, "fixture")
        )
    if mode is CaseKind.PROPERTY and not property_name:
        report.error(
            CODE_MISSING_FIELD,
            "Property cases require a property name",
            _join(path, "property"),
        )
    if mode is CaseKind.ASSERTION and (fixture or property_name):
        report.error(
            CODE_INVALID_VALUE,
            "Assertion cases cannot name fixtures or properties",
            path,
        )
    return report


def validate_suite_spec(raw: object, path: str = "suite") -> ValidationReport:
    """Validate a suite spec and its ordered cases."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Suite spec must be a mapping", path)
    _unknown_keys(report, raw, frozenset({"id", "name", "cases", "seed", "tags", "ticks"}), path)
    identifier = _text_field(report, raw, "id", path, required=True)
    if identifier is not None:
        for problem in validate_name(identifier, _join(path, "id")):
            report.add(problem)
    name = _text_field(report, raw, "name", path, required=True)
    if name is not None and not name.strip():
        report.error(CODE_INVALID_VALUE, "Suite name cannot be blank", _join(path, "name"))
    cases = raw.get("cases")
    if isinstance(cases, (str, bytes)) or not isinstance(cases, Sequence):
        report.error(CODE_INVALID_TYPE, "cases must be a sequence", _join(path, "cases"))
    else:
        if not cases:
            report.error(
                CODE_INVALID_VALUE, "Suite requires at least one case", _join(path, "cases")
            )
        if len(cases) > MAX_SUITE_CASES:
            report.error(
                CODE_TOO_MANY,
                f"Suite supports at most {MAX_SUITE_CASES} cases",
                _join(path, "cases"),
            )
        seen: set[str] = set()
        for position, entry in enumerate(cases):
            child = f"{_join(path, 'cases')}[{position}]"
            report.merge(validate_case_spec(entry, child))
            if isinstance(entry, Mapping) and isinstance(entry.get("name"), str):
                case_name = entry["name"]
                if case_name in seen:
                    report.error(
                        CODE_DUPLICATE, f"Duplicate case name: {case_name}", _join(child, "name")
                    )
                seen.add(case_name)
    seed = raw.get("seed", DEFAULT_SEED)
    for problem in validate_seed(seed, _join(path, "seed")):
        report.add(problem)
    tags = raw.get("tags", ())
    if isinstance(tags, (str, bytes)) or not isinstance(tags, Sequence):
        report.error(CODE_INVALID_TYPE, "tags must be a sequence", _join(path, "tags"))
    return report


def validate_report_payload(raw: object, path: str = "report") -> ValidationReport:
    """Validate a serialized test report."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Report must be a mapping", path)
    sequence = raw.get("sequence")
    if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 1:
        report.error(
            CODE_INVALID_RANGE, "sequence must be a positive integer", _join(path, "sequence")
        )
    for problem in validate_seed(raw.get("seed", DEFAULT_SEED), _join(path, "seed")):
        report.add(problem)
    suites = raw.get("suites", ())
    if isinstance(suites, (str, bytes)) or not isinstance(suites, Sequence):
        return report.error(CODE_INVALID_TYPE, "suites must be a sequence", _join(path, "suites"))
    seen: set[str] = set()
    for position, suite in enumerate(suites):
        child = f"{_join(path, 'suites')}[{position}]"
        if not isinstance(suite, Mapping):
            report.error(CODE_INVALID_TYPE, "Suite report must be a mapping", child)
            continue
        suite_id = suite.get("id")
        if not isinstance(suite_id, str) or not suite_id:
            report.error(CODE_MISSING_FIELD, "Suite report requires an id", _join(child, "id"))
        elif suite_id in seen:
            report.error(CODE_DUPLICATE, f"Duplicate suite id: {suite_id}", _join(child, "id"))
        else:
            seen.add(suite_id)
        cases = suite.get("cases", ())
        if isinstance(cases, (str, bytes)) or not isinstance(cases, Sequence):
            report.error(CODE_INVALID_TYPE, "cases must be a sequence", _join(child, "cases"))
            continue
        for index, case in enumerate(cases):
            case_path = f"{_join(child, 'cases')}[{index}]"
            if not isinstance(case, Mapping):
                report.error(CODE_INVALID_TYPE, "Case result must be a mapping", case_path)
                continue
            for key in ("id", "suite", "name"):
                value = case.get(key)
                if not isinstance(value, str) or not value:
                    report.error(
                        CODE_MISSING_FIELD, f"Case result requires {key}", _join(case_path, key)
                    )
            if isinstance(suite_id, str) and case.get("suite") not in (None, suite_id):
                report.error(
                    CODE_INVALID_VALUE,
                    "Case suite must match its parent suite",
                    _join(case_path, "suite"),
                )
            for problem in validate_status(case.get("status"), _join(case_path, "status")):
                report.add(problem)
            ticks = case.get("ticks", 0)
            if not isinstance(ticks, int) or isinstance(ticks, bool) or ticks < 0:
                report.error(
                    CODE_INVALID_RANGE,
                    "ticks must be a non-negative integer",
                    _join(case_path, "ticks"),
                )
            failure = case.get("failure")
            if failure is not None:
                if not isinstance(failure, Mapping):
                    report.error(
                        CODE_INVALID_TYPE, "failure must be a mapping", _join(case_path, "failure")
                    )
                else:
                    message = failure.get("message")
                    if not isinstance(message, str) or not message.strip():
                        report.error(
                            CODE_INVALID_VALUE,
                            "failure message cannot be blank",
                            _join(_join(case_path, "failure"), "message"),
                        )
    return report


def validate_run_payload(raw: object, path: str = "run") -> ValidationReport:
    """Validate a serialized harness run."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Run must be a mapping", path)
    sequence = raw.get("sequence")
    if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 1:
        report.error(
            CODE_INVALID_RANGE, "sequence must be a positive integer", _join(path, "sequence")
        )
    for problem in validate_seed(raw.get("seed", DEFAULT_SEED), _join(path, "seed")):
        report.add(problem)
    suite = raw.get("suite")
    if not isinstance(suite, str) or not suite:
        report.error(CODE_MISSING_FIELD, "Run requires a suite id", _join(path, "suite"))
    records = raw.get("records", ())
    if isinstance(records, (str, bytes)) or not isinstance(records, Sequence):
        report.error(CODE_INVALID_TYPE, "records must be a sequence", _join(path, "records"))
    else:
        for position, record in enumerate(records):
            child = f"{_join(path, 'records')}[{position}]"
            if not isinstance(record, Mapping):
                report.error(CODE_INVALID_TYPE, "Run record must be a mapping", child)
                continue
            for problem in validate_status(record.get("status"), _join(child, "status")):
                report.add(problem)
            if isinstance(suite, str) and record.get("suite") not in (None, suite):
                report.error(
                    CODE_INVALID_VALUE, "Record suite must match its run", _join(child, "suite")
                )
            ticks = record.get("ticks", 0)
            if not isinstance(ticks, int) or isinstance(ticks, bool) or ticks < 0:
                report.error(
                    CODE_INVALID_RANGE, "ticks must be non-negative", _join(child, "ticks")
                )
    if raw.get("report") is not None:
        report.merge(validate_report_payload(raw["report"], _join(path, "report")))
    return report


def validate_coverage_budget(raw: object, path: str = "budget") -> ValidationReport:
    """Validate a coverage budget payload."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Coverage budget must be a mapping", path)
    _unknown_keys(report, raw, frozenset({"total_budget", "minimum_ratio", "modules"}), path)
    _int_field(report, raw, "total_budget", path, default=0, minimum=0)
    ratio = raw.get("minimum_ratio", 0.8)
    if not isinstance(ratio, (int, float)) or isinstance(ratio, bool):
        report.error(
            CODE_INVALID_TYPE, "minimum_ratio must be numeric", _join(path, "minimum_ratio")
        )
    elif not 0.0 <= float(ratio) <= 1.0:
        report.error(
            CODE_INVALID_RANGE,
            "minimum_ratio must be between 0 and 1",
            _join(path, "minimum_ratio"),
        )
    modules = raw.get("modules", ())
    if isinstance(modules, (str, bytes)) or not isinstance(modules, Sequence):
        return report.error(CODE_INVALID_TYPE, "modules must be a sequence", _join(path, "modules"))
    seen: set[str] = set()
    for position, module in enumerate(modules):
        child = f"{_join(path, 'modules')}[{position}]"
        if not isinstance(module, Mapping):
            report.error(CODE_INVALID_TYPE, "Module entry must be a mapping", child)
            continue
        name = module.get("module")
        if not isinstance(name, str) or not _MODULE.match(name):
            report.error(CODE_INVALID_NAME, f"Invalid module name: {name}", _join(child, "module"))
        if isinstance(name, str):
            if name in seen:
                report.error(CODE_DUPLICATE, f"Duplicate module: {name}", _join(child, "module"))
            else:
                seen.add(name)
        total = _int_field(report, module, "total", child, default=0, minimum=0)
        covered = _int_field(report, module, "covered", child, default=0, minimum=0)
        if total is not None and covered is not None and covered > total:
            report.error(
                CODE_INVALID_RANGE,
                "covered cannot exceed total",
                _join(child, "covered"),
            )
    return report


def validate_path_value_payload(raw: object, path: str = "payload") -> ValidationReport:
    """Validate a golden or snapshot request carrying a path and content."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Payload must be a mapping", path)
    _unknown_keys(report, raw, frozenset({"path", "value", "content"}), path)
    for problem in validate_path(raw.get("path"), _join(path, "path")):
        report.add(problem)
    has_value = "value" in raw
    has_content = "content" in raw
    if not has_value and not has_content:
        report.error(
            CODE_MISSING_FIELD,
            "Payload requires value or content",
            path,
        )
    if has_content and not isinstance(raw.get("content"), str):
        report.error(CODE_INVALID_TYPE, "content must be a string", _join(path, "content"))
    if has_value:
        report.merge(validate_payload(raw.get("value"), path=_join(path, "value")))
    return report


def validate_version_payload(raw: object, path: str = "version") -> tuple[ValidationIssue, ...]:
    """Validate the harness API version string."""
    if raw is None:
        return ()
    if not isinstance(raw, str):
        return (_issue(CODE_INVALID_TYPE, "Version must be a string", path),)
    if raw != API_VERSION:
        return (_issue(CODE_INVALID_VALUE, f"Unsupported version: {raw}", path),)
    return ()


def first_issue_code(issues: Sequence[ValidationIssue]) -> str:
    """Return the code of the first issue, if any."""
    return issues[0].code if issues else ""
