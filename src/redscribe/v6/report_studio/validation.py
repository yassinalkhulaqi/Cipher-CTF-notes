"""Structured validation for report studio payloads and models.

Validators are deterministic and accumulate :class:`ValidationIssue` values
instead of raising, so one API call can report every problem in a document.
Codes are stable strings shared with the TypeScript mirror.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from redscribe.v6.report_studio.types import (
    IMAGE_MIME_TYPES,
    MAX_BLOCKS_PER_SECTION,
    MAX_CAPTION_LENGTH,
    MAX_CODE_LENGTH,
    MAX_FINDINGS,
    MAX_ID_LENGTH,
    MAX_LIST_ITEMS,
    MAX_MARGIN,
    MAX_NAME_LENGTH,
    MAX_POLICY_LINES,
    MAX_SECTIONS,
    MAX_TABLE_COLUMNS,
    MAX_TABLE_ROWS,
    MAX_TEXT_LENGTH,
    BlockKind,
    ColorPalette,
    ExportFormat,
    FindingSeverity,
    Margins,
    PageLayout,
    PageSize,
    ReportDocument,
    ReportTemplate,
    Section,
    Theme,
    TypographyScale,
    ValidationIssue,
    canonical_json,
)

CODE_INVALID_TYPE = "invalid_type"
CODE_INVALID_VALUE = "invalid_value"
CODE_INVALID_ID = "invalid_id"
CODE_INVALID_KIND = "invalid_kind"
CODE_INVALID_COLOR = "invalid_color"
CODE_INVALID_ENUM = "invalid_enum"
CODE_MISSING_FIELD = "missing_field"
CODE_UNKNOWN_FIELD = "unknown_field"
CODE_DUPLICATE_ID = "duplicate_id"
CODE_TOO_LONG = "too_long"
CODE_TOO_MANY = "too_many"
CODE_OUT_OF_RANGE = "out_of_range"
CODE_EMPTY_SECTION = "empty_section"
CODE_MISSING_SECTION = "missing_section"
CODE_UNKNOWN_THEME = "unknown_theme"
CODE_UNKNOWN_TEMPLATE = "unknown_template"
CODE_INVALID_CHECKSUM = "invalid_checksum"

MAX_RAW_TEXT = MAX_TEXT_LENGTH


@dataclass(slots=True)
class ValidationReport:
    """An accumulator of validation issues with merge and summary helpers."""

    _issues: list[ValidationIssue] = field(default_factory=list)

    @classmethod
    def of(cls, issues: Iterable[ValidationIssue]) -> ValidationReport:
        """Build a report from an issue sequence."""
        return cls(_issues=list(issues))

    @property
    def issues(self) -> tuple[ValidationIssue, ...]:
        """Return recorded issues in insertion order."""
        return tuple(self._issues)

    @property
    def ok(self) -> bool:
        """Return whether no issues were recorded."""
        return not self._issues

    @property
    def errors(self) -> tuple[ValidationIssue, ...]:
        """Return recorded issues (all issues are errors in this module)."""
        return self.issues

    def add(self, issue: ValidationIssue) -> ValidationReport:
        """Append one issue and return this report."""
        self._issues.append(issue)
        return self

    def error(self, code: str, message: str, path: str = "") -> ValidationReport:
        """Append one error issue."""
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
        """Return the first issue, if any."""
        return self._issues[0] if self._issues else None

    def codes(self) -> tuple[str, ...]:
        """Return the issue codes in order."""
        return tuple(issue.code for issue in self._issues)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "ok": self.ok,
            "count": len(self._issues),
            "issues": [i.as_dict() for i in self._issues],
        }


def issue(code: str, message: str, path: str = "") -> ValidationIssue:
    """Build one validation issue."""
    return ValidationIssue(code=code, message=message, path=path)


def _type_name(value: object) -> str:
    return type(value).__name__


def _as_int(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _as_float(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) and math.isfinite(float(value)):
        return float(value)
    return None


def validate_id_value(raw: object, path: str = "id") -> tuple[ValidationIssue, ...]:
    """Validate a short identifier."""
    if not isinstance(raw, str):
        return (issue(CODE_INVALID_TYPE, "Identifier must be a string", path),)
    if not raw:
        return (issue(CODE_INVALID_ID, "Identifier cannot be blank", path),)
    if len(raw) > MAX_ID_LENGTH:
        return (issue(CODE_TOO_LONG, f"Identifier exceeds {MAX_ID_LENGTH} characters", path),)
    if not all(char.isalnum() or char in "._-" for char in raw) or not raw[0].isalnum():
        return (issue(CODE_INVALID_ID, "Identifier contains unsupported characters", path),)
    return ()


def validate_text_value(
    raw: object,
    path: str,
    *,
    allow_empty: bool = False,
    maximum: int = MAX_RAW_TEXT,
) -> tuple[ValidationIssue, ...]:
    """Validate bounded text."""
    if not isinstance(raw, str):
        return (issue(CODE_INVALID_TYPE, "Value must be text", path),)
    if not allow_empty and not raw.strip():
        return (issue(CODE_INVALID_VALUE, "Value cannot be blank", path),)
    if len(raw) > maximum:
        return (issue(CODE_TOO_LONG, f"Value exceeds {maximum} characters", path),)
    return ()


def validate_margins(raw: object, path: str = "margins") -> ValidationReport:
    """Validate page margins from a mapping or typed value."""
    report = ValidationReport()
    if isinstance(raw, Margins):
        return report
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Margins must be a mapping", path)
    allowed = {"top", "right", "bottom", "left"}
    for key in sorted(set(raw) - allowed):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown margin: {key}", f"{path}.{key}")
    for side in ("top", "right", "bottom", "left"):
        value = raw.get(side, 56.0)
        number = _as_float(value)
        if number is None:
            report.error(CODE_INVALID_TYPE, f"Margin {side} must be numeric", f"{path}.{side}")
        elif not 0.0 <= number <= MAX_MARGIN:
            report.error(
                CODE_OUT_OF_RANGE,
                f"Margin {side} must be between 0 and {MAX_MARGIN}",
                f"{path}.{side}",
            )
    return report


def validate_page_layout(raw: object, path: str = "layout") -> ValidationReport:
    """Validate a page layout from a mapping or typed value."""
    report = ValidationReport()
    if isinstance(raw, PageLayout):
        return report
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Layout must be a mapping", path)
    allowed = {
        "size",
        "orientation",
        "margins",
        "header_height",
        "footer_height",
        "show_header",
        "show_footer",
        "header_text",
        "footer_text",
        "page_numbers",
    }
    for key in sorted(set(raw) - allowed):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown layout field: {key}", f"{path}.{key}")
    if "size" in raw:
        try:
            PageSize.parse(str(raw["size"]))
        except ValueError:
            report.error(
                CODE_INVALID_ENUM,
                f"Unknown page size: {raw['size']}",
                f"{path}.size",
            )
    if "orientation" in raw:
        orientation = str(raw["orientation"]).strip().casefold()
        if orientation not in {"portrait", "landscape"}:
            report.error(
                CODE_INVALID_ENUM,
                f"Unknown orientation: {raw['orientation']}",
                f"{path}.orientation",
            )
    if "margins" in raw:
        report.merge(validate_margins(raw["margins"], f"{path}.margins"))
    for key in ("header_height", "footer_height"):
        if key in raw:
            number = _as_float(raw[key])
            if number is None or not 0.0 <= number <= 200.0:
                report.error(CODE_OUT_OF_RANGE, f"{key} must be 0-200", f"{path}.{key}")
    for key in ("show_header", "show_footer", "page_numbers"):
        if key in raw and not isinstance(raw[key], bool):
            report.error(CODE_INVALID_TYPE, f"{key} must be a boolean", f"{path}.{key}")
    for key in ("header_text", "footer_text"):
        if key in raw:
            report.extend(
                validate_text_value(
                    raw[key],
                    f"{path}.{key}",
                    allow_empty=True,
                    maximum=MAX_NAME_LENGTH,
                )
            )
    return report


def validate_type_style(raw: object, path: str) -> ValidationReport:
    """Validate one typographic style."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Type style must be a mapping", path)
    allowed = {"size", "line_height", "weight", "letter_spacing"}
    for key in sorted(set(raw) - allowed):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown type style field: {key}", f"{path}.{key}")
    size = _as_float(raw.get("size", 10.0))
    if size is None or not 4.0 <= size <= 72.0:
        report.error(CODE_OUT_OF_RANGE, "Font size must be 4-72", f"{path}.size")
    line_height = _as_float(raw.get("line_height", 1.4))
    if line_height is None or not 0.8 <= line_height <= 3.0:
        report.error(CODE_OUT_OF_RANGE, "Line height must be 0.8-3.0", f"{path}.line_height")
    weight = _as_int(raw.get("weight", 400))
    if weight is None or weight % 100 != 0 or not 100 <= weight <= 900:
        report.error(
            CODE_OUT_OF_RANGE, "Weight must be a 100-900 multiple of 100", f"{path}.weight"
        )
    spacing = _as_float(raw.get("letter_spacing", 0.0))
    if spacing is None or not -1.0 <= spacing <= 5.0:
        report.error(CODE_OUT_OF_RANGE, "Letter spacing must be -1..5", f"{path}.letter_spacing")
    return report


