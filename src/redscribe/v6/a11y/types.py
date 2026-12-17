"""Immutable domain contracts for the v6 accessibility and internationalization layer.

The models in this module are shared by validation, the service, storage, the API
and the JavaScript client. They carry no wall-clock values: ordering is expressed
with monotonic integer sequences so that reports, snapshots and checksums are
reproducible across processes.

Everything here is a frozen slotted dataclass or a closed string enum. Nested
mappings and sequences are copied into plain dictionaries and tuples at
construction time, so callers can never mutate a value after it was validated.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue

MAX_NODE_ID_LENGTH = 128
MAX_LABEL_LENGTH = 256
MAX_DESCRIPTION_LENGTH = 1024
MAX_TEXT_LENGTH = 4096
MAX_MESSAGE_LENGTH = 8192
MAX_CATALOG_MESSAGES = 4000
MAX_TREE_NODES = 5000
MAX_TREE_DEPTH = 64
MAX_CHILDREN = 1000
MAX_SHORTCUTS = 512

DEFAULT_LOCALE = "en"
PSEUDO_LOCALE = "en-XA"
SUPPORTED_LOCALES: tuple[str, ...] = ("en", "ar", "fr", "de", "es", PSEUDO_LOCALE)

RTL_LANGUAGES: frozenset[str] = frozenset(
    {"ar", "arc", "ckb", "dv", "fa", "he", "ku", "ps", "sd", "ug", "ur", "yi"}
)

TEXT_SIZES: frozenset[str] = frozenset({"normal", "large"})
KEY_MODIFIERS: frozenset[str] = frozenset({"ctrl", "alt", "shift", "meta"})

_NODE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_LOCALE_PATTERN = re.compile(r"^[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})*$")
_MESSAGE_KEY_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_SHORTCUT_ID_PATTERN = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")
_SCOPE_PATTERN = re.compile(r"^[a-z][a-z0-9-]{0,31}$")

LOCALE_LABELS: Mapping[str, str] = {
    "en": "English",
    "ar": "العربية",
    "fr": "Français",
    "de": "Deutsch",
    "es": "Español",
    PSEUDO_LOCALE: "Pseudo (English)",
}


class IssueSeverity(str, Enum):
    """Ordered severity attached to audit findings."""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"

    @classmethod
    def parse(cls, value: IssueSeverity | str) -> IssueSeverity:
        """Parse a severity from an enum member or case-insensitive text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown issue severity: {value}")

    @property
    def rank(self) -> int:
        """Return the comparison rank, where error dominates info."""
        return {IssueSeverity.INFO: 0, IssueSeverity.WARNING: 1, IssueSeverity.ERROR: 2}[self]

    def dominates(self, other: IssueSeverity | str) -> bool:
        """Return whether this severity is at least as loud as another."""
        return self.rank >= IssueSeverity.parse(other).rank

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class RuleId(str, Enum):
    """Stable identifiers for every accessibility audit rule."""

    ROLE_INVALID = "a11y.role.invalid"
    NAME_MISSING = "a11y.name.missing"
    HEADING_ORDER = "a11y.heading.order"
    HEADING_LEVEL = "a11y.heading.level"
    HEADING_EMPTY = "a11y.heading.empty"
    ID_DUPLICATE = "a11y.id.duplicate"
    LANDMARK_MISSING = "a11y.landmark.missing"
    FOCUS_POSITIVE_TABINDEX = "a11y.focus.positive-tabindex"
    FOCUS_HIDDEN = "a11y.focus.hidden"
    FOCUS_NOT_FOCUSABLE = "a11y.focus.not-focusable"
    STATE_INVALID = "a11y.state.invalid"
    STATE_UNKNOWN = "a11y.state.unknown"
    STATE_ROLE_MISMATCH = "a11y.state.role-mismatch"
    CONTRAST_FAIL = "a11y.contrast.fail"
    CONTRAST_INVALID = "a11y.contrast.invalid"
    LIST_STRUCTURE = "a11y.list.structure"
    TREE_TOO_DEEP = "a11y.tree.too-deep"

    @classmethod
    def parse(cls, value: RuleId | str) -> RuleId:
        """Parse a rule identifier from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown accessibility rule: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class NodeRole(str, Enum):
    """The supported ARIA roles of the declarative UI tree model."""

    ALERT = "alert"
    ARTICLE = "article"
    BANNER = "banner"
    BUTTON = "button"
    CELL = "cell"
    CHECKBOX = "checkbox"
    COLUMNHEADER = "columnheader"
    COMBOBOX = "combobox"
    COMPLEMENTARY = "complementary"
    CONTENTINFO = "contentinfo"
    DEFINITION = "definition"
    DIALOG = "dialog"
    DOCUMENT = "document"
    FIGURE = "figure"
    FORM = "form"
    GRID = "grid"
    GROUP = "group"
    HEADING = "heading"
    IMG = "img"
    LINK = "link"
    LIST = "list"
    LISTBOX = "listbox"
    LISTITEM = "listitem"
    MAIN = "main"
    MENU = "menu"
    MENUBAR = "menubar"
    MENUITEM = "menuitem"
    MENUITEMCHECKBOX = "menuitemcheckbox"
    MENUITEMRADIO = "menuitemradio"
    NAVIGATION = "navigation"
    OPTION = "option"
    PARAGRAPH = "paragraph"
    PROGRESSBAR = "progressbar"
    RADIO = "radio"
    RADIOGROUP = "radiogroup"
    REGION = "region"
    ROW = "row"
    ROWGROUP = "rowgroup"
    SEARCH = "search"
    SEPARATOR = "separator"
    SLIDER = "slider"
    SPINBUTTON = "spinbutton"
    STATUS = "status"
    SWITCH = "switch"
    TAB = "tab"
    TABLE = "table"
    TABLIST = "tablist"
    TABPANEL = "tabpanel"
    TERM = "term"
    TEXTBOX = "textbox"
    TOOLTIP = "tooltip"
    TREE = "tree"
    TREEITEM = "treeitem"

    @classmethod
    def parse(cls, value: NodeRole | str) -> NodeRole:
        """Parse a role from an enum member or case-insensitive text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown node role: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


