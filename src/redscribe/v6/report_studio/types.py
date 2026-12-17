"""Immutable value models for the v6 report studio.

The models in this module are shared by the service, the API facade, the
storage snapshot codec and the TypeScript client. They deliberately carry no
wall-clock values -- a document's date is a caller-supplied label and ordering
is expressed with monotonic integer sequences -- so rendering the same
document twice yields byte-identical output.

Three layers live here:

* **Design tokens** -- ``Margins``, ``PageLayout``, ``TypeStyle``,
  ``TypographyScale``, ``ColorPalette``, ``SpacingScale`` and ``Theme``.
* **Content blocks** -- the ``*Block`` dataclasses and the ``BlockLike``
  protocol joining them into the ``Block`` union.
* **Document and output models** -- ``Section``, ``ReportTemplate``,
  ``ReportDocument``, ``Pagination`` and ``RenderedReport``.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol, cast

API_VERSION = "6.0"
SCHEMA_VERSION = 1

MAX_ID_LENGTH = 64
MAX_NAME_LENGTH = 120
MAX_TEXT_LENGTH = 20_000
MAX_CODE_LENGTH = 100_000
MAX_CAPTION_LENGTH = 400
MAX_SECTIONS = 100
MAX_BLOCKS_PER_SECTION = 200
MAX_TABLE_COLUMNS = 12
MAX_TABLE_ROWS = 200
MAX_FINDINGS = 100
MAX_LIST_ITEMS = 100
MAX_METADATA_KEYS = 32
MAX_IMAGE_DIMENSION = 20_000

MIN_MARGIN = 0.0
MAX_MARGIN = 288.0
MIN_FONT_SIZE = 4.0
MAX_FONT_SIZE = 72.0
MIN_LINE_HEIGHT = 0.8
MAX_LINE_HEIGHT = 3.0
MIN_LINES = 1
MAX_POLICY_LINES = 10

_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_HEX_COLOR = re.compile(r"^#[0-9a-f]{6}$")
_SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:[-_][a-z0-9]+)*$")


class BlockKind(str, Enum):
    """Discriminator for every block a report section may contain."""

    HEADING = "heading"
    PARAGRAPH = "paragraph"
    CODE = "code"
    TABLE = "table"
    IMAGE = "image"
    FINDINGS = "findings"
    QUOTE = "quote"
    LIST = "list"
    PAGE_BREAK = "page_break"
    DIVIDER = "divider"

    @classmethod
    def parse(cls, value: BlockKind | str) -> BlockKind:
        """Parse a block kind from an enum member or its wire value."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold().replace("-", "_").replace(" ", "_")
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown block kind: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class TextAlign(str, Enum):
    """Horizontal alignment for text-bearing blocks."""

    LEFT = "left"
    CENTER = "center"
    RIGHT = "right"
    JUSTIFY = "justify"

    @classmethod
    def parse(cls, value: TextAlign | str) -> TextAlign:
        """Parse an alignment from an enum member or its wire value."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown text alignment: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class FindingSeverity(str, Enum):
    """Ordered severity used by finding summaries in a report."""

    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

    @classmethod
    def parse(cls, value: FindingSeverity | str) -> FindingSeverity:
        """Parse a severity from an enum member or its wire value."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown finding severity: {value}")

    @property
    def rank(self) -> int:
        """Return the comparison rank, where critical dominates info."""
        return {
            FindingSeverity.INFO: 0,
            FindingSeverity.LOW: 1,
            FindingSeverity.MEDIUM: 2,
            FindingSeverity.HIGH: 3,
            FindingSeverity.CRITICAL: 4,
        }[self]

    def dominates(self, other: FindingSeverity | str) -> bool:
        """Return whether this severity is at least as loud as another."""
        return self.rank >= FindingSeverity.parse(other).rank

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class PageSize(str, Enum):
    """Supported paper presets, expressed in PostScript points."""

    A4 = "a4"
    LETTER = "letter"

    @classmethod
    def parse(cls, value: PageSize | str) -> PageSize:
        """Parse a paper preset from an enum member or its wire value."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown page size: {value}")

    @property
    def dimensions(self) -> tuple[float, float]:
        """Return the portrait ``(width, height)`` in points."""
        return {
            PageSize.A4: (595.0, 842.0),
            PageSize.LETTER: (612.0, 792.0),
        }[self]

    @property
    def label(self) -> str:
        """Return a human-readable name."""
        return {PageSize.A4: "A4", PageSize.LETTER: "Letter"}[self]

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class PageOrientation(str, Enum):
    """Portrait or landscape page orientation."""

    PORTRAIT = "portrait"
    LANDSCAPE = "landscape"

    @classmethod
    def parse(cls, value: PageOrientation | str) -> PageOrientation:
        """Parse an orientation from an enum member or its wire value."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown page orientation: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class PageKind(str, Enum):
    """Role of a page inside a paginated report."""

    COVER = "cover"
    TOC = "toc"
    CONTENT = "content"
    APPENDIX = "appendix"

    @classmethod
    def parse(cls, value: PageKind | str) -> PageKind:
        """Parse a page kind from an enum member or its wire value."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown page kind: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class ExportFormat(str, Enum):
    """Target format for a rendered report."""

    MARKDOWN = "markdown"
    HTML = "html"
    TEXT = "text"

    @classmethod
    def parse(cls, value: ExportFormat | str) -> ExportFormat:
        """Parse an export format from an enum member or its wire value."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        aliases = {"md": "markdown", "txt": "text", "htm": "html"}
        normalized = aliases.get(normalized, normalized)
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown export format: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


def canonical_json(value: object) -> str:
    """Serialize a value deterministically for checksums and snapshots."""
    return json.dumps(
        _render_json(value),
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _render_json(value: object) -> object:
    """Convert dataclasses, enums and mappings into JSON-native values."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): _render_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        rendered = [_render_json(item) for item in value]
        if isinstance(value, (set, frozenset)):
            rendered.sort(key=lambda item: canonical_json(item))
        return rendered
    if hasattr(value, "as_dict"):
        return _render_json(cast("Any", value).as_dict())
    return value


def render_value(value: object) -> object:
    """Render any supported value into a JSON-native structure."""
    return _render_json(value)


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    """One deterministic validation finding with a stable code and path."""

    code: str
    message: str
    path: str = ""

    def __post_init__(self) -> None:
        if not self.code.strip() or not self.message.strip():
            raise ValueError("Validation issue code and message cannot be blank")

    def at(self, path: str) -> ValidationIssue:
        """Return a copy anchored at another path."""
        return ValidationIssue(code=self.code, message=self.message, path=path)

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {"code": self.code, "message": self.message, "path": self.path}


def _check_id(value: str, label: str) -> None:
    """Validate a short identifier shared by blocks, sections and themes."""
    if not isinstance(value, str) or not _ID_PATTERN.match(value):
        raise ValueError(f"Invalid {label}: {value}")
    if len(value) > MAX_ID_LENGTH:
        raise ValueError(f"{label} exceeds {MAX_ID_LENGTH} characters")


def _check_text(value: str, label: str, maximum: int = MAX_TEXT_LENGTH) -> None:
    """Validate bounded, non-blank text."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} cannot be blank")
    if len(value) > maximum:
        raise ValueError(f"{label} exceeds {maximum} characters")


def _check_optional_text(value: str, label: str, maximum: int) -> None:
    """Validate bounded text that may be empty."""
    if not isinstance(value, str):
        raise ValueError(f"{label} must be text")
    if len(value) > maximum:
        raise ValueError(f"{label} exceeds {maximum} characters")


def _check_hex_color(value: str, label: str) -> str:
    """Validate and normalize one ``#rrggbb`` color."""
    if not isinstance(value, str) or not _HEX_COLOR.match(value.strip().casefold()):
        raise ValueError(f"{label} must be a #rrggbb color: {value}")
    return value.strip().casefold()


def _check_bool(value: object, label: str) -> bool:
    """Validate a boolean flag."""
    if not isinstance(value, bool):
        raise ValueError(f"{label} must be a boolean")
    return value


def _check_int(value: object, label: str, minimum: int, maximum: int) -> int:
    """Validate a bounded integer."""
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{label} must be an integer")
    if not minimum <= value <= maximum:
        raise ValueError(f"{label} must be between {minimum} and {maximum}")
    return value