def validate_typography(raw: object, path: str = "typography") -> ValidationReport:
    """Validate a full type ramp."""
    report = ValidationReport()
    if isinstance(raw, TypographyScale):
        return report
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Typography must be a mapping", path)
    allowed = {"body", "heading1", "heading2", "heading3", "caption", "code", "table"}
    for key in sorted(set(raw) - allowed):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown typography field: {key}", f"{path}.{key}")
    for key in sorted(allowed & set(raw)):
        report.merge(validate_type_style(raw[key], f"{path}.{key}"))
    return report


def validate_palette(raw: object, path: str = "palette") -> ValidationReport:
    """Validate a color palette, requiring ``#rrggbb`` values."""
    report = ValidationReport()
    if isinstance(raw, ColorPalette):
        return report
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Palette must be a mapping", path)
    known = set(ColorPalette().as_dict())
    for key in sorted(set(raw) - known):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown palette color: {key}", f"{path}.{key}")
    for key in sorted(known & set(raw)):
        value = raw[key]
        if not isinstance(value, str) or not (
            len(value.strip()) == 7 and value.strip().startswith("#")
        ):
            report.error(CODE_INVALID_COLOR, "Color must use #rrggbb", f"{path}.{key}")
            continue
        body = value.strip()[1:]
        if any(char not in "0123456789abcdefABCDEF" for char in body):
            report.error(CODE_INVALID_COLOR, "Color must use #rrggbb", f"{path}.{key}")
    return report


