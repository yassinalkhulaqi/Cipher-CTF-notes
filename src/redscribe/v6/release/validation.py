"""Deterministic payload validators for the release polish layer.

Validators never raise for bad input: they return a foundation
:class:`ValidationReport` full of structured issues with stable codes and
dotted paths. Constructors enforce hard invariants; these validators add
semantic checks that need whole-payload context, such as duplicate codes,
missing fields and cross-entry inconsistencies.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.release.budgets import (
    BudgetBaseline,
    BudgetSuite,
    Measurement,
    PerformanceBudget,
)
from redscribe.v6.release.flags import FlagDefinition, FlagSet
from redscribe.v6.release.notes import ReleaseNotes
from redscribe.v6.release.onboarding import Tour, TourProgress, TourStep
from redscribe.v6.release.surfaces import (
    EmptyState,
    EmptyStateCatalog,
    SkeletonLayout,
    SkeletonLibrary,
)
from redscribe.v6.release.taxonomy import AppError, ErrorCatalog
from redscribe.v6.release.types import (
    ErrorDomain,
    require_text,
)

CODE_INVALID_TYPE = "invalid_type"
CODE_INVALID_VALUE = "invalid_value"
CODE_MISSING_FIELD = "missing_field"
CODE_UNKNOWN_FIELD = "unknown_field"
CODE_DUPLICATE = "duplicate"
CODE_EMPTY = "empty_sequence"
CODE_INVALID_CODE = "invalid_code"
CODE_INVALID_VERSION = "invalid_version"
CODE_INVALID_URL = "invalid_url"

ERROR_FIELDS: frozenset[str] = frozenset(
    {"code", "domain", "severity", "message", "remediation", "retry", "retryable", "cause"}
)
BUDGET_FIELDS: frozenset[str] = frozenset(
    {"name", "operation", "max_ticks", "max_allocations", "description", "warn_ratio"}
)
MEASUREMENT_FIELDS: frozenset[str] = frozenset(
    {"budget", "ticks", "allocations", "sequence", "label"}
)
TOUR_FIELDS: frozenset[str] = frozenset({"id", "title", "description", "version", "steps"})
TOUR_STEP_FIELDS: frozenset[str] = frozenset(
    {"id", "anchor", "title", "body", "placement", "completion", "optional"}
)
EMPTY_STATE_FIELDS: frozenset[str] = frozenset(
    {"surface", "title", "message", "illustration", "primary", "secondary"}
)
SKELETON_FIELDS: frozenset[str] = frozenset({"name", "surface", "label", "blocks"})
NOTES_FIELDS: frozenset[str] = frozenset({"version", "title", "summary", "sections"})
FLAG_FIELDS: frozenset[str] = frozenset(
    {
        "key",
        "description",
        "default_enabled",
        "rollout",
        "allowlist",
        "denylist",
        "owner",
        "archived",
    }
)


def _require_mapping(
    raw: object,
    path: str,
    label: str,
) -> tuple[ValidationReport, Mapping[str, Any] | None]:
    """Return a report and the mapping, or an error report and ``None``."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        report.error(CODE_INVALID_TYPE, f"{label} must be a mapping", path)
        return report, None
    for key in raw:
        if not isinstance(key, str):
            report.error(CODE_INVALID_TYPE, f"{label} keys must be strings", path)
            return report, None
    return report, raw


def _unknown_fields(
    report: ValidationReport,
    raw: Mapping[str, Any],
    allowed: frozenset[str],
    path: str,
) -> None:
    """Report keys outside an allowlist."""
    for key in sorted(set(raw) - allowed):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown field: {key}", f"{path}.{key}")


def _missing_fields(
    report: ValidationReport,
    raw: Mapping[str, Any],
    required: Iterable[str],
    path: str,
) -> None:
    """Report required keys absent from a mapping."""
    for name in required:
        if name not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}")


def _capture(report: ValidationReport, build: object, path: str) -> None:
    """Call a constructor, converting its exception into one issue."""
    if not callable(build):
        return
    try:
        build()
    except (ValueError, TypeError, KeyError) as error:
        report.error(CODE_INVALID_VALUE, str(error), path)