def _check_float(value: object, label: str, minimum: float, maximum: float) -> float:
    """Validate a bounded, finite float."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"{label} must be numeric")
    number = float(value)
    if not math.isfinite(number) or not minimum <= number <= maximum:
        raise ValueError(f"{label} must be between {minimum} and {maximum}")
    return number


def _tuple_of_str(raw: object, label: str, maximum: int) -> tuple[str, ...]:
    """Coerce a sequence of strings into a bounded tuple."""
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        raise ValueError(f"{label} must be a sequence of strings")
    values = tuple(str(item) for item in raw)
    if len(values) > maximum:
        raise ValueError(f"{label} supports at most {maximum} entries")
    return values


@dataclass(frozen=True, slots=True)
class Margins:
    """Page margins in points; zero is edge-to-edge, 288 is half a page."""

    top: float = 56.0
    right: float = 56.0
    bottom: float = 56.0
    left: float = 56.0

    def __post_init__(self) -> None:
        for name in ("top", "right", "bottom", "left"):
            object.__setattr__(
                self,
                name,
                _check_float(getattr(self, name), f"margin {name}", MIN_MARGIN, MAX_MARGIN),
            )

    @classmethod
    def uniform(cls, value: float) -> Margins:
        """Build symmetric margins."""
        return cls(top=value, right=value, bottom=value, left=value)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Margins:
        """Build margins from a partial mapping."""
        return cls(
            top=float(raw.get("top", 56.0)),
            right=float(raw.get("right", 56.0)),
            bottom=float(raw.get("bottom", 56.0)),
            left=float(raw.get("left", 56.0)),
        )

    @property
    def horizontal(self) -> float:
        """Return the total horizontal margin."""
        return self.left + self.right

    @property
    def vertical(self) -> float:
        """Return the total vertical margin."""
        return self.top + self.bottom

    def with_side(self, side: str, value: float) -> Margins:
        """Return a copy with one side replaced."""
        if side not in {"top", "right", "bottom", "left"}:
            raise ValueError(f"Unknown margin side: {side}")
        values = self.as_dict()
        values[side] = value
        return Margins.from_dict(values)

    def as_dict(self) -> dict[str, float]:
        """Return a JSON-safe representation."""
        return {"top": self.top, "right": self.right, "bottom": self.bottom, "left": self.left}


DEFAULT_MARGINS = Margins()


@dataclass(frozen=True, slots=True)
class PageLayout:
    """Page geometry: paper, orientation, margins and running furniture."""

    size: PageSize = PageSize.A4
    orientation: PageOrientation = PageOrientation.PORTRAIT
    margins: Margins = field(default_factory=Margins)
    header_height: float = 24.0
    footer_height: float = 24.0
    show_header: bool = True
    show_footer: bool = True
    header_text: str = ""
    footer_text: str = ""
    page_numbers: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "size", PageSize.parse(self.size))
        object.__setattr__(self, "orientation", PageOrientation.parse(self.orientation))
        if not isinstance(self.margins, Margins):
            raise ValueError("margins must be a Margins value")
        object.__setattr__(
            self, "header_height", _check_float(self.header_height, "header height", 0, 200)
        )
        object.__setattr__(
            self, "footer_height", _check_float(self.footer_height, "footer height", 0, 200)
        )
        for name in ("show_header", "show_footer", "page_numbers"):
            object.__setattr__(self, name, _check_bool(getattr(self, name), name))
        _check_optional_text(self.header_text, "header text", MAX_NAME_LENGTH)
        _check_optional_text(self.footer_text, "footer text", MAX_NAME_LENGTH)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> PageLayout:
        """Build a layout from a partial mapping."""
        margins_raw = raw.get("margins", {})
        margins = (
            margins_raw
            if isinstance(margins_raw, Margins)
            else Margins.from_dict(margins_raw if isinstance(margins_raw, Mapping) else {})
        )
        return cls(
            size=PageSize.parse(str(raw.get("size", PageSize.A4.value))),
            orientation=PageOrientation.parse(
                str(raw.get("orientation", PageOrientation.PORTRAIT.value))
            ),
            margins=margins,
            header_height=float(raw.get("header_height", 24.0)),
            footer_height=float(raw.get("footer_height", 24.0)),
            show_header=bool(raw.get("show_header", True)),
            show_footer=bool(raw.get("show_footer", True)),
            header_text=str(raw.get("header_text", "")),
            footer_text=str(raw.get("footer_text", "")),
            page_numbers=bool(raw.get("page_numbers", True)),
        )

    @property
    def width_pt(self) -> float:
        """Return the page width in points for the current orientation."""
        width, height = self.size.dimensions
        return width if self.orientation is PageOrientation.PORTRAIT else height

    @property
    def height_pt(self) -> float:
        """Return the page height in points for the current orientation."""
        width, height = self.size.dimensions
        return height if self.orientation is PageOrientation.PORTRAIT else width

    @property
    def content_width_pt(self) -> float:
        """Return the usable text width after margins."""
        return max(1.0, self.width_pt - self.margins.horizontal)

    @property
    def content_height_pt(self) -> float:
        """Return the usable text height after margins and furniture."""
        furniture = 0.0
        if self.show_header:
            furniture += self.header_height
        if self.show_footer:
            furniture += self.footer_height
        return max(1.0, self.height_pt - self.margins.vertical - furniture)

    def with_margins(self, margins: Margins) -> PageLayout:
        """Return a copy with new margins."""
        return PageLayout(
            size=self.size,
            orientation=self.orientation,
            margins=margins,
            header_height=self.header_height,
            footer_height=self.footer_height,
            show_header=self.show_header,
            show_footer=self.show_footer,
            header_text=self.header_text,
            footer_text=self.footer_text,
            page_numbers=self.page_numbers,
        )

    def rotated(self) -> PageLayout:
        """Return a copy with the orientation flipped."""
        target = (
            PageOrientation.LANDSCAPE
            if self.orientation is PageOrientation.PORTRAIT
            else PageOrientation.PORTRAIT
        )
        values = self.as_dict()
        values["orientation"] = target.value
        return PageLayout.from_dict(values)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "size": self.size.value,
            "orientation": self.orientation.value,
            "margins": self.margins.as_dict(),
            "header_height": self.header_height,
            "footer_height": self.footer_height,
            "show_header": self.show_header,
            "show_footer": self.show_footer,
            "header_text": self.header_text,
            "footer_text": self.footer_text,
            "page_numbers": self.page_numbers,
        }


DEFAULT_LAYOUT = PageLayout()


@dataclass(frozen=True, slots=True)
class TypeStyle:
    """One typographic style: size, leading, weight and tracking."""

    size: float = 10.0
    line_height: float = 1.4
    weight: int = 400
    letter_spacing: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "size", _check_float(self.size, "font size", MIN_FONT_SIZE, MAX_FONT_SIZE)
        )
        object.__setattr__(
            self,
            "line_height",
            _check_float(self.line_height, "line height", MIN_LINE_HEIGHT, MAX_LINE_HEIGHT),
        )
        weight = _check_int(self.weight, "font weight", 100, 900)
        if weight % 100 != 0:
            raise ValueError("font weight must be a multiple of 100")
        object.__setattr__(self, "weight", weight)
        object.__setattr__(
            self,
            "letter_spacing",
            _check_float(self.letter_spacing, "letter spacing", -1.0, 5.0),
        )

    @property
    def line_pt(self) -> float:
        """Return the leading in points."""
        return self.size * self.line_height

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> TypeStyle:
        """Build a style from a partial mapping."""
        return cls(
            size=float(raw.get("size", 10.0)),
            line_height=float(raw.get("line_height", 1.4)),
            weight=int(raw.get("weight", 400)),
            letter_spacing=float(raw.get("letter_spacing", 0.0)),
        )

    def scaled(self, factor: float) -> TypeStyle:
        """Return a copy with the size multiplied by a factor."""
        return TypeStyle(
            size=min(MAX_FONT_SIZE, max(MIN_FONT_SIZE, self.size * factor)),
            line_height=self.line_height,
            weight=self.weight,
            letter_spacing=self.letter_spacing,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "size": self.size,
            "line_height": self.line_height,
            "weight": self.weight,
            "letter_spacing": self.letter_spacing,
        }


@dataclass(frozen=True, slots=True)
class TypographyScale:
    """The complete type ramp used by a theme."""

    body: TypeStyle = field(default_factory=lambda: TypeStyle(size=10.0, line_height=1.45))
    heading1: TypeStyle = field(
        default_factory=lambda: TypeStyle(size=20.0, line_height=1.25, weight=700)
    )
    heading2: TypeStyle = field(
        default_factory=lambda: TypeStyle(size=15.0, line_height=1.3, weight=600)
    )
    heading3: TypeStyle = field(
        default_factory=lambda: TypeStyle(size=12.0, line_height=1.35, weight=600)
    )
    caption: TypeStyle = field(default_factory=lambda: TypeStyle(size=8.0, line_height=1.3))
    code: TypeStyle = field(default_factory=lambda: TypeStyle(size=8.5, line_height=1.35))
    table: TypeStyle = field(default_factory=lambda: TypeStyle(size=9.0, line_height=1.35))

    def __post_init__(self) -> None:
        for name in ("body", "heading1", "heading2", "heading3", "caption", "code", "table"):
            if not isinstance(getattr(self, name), TypeStyle):
                raise ValueError(f"typography {name} must be a TypeStyle")

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> TypographyScale:
        """Build a scale from a partial mapping."""
        defaults = TypographyScale()

        def style(name: str, fallback: TypeStyle) -> TypeStyle:
            entry = raw.get(name)
            return TypeStyle.from_dict(entry) if isinstance(entry, Mapping) else fallback

        return cls(
            body=style("body", defaults.body),
            heading1=style("heading1", defaults.heading1),
            heading2=style("heading2", defaults.heading2),
            heading3=style("heading3", defaults.heading3),
            caption=style("caption", defaults.caption),
            code=style("code", defaults.code),
            table=style("table", defaults.table),
        )

    def heading(self, level: int) -> TypeStyle:
        """Return the style for a heading level, clamped to 1..3."""
        return {1: self.heading1, 2: self.heading2, 3: self.heading3}[max(1, min(3, level))]

    def lines_for(self, style: TypeStyle, text: str, width_chars: int) -> int:
        """Estimate wrapped line count for a style at a character width."""
        if width_chars < 1:
            return 1
        paragraphs = text.splitlines() or [""]
        total = 0
        for paragraph in paragraphs:
            words = paragraph.split()
            if not words:
                total += 1
                continue
            lines, current = 1, 0
            for word in words:
                addition = len(word) + (1 if current else 0)
                if current + addition > width_chars and current:
                    lines += 1
                    current = len(word)
                else:
                    current += addition
            total += lines
        return max(1, total)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "body": self.body.as_dict(),
            "heading1": self.heading1.as_dict(),
            "heading2": self.heading2.as_dict(),
            "heading3": self.heading3.as_dict(),
            "caption": self.caption.as_dict(),
            "code": self.code.as_dict(),
            "table": self.table.as_dict(),
        }


@dataclass(frozen=True, slots=True)
class ColorPalette:
    """Print-safe theme colors; every entry is a normalized ``#rrggbb``."""

    ink: str = "#1a1a1a"
    muted: str = "#5f6470"
    accent: str = "#1f4e79"
    rule: str = "#c8ccd4"
    surface: str = "#ffffff"
    cover_background: str = "#f4f1ea"
    code_background: str = "#f4f5f7"
    code_ink: str = "#23272f"
    success: str = "#1d6b3a"
    warning: str = "#8a5a00"
    danger: str = "#a11b2e"

    def __post_init__(self) -> None:
        for name in (
            "ink",
            "muted",
            "accent",
            "rule",
            "surface",
            "cover_background",
            "code_background",
            "code_ink",
            "success",
            "warning",
            "danger",
        ):
            object.__setattr__(self, name, _check_hex_color(getattr(self, name), f"palette {name}"))

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> ColorPalette:
        """Build a palette from a partial mapping."""
        defaults = ColorPalette()
        values: dict[str, str] = {}
        for name in defaults.as_dict():
            entry = raw.get(name, getattr(defaults, name))
            values[name] = str(entry)
        return cls(**values)

    def with_color(self, name: str, value: str) -> ColorPalette:
        """Return a copy with one color replaced."""
        values = self.as_dict()
        if name not in values:
            raise ValueError(f"Unknown palette color: {name}")
        values[name] = value
        return ColorPalette.from_dict(values)

    def tokens(self) -> dict[str, str]:
        """Return CSS custom property names mapped to colors."""
        return {
            f"--rs-color-{name.replace('_', '-')}": value for name, value in self.as_dict().items()
        }

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {
            "ink": self.ink,
            "muted": self.muted,
            "accent": self.accent,
            "rule": self.rule,
            "surface": self.surface,
            "cover_background": self.cover_background,
            "code_background": self.code_background,
            "code_ink": self.code_ink,
            "success": self.success,
            "warning": self.warning,
            "danger": self.danger,
        }