INTERACTIVE_ROLES: frozenset[str] = frozenset(
    {
        "button",
        "checkbox",
        "combobox",
        "dialog",
        "grid",
        "link",
        "listbox",
        "menu",
        "menubar",
        "menuitem",
        "menuitemcheckbox",
        "menuitemradio",
        "option",
        "radio",
        "radiogroup",
        "search",
        "slider",
        "spinbutton",
        "switch",
        "tab",
        "tablist",
        "textbox",
        "tree",
        "treeitem",
    }
)

LANDMARK_ROLES: frozenset[str] = frozenset(
    {
        "banner",
        "complementary",
        "contentinfo",
        "form",
        "main",
        "navigation",
        "region",
        "search",
    }
)

NAME_REQUIRED_ROLES: frozenset[str] = frozenset(
    {
        "button",
        "checkbox",
        "combobox",
        "dialog",
        "form",
        "img",
        "link",
        "listbox",
        "menuitem",
        "menuitemcheckbox",
        "menuitemradio",
        "navigation",
        "radio",
        "radiogroup",
        "region",
        "search",
        "slider",
        "spinbutton",
        "switch",
        "tab",
        "tablist",
        "textbox",
        "tree",
        "treeitem",
    }
)

CHECKABLE_ROLES: frozenset[str] = frozenset(
    {"checkbox", "menuitemcheckbox", "menuitemradio", "option", "radio", "switch"}
)
EXPANDABLE_ROLES: frozenset[str] = frozenset(
    {
        "button",
        "combobox",
        "grid",
        "menuitem",
        "row",
        "tab",
        "tree",
        "treeitem",
    }
)
PRESSABLE_ROLES: frozenset[str] = frozenset({"button"})
SELECTABLE_ROLES: frozenset[str] = frozenset(
    {"grid", "listbox", "option", "row", "tab", "treeitem"}
)
LEVELLED_ROLES: frozenset[str] = frozenset({"heading", "listitem", "row", "treeitem"})


def normalize_locale(raw: str) -> str:
    """Normalize a BCP-47-ish locale tag: language lower, region upper."""
    if not isinstance(raw, str):
        raise ValueError("Locale must be a string")
    text = raw.strip().replace("_", "-")
    if not text or not _LOCALE_PATTERN.match(text):
        raise ValueError(f"Invalid locale tag: {raw}")
    parts = text.split("-")
    normalized = [parts[0].lower()]
    for part in parts[1:]:
        if len(part) == 4 and part.isalpha():
            normalized.append(part.title())
        elif len(part) in (2, 3) and part.isalpha():
            normalized.append(part.upper())
        else:
            normalized.append(part)
    return "-".join(normalized)


def language_of(locale: str) -> str:
    """Return the primary language subtag of a locale."""
    return normalize_locale(locale).split("-")[0]


def direction_for_locale(locale: str) -> Direction:
    """Return the writing direction for a locale."""
    return Direction.RTL if language_of(locale) in RTL_LANGUAGES else Direction.LTR


def locale_label(locale: str) -> str:
    """Return a human-readable label for a locale, falling back to the tag."""
    normalized = normalize_locale(locale)
    return LOCALE_LABELS.get(normalized, LOCALE_LABELS.get(language_of(normalized), normalized))


def trim_text(value: str, limit: int) -> str:
    """Return text clipped to a limit without splitting surrogate pairs."""
    if not isinstance(value, str):
        raise ValueError("Text must be a string")
    return value if len(value) <= limit else value[:limit]


def validate_text(
    value: object,
    label: str,
    *,
    limit: int,
    allow_blank: bool = True,
) -> str:
    """Validate a text field and return it stripped of surrounding space."""
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a string")
    if not allow_blank and not value.strip():
        raise ValueError(f"{label} cannot be blank")
    if len(value) > limit:
        raise ValueError(f"{label} exceeds {limit} characters")
    return value


class Direction(str, Enum):
    """Writing direction of a locale or layout."""

    LTR = "ltr"
    RTL = "rtl"

    @classmethod
    def parse(cls, value: Direction | str) -> Direction:
        """Parse a direction value."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown direction: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class PluralCategory(str, Enum):
    """CLDR plural categories used by message catalogs."""

    ZERO = "zero"
    ONE = "one"
    TWO = "two"
    FEW = "few"
    MANY = "many"
    OTHER = "other"

    @classmethod
    def parse(cls, value: PluralCategory | str) -> PluralCategory:
        """Parse a plural category."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown plural category: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class ReadingMode(str, Enum):
    """Reading profiles offered by the accessibility layer."""

    STANDARD = "standard"
    DYSLEXIA = "dyslexia"
    HIGH_CONTRAST = "high-contrast"

    @classmethod
    def parse(cls, value: ReadingMode | str) -> ReadingMode:
        """Parse a reading mode from enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold().replace("_", "-")
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown reading mode: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class MotionPreference(str, Enum):
    """User preference for interface motion."""

    FULL = "full"
    SUBTLE = "subtle"
    OFF = "off"

    @classmethod
    def parse(cls, value: MotionPreference | str) -> MotionPreference:
        """Parse a motion preference from enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown motion preference: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class MotionLevel(str, Enum):
    """Resolved motion level after environment constraints are applied."""

    FULL = "full"
    SUBTLE = "subtle"
    OFF = "off"

    @classmethod
    def parse(cls, value: MotionLevel | str) -> MotionLevel:
        """Parse a motion level."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown motion level: {value}")

    @property
    def scale(self) -> float:
        """Return the animation scale factor for this level."""
        return {MotionLevel.FULL: 1.0, MotionLevel.SUBTLE: 0.6, MotionLevel.OFF: 0.0}[self]

    @property
    def animates(self) -> bool:
        """Return whether non-essential animation should run."""
        return self is not MotionLevel.OFF

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class ConflictKind(str, Enum):
    """Classification of a keyboard shortcut conflict."""

    DUPLICATE = "duplicate"
    SHADOWED = "shadowed"
    RESERVED = "reserved"

    @classmethod
    def parse(cls, value: ConflictKind | str) -> ConflictKind:
        """Parse a conflict kind."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown conflict kind: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