def validate_error_payload(raw: object, path: str = "error") -> ValidationReport:
    """Validate one catalogued error mapping."""
    report, values = _require_mapping(raw, path, "error")
    if values is None:
        return report
    _missing_fields(report, values, ("code", "domain", "severity", "message"), path)
    _unknown_fields(report, values, ERROR_FIELDS, path)
    if "code" in values:
        code = values["code"]
        if not isinstance(code, str):
            report.error(CODE_INVALID_TYPE, "Code must be a string", f"{path}.code")
        elif not code:
            report.error(CODE_EMPTY, "Code cannot be blank", f"{path}.code")
    _capture(report, lambda: AppError.from_dict(values), path)
    return report


def validate_error_catalog(raw: object, path: str = "catalog") -> ValidationReport:
    """Validate a catalog object or a sequence of error payloads."""
    report = ValidationReport()
    if isinstance(raw, ErrorCatalog):
        entries: Sequence[object] = tuple(raw)
    elif isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        return report.error(CODE_INVALID_TYPE, "Catalog must be a sequence", path)
    else:
        entries = raw
    if not entries:
        report.error(CODE_EMPTY, "Catalog cannot be empty", path)
    seen: dict[str, int] = {}
    for position, entry in enumerate(entries):
        child = f"{path}[{position}]"
        if isinstance(entry, AppError):
            report.merge(validate_error_payload(entry.as_dict(), child))
            seen[entry.code] = seen.get(entry.code, 0) + 1
            continue
        report.merge(validate_error_payload(entry, child))
        code = entry.get("code") if isinstance(entry, Mapping) else None
        if isinstance(code, str) and code:
            seen[code] = seen.get(code, 0) + 1
    for code, count in sorted(seen.items()):
        if count > 1:
            report.error(CODE_DUPLICATE, f"Duplicate error code: {code}", path)
    if isinstance(raw, ErrorCatalog):
        for issue in raw.validate():
            report.add(issue)
    return report


def validate_budget_payload(raw: object, path: str = "budget") -> ValidationReport:
    """Validate one performance budget mapping."""
    report, values = _require_mapping(raw, path, "budget")
    if values is None:
        return report
    _missing_fields(report, values, ("name", "operation", "max_ticks", "max_allocations"), path)
    _unknown_fields(report, values, BUDGET_FIELDS, path)
    _capture(report, lambda: PerformanceBudget.from_dict(values), path)
    return report


def validate_measurement_payload(raw: object, path: str = "measurement") -> ValidationReport:
    """Validate one measurement mapping."""
    report, values = _require_mapping(raw, path, "measurement")
    if values is None:
        return report
    _missing_fields(report, values, ("budget", "ticks", "allocations"), path)
    _unknown_fields(report, values, MEASUREMENT_FIELDS, path)
    _capture(report, lambda: Measurement.from_dict(values), path)
    return report


def validate_baseline_payload(raw: object, path: str = "baseline") -> ValidationReport:
    """Validate a baseline mapping of budget names to cost pairs."""
    report, values = _require_mapping(raw, path, "baseline")
    if values is None:
        return report
    entries = values.get("entries", {})
    if not isinstance(entries, Mapping):
        report.error(CODE_INVALID_TYPE, "Baseline entries must be a mapping", f"{path}.entries")
        return report
    for name, pair in entries.items():
        child = f"{path}.entries.{name}"
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            report.error(CODE_INVALID_VALUE, "Baseline cost must be a pair", child)
            continue
        for position, value in enumerate(pair):
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                report.error(
                    CODE_INVALID_VALUE,
                    "Baseline costs must be non-negative integers",
                    f"{child}[{position}]",
                )
    _capture(report, lambda: BudgetBaseline.from_dict(values), path)
    return report


def validate_budget_suite(suite: BudgetSuite, path: str = "budgets") -> ValidationReport:
    """Validate a budget suite against measurements it may evaluate."""
    report = ValidationReport()
    for issue in suite.validate():
        report.add(issue)
    for budget in suite.ordered():
        if budget.warn_ratio >= 1.0:
            report.error(
                CODE_INVALID_VALUE,
                "warn_ratio must be below 1 so failures are distinguishable",
                f"{path}.{budget.name}.warn_ratio",
            )
    return report