def validate_theme(raw: object, path: str = "theme") -> ValidationReport:
    """Validate a theme mapping or typed theme."""
    report = ValidationReport()
    if isinstance(raw, Theme):
        return report
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Theme must be a mapping", path)
    allowed = {
        "id",
        "name",
        "description",
        "typography",
        "palette",
        "spacing",
        "monochrome",
        "print_safe",
    }
    for key in sorted(set(raw) - allowed):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown theme field: {key}", f"{path}.{key}")
    for key in ("id", "name"):
        if key not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {key}", f"{path}.{key}")
    if "id" in raw:
        report.extend(validate_id_value(raw["id"], f"{path}.id"))
    if "name" in raw:
        report.extend(validate_text_value(raw["name"], f"{path}.name", maximum=MAX_NAME_LENGTH))
    if "description" in raw:
        report.extend(
            validate_text_value(
                raw["description"],
                f"{path}.description",
                allow_empty=True,
                maximum=MAX_CAPTION_LENGTH,
            )
        )
    if "typography" in raw:
        report.merge(validate_typography(raw["typography"], f"{path}.typography"))
    if "palette" in raw:
        report.merge(validate_palette(raw["palette"], f"{path}.palette"))
    if "spacing" in raw:
        spacing = raw["spacing"]
        if not isinstance(spacing, Mapping):
            report.error(CODE_INVALID_TYPE, "Spacing must be a mapping", f"{path}.spacing")
        else:
            for key in sorted(set(spacing) - {"unit", "block_gap", "section_gap", "page_gap"}):
                report.error(
                    CODE_UNKNOWN_FIELD,
                    f"Unknown spacing token: {key}",
                    f"{path}.spacing.{key}",
                )
            for key, value in spacing.items():
                number = _as_float(value)
                if number is None or not 0.0 <= number <= 96.0:
                    report.error(
                        CODE_OUT_OF_RANGE,
                        f"Spacing {key} must be 0-96",
                        f"{path}.spacing.{key}",
                    )
    for key in ("monochrome", "print_safe"):
        if key in raw and not isinstance(raw[key], bool):
            report.error(CODE_INVALID_TYPE, f"{key} must be a boolean", f"{path}.{key}")
    return report