@dataclass(frozen=True, slots=True)
class RuleMeta:
    """Static documentation for one audit rule."""

    rule: RuleId
    title: str
    severity: IssueSeverity
    description: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "rule", RuleId.parse(self.rule))
        object.__setattr__(self, "severity", IssueSeverity.parse(self.severity))
        validate_text(self.title, "Rule title", limit=120, allow_blank=False)
        validate_text(self.description, "Rule description", limit=500, allow_blank=False)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "rule": self.rule.value,
            "title": self.title,
            "severity": self.severity.value,
            "description": self.description,
        }


RULE_META: Mapping[RuleId, RuleMeta] = {
    RuleId.ROLE_INVALID: RuleMeta(
        RuleId.ROLE_INVALID,
        "Invalid role",
        IssueSeverity.ERROR,
        "A node declares a role that is not part of the supported ARIA role set.",
    ),
    RuleId.NAME_MISSING: RuleMeta(
        RuleId.NAME_MISSING,
        "Missing accessible name",
        IssueSeverity.ERROR,
        "Interactive, landmark or image nodes need a label or text content.",
    ),
    RuleId.HEADING_ORDER: RuleMeta(
        RuleId.HEADING_ORDER,
        "Skipped heading level",
        IssueSeverity.WARNING,
        "Heading levels should increase by one so screen-reader outlines stay coherent.",
    ),
    RuleId.HEADING_LEVEL: RuleMeta(
        RuleId.HEADING_LEVEL,
        "Invalid heading level",
        IssueSeverity.ERROR,
        "Headings need a positive integer level in their state.",
    ),
    RuleId.HEADING_EMPTY: RuleMeta(
        RuleId.HEADING_EMPTY,
        "Empty heading",
        IssueSeverity.WARNING,
        "A heading without text is announced as an empty outline entry.",
    ),
    RuleId.ID_DUPLICATE: RuleMeta(
        RuleId.ID_DUPLICATE,
        "Duplicate node id",
        IssueSeverity.ERROR,
        "Node ids must be unique so references and focus targets stay unambiguous.",
    ),
    RuleId.LANDMARK_MISSING: RuleMeta(
        RuleId.LANDMARK_MISSING,
        "Missing landmark",
        IssueSeverity.WARNING,
        "A page should expose landmarks, and usually a main landmark.",
    ),
    RuleId.FOCUS_POSITIVE_TABINDEX: RuleMeta(
        RuleId.FOCUS_POSITIVE_TABINDEX,
        "Positive tabindex",
        IssueSeverity.WARNING,
        "Positive tabindex values reorder focus unpredictably; prefer 0 and DOM order.",
    ),
    RuleId.FOCUS_HIDDEN: RuleMeta(
        RuleId.FOCUS_HIDDEN,
        "Focusable hidden node",
        IssueSeverity.ERROR,
        "Nodes hidden from assistive technology must not remain keyboard focusable.",
    ),
    RuleId.FOCUS_NOT_FOCUSABLE: RuleMeta(
        RuleId.FOCUS_NOT_FOCUSABLE,
        "Interactive node not focusable",
        IssueSeverity.WARNING,
        "Interactive roles should be reachable with the keyboard unless disabled.",
    ),
    RuleId.STATE_INVALID: RuleMeta(
        RuleId.STATE_INVALID,
        "Invalid ARIA state",
        IssueSeverity.ERROR,
        "A state value does not match the type or value set allowed by ARIA.",
    ),
    RuleId.STATE_UNKNOWN: RuleMeta(
        RuleId.STATE_UNKNOWN,
        "Unknown ARIA state",
        IssueSeverity.WARNING,
        "The state key is not part of the supported ARIA state vocabulary.",
    ),
    RuleId.STATE_ROLE_MISMATCH: RuleMeta(
        RuleId.STATE_ROLE_MISMATCH,
        "State not supported by role",
        IssueSeverity.WARNING,
        "The node declares a state that its role does not support.",
    ),
    RuleId.CONTRAST_FAIL: RuleMeta(
        RuleId.CONTRAST_FAIL,
        "Insufficient color contrast",
        IssueSeverity.ERROR,
        "Text and meaningful graphics must meet WCAG AA contrast thresholds.",
    ),
    RuleId.CONTRAST_INVALID: RuleMeta(
        RuleId.CONTRAST_INVALID,
        "Invalid color value",
        IssueSeverity.ERROR,
        "Foreground and background colors must be parseable hex values.",
    ),
    RuleId.LIST_STRUCTURE: RuleMeta(
        RuleId.LIST_STRUCTURE,
        "Invalid list structure",
        IssueSeverity.WARNING,
        "List roles should own listitem children and nothing else.",
    ),
    RuleId.TREE_TOO_DEEP: RuleMeta(
        RuleId.TREE_TOO_DEEP,
        "Tree too deep",
        IssueSeverity.ERROR,
        "The declarative tree exceeds the supported nesting depth.",
    ),
}

AA_NORMAL = 4.5
AA_LARGE = 3.0
AAA_NORMAL = 7.0
AAA_LARGE = 4.5
UI_COMPONENT = 3.0


def wcag_level(ratio: float, large: bool = False) -> str:
    """Classify a contrast ratio against the WCAG AA and AAA thresholds."""
    if ratio >= (AAA_LARGE if large else AAA_NORMAL):
        return "AAA"
    if ratio >= (AA_LARGE if large else AA_NORMAL):
        return "AA"
    if ratio >= AA_LARGE:
        return "AA Large"
    return "Fail"


def meets_aa(ratio: float, large: bool = False) -> bool:
    """Return whether a ratio meets the AA threshold for the text size."""
    return ratio >= (AA_LARGE if large else AA_NORMAL)


def meets_aaa(ratio: float, large: bool = False) -> bool:
    """Return whether a ratio meets the AAA threshold for the text size."""
    return ratio >= (AAA_LARGE if large else AAA_NORMAL)