def validate_tour_step_payload(raw: object, path: str = "step") -> ValidationReport:
    """Validate one tour step mapping."""
    report, values = _require_mapping(raw, path, "tour step")
    if values is None:
        return report
    _missing_fields(report, values, ("id", "anchor", "title", "body"), path)
    _unknown_fields(report, values, TOUR_STEP_FIELDS, path)
    if "anchor" in values and isinstance(values["anchor"], str):
        anchor = values["anchor"]
        if any(ch.isspace() for ch in anchor):
            report.error(CODE_INVALID_VALUE, "Anchor cannot contain whitespace", f"{path}.anchor")
    _capture(report, lambda: TourStep.from_dict(values), path)
    return report


def validate_tour_payload(raw: object, path: str = "tour") -> ValidationReport:
    """Validate a tour mapping including its steps."""
    report, values = _require_mapping(raw, path, "tour")
    if values is None:
        return report
    _missing_fields(report, values, ("id", "title", "steps"), path)
    _unknown_fields(report, values, TOUR_FIELDS, path)
    steps = values.get("steps")
    if steps is not None:
        if isinstance(steps, (str, bytes)) or not isinstance(steps, Sequence):
            report.error(CODE_INVALID_TYPE, "Steps must be a sequence", f"{path}.steps")
        else:
            if not steps:
                report.error(CODE_EMPTY, "Tour needs at least one step", f"{path}.steps")
            ids: list[str] = []
            anchors: list[str] = []
            for position, entry in enumerate(steps):
                report.merge(validate_tour_step_payload(entry, f"{path}.steps[{position}]"))
                if isinstance(entry, Mapping):
                    ids.append(str(entry.get("id", "")))
                    anchors.append(str(entry.get("anchor", "")))
            for label, values_seen in (("step id", ids), ("anchor", anchors)):
                duplicates = sorted(
                    {item for item in values_seen if values_seen.count(item) > 1 and item}
                )
                for duplicate in duplicates:
                    report.error(
                        CODE_DUPLICATE,
                        f"Duplicate {label}: {duplicate}",
                        f"{path}.steps",
                    )
    _capture(report, lambda: Tour.from_dict(values), path)
    return report


def validate_tour_progress_payload(raw: object, path: str = "progress") -> ValidationReport:
    """Validate a tour progress mapping."""
    report, values = _require_mapping(raw, path, "tour progress")
    if values is None:
        return report
    _missing_fields(report, values, ("tour_id",), path)
    completed = values.get("completed", ())
    if isinstance(completed, (str, bytes)) or not isinstance(completed, Sequence):
        report.error(CODE_INVALID_TYPE, "Completed steps must be a sequence", f"{path}.completed")
    else:
        counts: dict[str, int] = {}
        for item in completed:
            counts[str(item)] = counts.get(str(item), 0) + 1
        for step_id, count in sorted(counts.items()):
            if count > 1:
                report.error(
                    CODE_DUPLICATE,
                    f"Duplicate completed step: {step_id}",
                    f"{path}.completed",
                )
    _capture(report, lambda: TourProgress.from_dict(values), path)
    return report


def validate_empty_state_payload(raw: object, path: str = "empty_state") -> ValidationReport:
    """Validate one empty state mapping."""
    report, values = _require_mapping(raw, path, "empty state")
    if values is None:
        return report
    _missing_fields(report, values, ("surface", "title", "message", "illustration"), path)
    _unknown_fields(report, values, EMPTY_STATE_FIELDS, path)
    illustration = values.get("illustration")
    if illustration is not None and not isinstance(illustration, Mapping):
        report.error(
            CODE_INVALID_TYPE,
            "Illustration must be a mapping",
            f"{path}.illustration",
        )
    _capture(report, lambda: EmptyState.from_dict(values), path)
    return report


def validate_empty_catalog(catalog: EmptyStateCatalog, path: str = "empty") -> ValidationReport:
    """Validate the empty-state catalog for coverage and duplicates."""
    report = ValidationReport()
    for issue in catalog.validate():
        report.add(issue)
    for state in catalog.ordered():
        if not state.actions:
            report.error(
                CODE_MISSING_FIELD,
                "Empty state should offer at least one action",
                f"{path}.{state.surface.value}",
            )
    return report