@dataclass(frozen=True, slots=True)
class SpacingScale:
    """Spacing tokens in points used by both print and screen renderers."""

    unit: float = 4.0
    block_gap: float = 8.0
    section_gap: float = 16.0
    page_gap: float = 24.0

    def __post_init__(self) -> None:
        for name in ("unit", "block_gap", "section_gap", "page_gap"):
            object.__setattr__(
                self, name, _check_float(getattr(self, name), f"spacing {name}", 0, 96)
            )

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> SpacingScale:
        """Build a spacing scale from a partial mapping."""
        return cls(
            unit=float(raw.get("unit", 4.0)),
            block_gap=float(raw.get("block_gap", 8.0)),
            section_gap=float(raw.get("section_gap", 16.0)),
            page_gap=float(raw.get("page_gap", 24.0)),
        )

    def steps(self, count: int) -> tuple[float, ...]:
        """Return the first ``count`` multiples of the base unit."""
        return tuple(self.unit * step for step in range(max(0, count)))

    def as_dict(self) -> dict[str, float]:
        """Return a JSON-safe representation."""
        return {
            "unit": self.unit,
            "block_gap": self.block_gap,
            "section_gap": self.section_gap,
            "page_gap": self.page_gap,
        }


@dataclass(frozen=True, slots=True)
class Theme:
    """A named bundle of typography, palette and spacing tokens."""

    id: str
    name: str
    typography: TypographyScale = field(default_factory=TypographyScale)
    palette: ColorPalette = field(default_factory=ColorPalette)
    spacing: SpacingScale = field(default_factory=SpacingScale)
    description: str = ""
    monochrome: bool = False
    print_safe: bool = True

    def __post_init__(self) -> None:
        _check_id(self.id, "theme id")
        _check_text(self.name, "theme name", MAX_NAME_LENGTH)
        _check_optional_text(self.description, "theme description", MAX_CAPTION_LENGTH)
        if not isinstance(self.typography, TypographyScale):
            raise ValueError("theme typography must be a TypographyScale")
        if not isinstance(self.palette, ColorPalette):
            raise ValueError("theme palette must be a ColorPalette")
        if not isinstance(self.spacing, SpacingScale):
            raise ValueError("theme spacing must be a SpacingScale")
        object.__setattr__(self, "monochrome", _check_bool(self.monochrome, "monochrome"))
        object.__setattr__(self, "print_safe", _check_bool(self.print_safe, "print_safe"))

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Theme:
        """Build a theme from a mapping."""
        typography = raw.get("typography")
        palette = raw.get("palette")
        spacing = raw.get("spacing")
        return cls(
            id=str(raw.get("id", "")),
            name=str(raw.get("name", "")),
            typography=(
                TypographyScale.from_dict(typography)
                if isinstance(typography, Mapping)
                else TypographyScale()
            ),
            palette=ColorPalette.from_dict(palette)
            if isinstance(palette, Mapping)
            else ColorPalette(),
            spacing=SpacingScale.from_dict(spacing)
            if isinstance(spacing, Mapping)
            else SpacingScale(),
            description=str(raw.get("description", "")),
            monochrome=bool(raw.get("monochrome", False)),
            print_safe=bool(raw.get("print_safe", True)),
        )

    def css_variables(self) -> dict[str, str]:
        """Return every design token as a CSS custom property."""
        tokens = self.palette.tokens()
        tokens["--rs-font-body"] = f"{self.typography.body.size}pt"
        tokens["--rs-font-code"] = f"{self.typography.code.size}pt"
        tokens["--rs-leading-body"] = str(self.typography.body.line_height)
        tokens["--rs-space-unit"] = f"{self.spacing.unit}pt"
        tokens["--rs-space-block"] = f"{self.spacing.block_gap}pt"
        tokens["--rs-space-section"] = f"{self.spacing.section_gap}pt"
        return tokens

    def with_palette(self, palette: ColorPalette) -> Theme:
        """Return a copy with a different palette."""
        return Theme(
            id=self.id,
            name=self.name,
            typography=self.typography,
            palette=palette,
            spacing=self.spacing,
            description=self.description,
            monochrome=self.monochrome,
            print_safe=self.print_safe,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "typography": self.typography.as_dict(),
            "palette": self.palette.as_dict(),
            "spacing": self.spacing.as_dict(),
            "monochrome": self.monochrome,
            "print_safe": self.print_safe,
        }


THEME_PRINT_CLASSIC = Theme(
    id="print-classic",
    name="Print classic",
    description="Warm serif-friendly ink on paper white with a navy accent.",
    typography=TypographyScale(),
    palette=ColorPalette(),
    spacing=SpacingScale(),
)

THEME_PRINT_MONO = Theme(
    id="print-mono",
    name="Print mono",
    description="High-contrast monochrome palette for photocopy-safe output.",
    typography=TypographyScale(
        body=TypeStyle(size=10.0, line_height=1.45),
        heading1=TypeStyle(size=19.0, line_height=1.25, weight=700),
        heading2=TypeStyle(size=14.0, line_height=1.3, weight=700),
        heading3=TypeStyle(size=11.5, line_height=1.35, weight=700),
    ),
    palette=ColorPalette(
        ink="#000000",
        muted="#3d3d3d",
        accent="#000000",
        rule="#8a8a8a",
        surface="#ffffff",
        cover_background="#ffffff",
        code_background="#f0f0f0",
        code_ink="#000000",
        success="#000000",
        warning="#3d3d3d",
        danger="#000000",
    ),
    spacing=SpacingScale(block_gap=7.0, section_gap=14.0),
    monochrome=True,
)

THEME_PRINT_CONTRAST = Theme(
    id="print-contrast",
    name="Print contrast",
    description="Large type and deep colors for accessibility-first printing.",
    typography=TypographyScale(
        body=TypeStyle(size=12.0, line_height=1.6),
        heading1=TypeStyle(size=24.0, line_height=1.25, weight=800),
        heading2=TypeStyle(size=18.0, line_height=1.3, weight=700),
        heading3=TypeStyle(size=14.5, line_height=1.35, weight=700),
        caption=TypeStyle(size=10.0, line_height=1.35),
        code=TypeStyle(size=10.0, line_height=1.4),
        table=TypeStyle(size=10.5, line_height=1.4),
    ),
    palette=ColorPalette(
        ink="#0b0b0b",
        muted="#333333",
        accent="#003a70",
        rule="#5c5c5c",
        surface="#ffffff",
        cover_background="#ffffff",
        code_background="#eef1f4",
        code_ink="#0b0b0b",
        success="#0d4d26",
        warning="#5c3d00",
        danger="#7d0d1d",
    ),
    spacing=SpacingScale(unit=5.0, block_gap=10.0, section_gap=20.0),
)

BUILTIN_THEMES: tuple[Theme, ...] = (
    THEME_PRINT_CLASSIC,
    THEME_PRINT_MONO,
    THEME_PRINT_CONTRAST,
)

DEFAULT_THEME_ID = THEME_PRINT_CLASSIC.id


def theme_ids() -> tuple[str, ...]:
    """Return the built-in theme identifiers in stable order."""
    return tuple(theme.id for theme in BUILTIN_THEMES)