@dataclass(frozen=True, slots=True)
class UiNode:
    """One node of a declarative UI tree.

    ``role`` is kept as free text instead of a :class:`NodeRole` so that a tree
    captured from a real DOM can carry unknown roles; the audit reports them as
    ``a11y.role.invalid`` instead of refusing to model the page.
    """

    id: str
    role: str
    label: str = ""
    description: str = ""
    text: str = ""
    state: Mapping[str, Any] = field(default_factory=dict)
    children: tuple[UiNode, ...] = ()
    focusable: bool | None = None
    foreground: str = ""
    background: str = ""
    text_size: str = "normal"

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not _NODE_ID_PATTERN.match(self.id):
            raise ValueError(f"Invalid node id: {self.id}")
        if not isinstance(self.role, str) or not self.role.strip():
            raise ValueError("Node role cannot be blank")
        if len(self.role) > 64:
            raise ValueError("Node role exceeds 64 characters")
        object.__setattr__(self, "role", self.role.strip().casefold())
        validate_text(self.label, "Node label", limit=MAX_LABEL_LENGTH)
        validate_text(self.description, "Node description", limit=MAX_DESCRIPTION_LENGTH)
        validate_text(self.text, "Node text", limit=MAX_TEXT_LENGTH)
        if not isinstance(self.state, Mapping):
            raise ValueError("Node state must be a mapping")
        for key in self.state:
            if not isinstance(key, str) or not key:
                raise ValueError("Node state keys must be non-empty strings")
        object.__setattr__(self, "state", dict(self.state))
        children = tuple(self.children)
        if len(children) > MAX_CHILDREN:
            raise ValueError(f"Node supports at most {MAX_CHILDREN} children")
        for child in children:
            if not isinstance(child, UiNode):
                raise ValueError("Node children must be UiNode values")
        object.__setattr__(self, "children", children)
        if self.focusable is not None and not isinstance(self.focusable, bool):
            raise ValueError("focusable must be a boolean or None")
        validate_text(self.foreground, "Foreground color", limit=32)
        validate_text(self.background, "Background color", limit=32)
        if self.text_size not in TEXT_SIZES:
            raise ValueError(f"Unknown text size: {self.text_size}")

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> UiNode:
        """Build a node from a decoded payload, raising on structural problems."""
        if not isinstance(raw, Mapping):
            raise ValueError("Node payload must be a mapping")
        if "id" not in raw:
            raise ValueError("Node payload requires an id")
        if "role" not in raw:
            raise ValueError("Node payload requires a role")
        raw_state = raw.get("state", {})
        if raw_state is None:
            raw_state = {}
        if not isinstance(raw_state, Mapping):
            raise ValueError("Node state must be a mapping")
        raw_children = raw.get("children", ())
        if raw_children is None:
            raw_children = ()
        if isinstance(raw_children, (str, bytes)) or not isinstance(raw_children, Sequence):
            raise ValueError("Node children must be a sequence")
        children: list[UiNode] = []
        for position, entry in enumerate(raw_children):
            if not isinstance(entry, Mapping):
                raise ValueError(f"Node child {position} must be a mapping")
            try:
                children.append(cls.from_dict(entry))
            except ValueError as error:
                raise ValueError(f"children[{position}]: {error}") from error
        focusable = raw.get("focusable")
        if focusable is not None and not isinstance(focusable, bool):
            raise ValueError("focusable must be a boolean or None")
        text_size = raw.get("text_size", "normal")
        return cls(
            id=str(raw["id"]),
            role=str(raw["role"]),
            label=str(raw.get("label", "")),
            description=str(raw.get("description", "")),
            text=str(raw.get("text", "")),
            state=dict(raw_state),
            children=tuple(children),
            focusable=focusable,
            foreground=str(raw.get("foreground", "")),
            background=str(raw.get("background", "")),
            text_size=str(text_size),
        )

    @property
    def role_value(self) -> str:
        """Return the normalized role text."""
        return self.role

    @property
    def has_label(self) -> bool:
        """Return whether an explicit label is present."""
        return bool(self.label.strip())

    @property
    def accessible_name(self) -> str:
        """Return the best available accessible name for this node."""
        explicit = self.label.strip()
        if explicit:
            return explicit
        return self.text.strip()

    @property
    def is_interactive(self) -> bool:
        """Return whether the role is an interactive widget."""
        return self.role in INTERACTIVE_ROLES

    @property
    def is_landmark(self) -> bool:
        """Return whether the role is a landmark."""
        return self.role in LANDMARK_ROLES

    @property
    def is_disabled(self) -> bool:
        """Return whether the node is disabled."""
        return self.state.get("disabled") is True

    @property
    def is_hidden(self) -> bool:
        """Return whether the node is hidden from assistive technology."""
        return self.state.get("hidden") is True

    @property
    def tabindex(self) -> int | None:
        """Return the declared tabindex, when it is an integer."""
        value = self.state.get("tabindex")
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        return None

    @property
    def is_focusable(self) -> bool:
        """Return whether the node can receive focus."""
        if self.focusable is not None:
            return self.focusable
        return self.is_interactive and not self.is_disabled

    @property
    def is_tabbable(self) -> bool:
        """Return whether the node participates in sequential tab order."""
        return self.is_focusable and self.tabindex != -1

    @property
    def child_count(self) -> int:
        """Return the number of direct children."""
        return len(self.children)

    def children_of(self, role: NodeRole | str) -> tuple[UiNode, ...]:
        """Return direct children with a given role."""
        wanted = str(role).strip().casefold()
        return tuple(child for child in self.children if child.role == wanted)

    def walk(self) -> Iterator[tuple[str, UiNode, int]]:
        """Yield ``(path, node, depth)`` in document order."""
        yield from _walk_node(self, "root", 0)

    def find(self, node_id: str) -> UiNode | None:
        """Return the first node with an id, or ``None``."""
        for _, node, _ in self.walk():
            if node.id == node_id:
                return node
        return None

    @property
    def size(self) -> int:
        """Return the total node count including this node."""
        return sum(1 for _ in self.walk())

    @property
    def depth(self) -> int:
        """Return the maximum depth below this node (0 for a leaf)."""
        return max(depth for _, _, depth in self.walk())

    def replace_child(self, index: int, node: UiNode) -> UiNode:
        """Return a copy with one child replaced."""
        if index < 0 or index >= len(self.children):
            raise IndexError(f"Child index out of range: {index}")
        children = list(self.children)
        children[index] = node
        return UiNode(
            id=self.id,
            role=self.role,
            label=self.label,
            description=self.description,
            text=self.text,
            state=self.state,
            children=tuple(children),
            focusable=self.focusable,
            foreground=self.foreground,
            background=self.background,
            text_size=self.text_size,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "role": self.role,
            "label": self.label,
            "description": self.description,
            "text": self.text,
            "state": dict(self.state),
            "children": [child.as_dict() for child in self.children],
            "focusable": self.focusable,
            "foreground": self.foreground,
            "background": self.background,
            "text_size": self.text_size,
        }