def validate_skeleton_layout_payload(raw: object, path: str = "skeleton") -> ValidationReport:
    """Validate one skeleton layout mapping."""
    report, values = _require_mapping(raw, path, "skeleton")
    if values is None:
        return report
    _missing_fields(report, values, ("name", "surface", "blocks"), path)
    _unknown_fields(report, values, SKELETON_FIELDS, path)
    blocks = values.get("blocks")
    if blocks is not None:
        if isinstance(blocks, (str, bytes)) or not isinstance(blocks, Sequence):
            report.error(CODE_INVALID_TYPE, "Blocks must be a sequence", f"{path}.blocks")
        elif not blocks:
            report.error(CODE_EMPTY, "Skeleton needs at least one block", f"{path}.blocks")
        else:
            for position, entry in enumerate(blocks):
                if not isinstance(entry, Mapping):
                    report.error(
                        CODE_INVALID_TYPE,
                        "Block must be a mapping",
                        f"{path}.blocks[{position}]",
                    )
                    continue
                width = entry.get("width", 100)
                if not isinstance(width, int) or isinstance(width, bool) or not 1 <= width <= 100:
                    report.error(
                        CODE_INVALID_VALUE,
                        "Block width must be between 1 and 100",
                        f"{path}.blocks[{position}].width",
                    )
    _capture(report, lambda: SkeletonLayout.from_dict(values), path)
    return report


def validate_skeleton_library(
    library: SkeletonLibrary, path: str = "skeletons"
) -> ValidationReport:
    """Validate a skeleton library."""
    report = ValidationReport()
    for issue in library.validate():
        report.add(issue)
    if not library:
        report.error(CODE_EMPTY, "Skeleton library is empty", path)
    return report


def validate_release_notes_payload(raw: object, path: str = "notes") -> ValidationReport:
    """Validate a release notes mapping, including sections and links."""
    report, values = _require_mapping(raw, path, "release notes")
    if values is None:
        return report
    _missing_fields(report, values, ("version", "sections"), path)
    _unknown_fields(report, values, NOTES_FIELDS, path)
    version = values.get("version")
    if version is not None and not isinstance(version, str):
        report.error(CODE_INVALID_TYPE, "Version must be a string", f"{path}.version")
    sections = values.get("sections")
    if sections is not None:
        if isinstance(sections, (str, bytes)) or not isinstance(sections, Sequence):
            report.error(CODE_INVALID_TYPE, "Sections must be a sequence", f"{path}.sections")
        else:
            if not sections:
                report.error(CODE_EMPTY, "Notes need at least one section", f"{path}.sections")
            kinds: list[str] = []
            for position, entry in enumerate(sections):
                child = f"{path}.sections[{position}]"
                if not isinstance(entry, Mapping):
                    report.error(CODE_INVALID_TYPE, "Section must be a mapping", child)
                    continue
                kind = entry.get("section")
                kinds.append(str(kind))
                entries = entry.get("entries")
                if isinstance(entries, (str, bytes)) or not isinstance(entries, Sequence):
                    report.error(
                        CODE_INVALID_TYPE, "Entries must be a sequence", f"{child}.entries"
                    )
                    continue
                if not entries:
                    report.error(CODE_EMPTY, "Section needs at least one entry", f"{child}.entries")
                for entry_position, item in enumerate(entries):
                    if not isinstance(item, Mapping):
                        report.error(
                            CODE_INVALID_TYPE,
                            "Entry must be a mapping",
                            f"{child}.entries[{entry_position}]",
                        )
                        continue
                    summary = item.get("summary")
                    if not isinstance(summary, str) or not summary.strip():
                        report.error(
                            CODE_MISSING_FIELD,
                            "Entry summary is required",
                            f"{child}.entries[{entry_position}].summary",
                        )
                    links = item.get("links", ())
                    if isinstance(links, (str, bytes)) or not isinstance(links, Sequence):
                        report.error(
                            CODE_INVALID_TYPE,
                            "Links must be a sequence",
                            f"{child}.entries[{entry_position}].links",
                        )
                        continue
                    for link_position, link in enumerate(links):
                        link_path = f"{child}.entries[{entry_position}].links[{link_position}]"
                        if not isinstance(link, Mapping):
                            report.error(CODE_INVALID_TYPE, "Link must be a mapping", link_path)
                            continue
                        url = link.get("url")
                        if not isinstance(url, str) or not url.startswith("https://"):
                            report.error(
                                CODE_INVALID_URL,
                                "Link URL must use https",
                                f"{link_path}.url",
                            )
            for kind in sorted({item for item in kinds if kinds.count(item) > 1 and item}):
                report.error(CODE_DUPLICATE, f"Duplicate section: {kind}", f"{path}.sections")
    _capture(report, lambda: ReleaseNotes.from_dict(values), path)
    return report