def validate_block(raw: object, path: str = "block") -> ValidationReport:
    """Validate one block mapping with kind-specific rules."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Block must be a mapping", path)
    kind_raw = raw.get("kind")
    try:
        kind = BlockKind.parse(str(kind_raw))
    except ValueError:
        return report.error(CODE_INVALID_KIND, f"Unknown block kind: {kind_raw}", f"{path}.kind")
    if "block_id" not in raw:
        report.error(CODE_MISSING_FIELD, "Missing block_id", f"{path}.block_id")
    else:
        report.extend(validate_id_value(raw["block_id"], f"{path}.block_id"))
    if kind is BlockKind.HEADING:
        report.extend(validate_text_value(raw.get("text"), f"{path}.text", maximum=MAX_NAME_LENGTH))
        level = _as_int(raw.get("level", 1))
        if level is None or not 1 <= level <= 3:
            report.error(CODE_OUT_OF_RANGE, "Heading level must be 1-3", f"{path}.level")
    elif kind is BlockKind.PARAGRAPH:
        report.extend(validate_text_value(raw.get("text"), f"{path}.text"))
        align = raw.get("align", "left")
        if str(align).strip().casefold() not in {"left", "center", "right", "justify"}:
            report.error(CODE_INVALID_ENUM, f"Unknown alignment: {align}", f"{path}.align")
    elif kind is BlockKind.CODE:
        report.extend(validate_text_value(raw.get("code"), f"{path}.code", maximum=MAX_CODE_LENGTH))
        report.extend(
            validate_text_value(
                raw.get("language", "text"),
                f"{path}.language",
                allow_empty=True,
                maximum=40,
            )
        )
        report.extend(
            validate_text_value(
                raw.get("caption", ""),
                f"{path}.caption",
                allow_empty=True,
                maximum=MAX_CAPTION_LENGTH,
            )
        )
    elif kind is BlockKind.TABLE:
        columns = raw.get("columns")
        if isinstance(columns, Sequence) and not isinstance(columns, (str, bytes)):
            if not columns:
                report.error(
                    CODE_INVALID_VALUE, "Table needs at least one column", f"{path}.columns"
                )
            if len(columns) > MAX_TABLE_COLUMNS:
                report.error(
                    CODE_TOO_MANY,
                    f"Table supports at most {MAX_TABLE_COLUMNS} columns",
                    f"{path}.columns",
                )
            for position, column in enumerate(columns):
                report.extend(
                    validate_text_value(
                        column, f"{path}.columns[{position}]", maximum=MAX_NAME_LENGTH
                    )
                )
            rows = raw.get("rows", ())
            if isinstance(rows, Sequence) and not isinstance(rows, (str, bytes)):
                if len(rows) > MAX_TABLE_ROWS:
                    report.error(
                        CODE_TOO_MANY,
                        f"Table supports at most {MAX_TABLE_ROWS} rows",
                        f"{path}.rows",
                    )
                for position, row in enumerate(rows):
                    if not isinstance(row, Sequence) or isinstance(row, (str, bytes)):
                        report.error(
                            CODE_INVALID_TYPE,
                            "Table row must be a sequence",
                            f"{path}.rows[{position}]",
                        )
                    elif len(row) != len(columns):
                        report.error(
                            CODE_INVALID_VALUE,
                            "Table row must match the column count",
                            f"{path}.rows[{position}]",
                        )
            else:
                report.error(CODE_INVALID_TYPE, "Table rows must be a sequence", f"{path}.rows")
        else:
            report.error(CODE_INVALID_TYPE, "Table columns must be a sequence", f"{path}.columns")
    elif kind is BlockKind.IMAGE:
        report.extend(
            validate_text_value(raw.get("alt"), f"{path}.alt", maximum=MAX_CAPTION_LENGTH)
        )
        mime = str(raw.get("mime", "image/png"))
        if mime not in IMAGE_MIME_TYPES:
            report.error(CODE_INVALID_ENUM, f"Unsupported image mime: {mime}", f"{path}.mime")
        for key in ("width_px", "height_px"):
            value = _as_int(raw.get(key, 0))
            if value is None or value < 0:
                report.error(CODE_OUT_OF_RANGE, f"{key} must be non-negative", f"{path}.{key}")
    elif kind is BlockKind.FINDINGS:
        report.extend(
            validate_text_value(raw.get("title"), f"{path}.title", maximum=MAX_NAME_LENGTH)
        )
        findings = raw.get("findings", ())
        if not isinstance(findings, Sequence) or isinstance(findings, (str, bytes)):
            report.error(CODE_INVALID_TYPE, "Findings must be a sequence", f"{path}.findings")
        else:
            if len(findings) > MAX_FINDINGS:
                report.error(
                    CODE_TOO_MANY,
                    f"Findings block supports at most {MAX_FINDINGS} entries",
                    f"{path}.findings",
                )
            for position, entry in enumerate(findings):
                child = f"{path}.findings[{position}]"
                if not isinstance(entry, Mapping):
                    report.error(CODE_INVALID_TYPE, "Finding must be a mapping", child)
                    continue
                report.extend(validate_id_value(entry.get("finding_id"), f"{child}.finding_id"))
                report.extend(
                    validate_text_value(
                        entry.get("title"), f"{child}.title", maximum=MAX_NAME_LENGTH
                    )
                )
                try:
                    FindingSeverity.parse(str(entry.get("severity", "medium")))
                except ValueError:
                    report.error(
                        CODE_INVALID_ENUM,
                        f"Unknown severity: {entry.get('severity')}",
                        f"{child}.severity",
                    )
                cvss = _as_float(entry.get("cvss", 0.0))
                if cvss is None or not 0.0 <= cvss <= 10.0:
                    report.error(CODE_OUT_OF_RANGE, "CVSS must be 0-10", f"{child}.cvss")
    elif kind is BlockKind.QUOTE:
        report.extend(validate_text_value(raw.get("text"), f"{path}.text"))
    elif kind is BlockKind.LIST:
        items = raw.get("items")
        if not isinstance(items, Sequence) or isinstance(items, (str, bytes)):
            report.error(CODE_INVALID_TYPE, "List items must be a sequence", f"{path}.items")
        else:
            if not items:
                report.error(CODE_INVALID_VALUE, "List needs at least one item", f"{path}.items")
            if len(items) > MAX_LIST_ITEMS:
                report.error(
                    CODE_TOO_MANY,
                    f"List supports at most {MAX_LIST_ITEMS} items",
                    f"{path}.items",
                )
            for position, item in enumerate(items):
                report.extend(validate_text_value(item, f"{path}.items[{position}]"))
        ordered = raw.get("ordered", False)
        if not isinstance(ordered, bool):
            report.error(CODE_INVALID_TYPE, "ordered must be a boolean", f"{path}.ordered")
    return report


def validate_section(raw: object, path: str = "section") -> ValidationReport:
    """Validate one section mapping."""
    report = ValidationReport()
    if isinstance(raw, Section):
        return report
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Section must be a mapping", path)
    allowed = {"id", "title", "blocks", "level", "page_break_before"}
    for key in sorted(set(raw) - allowed):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown section field: {key}", f"{path}.{key}")
    for key in ("id", "title"):
        if key not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {key}", f"{path}.{key}")
    if "id" in raw:
        report.extend(validate_id_value(raw["id"], f"{path}.id"))
    if "title" in raw:
        report.extend(validate_text_value(raw["title"], f"{path}.title", maximum=MAX_NAME_LENGTH))
    level = _as_int(raw.get("level", 1))
    if level is None or not 1 <= level <= 3:
        report.error(CODE_OUT_OF_RANGE, "Section level must be 1-3", f"{path}.level")
    if "page_break_before" in raw and not isinstance(raw["page_break_before"], bool):
        report.error(
            CODE_INVALID_TYPE,
            "page_break_before must be a boolean",
            f"{path}.page_break_before",
        )
    blocks = raw.get("blocks", ())
    if not isinstance(blocks, Sequence) or isinstance(blocks, (str, bytes)):
        report.error(CODE_INVALID_TYPE, "Section blocks must be a sequence", f"{path}.blocks")
    else:
        if len(blocks) > MAX_BLOCKS_PER_SECTION:
            report.error(
                CODE_TOO_MANY,
                f"Section supports at most {MAX_BLOCKS_PER_SECTION} blocks",
                f"{path}.blocks",
            )
        seen: set[str] = set()
        for position, entry in enumerate(blocks):
            child = f"{path}.blocks[{position}]"
            report.merge(validate_block(entry, child))
            if isinstance(entry, Mapping):
                block_id = entry.get("block_id")
                if isinstance(block_id, str):
                    if block_id in seen:
                        report.error(
                            CODE_DUPLICATE_ID,
                            f"Duplicate block id: {block_id}",
                            f"{child}.block_id",
                        )
                    seen.add(block_id)
    return report


def validate_template(raw: object, path: str = "template") -> ValidationReport:
    """Validate a template mapping or typed template."""
    report = ValidationReport()
    if isinstance(raw, ReportTemplate):
        return report
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Template must be a mapping", path)
    allowed = {
        "id",
        "name",
        "description",
        "theme_id",
        "layout",
        "sections",
        "widow_lines",
        "orphan_lines",
        "include_cover",
        "include_toc",
        "include_appendix",
        "appendix_title",
    }
    for key in sorted(set(raw) - allowed):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown template field: {key}", f"{path}.{key}")
    for key in ("id", "name"):
        if key not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {key}", f"{path}.{key}")
    if "id" in raw:
        report.extend(validate_id_value(raw["id"], f"{path}.id"))
    if "name" in raw:
        report.extend(validate_text_value(raw["name"], f"{path}.name", maximum=MAX_NAME_LENGTH))
    if "theme_id" in raw:
        report.extend(validate_id_value(raw["theme_id"], f"{path}.theme_id"))
    if "layout" in raw:
        report.merge(validate_page_layout(raw["layout"], f"{path}.layout"))
    sections = raw.get("sections", ())
    if not isinstance(sections, Sequence) or isinstance(sections, (str, bytes)):
        report.error(CODE_INVALID_TYPE, "Template sections must be a sequence", f"{path}.sections")
    else:
        if len(sections) > MAX_SECTIONS:
            report.error(
                CODE_TOO_MANY,
                f"Template supports at most {MAX_SECTIONS} sections",
                f"{path}.sections",
            )
        seen: set[str] = set()
        for position, entry in enumerate(sections):
            child = f"{path}.sections[{position}]"
            if not isinstance(entry, Mapping):
                report.error(CODE_INVALID_TYPE, "Template section must be a mapping", child)
                continue
            for key in sorted(set(entry) - {"id", "title", "level", "hint", "required"}):
                report.error(
                    CODE_UNKNOWN_FIELD,
                    f"Unknown template section field: {key}",
                    f"{child}.{key}",
                )
            if "id" not in entry:
                report.error(CODE_MISSING_FIELD, "Missing section id", f"{child}.id")
            else:
                report.extend(validate_id_value(entry["id"], f"{child}.id"))
                section_id = entry["id"]
                if isinstance(section_id, str):
                    if section_id in seen:
                        report.error(
                            CODE_DUPLICATE_ID,
                            f"Duplicate template section: {section_id}",
                            f"{child}.id",
                        )
                    seen.add(section_id)
            if "title" not in entry:
                report.error(CODE_MISSING_FIELD, "Missing section title", f"{child}.title")
            else:
                report.extend(
                    validate_text_value(entry["title"], f"{child}.title", maximum=MAX_NAME_LENGTH)
                )
            level = _as_int(entry.get("level", 1))
            if level is None or not 1 <= level <= 3:
                report.error(CODE_OUT_OF_RANGE, "Level must be 1-3", f"{child}.level")
    report.merge(_validate_policy(raw.get("widow_lines", 2), raw.get("orphan_lines", 2), path=path))
    for key in ("include_cover", "include_toc", "include_appendix"):
        if key in raw and not isinstance(raw[key], bool):
            report.error(CODE_INVALID_TYPE, f"{key} must be a boolean", f"{path}.{key}")
    return report


def _validate_policy(widows: object, orphans: object, path: str) -> ValidationReport:
    report = ValidationReport()
    for label, value in (("widow_lines", widows), ("orphan_lines", orphans)):
        number = _as_int(value)
        if number is None or not 1 <= number <= MAX_POLICY_LINES:
            report.error(
                CODE_OUT_OF_RANGE,
                f"{label} must be 1-{MAX_POLICY_LINES}",
                f"{path}.{label}",
            )
    return report


def validate_document(
    raw: object,
    path: str = "document",
    *,
    known_theme_ids: Iterable[str] | None = None,
    known_template_ids: Iterable[str] | None = None,
) -> ValidationReport:
    """Validate a document mapping or typed document.

    When theme or template registries are supplied, references are checked
    against them; otherwise only identifier syntax is validated.
    """
    report = ValidationReport()
    if isinstance(raw, ReportDocument):
        return report
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Document must be a mapping", path)
    allowed = {
        "id",
        "title",
        "subtitle",
        "author",
        "organization",
        "classification",
        "date_label",
        "template_id",
        "theme_id",
        "layout",
        "cover",
        "sections",
        "appendix",
        "metadata",
        "sequence",
        "revision",
        "widow_lines",
        "orphan_lines",
        "include_cover",
        "include_toc",
        "appendix_title",
    }
    for key in sorted(set(raw) - allowed):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown document field: {key}", f"{path}.{key}")
    for key in ("id", "title", "template_id"):
        if key not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {key}", f"{path}.{key}")
    if "id" in raw:
        report.extend(validate_id_value(raw["id"], f"{path}.id"))
    if "title" in raw:
        report.extend(validate_text_value(raw["title"], f"{path}.title", maximum=MAX_NAME_LENGTH))
    if "template_id" in raw:
        report.extend(validate_id_value(raw["template_id"], f"{path}.template_id"))
        if known_template_ids is not None and raw["template_id"] not in set(known_template_ids):
            report.error(
                CODE_UNKNOWN_TEMPLATE,
                f"Unknown template: {raw['template_id']}",
                f"{path}.template_id",
            )
    if "theme_id" in raw:
        report.extend(validate_id_value(raw["theme_id"], f"{path}.theme_id"))
        if known_theme_ids is not None and raw["theme_id"] not in set(known_theme_ids):
            report.error(
                CODE_UNKNOWN_THEME,
                f"Unknown theme: {raw['theme_id']}",
                f"{path}.theme_id",
            )
    if "layout" in raw:
        report.merge(validate_page_layout(raw["layout"], f"{path}.layout"))
    if "cover" in raw and raw["cover"] is not None:
        cover = raw["cover"]
        if not isinstance(cover, Mapping):
            report.error(CODE_INVALID_TYPE, "Cover must be a mapping", f"{path}.cover")
        else:
            for key in sorted(
                set(cover)
                - {
                    "title",
                    "subtitle",
                    "author",
                    "organization",
                    "classification",
                    "date_label",
                }
            ):
                report.error(
                    CODE_UNKNOWN_FIELD,
                    f"Unknown cover field: {key}",
                    f"{path}.cover.{key}",
                )
            if "title" not in cover:
                report.error(CODE_MISSING_FIELD, "Cover needs a title", f"{path}.cover.title")
            else:
                report.extend(
                    validate_text_value(
                        cover["title"], f"{path}.cover.title", maximum=MAX_NAME_LENGTH
                    )
                )
            for key in ("subtitle", "author", "organization", "classification", "date_label"):
                if key in cover:
                    report.extend(
                        validate_text_value(
                            cover[key],
                            f"{path}.cover.{key}",
                            allow_empty=True,
                            maximum=MAX_NAME_LENGTH,
                        )
                    )
    seen_sections: set[str] = set()
    for key in ("sections", "appendix"):
        sections = raw.get(key, ())
        if not isinstance(sections, Sequence) or isinstance(sections, (str, bytes)):
            report.error(CODE_INVALID_TYPE, f"{key} must be a sequence", f"{path}.{key}")
            continue
        for position, entry in enumerate(sections):
            child = f"{path}.{key}[{position}]"
            report.merge(validate_section(entry, child))
            if isinstance(entry, Mapping) and isinstance(entry.get("id"), str):
                section_id = str(entry["id"])
                if section_id in seen_sections:
                    report.error(
                        CODE_DUPLICATE_ID,
                        f"Duplicate document section: {section_id}",
                        f"{child}.id",
                    )
                seen_sections.add(section_id)
    metadata = raw.get("metadata", {})
    if not isinstance(metadata, Mapping):
        report.error(CODE_INVALID_TYPE, "Metadata must be a mapping", f"{path}.metadata")
    else:
        for key, value in metadata.items():
            report.extend(validate_id_value(key, f"{path}.metadata.{key}"))
            report.extend(
                validate_text_value(
                    value,
                    f"{path}.metadata.{key}",
                    allow_empty=True,
                    maximum=MAX_TEXT_LENGTH,
                )
            )
    for key in ("sequence", "revision"):
        if key in raw:
            number = _as_int(raw[key])
            if number is None or number < 0:
                report.error(CODE_OUT_OF_RANGE, f"{key} must be non-negative", f"{path}.{key}")
    report.merge(_validate_policy(raw.get("widow_lines", 2), raw.get("orphan_lines", 2), path=path))
    return report


def validate_export_format(raw: object, path: str = "format") -> tuple[ValidationIssue, ...]:
    """Validate an export format name or enum member."""
    if isinstance(raw, ExportFormat):
        return ()
    try:
        ExportFormat.parse(str(raw))
    except ValueError:
        return (issue(CODE_INVALID_ENUM, f"Unknown export format: {raw}", path),)
    return ()


def validate_theme_reference(
    theme_id: object,
    known: Iterable[str],
    path: str = "theme_id",
) -> tuple[ValidationIssue, ...]:
    """Validate that a theme identifier is registered."""
    issues = validate_id_value(theme_id, path)
    if issues:
        return issues
    if str(theme_id) not in set(known):
        return (issue(CODE_UNKNOWN_THEME, f"Unknown theme: {theme_id}", path),)
    return ()


def validate_template_reference(
    template_id: object,
    known: Iterable[str],
    path: str = "template_id",
) -> tuple[ValidationIssue, ...]:
    """Validate that a template identifier is registered."""
    issues = validate_id_value(template_id, path)
    if issues:
        return issues
    if str(template_id) not in set(known):
        return (issue(CODE_UNKNOWN_TEMPLATE, f"Unknown template: {template_id}", path),)
    return ()


def validate_snapshot(raw: object, path: str = "snapshot") -> ValidationReport:
    """Validate a storage snapshot before restoring it."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Snapshot must be a mapping", path)
    for key in ("version", "sequence", "entries", "history"):
        if key not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing snapshot field: {key}", f"{path}.{key}")
    version = _as_int(raw.get("version"))
    if version is not None and version != 1:
        report.error(
            CODE_INVALID_VALUE, f"Unsupported snapshot version: {version}", f"{path}.version"
        )
    sequence = _as_int(raw.get("sequence"))
    if sequence is not None and sequence < 0:
        report.error(CODE_OUT_OF_RANGE, "Sequence must be non-negative", f"{path}.sequence")
    for key in ("entries", "history"):
        entries = raw.get(key)
        if entries is None:
            continue
        if not isinstance(entries, Sequence) or isinstance(entries, (str, bytes)):
            report.error(CODE_INVALID_TYPE, f"{key} must be a sequence", f"{path}.{key}")
            continue
        for position, entry in enumerate(entries):
            child = f"{path}.{key}[{position}]"
            if not isinstance(entry, Mapping):
                report.error(CODE_INVALID_TYPE, "Entry must be a mapping", child)
                continue
            for field_name in ("kind", "id", "revision", "checksum", "payload"):
                if field_name not in entry:
                    report.error(
                        CODE_MISSING_FIELD,
                        f"Missing entry field: {field_name}",
                        f"{child}.{field_name}",
                    )
            kind = entry.get("kind")
            if kind is not None and kind not in {"template", "document"}:
                report.error(CODE_INVALID_VALUE, f"Unknown entry kind: {kind}", f"{child}.kind")
            checksum = entry.get("checksum")
            if isinstance(checksum, str) and len(checksum) != 64:
                report.error(
                    CODE_INVALID_CHECKSUM,
                    "Checksum must be 64 hex characters",
                    f"{child}.checksum",
                )
            payload = entry.get("payload")
            if isinstance(payload, Mapping) and kind == "document":
                report.merge(validate_document(payload, f"{child}.payload"))
            elif isinstance(payload, Mapping) and kind == "template":
                report.merge(validate_template(payload, f"{child}.payload"))
    return report


def validate_composition_inputs(
    theme: Theme,
    template: ReportTemplate,
    document: ReportDocument,
) -> ValidationReport:
    """Cross-check a resolved theme/template/document triple."""
    report = ValidationReport()
    if theme.id != document.theme_id:
        report.error(
            CODE_INVALID_VALUE,
            f"Theme mismatch: {theme.id} != {document.theme_id}",
            "theme_id",
        )
    if template.id != document.template_id:
        report.error(
            CODE_INVALID_VALUE,
            f"Template mismatch: {template.id} != {document.template_id}",
            "template_id",
        )
    required = set(template.required_section_ids)
    present = set(document.section_ids)
    for section_id in sorted(required - present):
        report.error(
            CODE_MISSING_SECTION,
            f"Required section is missing: {section_id}",
            f"sections.{section_id}",
        )
    if document.cover is not None and document.cover.title != document.title:
        report.error(
            CODE_INVALID_VALUE,
            "Cover title must match the document title",
            "cover.title",
        )
    return report


def fingerprint(value: object) -> str:
    """Return a deterministic checksum for any supported value."""
    import hashlib

    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()