def builtin_theme(theme_id: str) -> Theme:
    """Return a built-in theme by id, raising ``KeyError`` when unknown."""
    for theme in BUILTIN_THEMES:
        if theme.id == theme_id:
            return theme
    raise KeyError(theme_id)


class BlockLike(Protocol):
    """Structural contract implemented by every report block."""

    @property
    def block_id(self) -> str:
        """Return the stable block identifier."""
        ...

    @property
    def kind(self) -> BlockKind:
        """Return the block discriminator."""
        ...

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        ...


@dataclass(frozen=True, slots=True)
class HeadingBlock:
    """A section heading with a level and optional anchor."""

    block_id: str
    text: str
    level: int = 1
    anchor: str = ""

    def __post_init__(self) -> None:
        _check_id(self.block_id, "heading block id")
        _check_text(self.text, "heading text", MAX_NAME_LENGTH)
        _check_int(self.level, "heading level", 1, 3)
        if self.anchor:
            _check_id(self.anchor, "heading anchor")

    @property
    def kind(self) -> BlockKind:
        """Return the block discriminator."""
        return BlockKind.HEADING

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> HeadingBlock:
        """Build a heading from a mapping."""
        return cls(
            block_id=str(raw.get("block_id", "")),
            text=str(raw.get("text", "")),
            level=int(raw.get("level", 1)),
            anchor=str(raw.get("anchor", "")),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind.value,
            "block_id": self.block_id,
            "text": self.text,
            "level": self.level,
            "anchor": self.anchor,
        }


@dataclass(frozen=True, slots=True)
class ParagraphBlock:
    """A run of prose, optionally aligned."""

    block_id: str
    text: str
    align: TextAlign = TextAlign.LEFT

    def __post_init__(self) -> None:
        _check_id(self.block_id, "paragraph block id")
        _check_text(self.text, "paragraph text")
        object.__setattr__(self, "align", TextAlign.parse(self.align))

    @property
    def kind(self) -> BlockKind:
        """Return the block discriminator."""
        return BlockKind.PARAGRAPH

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> ParagraphBlock:
        """Build a paragraph from a mapping."""
        return cls(
            block_id=str(raw.get("block_id", "")),
            text=str(raw.get("text", "")),
            align=TextAlign.parse(str(raw.get("align", TextAlign.LEFT.value))),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind.value,
            "block_id": self.block_id,
            "text": self.text,
            "align": self.align.value,
        }


@dataclass(frozen=True, slots=True)
class CodeBlock:
    """A verbatim code listing with an optional language and caption."""

    block_id: str
    code: str
    language: str = "text"
    caption: str = ""

    def __post_init__(self) -> None:
        _check_id(self.block_id, "code block id")
        if not isinstance(self.code, str) or not self.code.strip():
            raise ValueError("code cannot be blank")
        if len(self.code) > MAX_CODE_LENGTH:
            raise ValueError(f"code exceeds {MAX_CODE_LENGTH} characters")
        _check_optional_text(self.language, "code language", 40)
        _check_optional_text(self.caption, "code caption", MAX_CAPTION_LENGTH)

    @property
    def kind(self) -> BlockKind:
        """Return the block discriminator."""
        return BlockKind.CODE

    @property
    def line_count(self) -> int:
        """Return the number of source lines."""
        return len(self.code.splitlines()) or 1

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> CodeBlock:
        """Build a code block from a mapping."""
        return cls(
            block_id=str(raw.get("block_id", "")),
            code=str(raw.get("code", "")),
            language=str(raw.get("language", "text")),
            caption=str(raw.get("caption", "")),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind.value,
            "block_id": self.block_id,
            "code": self.code,
            "language": self.language,
            "caption": self.caption,
        }


@dataclass(frozen=True, slots=True)
class TableBlock:
    """A rectangular table with a header row and string cells."""

    block_id: str
    columns: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...] = ()
    caption: str = ""

    def __post_init__(self) -> None:
        _check_id(self.block_id, "table block id")
        columns = tuple(str(column) for column in self.columns)
        if not columns:
            raise ValueError("table requires at least one column")
        if len(columns) > MAX_TABLE_COLUMNS:
            raise ValueError(f"table supports at most {MAX_TABLE_COLUMNS} columns")
        for column in columns:
            _check_text(column, "table column", MAX_NAME_LENGTH)
        rows = tuple(tuple(str(cell) for cell in row) for row in self.rows)
        if len(rows) > MAX_TABLE_ROWS:
            raise ValueError(f"table supports at most {MAX_TABLE_ROWS} rows")
        for row in rows:
            if len(row) != len(columns):
                raise ValueError("table rows must match the column count")
        _check_optional_text(self.caption, "table caption", MAX_CAPTION_LENGTH)
        object.__setattr__(self, "columns", columns)
        object.__setattr__(self, "rows", rows)

    @property
    def kind(self) -> BlockKind:
        """Return the block discriminator."""
        return BlockKind.TABLE

    @property
    def column_count(self) -> int:
        """Return the number of columns."""
        return len(self.columns)

    @property
    def row_count(self) -> int:
        """Return the number of data rows."""
        return len(self.rows)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> TableBlock:
        """Build a table from a mapping."""
        rows_raw = raw.get("rows", ())
        rows: tuple[tuple[str, ...], ...] = ()
        if isinstance(rows_raw, Sequence) and not isinstance(rows_raw, (str, bytes)):
            rows = tuple(
                tuple(str(cell) for cell in row)
                for row in rows_raw
                if isinstance(row, Sequence) and not isinstance(row, (str, bytes))
            )
        columns_raw = raw.get("columns", ())
        columns = (
            tuple(str(column) for column in columns_raw)
            if isinstance(columns_raw, Sequence) and not isinstance(columns_raw, (str, bytes))
            else ()
        )
        return cls(
            block_id=str(raw.get("block_id", "")),
            columns=columns,
            rows=rows,
            caption=str(raw.get("caption", "")),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind.value,
            "block_id": self.block_id,
            "columns": list(self.columns),
            "rows": [list(row) for row in self.rows],
            "caption": self.caption,
        }


IMAGE_MIME_TYPES: tuple[str, ...] = (
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/gif",
    "image/svg+xml",
)


@dataclass(frozen=True, slots=True)
class ImageBlock:
    """Image placeholder metadata; report output never embeds binary data."""

    block_id: str
    alt: str
    caption: str = ""
    mime: str = "image/png"
    width_px: int = 0
    height_px: int = 0
    source_id: str = ""

    def __post_init__(self) -> None:
        _check_id(self.block_id, "image block id")
        _check_text(self.alt, "image alt text", MAX_CAPTION_LENGTH)
        _check_optional_text(self.caption, "image caption", MAX_CAPTION_LENGTH)
        if self.mime not in IMAGE_MIME_TYPES:
            raise ValueError(f"Unsupported image mime type: {self.mime}")
        _check_int(self.width_px, "image width", 0, MAX_IMAGE_DIMENSION)
        _check_int(self.height_px, "image height", 0, MAX_IMAGE_DIMENSION)
        if self.source_id:
            _check_id(self.source_id, "image source id")

    @property
    def kind(self) -> BlockKind:
        """Return the block discriminator."""
        return BlockKind.IMAGE

    @property
    def aspect_ratio(self) -> float:
        """Return width over height, defaulting to 16:9 when unknown."""
        if self.width_px <= 0 or self.height_px <= 0:
            return 16 / 9
        return self.width_px / self.height_px

    @property
    def has_dimensions(self) -> bool:
        """Return whether both pixel dimensions are known."""
        return self.width_px > 0 and self.height_px > 0

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> ImageBlock:
        """Build an image placeholder from a mapping."""
        return cls(
            block_id=str(raw.get("block_id", "")),
            alt=str(raw.get("alt", "")),
            caption=str(raw.get("caption", "")),
            mime=str(raw.get("mime", "image/png")),
            width_px=int(raw.get("width_px", 0)),
            height_px=int(raw.get("height_px", 0)),
            source_id=str(raw.get("source_id", "")),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind.value,
            "block_id": self.block_id,
            "alt": self.alt,
            "caption": self.caption,
            "mime": self.mime,
            "width_px": self.width_px,
            "height_px": self.height_px,
            "source_id": self.source_id,
        }


@dataclass(frozen=True, slots=True)
class FindingSummary:
    """A compact finding row embedded in a findings block."""

    finding_id: str
    title: str
    severity: FindingSeverity = FindingSeverity.MEDIUM
    cvss: float = 0.0
    status: str = "open"
    summary: str = ""

    def __post_init__(self) -> None:
        _check_id(self.finding_id, "finding id")
        _check_text(self.title, "finding title", MAX_NAME_LENGTH)
        object.__setattr__(self, "severity", FindingSeverity.parse(self.severity))
        object.__setattr__(self, "cvss", _check_float(self.cvss, "finding cvss", 0.0, 10.0))
        _check_text(self.status, "finding status", 40)
        _check_optional_text(self.summary, "finding summary", MAX_CAPTION_LENGTH)

    @property
    def severity_label(self) -> str:
        """Return an upper-case severity label."""
        return self.severity.value.upper()

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> FindingSummary:
        """Build a finding summary from a mapping."""
        return cls(
            finding_id=str(raw.get("finding_id", "")),
            title=str(raw.get("title", "")),
            severity=FindingSeverity.parse(str(raw.get("severity", FindingSeverity.MEDIUM.value))),
            cvss=float(raw.get("cvss", 0.0)),
            status=str(raw.get("status", "open")),
            summary=str(raw.get("summary", "")),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "finding_id": self.finding_id,
            "title": self.title,
            "severity": self.severity.value,
            "cvss": self.cvss,
            "status": self.status,
            "summary": self.summary,
        }