def validate_flag_definition_payload(raw: object, path: str = "flag") -> ValidationReport:
    """Validate one feature flag definition mapping."""
    report, values = _require_mapping(raw, path, "flag")
    if values is None:
        return report
    _missing_fields(report, values, ("key",), path)
    _unknown_fields(report, values, FLAG_FIELDS, path)
    rollout = values.get("rollout", 0)
    if isinstance(rollout, bool) or not isinstance(rollout, int) or not 0 <= rollout <= 100:
        report.error(
            CODE_INVALID_VALUE,
            "Rollout must be an integer between 0 and 100",
            f"{path}.rollout",
        )
    allow = values.get("allowlist", ())
    deny = values.get("denylist", ())
    if isinstance(allow, (str, bytes)) or not isinstance(allow, Sequence):
        report.error(CODE_INVALID_TYPE, "Allowlist must be a sequence", f"{path}.allowlist")
    elif isinstance(deny, (str, bytes)) or not isinstance(deny, Sequence):
        report.error(CODE_INVALID_TYPE, "Denylist must be a sequence", f"{path}.denylist")
    else:
        overlap = sorted({str(item) for item in allow} & {str(item) for item in deny})
        for subject in overlap:
            report.error(
                CODE_INVALID_VALUE,
                f"Subject is both allowed and denied: {subject}",
                f"{path}.allowlist",
            )
    _capture(report, lambda: FlagDefinition.from_dict(values), path)
    return report


def validate_flag_set(flag_set: FlagSet, path: str = "flags") -> ValidationReport:
    """Validate a flag set and its rollout coverage."""
    report = ValidationReport()
    for issue in flag_set.validate():
        report.add(issue)
    for definition in flag_set:
        if definition.archived and definition.allowlist:
            report.error(
                CODE_INVALID_VALUE,
                "Archived flags should not keep an allowlist",
                f"{path}.{definition.key}.allowlist",
            )
    return report


def validate_domain_coverage(
    catalog: ErrorCatalog,
    required: Iterable[ErrorDomain] = (),
) -> ValidationReport:
    """Validate that a catalog covers required domains."""
    report = ValidationReport()
    present = set(catalog.domains())
    for domain in required:
        resolved = ErrorDomain.parse(domain)
        if resolved not in present:
            report.error(
                CODE_MISSING_FIELD,
                f"Catalog has no errors for domain {resolved.value}",
                f"catalog.{resolved.value}",
            )
    return report


def summarize_issues(issues: Iterable[ValidationIssue]) -> dict[str, int]:
    """Count issues per code."""
    counts: dict[str, int] = {}
    for issue in issues:
        counts[issue.code] = counts.get(issue.code, 0) + 1
    return dict(sorted(counts.items()))


def first_message(report: ValidationReport, fallback: str = "Validation failed") -> str:
    """Return the first issue message of a report or a fallback."""
    first = report.first()
    return fallback if first is None else first.message


def require_text_field(
    report: ValidationReport,
    raw: Mapping[str, Any],
    name: str,
    path: str,
) -> str:
    """Validate one required text field and return its value (or empty)."""
    value = raw.get(name)
    if value is None:
        report.error(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}")
        return ""
    try:
        return require_text(value, name, 512)
    except ValueError as error:
        report.error(CODE_INVALID_VALUE, str(error), f"{path}.{name}")
        return ""