def _walk_node(node: UiNode, path: str, depth: int) -> Iterator[tuple[str, UiNode, int]]:
    """Yield a node and its descendants with stable dotted paths."""
    yield path, node, depth
    for index, child in enumerate(node.children):
        yield from _walk_node(child, f"{path}.children[{index}]", depth + 1)


@dataclass(frozen=True, slots=True)
class AuditIssue:
    """One deterministic accessibility finding with a rule, path and fix hint."""

    rule: RuleId
    severity: IssueSeverity
    path: str
    message: str
    hint: str
    node_id: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "rule", RuleId.parse(self.rule))
        object.__setattr__(self, "severity", IssueSeverity.parse(self.severity))
        validate_text(self.path, "Issue path", limit=512)
        validate_text(self.message, "Issue message", limit=500, allow_blank=False)
        validate_text(self.hint, "Issue hint", limit=500, allow_blank=False)
        validate_text(self.node_id, "Issue node id", limit=MAX_NODE_ID_LENGTH)

    def to_validation_issue(self) -> ValidationIssue:
        """Convert the finding into the shared foundation issue shape."""
        return ValidationIssue(code=self.rule.value, message=self.message, path=self.path)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "rule": self.rule.value,
            "severity": self.severity.value,
            "path": self.path,
            "message": self.message,
            "hint": self.hint,
            "node_id": self.node_id,
        }


def audit_score(errors: int, warnings: int, infos: int) -> int:
    """Return a deterministic 0-100 quality score for an issue mix."""
    for value, name in ((errors, "errors"), (warnings, "warnings"), (infos, "infos")):
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise ValueError(f"{name} must be a non-negative integer")
    return max(0, 100 - 12 * errors - 4 * warnings - infos)


@dataclass(frozen=True, slots=True)
class AuditReport:
    """The aggregated result of auditing one UI tree."""

    issues: tuple[AuditIssue, ...] = ()
    node_count: int = 0
    max_depth: int = 0
    rules: tuple[RuleId, ...] = ()
    score: int = 100

    def __post_init__(self) -> None:
        issues = tuple(self.issues)
        for issue in issues:
            if not isinstance(issue, AuditIssue):
                raise ValueError("Report issues must be AuditIssue values")
        object.__setattr__(self, "issues", issues)
        for value, name in (
            (self.node_count, "node_count"),
            (self.max_depth, "max_depth"),
            (self.score, "score"),
        ):
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        if self.score > 100:
            raise ValueError("score cannot exceed 100")
        unique = {RuleId.parse(rule) for rule in self.rules}
        rules = tuple(sorted(unique, key=lambda item: item.value))
        object.__setattr__(self, "rules", rules)

    @classmethod
    def build(
        cls,
        issues: Sequence[AuditIssue],
        node_count: int,
        max_depth: int,
        rules: Sequence[RuleId],
    ) -> AuditReport:
        """Build a report and derive its score from the issue mix."""
        ordered = tuple(sorted(issues, key=_issue_order))
        errors = sum(1 for issue in ordered if issue.severity is IssueSeverity.ERROR)
        warnings = sum(1 for issue in ordered if issue.severity is IssueSeverity.WARNING)
        infos = sum(1 for issue in ordered if issue.severity is IssueSeverity.INFO)
        return cls(
            issues=ordered,
            node_count=node_count,
            max_depth=max_depth,
            rules=tuple(rules),
            score=audit_score(errors, warnings, infos),
        )

    @property
    def errors(self) -> tuple[AuditIssue, ...]:
        """Return issues with error severity."""
        return tuple(issue for issue in self.issues if issue.severity is IssueSeverity.ERROR)

    @property
    def warnings(self) -> tuple[AuditIssue, ...]:
        """Return issues with warning severity."""
        return tuple(issue for issue in self.issues if issue.severity is IssueSeverity.WARNING)

    @property
    def infos(self) -> tuple[AuditIssue, ...]:
        """Return issues with info severity."""
        return tuple(issue for issue in self.issues if issue.severity is IssueSeverity.INFO)

    @property
    def passed(self) -> bool:
        """Return whether the audit found no errors."""
        return not self.errors

    @property
    def issue_count(self) -> int:
        """Return the total number of issues."""
        return len(self.issues)

    def by_severity(self) -> dict[str, int]:
        """Return issue counts per severity, in severity order."""
        return {
            severity.value: sum(1 for issue in self.issues if issue.severity is severity)
            for severity in (IssueSeverity.ERROR, IssueSeverity.WARNING, IssueSeverity.INFO)
        }

    def by_rule(self) -> dict[str, int]:
        """Return issue counts per rule, sorted by rule id."""
        counts: dict[str, int] = {}
        for issue in self.issues:
            counts[issue.rule.value] = counts.get(issue.rule.value, 0) + 1
        return dict(sorted(counts.items()))

    def of_rule(self, rule: RuleId | str) -> tuple[AuditIssue, ...]:
        """Return issues belonging to one rule."""
        wanted = RuleId.parse(rule)
        return tuple(issue for issue in self.issues if issue.rule is wanted)

    def worst(self) -> AuditIssue | None:
        """Return the most severe issue, breaking ties by path."""
        return self.issues[0] if self.issues else None

    def summary(self) -> str:
        """Return a one-line human summary."""
        counts = self.by_severity()
        return (
            f"{self.issue_count} issues "
            f"({counts['error']} errors, {counts['warning']} warnings, "
            f"{counts['info']} info) across {self.node_count} nodes; score {self.score}"
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "issues": [issue.as_dict() for issue in self.issues],
            "node_count": self.node_count,
            "max_depth": self.max_depth,
            "rules": [rule.value for rule in self.rules],
            "score": self.score,
            "passed": self.passed,
            "counts": self.by_severity(),
            "by_rule": self.by_rule(),
        }