@dataclass(frozen=True, slots=True)
class FindingsBlock:
    """A titled collection of finding summaries."""

    block_id: str
    title: str
    findings: tuple[FindingSummary, ...] = ()
    caption: str = ""

    def __post_init__(self) -> None:
        _check_id(self.block_id, "findings block id")
        _check_text(self.title, "findings title", MAX_NAME_LENGTH)
        findings = tuple(self.findings)
        if len(findings) > MAX_FINDINGS:
            raise ValueError(f"findings block supports at most {MAX_FINDINGS} findings")
        for finding in findings:
            if not isinstance(finding, FindingSummary):
                raise ValueError("findings must be FindingSummary values")
        _check_optional_text(self.caption, "findings caption", MAX_CAPTION_LENGTH)
        object.__setattr__(self, "findings", findings)

    @property
    def kind(self) -> BlockKind:
        """Return the block discriminator."""
        return BlockKind.FINDINGS

    @property
    def highest_severity(self) -> FindingSeverity:
        """Return the loudest severity in the block."""
        best = FindingSeverity.INFO
        for finding in self.findings:
            if finding.severity.rank > best.rank:
                best = finding.severity
        return best

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> FindingsBlock:
        """Build a findings block from a mapping."""
        findings_raw = raw.get("findings", ())
        findings: tuple[FindingSummary, ...] = ()
        if isinstance(findings_raw, Sequence) and not isinstance(findings_raw, (str, bytes)):
            findings = tuple(
                FindingSummary.from_dict(entry)
                for entry in findings_raw
                if isinstance(entry, Mapping)
            )
        return cls(
            block_id=str(raw.get("block_id", "")),
            title=str(raw.get("title", "")),
            findings=findings,
            caption=str(raw.get("caption", "")),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind.value,
            "block_id": self.block_id,
            "title": self.title,
            "findings": [finding.as_dict() for finding in self.findings],
            "caption": self.caption,
        }


@dataclass(frozen=True, slots=True)
class QuoteBlock:
    """An indented quotation with an optional attribution."""

    block_id: str
    text: str
    attribution: str = ""

    def __post_init__(self) -> None:
        _check_id(self.block_id, "quote block id")
        _check_text(self.text, "quote text")
        _check_optional_text(self.attribution, "quote attribution", MAX_NAME_LENGTH)

    @property
    def kind(self) -> BlockKind:
        """Return the block discriminator."""
        return BlockKind.QUOTE

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> QuoteBlock:
        """Build a quote from a mapping."""
        return cls(
            block_id=str(raw.get("block_id", "")),
            text=str(raw.get("text", "")),
            attribution=str(raw.get("attribution", "")),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind.value,
            "block_id": self.block_id,
            "text": self.text,
            "attribution": self.attribution,
        }


@dataclass(frozen=True, slots=True)
class ListBlock:
    """An ordered or bulleted list of short items."""

    block_id: str
    items: tuple[str, ...]
    ordered: bool = False

    def __post_init__(self) -> None:
        _check_id(self.block_id, "list block id")
        items = _tuple_of_str(self.items, "list items", MAX_LIST_ITEMS)
        if not items:
            raise ValueError("list requires at least one item")
        for item in items:
            _check_text(item, "list item", MAX_TEXT_LENGTH)
        object.__setattr__(self, "items", items)
        object.__setattr__(self, "ordered", _check_bool(self.ordered, "ordered"))

    @property
    def kind(self) -> BlockKind:
        """Return the block discriminator."""
        return BlockKind.LIST

    def marker(self, index: int) -> str:
        """Return the bullet or number prefix for an item."""
        return f"{index + 1}." if self.ordered else "-"

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> ListBlock:
        """Build a list from a mapping."""
        return cls(
            block_id=str(raw.get("block_id", "")),
            items=_tuple_of_str(raw.get("items", ()), "list items", MAX_LIST_ITEMS),
            ordered=bool(raw.get("ordered", False)),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind.value,
            "block_id": self.block_id,
            "items": list(self.items),
            "ordered": self.ordered,
        }


@dataclass(frozen=True, slots=True)
class PageBreakBlock:
    """An explicit page break, optionally labelled."""

    block_id: str
    label: str = ""

    def __post_init__(self) -> None:
        _check_id(self.block_id, "page break block id")
        _check_optional_text(self.label, "page break label", MAX_NAME_LENGTH)

    @property
    def kind(self) -> BlockKind:
        """Return the block discriminator."""
        return BlockKind.PAGE_BREAK

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> PageBreakBlock:
        """Build a page break from a mapping."""
        return cls(block_id=str(raw.get("block_id", "")), label=str(raw.get("label", "")))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"kind": self.kind.value, "block_id": self.block_id, "label": self.label}


@dataclass(frozen=True, slots=True)
class DividerBlock:
    """A horizontal rule separating subsections."""

    block_id: str

    def __post_init__(self) -> None:
        _check_id(self.block_id, "divider block id")

    @property
    def kind(self) -> BlockKind:
        """Return the block discriminator."""
        return BlockKind.DIVIDER

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> DividerBlock:
        """Build a divider from a mapping."""
        return cls(block_id=str(raw.get("block_id", "")))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"kind": self.kind.value, "block_id": self.block_id}


Block = (
    HeadingBlock
    | ParagraphBlock
    | CodeBlock
    | TableBlock
    | ImageBlock
    | FindingsBlock
    | QuoteBlock
    | ListBlock
    | PageBreakBlock
    | DividerBlock
)

BLOCK_TYPES: tuple[type, ...] = (
    HeadingBlock,
    ParagraphBlock,
    CodeBlock,
    TableBlock,
    ImageBlock,
    FindingsBlock,
    QuoteBlock,
    ListBlock,
    PageBreakBlock,
    DividerBlock,
)

BLOCK_BUILDERS: dict[BlockKind, Any] = {
    BlockKind.HEADING: HeadingBlock.from_dict,
    BlockKind.PARAGRAPH: ParagraphBlock.from_dict,
    BlockKind.CODE: CodeBlock.from_dict,
    BlockKind.TABLE: TableBlock.from_dict,
    BlockKind.IMAGE: ImageBlock.from_dict,
    BlockKind.FINDINGS: FindingsBlock.from_dict,
    BlockKind.QUOTE: QuoteBlock.from_dict,
    BlockKind.LIST: ListBlock.from_dict,
    BlockKind.PAGE_BREAK: PageBreakBlock.from_dict,
    BlockKind.DIVIDER: DividerBlock.from_dict,
}


def parse_block(raw: Mapping[str, Any]) -> BlockLike:
    """Build a typed block from its wire mapping."""
    if not isinstance(raw, Mapping):
        raise ValueError("Block must be a mapping")
    kind = BlockKind.parse(str(raw.get("kind", "")))
    builder = BLOCK_BUILDERS[kind]
    return cast("BlockLike", builder(raw))


def block_kind(raw: object) -> BlockKind | None:
    """Return the kind of a block-like value, if it carries one."""
    candidate = getattr(raw, "kind", None)
    if isinstance(candidate, BlockKind):
        return candidate
    return None


@dataclass(frozen=True, slots=True)
class Section:
    """A titled group of blocks with an optional leading page break."""

    id: str
    title: str
    blocks: tuple[BlockLike, ...] = ()
    level: int = 1
    page_break_before: bool = False

    def __post_init__(self) -> None:
        _check_id(self.id, "section id")
        _check_text(self.title, "section title", MAX_NAME_LENGTH)
        _check_int(self.level, "section level", 1, 3)
        blocks = tuple(self.blocks)
        if len(blocks) > MAX_BLOCKS_PER_SECTION:
            raise ValueError(f"section supports at most {MAX_BLOCKS_PER_SECTION} blocks")
        for block in blocks:
            if not isinstance(block, BLOCK_TYPES):
                raise ValueError(f"Unsupported block type: {type(block).__name__}")
        object.__setattr__(self, "blocks", blocks)
        object.__setattr__(
            self, "page_break_before", _check_bool(self.page_break_before, "page_break_before")
        )

    @property
    def block_count(self) -> int:
        """Return the number of blocks."""
        return len(self.blocks)

    @property
    def heading(self) -> str:
        """Return the display heading including numbering-free title."""
        return self.title

    def kinds(self) -> dict[str, int]:
        """Return a count of blocks per kind."""
        counts: dict[str, int] = {}
        for block in self.blocks:
            counts[block.kind.value] = counts.get(block.kind.value, 0) + 1
        return counts

    def append(self, block: BlockLike) -> Section:
        """Return a copy with one more block."""
        return Section(
            id=self.id,
            title=self.title,
            blocks=(*self.blocks, block),
            level=self.level,
            page_break_before=self.page_break_before,
        )

    def with_blocks(self, blocks: Sequence[BlockLike]) -> Section:
        """Return a copy with replaced blocks."""
        return Section(
            id=self.id,
            title=self.title,
            blocks=tuple(blocks),
            level=self.level,
            page_break_before=self.page_break_before,
        )

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Section:
        """Build a section from a mapping."""
        blocks_raw = raw.get("blocks", ())
        blocks: list[BlockLike] = []
        if isinstance(blocks_raw, Sequence) and not isinstance(blocks_raw, (str, bytes)):
            for entry in blocks_raw:
                if isinstance(entry, Mapping):
                    blocks.append(parse_block(entry))
        return cls(
            id=str(raw.get("id", "")),
            title=str(raw.get("title", "")),
            blocks=tuple(blocks),
            level=int(raw.get("level", 1)),
            page_break_before=bool(raw.get("page_break_before", False)),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "title": self.title,
            "blocks": [block.as_dict() for block in self.blocks],
            "level": self.level,
            "page_break_before": self.page_break_before,
        }


@dataclass(frozen=True, slots=True)
class TemplateSection:
    """A slot declared by a report template."""

    id: str
    title: str
    level: int = 1
    hint: str = ""
    required: bool = False

    def __post_init__(self) -> None:
        _check_id(self.id, "template section id")
        _check_text(self.title, "template section title", MAX_NAME_LENGTH)
        _check_int(self.level, "template section level", 1, 3)
        _check_optional_text(self.hint, "template section hint", MAX_CAPTION_LENGTH)
        object.__setattr__(self, "required", _check_bool(self.required, "required"))

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> TemplateSection:
        """Build a template section from a mapping."""
        return cls(
            id=str(raw.get("id", "")),
            title=str(raw.get("title", "")),
            level=int(raw.get("level", 1)),
            hint=str(raw.get("hint", "")),
            required=bool(raw.get("required", False)),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "title": self.title,
            "level": self.level,
            "hint": self.hint,
            "required": self.required,
        }


@dataclass(frozen=True, slots=True)
class ReportTemplate:
    """A reusable report skeleton with defaults for theme and layout."""

    id: str
    name: str
    description: str = ""
    theme_id: str = DEFAULT_THEME_ID
    layout: PageLayout = field(default_factory=PageLayout)
    sections: tuple[TemplateSection, ...] = ()
    widow_lines: int = 2
    orphan_lines: int = 2
    include_cover: bool = True
    include_toc: bool = True
    include_appendix: bool = False
    appendix_title: str = "Appendix"

    def __post_init__(self) -> None:
        _check_id(self.id, "template id")
        _check_text(self.name, "template name", MAX_NAME_LENGTH)
        _check_optional_text(self.description, "template description", MAX_CAPTION_LENGTH)
        _check_id(self.theme_id, "template theme id")
        if not isinstance(self.layout, PageLayout):
            raise ValueError("template layout must be a PageLayout")
        sections = tuple(self.sections)
        if len(sections) > MAX_SECTIONS:
            raise ValueError(f"template supports at most {MAX_SECTIONS} sections")
        seen: set[str] = set()
        for section in sections:
            if not isinstance(section, TemplateSection):
                raise ValueError("template sections must be TemplateSection values")
            if section.id in seen:
                raise ValueError(f"Duplicate template section: {section.id}")
            seen.add(section.id)
        object.__setattr__(self, "sections", sections)
        object.__setattr__(
            self,
            "widow_lines",
            _check_int(self.widow_lines, "widow lines", MIN_LINES, MAX_POLICY_LINES),
        )
        object.__setattr__(
            self,
            "orphan_lines",
            _check_int(self.orphan_lines, "orphan lines", MIN_LINES, MAX_POLICY_LINES),
        )
        for name in ("include_cover", "include_toc", "include_appendix"):
            object.__setattr__(self, name, _check_bool(getattr(self, name), name))
        _check_text(self.appendix_title, "appendix title", MAX_NAME_LENGTH)

    @property
    def section_ids(self) -> tuple[str, ...]:
        """Return declared section identifiers in order."""
        return tuple(section.id for section in self.sections)

    @property
    def required_section_ids(self) -> tuple[str, ...]:
        """Return required section identifiers in order."""
        return tuple(section.id for section in self.sections if section.required)

    def section(self, section_id: str) -> TemplateSection | None:
        """Return one declared section, if present."""
        return next((section for section in self.sections if section.id == section_id), None)

    def with_section(self, section: TemplateSection) -> ReportTemplate:
        """Return a copy with one section appended or replaced."""
        kept = tuple(entry for entry in self.sections if entry.id != section.id)
        return ReportTemplate(
            id=self.id,
            name=self.name,
            description=self.description,
            theme_id=self.theme_id,
            layout=self.layout,
            sections=(*kept, section),
            widow_lines=self.widow_lines,
            orphan_lines=self.orphan_lines,
            include_cover=self.include_cover,
            include_toc=self.include_toc,
            include_appendix=self.include_appendix,
            appendix_title=self.appendix_title,
        )

    def without_section(self, section_id: str) -> ReportTemplate:
        """Return a copy without one section."""
        return ReportTemplate(
            id=self.id,
            name=self.name,
            description=self.description,
            theme_id=self.theme_id,
            layout=self.layout,
            sections=tuple(entry for entry in self.sections if entry.id != section_id),
            widow_lines=self.widow_lines,
            orphan_lines=self.orphan_lines,
            include_cover=self.include_cover,
            include_toc=self.include_toc,
            include_appendix=self.include_appendix,
            appendix_title=self.appendix_title,
        )

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> ReportTemplate:
        """Build a template from a mapping."""
        sections_raw = raw.get("sections", ())
        sections: tuple[TemplateSection, ...] = ()
        if isinstance(sections_raw, Sequence) and not isinstance(sections_raw, (str, bytes)):
            sections = tuple(
                TemplateSection.from_dict(entry)
                for entry in sections_raw
                if isinstance(entry, Mapping)
            )
        layout_raw = raw.get("layout")
        return cls(
            id=str(raw.get("id", "")),
            name=str(raw.get("name", "")),
            description=str(raw.get("description", "")),
            theme_id=str(raw.get("theme_id", DEFAULT_THEME_ID)),
            layout=(
                PageLayout.from_dict(layout_raw)
                if isinstance(layout_raw, Mapping)
                else PageLayout()
            ),
            sections=sections,
            widow_lines=int(raw.get("widow_lines", 2)),
            orphan_lines=int(raw.get("orphan_lines", 2)),
            include_cover=bool(raw.get("include_cover", True)),
            include_toc=bool(raw.get("include_toc", True)),
            include_appendix=bool(raw.get("include_appendix", False)),
            appendix_title=str(raw.get("appendix_title", "Appendix")),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "theme_id": self.theme_id,
            "layout": self.layout.as_dict(),
            "sections": [section.as_dict() for section in self.sections],
            "widow_lines": self.widow_lines,
            "orphan_lines": self.orphan_lines,
            "include_cover": self.include_cover,
            "include_toc": self.include_toc,
            "include_appendix": self.include_appendix,
            "appendix_title": self.appendix_title,
        }


@dataclass(frozen=True, slots=True)
class CoverPage:
    """The front cover of a report; all fields are caller supplied."""

    title: str
    subtitle: str = ""
    author: str = ""
    organization: str = ""
    classification: str = ""
    date_label: str = ""

    def __post_init__(self) -> None:
        _check_text(self.title, "cover title", MAX_NAME_LENGTH)
        _check_optional_text(self.subtitle, "cover subtitle", MAX_NAME_LENGTH)
        _check_optional_text(self.author, "cover author", MAX_NAME_LENGTH)
        _check_optional_text(self.organization, "cover organization", MAX_NAME_LENGTH)
        _check_optional_text(self.classification, "cover classification", MAX_NAME_LENGTH)
        _check_optional_text(self.date_label, "cover date label", MAX_NAME_LENGTH)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> CoverPage:
        """Build a cover from a mapping."""
        return cls(
            title=str(raw.get("title", "")),
            subtitle=str(raw.get("subtitle", "")),
            author=str(raw.get("author", "")),
            organization=str(raw.get("organization", "")),
            classification=str(raw.get("classification", "")),
            date_label=str(raw.get("date_label", "")),
        )

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {
            "title": self.title,
            "subtitle": self.subtitle,
            "author": self.author,
            "organization": self.organization,
            "classification": self.classification,
            "date_label": self.date_label,
        }