def _issue_order(issue: AuditIssue) -> tuple[int, str, str]:
    """Sort issues by descending severity, then path and rule."""
    return (-issue.severity.rank, issue.path, issue.rule.value)


@dataclass(frozen=True, slots=True)
class ContrastSample:
    """The measured contrast of one foreground/background pair."""

    label: str
    foreground: str
    background: str
    ratio: float
    large: bool = False
    minimum: float | None = None

    def __post_init__(self) -> None:
        validate_text(self.label, "Contrast label", limit=120, allow_blank=False)
        validate_text(self.foreground, "Foreground color", limit=32, allow_blank=False)
        validate_text(self.background, "Background color", limit=32, allow_blank=False)
        if not isinstance(self.ratio, (int, float)) or isinstance(self.ratio, bool):
            raise ValueError("Contrast ratio must be numeric")
        value = float(self.ratio)
        if value != value or value < 1.0 or value > 21.0:
            raise ValueError("Contrast ratio must be between 1 and 21")
        object.__setattr__(self, "ratio", value)
        if not isinstance(self.large, bool):
            raise ValueError("large must be a boolean")
        if self.minimum is not None:
            if not isinstance(self.minimum, (int, float)) or isinstance(self.minimum, bool):
                raise ValueError("minimum must be numeric or None")
            if float(self.minimum) <= 0:
                raise ValueError("minimum must be positive")
            object.__setattr__(self, "minimum", float(self.minimum))

    @property
    def required(self) -> float:
        """Return the contrast threshold that applies to this sample."""
        if self.minimum is not None:
            return self.minimum
        return AA_LARGE if self.large else AA_NORMAL

    @property
    def level(self) -> str:
        """Return the WCAG level achieved by this pair."""
        return wcag_level(self.ratio, self.large)

    @property
    def passes(self) -> bool:
        """Return whether the pair meets its required threshold."""
        return self.ratio >= self.required

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "label": self.label,
            "foreground": self.foreground,
            "background": self.background,
            "ratio": round(self.ratio, 2),
            "large": self.large,
            "required": self.required,
            "level": self.level,
            "passes": self.passes,
        }


@dataclass(frozen=True, slots=True)
class MessageIssue:
    """A structured problem found while formatting or validating a message."""

    code: str
    message: str
    key: str = ""
    locale: str = ""

    def __post_init__(self) -> None:
        validate_text(self.code, "Message issue code", limit=64, allow_blank=False)
        validate_text(self.message, "Message issue text", limit=500, allow_blank=False)
        if self.locale:
            object.__setattr__(self, "locale", normalize_locale(self.locale))

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {
            "code": self.code,
            "message": self.message,
            "key": self.key,
            "locale": self.locale,
        }


@dataclass(frozen=True, slots=True)
class TranslationResult:
    """The outcome of resolving one message key against a catalog chain."""

    key: str
    text: str
    locale: str
    key_used: str = ""
    found: bool = True
    issues: tuple[MessageIssue, ...] = ()

    def __post_init__(self) -> None:
        validate_text(self.key, "Translation key", limit=128, allow_blank=False)
        validate_text(self.text, "Translation text", limit=MAX_MESSAGE_LENGTH)
        object.__setattr__(self, "locale", normalize_locale(self.locale))
        if not isinstance(self.found, bool):
            raise ValueError("found must be a boolean")
        object.__setattr__(self, "issues", tuple(self.issues))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "key": self.key,
            "text": self.text,
            "locale": self.locale,
            "key_used": self.key_used,
            "found": self.found,
            "issues": [issue.as_dict() for issue in self.issues],
        }


@dataclass(frozen=True, slots=True)
class LocaleCatalog:
    """An immutable message catalog for one locale."""

    locale: str
    messages: Mapping[str, str] = field(default_factory=dict)
    fallbacks: tuple[str, ...] = ()
    label: str = ""

    def __post_init__(self) -> None:
        normalized = normalize_locale(self.locale)
        object.__setattr__(self, "locale", normalized)
        if not isinstance(self.messages, Mapping):
            raise ValueError("Catalog messages must be a mapping")
        if len(self.messages) > MAX_CATALOG_MESSAGES:
            raise ValueError(f"Catalog supports at most {MAX_CATALOG_MESSAGES} messages")
        messages: dict[str, str] = {}
        for key, value in self.messages.items():
            if not isinstance(key, str) or not _MESSAGE_KEY_PATTERN.match(key):
                raise ValueError(f"Invalid message key: {key}")
            if not isinstance(value, str):
                raise ValueError(f"Message {key} must be a string")
            if len(value) > MAX_MESSAGE_LENGTH:
                raise ValueError(f"Message {key} exceeds {MAX_MESSAGE_LENGTH} characters")
            messages[key] = value
        object.__setattr__(self, "messages", messages)
        fallbacks: list[str] = []
        for entry in self.fallbacks:
            candidate = normalize_locale(entry)
            if candidate != normalized and candidate not in fallbacks:
                fallbacks.append(candidate)
        object.__setattr__(self, "fallbacks", tuple(fallbacks))
        label = self.label.strip() or locale_label(normalized)
        object.__setattr__(self, "label", validate_text(label, "Catalog label", limit=120))

    @property
    def language(self) -> str:
        """Return the primary language subtag."""
        return language_of(self.locale)

    @property
    def direction(self) -> Direction:
        """Return the writing direction for the catalog locale."""
        return direction_for_locale(self.locale)

    @property
    def message_count(self) -> int:
        """Return the number of messages."""
        return len(self.messages)

    def keys(self) -> tuple[str, ...]:
        """Return message keys in sorted order."""
        return tuple(sorted(self.messages))

    def get(self, key: str) -> str | None:
        """Return one raw message, if present."""
        return self.messages.get(key)

    def with_message(self, key: str, value: str) -> LocaleCatalog:
        """Return a copy with one message added or replaced."""
        merged = dict(self.messages)
        merged[key] = value
        return LocaleCatalog(
            locale=self.locale,
            messages=merged,
            fallbacks=self.fallbacks,
            label=self.label,
        )

    def merged(self, other: LocaleCatalog) -> LocaleCatalog:
        """Return a catalog where messages from another catalog win."""
        combined = {**self.messages, **other.messages}
        fallbacks = tuple(dict.fromkeys((*self.fallbacks, *other.fallbacks)))
        return LocaleCatalog(
            locale=self.locale,
            messages=combined,
            fallbacks=fallbacks,
            label=self.label,
        )

    def payload(self) -> dict[str, object]:
        """Return the deterministic payload used for checksums."""
        return {
            "locale": self.locale,
            "messages": dict(self.messages),
            "fallbacks": list(self.fallbacks),
        }

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            **self.payload(),
            "label": self.label,
            "direction": self.direction.value,
            "message_count": self.message_count,
        }