@dataclass(frozen=True, slots=True)
class ReportDocument:
    """A complete report: identity, design choices and ordered content."""

    id: str
    title: str
    template_id: str
    sections: tuple[Section, ...] = ()
    subtitle: str = ""
    author: str = ""
    organization: str = ""
    classification: str = ""
    date_label: str = ""
    theme_id: str = DEFAULT_THEME_ID
    layout: PageLayout = field(default_factory=PageLayout)
    cover: CoverPage | None = None
    appendix: tuple[Section, ...] = ()
    metadata: Mapping[str, str] = field(default_factory=dict)
    sequence: int = 0
    revision: int = 1
    widow_lines: int = 2
    orphan_lines: int = 2
    include_cover: bool = True
    include_toc: bool = True
    appendix_title: str = "Appendix"

    def __post_init__(self) -> None:
        _check_id(self.id, "document id")
        _check_text(self.title, "document title", MAX_NAME_LENGTH)
        _check_id(self.template_id, "document template id")
        _check_id(self.theme_id, "document theme id")
        for label in ("subtitle", "author", "organization", "classification", "date_label"):
            _check_optional_text(getattr(self, label), f"document {label}", MAX_NAME_LENGTH)
        if not isinstance(self.layout, PageLayout):
            raise ValueError("document layout must be a PageLayout")
        if self.cover is not None and not isinstance(self.cover, CoverPage):
            raise ValueError("document cover must be a CoverPage or None")
        sections = tuple(self.sections)
        appendix = tuple(self.appendix)
        if len(sections) + len(appendix) > MAX_SECTIONS:
            raise ValueError(f"document supports at most {MAX_SECTIONS} sections")
        seen: set[str] = set()
        for section in (*sections, *appendix):
            if not isinstance(section, Section):
                raise ValueError("document sections must be Section values")
            if section.id in seen:
                raise ValueError(f"Duplicate document section: {section.id}")
            seen.add(section.id)
        object.__setattr__(self, "sections", sections)
        object.__setattr__(self, "appendix", appendix)
        metadata = {str(key): str(value) for key, value in self.metadata.items()}
        if len(metadata) > MAX_METADATA_KEYS:
            raise ValueError(f"document supports at most {MAX_METADATA_KEYS} metadata keys")
        for key, value in metadata.items():
            _check_id(key, "metadata key")
            _check_optional_text(value, "metadata value", MAX_TEXT_LENGTH)
        object.__setattr__(self, "metadata", metadata)
        if (
            not isinstance(self.sequence, int)
            or isinstance(self.sequence, bool)
            or self.sequence < 0
        ):
            raise ValueError("document sequence must be a non-negative integer")
        if not isinstance(self.revision, int) or self.revision < 1:
            raise ValueError("document revision must be a positive integer")
        object.__setattr__(
            self,
            "widow_lines",
            _check_int(self.widow_lines, "widow lines", MIN_LINES, MAX_POLICY_LINES),
        )
        object.__setattr__(
            self,
            "orphan_lines",
            _check_int(self.orphan_lines, "orphan lines", MIN_LINES, MAX_POLICY_LINES),
        )
        for name in ("include_cover", "include_toc"):
            object.__setattr__(self, name, _check_bool(getattr(self, name), name))
        _check_text(self.appendix_title, "appendix title", MAX_NAME_LENGTH)

    @property
    def section_ids(self) -> tuple[str, ...]:
        """Return content and appendix section identifiers in order."""
        return tuple(section.id for section in (*self.sections, *self.appendix))

    @property
    def block_count(self) -> int:
        """Return the total number of blocks across every section."""
        return sum(section.block_count for section in (*self.sections, *self.appendix))

    @property
    def all_sections(self) -> tuple[Section, ...]:
        """Return content sections followed by appendix sections."""
        return (*self.sections, *self.appendix)

    def section(self, section_id: str) -> Section | None:
        """Return one section by id, if present."""
        return next((entry for entry in self.all_sections if entry.id == section_id), None)

    def cover_page(self) -> CoverPage:
        """Return the explicit cover or one derived from document fields."""
        if self.cover is not None:
            return self.cover
        return CoverPage(
            title=self.title,
            subtitle=self.subtitle,
            author=self.author,
            organization=self.organization,
            classification=self.classification,
            date_label=self.date_label,
        )

    def with_section(self, section: Section) -> ReportDocument:
        """Return a copy with a content section appended or replaced."""
        kept = tuple(entry for entry in self.sections if entry.id != section.id)
        values = self.as_dict()
        values["sections"] = [entry.as_dict() for entry in (*kept, section)]
        return ReportDocument.from_dict(values)

    def without_section(self, section_id: str) -> ReportDocument:
        """Return a copy without a content or appendix section."""
        values = self.as_dict()
        values["sections"] = [entry.as_dict() for entry in self.sections if entry.id != section_id]
        values["appendix"] = [entry.as_dict() for entry in self.appendix if entry.id != section_id]
        return ReportDocument.from_dict(values)

    def with_theme(self, theme_id: str) -> ReportDocument:
        """Return a copy using another theme."""
        values = self.as_dict()
        values["theme_id"] = theme_id
        return ReportDocument.from_dict(values)

    def with_layout(self, layout: PageLayout) -> ReportDocument:
        """Return a copy using another page layout."""
        values = self.as_dict()
        values["layout"] = layout.as_dict()
        return ReportDocument.from_dict(values)

    def next_revision(self) -> ReportDocument:
        """Return a copy with a bumped revision."""
        values = self.as_dict()
        values["revision"] = self.revision + 1
        return ReportDocument.from_dict(values)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> ReportDocument:
        """Build a document from a mapping."""
        sections_raw = raw.get("sections", ())
        appendix_raw = raw.get("appendix", ())
        metadata_raw = raw.get("metadata", {})
        cover_raw = raw.get("cover")
        layout_raw = raw.get("layout")
        sections: tuple[Section, ...] = ()
        if isinstance(sections_raw, Sequence) and not isinstance(sections_raw, (str, bytes)):
            sections = tuple(
                Section.from_dict(entry) for entry in sections_raw if isinstance(entry, Mapping)
            )
        appendix: tuple[Section, ...] = ()
        if isinstance(appendix_raw, Sequence) and not isinstance(appendix_raw, (str, bytes)):
            appendix = tuple(
                Section.from_dict(entry) for entry in appendix_raw if isinstance(entry, Mapping)
            )
        metadata = (
            {str(key): str(value) for key, value in metadata_raw.items()}
            if isinstance(metadata_raw, Mapping)
            else {}
        )
        return cls(
            id=str(raw.get("id", "")),
            title=str(raw.get("title", "")),
            template_id=str(raw.get("template_id", "")),
            sections=sections,
            subtitle=str(raw.get("subtitle", "")),
            author=str(raw.get("author", "")),
            organization=str(raw.get("organization", "")),
            classification=str(raw.get("classification", "")),
            date_label=str(raw.get("date_label", "")),
            theme_id=str(raw.get("theme_id", DEFAULT_THEME_ID)),
            layout=(
                PageLayout.from_dict(layout_raw)
                if isinstance(layout_raw, Mapping)
                else PageLayout()
            ),
            cover=CoverPage.from_dict(cover_raw) if isinstance(cover_raw, Mapping) else None,
            appendix=appendix,
            metadata=metadata,
            sequence=int(raw.get("sequence", 0)),
            revision=int(raw.get("revision", 1)),
            widow_lines=int(raw.get("widow_lines", 2)),
            orphan_lines=int(raw.get("orphan_lines", 2)),
            include_cover=bool(raw.get("include_cover", True)),
            include_toc=bool(raw.get("include_toc", True)),
            appendix_title=str(raw.get("appendix_title", "Appendix")),
        )

    def summary(self) -> dict[str, object]:
        """Return a compact representation for list endpoints."""
        return {
            "id": self.id,
            "title": self.title,
            "template_id": self.template_id,
            "theme_id": self.theme_id,
            "section_count": len(self.all_sections),
            "block_count": self.block_count,
            "revision": self.revision,
        }

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "title": self.title,
            "subtitle": self.subtitle,
            "author": self.author,
            "organization": self.organization,
            "classification": self.classification,
            "date_label": self.date_label,
            "template_id": self.template_id,
            "theme_id": self.theme_id,
            "layout": self.layout.as_dict(),
            "cover": None if self.cover is None else self.cover.as_dict(),
            "sections": [section.as_dict() for section in self.sections],
            "appendix": [section.as_dict() for section in self.appendix],
            "metadata": dict(self.metadata),
            "sequence": self.sequence,
            "revision": self.revision,
            "widow_lines": self.widow_lines,
            "orphan_lines": self.orphan_lines,
            "include_cover": self.include_cover,
            "include_toc": self.include_toc,
            "appendix_title": self.appendix_title,
        }


@dataclass(frozen=True, slots=True)
class ComposedSection:
    """A section resolved into the document flow for pagination."""

    section_id: str
    title: str
    level: int
    page_kind: PageKind
    blocks: tuple[BlockLike, ...] = ()
    page_break_before: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "page_kind", PageKind.parse(self.page_kind))
        blocks = tuple(self.blocks)
        for block in blocks:
            if not isinstance(block, BLOCK_TYPES):
                raise ValueError(f"Unsupported block type: {type(block).__name__}")
        object.__setattr__(self, "blocks", blocks)
        object.__setattr__(
            self, "page_break_before", _check_bool(self.page_break_before, "page_break_before")
        )

    @property
    def block_count(self) -> int:
        """Return the number of blocks in the flow."""
        return len(self.blocks)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "section_id": self.section_id,
            "title": self.title,
            "level": self.level,
            "page_kind": self.page_kind.value,
            "blocks": [block.as_dict() for block in self.blocks],
            "page_break_before": self.page_break_before,
        }


@dataclass(frozen=True, slots=True)
class Composition:
    """A document resolved against its theme and layout."""

    document: ReportDocument
    theme: Theme
    layout: PageLayout
    sections: tuple[ComposedSection, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.document, ReportDocument):
            raise ValueError("composition document must be a ReportDocument")
        if not isinstance(self.theme, Theme):
            raise ValueError("composition theme must be a Theme")
        if not isinstance(self.layout, PageLayout):
            raise ValueError("composition layout must be a PageLayout")
        sections = tuple(self.sections)
        for section in sections:
            if not isinstance(section, ComposedSection):
                raise ValueError("composition sections must be ComposedSection values")
        object.__setattr__(self, "sections", sections)

    @property
    def block_count(self) -> int:
        """Return the number of blocks in the flow."""
        return sum(section.block_count for section in self.sections)

    @property
    def section_ids(self) -> tuple[str, ...]:
        """Return the flow's section identifiers in order."""
        return tuple(section.section_id for section in self.sections)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "document": self.document.summary(),
            "theme_id": self.theme.id,
            "layout": self.layout.as_dict(),
            "sections": [section.as_dict() for section in self.sections],
            "block_count": self.block_count,
        }


@dataclass(frozen=True, slots=True)
class PlacedBlock:
    """A block fragment placed on one page.

    ``part`` and ``parts`` describe how a splittable block was divided: a
    paragraph split across two pages yields ``(part=1, parts=2)`` on the first
    page and ``(part=2, parts=2)`` on the second.
    """

    block_id: str
    kind: BlockKind
    lines: int
    section_id: str = ""
    part: int = 1
    parts: int = 1

    def __post_init__(self) -> None:
        _check_id(self.block_id, "placed block id")
        object.__setattr__(self, "kind", BlockKind.parse(self.kind))
        if not isinstance(self.lines, int) or self.lines < 1:
            raise ValueError("placed block lines must be positive")
        if not isinstance(self.part, int) or not isinstance(self.parts, int):
            raise ValueError("placed block part fields must be integers")
        if not 1 <= self.part <= self.parts:
            raise ValueError("placed block part must be within parts")

    @property
    def continued(self) -> bool:
        """Return whether the block continues on the next page."""
        return self.part < self.parts

    @property
    def continued_from_previous(self) -> bool:
        """Return whether the block started on a previous page."""
        return self.part > 1

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "block_id": self.block_id,
            "kind": self.kind.value,
            "lines": self.lines,
            "section_id": self.section_id,
            "part": self.part,
            "parts": self.parts,
        }


@dataclass(frozen=True, slots=True)
class Page:
    """One physical page with its placed block fragments."""

    number: int
    kind: PageKind
    blocks: tuple[PlacedBlock, ...] = ()
    capacity: int = 0
    numbered: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.number, int) or isinstance(self.number, bool) or self.number < 1:
            raise ValueError("page number must be a positive integer")
        object.__setattr__(self, "kind", PageKind.parse(self.kind))
        blocks = tuple(self.blocks)
        for block in blocks:
            if not isinstance(block, PlacedBlock):
                raise ValueError("page blocks must be PlacedBlock values")
        object.__setattr__(self, "blocks", blocks)
        if not isinstance(self.capacity, int) or self.capacity < 0:
            raise ValueError("page capacity must be a non-negative integer")
        if self.used_lines > self.capacity:
            raise ValueError("page content exceeds its capacity")

    @property
    def used_lines(self) -> int:
        """Return the total placed lines."""
        return sum(block.lines for block in self.blocks)

    @property
    def remaining_lines(self) -> int:
        """Return the free lines left on the page."""
        return max(0, self.capacity - self.used_lines)

    @property
    def is_empty(self) -> bool:
        """Return whether the page holds no blocks."""
        return not self.blocks

    @property
    def fill_ratio(self) -> float:
        """Return the fraction of capacity used, between 0 and 1."""
        if self.capacity <= 0:
            return 0.0
        return self.used_lines / self.capacity

    def block_ids(self) -> tuple[str, ...]:
        """Return the placed block identifiers in order."""
        return tuple(block.block_id for block in self.blocks)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "number": self.number,
            "kind": self.kind.value,
            "blocks": [block.as_dict() for block in self.blocks],
            "capacity": self.capacity,
            "used_lines": self.used_lines,
            "numbered": self.numbered,
        }


@dataclass(frozen=True, slots=True)
class OverflowNotice:
    """A block that could not be split and exceeded a page's capacity."""

    block_id: str
    reason: str
    lines: int
    capacity: int

    def __post_init__(self) -> None:
        _check_id(self.block_id, "overflow block id")
        _check_text(self.reason, "overflow reason", MAX_CAPTION_LENGTH)
        if self.lines < 1 or self.capacity < 1:
            raise ValueError("overflow measurements must be positive")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "block_id": self.block_id,
            "reason": self.reason,
            "lines": self.lines,
            "capacity": self.capacity,
        }


@dataclass(frozen=True, slots=True)
class TocEntry:
    """One table-of-contents row with its resolved page number."""

    section_id: str
    title: str
    page: int
    level: int = 1
    appendix: bool = False

    def __post_init__(self) -> None:
        _check_id(self.section_id, "toc section id")
        _check_text(self.title, "toc title", MAX_NAME_LENGTH)
        if not isinstance(self.page, int) or self.page < 1:
            raise ValueError("toc page must be a positive integer")
        _check_int(self.level, "toc level", 1, 3)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "section_id": self.section_id,
            "title": self.title,
            "page": self.page,
            "level": self.level,
            "appendix": self.appendix,
        }


@dataclass(frozen=True, slots=True)
class Pagination:
    """The fully paginated report: pages, table of contents and overflow."""

    theme_id: str
    layout: PageLayout
    pages: tuple[Page, ...] = ()
    toc: tuple[TocEntry, ...] = ()
    section_pages: Mapping[str, int] = field(default_factory=dict)
    capacity_lines: int = 0
    total_lines: int = 0
    overflow: tuple[OverflowNotice, ...] = ()

    def __post_init__(self) -> None:
        _check_id(self.theme_id, "pagination theme id")
        if not isinstance(self.layout, PageLayout):
            raise ValueError("pagination layout must be a PageLayout")
        pages = tuple(self.pages)
        for position, page in enumerate(pages, start=1):
            if not isinstance(page, Page):
                raise ValueError("pagination pages must be Page values")
            if page.number != position:
                raise ValueError("pagination pages must be numbered contiguously from 1")
        toc = tuple(self.toc)
        for entry in toc:
            if not isinstance(entry, TocEntry):
                raise ValueError("pagination toc entries must be TocEntry values")
        section_pages = {str(key): int(value) for key, value in self.section_pages.items()}
        overflow = tuple(self.overflow)
        for notice in overflow:
            if not isinstance(notice, OverflowNotice):
                raise ValueError("overflow entries must be OverflowNotice values")
        object.__setattr__(self, "pages", pages)
        object.__setattr__(self, "toc", toc)
        object.__setattr__(self, "section_pages", section_pages)
        object.__setattr__(self, "overflow", overflow)
        if not isinstance(self.capacity_lines, int) or self.capacity_lines < 0:
            raise ValueError("pagination capacity must be a non-negative integer")
        if not isinstance(self.total_lines, int) or self.total_lines < 0:
            raise ValueError("pagination total lines must be a non-negative integer")

    @property
    def page_count(self) -> int:
        """Return the number of physical pages."""
        return len(self.pages)

    @property
    def numbered_pages(self) -> tuple[Page, ...]:
        """Return only pages that show a page number."""
        return tuple(page for page in self.pages if page.numbered)

    @property
    def has_overflow(self) -> bool:
        """Return whether any block overflowed a page."""
        return bool(self.overflow)

    def page(self, number: int) -> Page | None:
        """Return one page by 1-based number."""
        if 1 <= number <= len(self.pages):
            return self.pages[number - 1]
        return None

    def page_for(self, section_id: str) -> int | None:
        """Return the page where a section starts."""
        return self.section_pages.get(section_id)

    def pages_of_kind(self, kind: PageKind | str) -> tuple[Page, ...]:
        """Return every page of one kind."""
        resolved = PageKind.parse(kind)
        return tuple(page for page in self.pages if page.kind is resolved)

    def toc_entry(self, section_id: str) -> TocEntry | None:
        """Return the table-of-contents row for a section."""
        return next((entry for entry in self.toc if entry.section_id == section_id), None)

    def checksum(self) -> str:
        """Return a deterministic checksum of the pagination."""
        import hashlib

        return hashlib.sha256(canonical_json(self).encode("utf-8")).hexdigest()

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "theme_id": self.theme_id,
            "layout": self.layout.as_dict(),
            "pages": [page.as_dict() for page in self.pages],
            "toc": [entry.as_dict() for entry in self.toc],
            "section_pages": dict(self.section_pages),
            "capacity_lines": self.capacity_lines,
            "total_lines": self.total_lines,
            "overflow": [notice.as_dict() for notice in self.overflow],
        }


@dataclass(frozen=True, slots=True)
class RenderedReport:
    """All three export formats plus the pagination that produced them."""

    document_id: str
    pagination: Pagination
    markdown: str
    html: str
    text: str

    def __post_init__(self) -> None:
        _check_id(self.document_id, "rendered document id")
        if not isinstance(self.pagination, Pagination):
            raise ValueError("rendered pagination must be a Pagination")
        for name in ("markdown", "html", "text"):
            if not isinstance(getattr(self, name), str):
                raise ValueError(f"rendered {name} must be text")

    def body(self, format_name: ExportFormat | str) -> str:
        """Return one rendered format by name."""
        resolved = ExportFormat.parse(format_name)
        if resolved is ExportFormat.MARKDOWN:
            return self.markdown
        if resolved is ExportFormat.HTML:
            return self.html
        return self.text

    @property
    def formats(self) -> tuple[ExportFormat, ...]:
        """Return the formats available on this bundle."""
        return (ExportFormat.MARKDOWN, ExportFormat.HTML, ExportFormat.TEXT)

    def line_counts(self) -> dict[str, int]:
        """Return the line count of each rendered format."""
        return {
            "markdown": len(self.markdown.splitlines()),
            "html": len(self.html.splitlines()),
            "text": len(self.text.splitlines()),
        }

    def as_dict(self, *, include_bodies: bool = True) -> dict[str, object]:
        """Return a JSON-safe representation, optionally without bodies."""
        payload: dict[str, object] = {
            "document_id": self.document_id,
            "pagination": self.pagination.as_dict(),
            "line_counts": self.line_counts(),
        }
        if include_bodies:
            payload["markdown"] = self.markdown
            payload["html"] = self.html
            payload["text"] = self.text
        return payload