@dataclass(frozen=True, slots=True)
class ReadingTokens:
    """Typography and spacing tokens for one reading mode."""

    font_family: str
    font_size: float
    line_height: float
    letter_spacing: float
    word_spacing: float
    paragraph_spacing: float
    max_width: int

    def __post_init__(self) -> None:
        validate_text(self.font_family, "Font family", limit=200, allow_blank=False)
        for value, name in (
            (self.font_size, "font_size"),
            (self.line_height, "line_height"),
            (self.letter_spacing, "letter_spacing"),
            (self.word_spacing, "word_spacing"),
            (self.paragraph_spacing, "paragraph_spacing"),
        ):
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise ValueError(f"{name} must be numeric")
        if self.font_size <= 0:
            raise ValueError("font_size must be positive")
        if self.line_height < 1:
            raise ValueError("line_height must be at least 1")
        if self.paragraph_spacing < 0:
            raise ValueError("paragraph_spacing cannot be negative")
        if not isinstance(self.max_width, int) or isinstance(self.max_width, bool):
            raise ValueError("max_width must be an integer")
        if self.max_width < 320:
            raise ValueError("max_width must be at least 320")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "font_family": self.font_family,
            "font_size": self.font_size,
            "line_height": self.line_height,
            "letter_spacing": self.letter_spacing,
            "word_spacing": self.word_spacing,
            "paragraph_spacing": self.paragraph_spacing,
            "max_width": self.max_width,
        }

    def css_variables(self, prefix: str = "--v6-a11y") -> dict[str, str]:
        """Render the tokens as CSS custom properties."""
        return {
            f"{prefix}-font-family": self.font_family,
            f"{prefix}-font-size": f"{self.font_size}px",
            f"{prefix}-line-height": str(self.line_height),
            f"{prefix}-letter-spacing": f"{self.letter_spacing}px",
            f"{prefix}-word-spacing": f"{self.word_spacing}px",
            f"{prefix}-paragraph-spacing": f"{self.paragraph_spacing}px",
            f"{prefix}-measure": f"{self.max_width}px",
        }


@dataclass(frozen=True, slots=True)
class MotionContext:
    """Inputs that decide how much motion the interface may use."""

    reduced_motion: bool = False
    preference: MotionPreference = MotionPreference.FULL
    essential: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "preference", MotionPreference.parse(self.preference))
        if not isinstance(self.reduced_motion, bool) or not isinstance(self.essential, bool):
            raise ValueError("Motion flags must be booleans")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "reduced_motion": self.reduced_motion,
            "preference": self.preference.value,
            "essential": self.essential,
        }


@dataclass(frozen=True, slots=True)
class KeyChord:
    """A normalized keyboard chord: a set of modifiers plus one key."""

    modifiers: frozenset[str] = frozenset()
    key: str = ""

    def __post_init__(self) -> None:
        modifiers = frozenset(str(item).strip().casefold() for item in self.modifiers)
        unknown = modifiers - KEY_MODIFIERS
        if unknown:
            raise ValueError(f"Unknown key modifiers: {', '.join(sorted(unknown))}")
        object.__setattr__(self, "modifiers", modifiers)
        key = self.key.strip().casefold() if isinstance(self.key, str) else ""
        if not key or len(key) > 32 or "+" in key or any(char.isspace() for char in key):
            raise ValueError(f"Invalid chord key: {self.key}")
        object.__setattr__(self, "key", key)

    @property
    def canonical(self) -> str:
        """Return the canonical modifier-sorted identifier."""
        order = ("ctrl", "alt", "shift", "meta")
        parts = [name for name in order if name in self.modifiers]
        return "+".join([*parts, self.key])

    def matches(self, other: KeyChord) -> bool:
        """Return whether two chords are identical after normalization."""
        return self.key == other.key and self.modifiers == other.modifiers

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "modifiers": sorted(self.modifiers),
            "key": self.key,
            "canonical": self.canonical,
        }


@dataclass(frozen=True, slots=True)
class ShortcutSpec:
    """A documented keyboard shortcut bound to a command id."""

    id: str
    title: str
    chord: KeyChord
    scope: str = "global"
    description: str = ""
    allow_in_editable: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not _SHORTCUT_ID_PATTERN.match(self.id):
            raise ValueError(f"Invalid shortcut id: {self.id}")
        validate_text(self.title, "Shortcut title", limit=120, allow_blank=False)
        if not isinstance(self.chord, KeyChord):
            raise ValueError("Shortcut chord must be a KeyChord")
        if not isinstance(self.scope, str) or not _SCOPE_PATTERN.match(self.scope):
            raise ValueError(f"Invalid shortcut scope: {self.scope}")
        validate_text(self.description, "Shortcut description", limit=500)
        if not isinstance(self.allow_in_editable, bool):
            raise ValueError("allow_in_editable must be a boolean")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "title": self.title,
            "chord": self.chord.as_dict(),
            "scope": self.scope,
            "description": self.description,
            "allow_in_editable": self.allow_in_editable,
        }


@dataclass(frozen=True, slots=True)
class KeyboardConflict:
    """One detected conflict between registered shortcuts."""

    chord: KeyChord
    shortcut_ids: tuple[str, ...]
    kind: ConflictKind
    severity: IssueSeverity
    hint: str

    def __post_init__(self) -> None:
        if not isinstance(self.chord, KeyChord):
            raise ValueError("Conflict chord must be a KeyChord")
        ids = tuple(sorted(set(self.shortcut_ids)))
        if not ids:
            raise ValueError("A conflict needs at least one shortcut id")
        object.__setattr__(self, "shortcut_ids", ids)
        object.__setattr__(self, "kind", ConflictKind.parse(self.kind))
        object.__setattr__(self, "severity", IssueSeverity.parse(self.severity))
        validate_text(self.hint, "Conflict hint", limit=300, allow_blank=False)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "chord": self.chord.as_dict(),
            "shortcut_ids": list(self.shortcut_ids),
            "kind": self.kind.value,
            "severity": self.severity.value,
            "hint": self.hint,
        }


@dataclass(frozen=True, slots=True)
class A11ySettings:
    """User-facing accessibility and internationalization preferences."""

    locale: str = DEFAULT_LOCALE
    reading_mode: ReadingMode = ReadingMode.STANDARD
    motion_preference: MotionPreference = MotionPreference.FULL
    reduced_motion: bool = False
    high_contrast: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "locale", normalize_locale(self.locale))
        object.__setattr__(self, "reading_mode", ReadingMode.parse(self.reading_mode))
        object.__setattr__(
            self, "motion_preference", MotionPreference.parse(self.motion_preference)
        )
        if not isinstance(self.reduced_motion, bool) or not isinstance(self.high_contrast, bool):
            raise ValueError("Settings flags must be booleans")

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> A11ySettings:
        """Build settings from a partial mapping, rejecting unknown keys."""
        if not isinstance(raw, Mapping):
            raise ValueError("Settings payload must be a mapping")
        allowed = {"locale", "reading_mode", "motion_preference", "reduced_motion", "high_contrast"}
        unknown = sorted(set(raw) - allowed)
        if unknown:
            raise ValueError(f"Unknown settings fields: {', '.join(unknown)}")
        return cls(
            locale=str(raw.get("locale", DEFAULT_LOCALE)),
            reading_mode=ReadingMode.parse(str(raw.get("reading_mode", ReadingMode.STANDARD))),
            motion_preference=MotionPreference.parse(
                str(raw.get("motion_preference", MotionPreference.FULL))
            ),
            reduced_motion=bool(raw.get("reduced_motion", False)),
            high_contrast=bool(raw.get("high_contrast", False)),
        )

    def patched(self, values: Mapping[str, Any]) -> A11ySettings:
        """Return settings with a validated partial update applied."""
        return A11ySettings.from_dict({**self.as_dict(), **dict(values)})

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "locale": self.locale,
            "reading_mode": self.reading_mode.value,
            "motion_preference": self.motion_preference.value,
            "reduced_motion": self.reduced_motion,
            "high_contrast": self.high_contrast,
        }


@dataclass(frozen=True, slots=True)
class ServiceEvent:
    """One entry in the deterministic service activity log."""

    sequence: int
    action: str
    detail: Mapping[str, Any] = field(default_factory=dict)
    revision: int = 0

    def __post_init__(self) -> None:
        for value, name in (
            (self.sequence, "sequence"),
            (self.revision, "revision"),
        ):
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"Service event {name} must be a non-negative integer")
        if not isinstance(self.action, str) or not self.action.strip():
            raise ValueError("Service event action cannot be blank")
        if not isinstance(self.detail, Mapping):
            raise ValueError("Service event detail must be a mapping")
        object.__setattr__(self, "detail", dict(self.detail))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "action": self.action,
            "detail": dict(self.detail),
            "revision": self.revision,
        }


def demo_tree() -> UiNode:
    """Return a small sample tree that exercises several audit rules."""
    return UiNode(
        id="root",
        role="main",
        label="Accessibility workbench",
        children=(
            UiNode(
                id="title",
                role="heading",
                text="Accessibility & i18n",
                state={"level": 1},
            ),
            UiNode(
                id="sections",
                role="navigation",
                label="Sections",
                children=(
                    UiNode(id="nav-audit", role="link", text="Audit"),
                    UiNode(id="nav-locales", role="link", text="Locales"),
                    UiNode(
                        id="theme-toggle",
                        role="button",
                        label="Toggle theme",
                        state={"pressed": False},
                    ),
                ),
            ),
            UiNode(id="logo", role="img"),
            UiNode(id="contrast-heading", role="heading", text="Contrast", state={"level": 3}),
            UiNode(id="save", role="button"),
            UiNode(id="search", role="textbox", label="Search", state={"expanded": "yes"}),
            UiNode(
                id="results",
                role="list",
                children=(
                    UiNode(id="result-1", role="listitem", text="Contrast rules"),
                    UiNode(id="result-2", role="paragraph", text="Not a list item"),
                ),
            ),
            UiNode(
                id="muted-sample",
                role="paragraph",
                text="Muted sample",
                foreground="#9a9a9a",
                background="#ffffff",
            ),
        ),
    )


def empty_catalogs() -> tuple[LocaleCatalog, ...]:
    """Return the default English and Arabic catalogs used by the service."""
    english = LocaleCatalog(
        locale="en",
        label="English",
        messages={
            "app.title": "RedScribe",
            "audit.issues": "{count} issues",
            "audit.issues.one": "{count} issue",
            "audit.issues.other": "{count} issues",
            "locale.switched": "Language set to {locale}",
            "shortcut.conflict": "Shortcut {chord} is already bound",
        },
    )
    arabic = LocaleCatalog(
        locale="ar",
        label="العربية",
        fallbacks=("en",),
        messages={
            "app.title": "RedScribe",
            "audit.issues.zero": "لا مشاكل",
            "audit.issues.one": "مشكلة واحدة",
            "audit.issues.two": "مشكلتان",
            "audit.issues.few": "{count} مشاكل",
            "audit.issues.many": "{count} مشكلة",
            "audit.issues.other": "{count} مشكلة",
            "locale.switched": "تم تغيير اللغة إلى {locale}",
        },
    )
    return (english, arabic)
