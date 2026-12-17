"""Accessibility auditing over a declarative UI tree, plus payload validation.

The audit walks a :class:`~redscribe.v6.a11y.types.UiNode` tree in document
order and reports structured :class:`~redscribe.v6.a11y.types.AuditIssue`
values. It never raises on bad input: unknown roles, malformed colors and
invalid ARIA states all become findings with a rule id, a severity, a dotted
path and a fix hint.

Payload validators follow the foundation convention: they return a
``ValidationReport`` of ``ValidationIssue`` values with stable codes and paths
instead of raising from deep helpers.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from redscribe.v6.a11y.contrast import ContrastError, contrast_ratio, parse_hex_color
from redscribe.v6.a11y.keyboard import KeyboardError, chord_from_payload
from redscribe.v6.a11y.locale import MessageError, catalog_issues, placeholders, resolve_message
from redscribe.v6.a11y.types import (
    AA_LARGE,
    AA_NORMAL,
    CHECKABLE_ROLES,
    EXPANDABLE_ROLES,
    INTERACTIVE_ROLES,
    LANDMARK_ROLES,
    LEVELLED_ROLES,
    MAX_LABEL_LENGTH,
    MAX_MESSAGE_LENGTH,
    MAX_TREE_DEPTH,
    NAME_REQUIRED_ROLES,
    PRESSABLE_ROLES,
    RULE_META,
    SELECTABLE_ROLES,
    TEXT_SIZES,
    AuditIssue,
    AuditReport,
    LocaleCatalog,
    MessageIssue,
    MotionPreference,
    NodeRole,
    ReadingMode,
    RuleId,
    ShortcutSpec,
    TranslationResult,
    UiNode,
    normalize_locale,
)
from redscribe.v6.foundation.types import ValidationIssue
from redscribe.v6.foundation.validation import (
    CODE_INVALID_TYPE,
    CODE_INVALID_VALUE,
    CODE_MISSING_FIELD,
    CODE_TOO_LONG,
    CODE_UNKNOWN_FIELD,
    ValidationReport,
)

KNOWN_STATES: frozenset[str] = frozenset(
    {
        "busy",
        "checked",
        "current",
        "disabled",
        "expanded",
        "hidden",
        "invalid",
        "level",
        "live",
        "modal",
        "orientation",
        "pressed",
        "required",
        "selected",
        "tabindex",
        "value_max",
        "value_min",
        "value_now",
    }
)

_BOOLEAN_STATES: frozenset[str] = frozenset(
    {"busy", "disabled", "expanded", "hidden", "modal", "required", "selected"}
)
_TRISTATE_STATES: frozenset[str] = frozenset({"checked", "pressed"})
_CURRENT_VALUES: frozenset[str] = frozenset({"page", "step", "location", "date", "time"})
_INVALID_VALUES: frozenset[str] = frozenset({"grammar", "spelling"})
_LIVE_VALUES: frozenset[str] = frozenset({"polite", "assertive", "off"})
_ORIENTATIONS: frozenset[str] = frozenset({"horizontal", "vertical"})

StateCheck = Callable[[object], str | None]


def _check_tristate(name: str) -> StateCheck:
    def check(value: object) -> str | None:
        if isinstance(value, bool) or value == "mixed":
            return None
        return f"{name} must be a boolean or 'mixed'"

    return check


def _check_boolean(name: str) -> StateCheck:
    def check(value: object) -> str | None:
        return None if isinstance(value, bool) else f"{name} must be a boolean"

    return check


def _check_current(value: object) -> str | None:
    if isinstance(value, bool) or value in _CURRENT_VALUES:
        return None
    return "current must be a boolean or a token such as 'page'"


def _check_invalid(value: object) -> str | None:
    if isinstance(value, bool) or value in _INVALID_VALUES:
        return None
    return "invalid must be a boolean, 'grammar' or 'spelling'"


def _check_live(value: object) -> str | None:
    return None if value in _LIVE_VALUES else "live must be polite, assertive or off"


def _check_orientation(value: object) -> str | None:
    return None if value in _ORIENTATIONS else "orientation must be horizontal or vertical"


def _check_level(value: object) -> str | None:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 1:
        return None
    return "level must be a positive integer"


def _check_number(name: str) -> StateCheck:
    def check(value: object) -> str | None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return f"{name} must be numeric"
        return None if math.isfinite(float(value)) else f"{name} must be finite"

    return check


def _check_tabindex(value: object) -> str | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return None
    return "tabindex must be an integer"


STATE_CHECKS: Mapping[str, StateCheck] = {
    "busy": _check_boolean("busy"),
    "checked": _check_tristate("checked"),
    "current": _check_current,
    "disabled": _check_boolean("disabled"),
    "expanded": _check_boolean("expanded"),
    "hidden": _check_boolean("hidden"),
    "invalid": _check_invalid,
    "level": _check_level,
    "live": _check_live,
    "modal": _check_boolean("modal"),
    "orientation": _check_orientation,
    "pressed": _check_tristate("pressed"),
    "required": _check_boolean("required"),
    "selected": _check_boolean("selected"),
    "tabindex": _check_tabindex,
    "value_max": _check_number("value_max"),
    "value_min": _check_number("value_min"),
    "value_now": _check_number("value_now"),
}


def state_check(name: str) -> StateCheck | None:
    """Return the validator for a known ARIA state, if any."""
    return STATE_CHECKS.get(name)


def validate_state_value(name: str, value: object) -> str | None:
    """Return a problem description for a state value, or ``None``."""
    check = STATE_CHECKS.get(name)
    return None if check is None else check(value)


def state_role_mismatch(role: str, name: str) -> str | None:
    """Return a description when a role does not support a state."""
    normalized = str(role).strip().casefold()
    if name == "checked" and normalized not in CHECKABLE_ROLES:
        return f"Role '{normalized}' does not support 'checked'"
    if name == "expanded" and normalized not in EXPANDABLE_ROLES:
        return f"Role '{normalized}' does not support 'expanded'"
    if name == "pressed" and normalized not in PRESSABLE_ROLES:
        return f"Role '{normalized}' does not support 'pressed'"
    if name == "selected" and normalized not in SELECTABLE_ROLES:
        return f"Role '{normalized}' does not support 'selected'"
    if name == "level" and normalized not in LEVELLED_ROLES:
        return f"Role '{normalized}' does not support 'level'"
    return None


@dataclass(slots=True)
class _AuditContext:
    """Mutable accumulator threaded through the recursive audit."""

    active: frozenset[RuleId]
    issues: list[AuditIssue] = field(default_factory=list)
    seen_ids: dict[str, str] = field(default_factory=dict)
    landmarks: set[str] = field(default_factory=set)
    last_heading: int = 0
    node_count: int = 0
    max_depth: int = 0


def _add(
    context: _AuditContext,
    rule: RuleId,
    path: str,
    message: str,
    hint: str,
    node_id: str = "",
) -> None:
    """Record one issue when its rule is active."""
    if rule not in context.active:
        return
    context.issues.append(
        AuditIssue(
            rule=rule,
            severity=RULE_META[rule].severity,
            path=path,
            message=message,
            hint=hint,
            node_id=node_id,
        )
    )


def audit_ui_tree(
    root: UiNode,
    *,
    rules: Iterable[RuleId | str] | None = None,
) -> AuditReport:
    """Audit a UI tree and return a scored report.

    When ``rules`` is omitted every rule runs. Passing a subset is useful for
    progressive disclosure in the UI and for fast focused re-audits.
    """
    if not isinstance(root, UiNode):
        raise ValueError("Audit root must be a UiNode")
    active = frozenset(RuleId) if rules is None else frozenset(RuleId.parse(rule) for rule in rules)
    context = _AuditContext(active=active)
    _audit_node(context, root, "root", 0, False)
    if RuleId.LANDMARK_MISSING in active:
        if not context.landmarks:
            _add(
                context,
                RuleId.LANDMARK_MISSING,
                "root",
                "Tree has no landmark roles",
                "Wrap content in main, navigation, banner or contentinfo landmarks.",
            )
        elif "main" not in context.landmarks:
            _add(
                context,
                RuleId.LANDMARK_MISSING,
                "root",
                "Tree has no main landmark",
                "Add a main landmark around the primary content.",
            )
    return AuditReport.build(
        context.issues,
        context.node_count,
        context.max_depth,
        sorted(active, key=lambda rule: rule.value),
    )


def _audit_node(
    context: _AuditContext,
    node: UiNode,
    path: str,
    depth: int,
    hidden: bool,
) -> None:
    """Audit one node and recurse into its children."""
    context.node_count += 1
    context.max_depth = max(context.max_depth, depth)
    if depth > MAX_TREE_DEPTH:
        _add(
            context,
            RuleId.TREE_TOO_DEEP,
            path,
            f"Node is nested deeper than {MAX_TREE_DEPTH} levels",
            "Flatten the tree or split it into smaller regions.",
            node.id,
        )
        return
    role: NodeRole | None
    try:
        role = NodeRole.parse(node.role)
    except ValueError:
        role = None
        _add(
            context,
            RuleId.ROLE_INVALID,
            path,
            f"Unknown role '{node.role}'",
            "Use a supported ARIA role or remove the role attribute.",
            node.id,
        )
    if role is not None and role.value in NAME_REQUIRED_ROLES and not node.accessible_name:
        _add(
            context,
            RuleId.NAME_MISSING,
            path,
            f"Role '{role.value}' has no accessible name",
            "Provide a label, visible text, or an aria-labelledby reference.",
            node.id,
        )
    if role is NodeRole.HEADING:
        _audit_heading(context, node, path)
    previous = context.seen_ids.get(node.id)
    if previous is not None:
        _add(
            context,
            RuleId.ID_DUPLICATE,
            path,
            f"Duplicate node id '{node.id}' (first seen at {previous})",
            "Rename one of the nodes so ids stay unique.",
            node.id,
        )
    else:
        context.seen_ids[node.id] = path
    if role is not None and role.value in LANDMARK_ROLES:
        context.landmarks.add(role.value)
    effective_hidden = hidden or node.is_hidden
    _audit_focus(context, node, path, effective_hidden)
    _audit_states(context, node, path, role)
    _audit_contrast(context, node, path)
    if role is NodeRole.LIST:
        _audit_list(context, node, path)
    for index, child in enumerate(node.children):
        _audit_node(
            context,
            child,
            f"{path}.children[{index}]",
            depth + 1,
            effective_hidden,
        )


def _audit_heading(context: _AuditContext, node: UiNode, path: str) -> None:
    """Check heading level continuity and content."""
    level = node.state.get("level")
    if not isinstance(level, int) or isinstance(level, bool) or level < 1:
        _add(
            context,
            RuleId.HEADING_LEVEL,
            path,
            "Heading needs a positive integer level",
            "Set state.level to a value between 1 and 6.",
            node.id,
        )
    else:
        if context.last_heading and level > context.last_heading + 1:
            _add(
                context,
                RuleId.HEADING_ORDER,
                path,
                f"Heading level jumps from {context.last_heading} to {level}",
                f"Insert an h{context.last_heading + 1} section before this h{level}.",
                node.id,
            )
        context.last_heading = level
    if not node.accessible_name:
        _add(
            context,
            RuleId.HEADING_EMPTY,
            path,
            "Heading has no text",
            "Give the heading visible text so the outline is meaningful.",
            node.id,
        )


def _audit_focus(
    context: _AuditContext,
    node: UiNode,
    path: str,
    hidden: bool,
) -> None:
    """Check tab index, hidden focusables and unreachable widgets."""
    tabindex = node.tabindex
    if tabindex is not None and tabindex > 0:
        _add(
            context,
            RuleId.FOCUS_POSITIVE_TABINDEX,
            path,
            f"tabindex={tabindex} reorders the focus sequence",
            "Use tabindex 0 and rely on document order.",
            node.id,
        )
    if node.is_focusable and hidden:
        _add(
            context,
            RuleId.FOCUS_HIDDEN,
            path,
            "Focusable node is hidden from assistive technology",
            "Remove it from the tab order or stop hiding it.",
            node.id,
        )
    if node.role in INTERACTIVE_ROLES and not node.is_focusable and not node.is_disabled:
        _add(
            context,
            RuleId.FOCUS_NOT_FOCUSABLE,
            path,
            f"Role '{node.role}' is not keyboard focusable",
            "Make the widget focusable or mark it disabled.",
            node.id,
        )


def _audit_states(
    context: _AuditContext,
    node: UiNode,
    path: str,
    role: NodeRole | None,
) -> None:
    """Check ARIA state names, values and role compatibility."""
    for name in sorted(node.state):
        value = node.state[name]
        if name not in KNOWN_STATES:
            _add(
                context,
                RuleId.STATE_UNKNOWN,
                path,
                f"Unknown ARIA state '{name}'",
                "Remove it or expose it as a data attribute instead.",
                node.id,
            )
            continue
        problem = validate_state_value(name, value)
        if problem is not None:
            _add(
                context,
                RuleId.STATE_INVALID,
                path,
                problem,
                "Use a value allowed by ARIA for this state.",
                node.id,
            )
            continue
        if role is not None:
            mismatch = state_role_mismatch(role.value, name)
            if mismatch is not None:
                _add(
                    context,
                    RuleId.STATE_ROLE_MISMATCH,
                    path,
                    mismatch,
                    "Move the state to a role that supports it.",
                    node.id,
                )


def _audit_contrast(context: _AuditContext, node: UiNode, path: str) -> None:
    """Check foreground/background pairs against WCAG AA."""
    if not node.foreground or not node.background:
        return
    try:
        ratio = contrast_ratio(node.foreground, node.background)
    except ContrastError as error:
        _add(
            context,
            RuleId.CONTRAST_INVALID,
            path,
            str(error),
            "Use #rgb or #rrggbb hex colors.",
            node.id,
        )
        return
    large = node.text_size == "large"
    required = AA_LARGE if large else AA_NORMAL
    if ratio < required:
        _add(
            context,
            RuleId.CONTRAST_FAIL,
            path,
            f"Contrast {ratio:.2f}:1 is below {required:g}:1 for {node.text_size} text",
            "Darken or lighten the text or background until the ratio passes.",
            node.id,
        )


def _audit_list(context: _AuditContext, node: UiNode, path: str) -> None:
    """Check that a list only owns list items."""
    for index, child in enumerate(node.children):
        if child.role == NodeRole.LISTITEM.value:
            continue
        _add(
            context,
            RuleId.LIST_STRUCTURE,
            f"{path}.children[{index}]",
            f"List child has role '{child.role}'",
            "Lists should contain only listitem children.",
            child.id,
        )


def rule_catalog() -> tuple[dict[str, object], ...]:
    """Return rule metadata sorted by rule id for API discovery."""
    return tuple(RULE_META[rule].as_dict() for rule in sorted(RuleId, key=lambda item: item.value))


def validate_node_payload(raw: object, path: str = "node") -> ValidationReport:
    """Validate a declarative UI node payload recursively."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Node must be a mapping", path)
    allowed = {
        "id",
        "role",
        "label",
        "description",
        "text",
        "state",
        "children",
        "focusable",
        "foreground",
        "background",
        "text_size",
    }
    for key in sorted(set(raw) - allowed):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown node field: {key}", f"{path}.{key}")
    for required in ("id", "role"):
        if required not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {required}", f"{path}.{required}")
    node_id = raw.get("id")
    if "id" in raw:
        if not isinstance(node_id, str) or not node_id.strip():
            report.error(CODE_INVALID_VALUE, "Node id cannot be blank", f"{path}.id")
        elif len(node_id) > 128:
            report.error(CODE_TOO_LONG, "Node id exceeds 128 characters", f"{path}.id")
    role = raw.get("role")
    if "role" in raw and (not isinstance(role, str) or not role.strip()):
        report.error(CODE_INVALID_VALUE, "Node role cannot be blank", f"{path}.role")
    for text_field in ("label", "description", "text"):
        if text_field in raw and not isinstance(raw[text_field], str):
            report.error(
                CODE_INVALID_TYPE,
                f"{text_field} must be a string",
                f"{path}.{text_field}",
            )
    if "label" in raw and isinstance(raw["label"], str) and len(raw["label"]) > MAX_LABEL_LENGTH:
        report.error(CODE_TOO_LONG, "Label is too long", f"{path}.label")
    state = raw.get("state", {})
    if state is not None and not isinstance(state, Mapping):
        report.error(CODE_INVALID_TYPE, "state must be a mapping", f"{path}.state")
    elif isinstance(state, Mapping):
        for key in state:
            if not isinstance(key, str) or not key:
                report.error(
                    CODE_INVALID_VALUE,
                    "State keys must be non-empty strings",
                    f"{path}.state",
                )
    children = raw.get("children", ())
    if children is not None:
        if isinstance(children, (str, bytes)) or not isinstance(children, Sequence):
            report.error(CODE_INVALID_TYPE, "children must be a sequence", f"{path}.children")
        else:
            for index, child in enumerate(children):
                report.merge(validate_node_payload(child, f"{path}.children[{index}]"))
    focusable = raw.get("focusable")
    if focusable is not None and not isinstance(focusable, bool):
        report.error(CODE_INVALID_TYPE, "focusable must be a boolean", f"{path}.focusable")
    for color_field in ("foreground", "background"):
        if color_field in raw and not isinstance(raw[color_field], str):
            report.error(
                CODE_INVALID_TYPE,
                f"{color_field} must be a string",
                f"{path}.{color_field}",
            )
    text_size = raw.get("text_size", "normal")
    if text_size not in TEXT_SIZES:
        report.error(
            CODE_INVALID_VALUE,
            f"text_size must be one of: {', '.join(sorted(TEXT_SIZES))}",
            f"{path}.text_size",
        )
    return report


def parse_node_payload(raw: object) -> tuple[UiNode | None, ValidationReport]:
    """Validate and build a node, returning ``(node, report)``."""
    report = validate_node_payload(raw)
    if not report.ok or not isinstance(raw, Mapping):
        return None, report
    try:
        node = UiNode.from_dict(raw)
    except ValueError as error:
        report.error(CODE_INVALID_VALUE, str(error), "node")
        return None, report
    if node.size > 5000:
        report.error(CODE_INVALID_VALUE, "Tree exceeds 5000 nodes", "node")
        return None, report
    return node, report


def validate_settings_payload(raw: object, path: str = "settings") -> ValidationReport:
    """Validate a partial accessibility settings update."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Settings must be a mapping", path)
    allowed = {
        "locale",
        "reading_mode",
        "motion_preference",
        "reduced_motion",
        "high_contrast",
    }
    for key in sorted(set(raw) - allowed):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown settings field: {key}", f"{path}.{key}")
    if "locale" in raw:
        try:
            normalize_locale(str(raw["locale"]))
        except ValueError as error:
            report.error(CODE_INVALID_VALUE, str(error), f"{path}.locale")
    if "reading_mode" in raw:
        try:
            ReadingMode.parse(str(raw["reading_mode"]))
        except ValueError as error:
            report.error(CODE_INVALID_VALUE, str(error), f"{path}.reading_mode")
    if "motion_preference" in raw:
        try:
            MotionPreference.parse(str(raw["motion_preference"]))
        except ValueError as error:
            report.error(CODE_INVALID_VALUE, str(error), f"{path}.motion_preference")
    for flag in ("reduced_motion", "high_contrast"):
        if flag in raw and not isinstance(raw[flag], bool):
            report.error(CODE_INVALID_TYPE, f"{flag} must be a boolean", f"{path}.{flag}")
    return report


def validate_catalog_payload(raw: object, path: str = "catalog") -> ValidationReport:
    """Validate one locale catalog payload."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Catalog must be a mapping", path)
    allowed = {"locale", "messages", "fallbacks", "label"}
    for key in sorted(set(raw) - allowed):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown catalog field: {key}", f"{path}.{key}")
    if "locale" not in raw:
        report.error(CODE_MISSING_FIELD, "Missing field: locale", f"{path}.locale")
    messages = raw.get("messages", {})
    if not isinstance(messages, Mapping):
        report.error(CODE_INVALID_TYPE, "messages must be a mapping", f"{path}.messages")
    else:
        for key, value in messages.items():
            if not isinstance(key, str) or not key:
                report.error(
                    CODE_INVALID_VALUE,
                    "Message keys must be non-empty strings",
                    f"{path}.messages",
                )
                continue
            if not isinstance(value, str):
                report.error(
                    CODE_INVALID_TYPE,
                    f"Message {key} must be a string",
                    f"{path}.messages.{key}",
                )
                continue
            if len(value) > MAX_MESSAGE_LENGTH:
                report.error(
                    CODE_TOO_LONG,
                    f"Message {key} is too long",
                    f"{path}.messages.{key}",
                )
            try:
                placeholders(value)
            except MessageError as error:
                report.error(error.code, str(error), f"{path}.messages.{key}")
    fallbacks = raw.get("fallbacks", ())
    if isinstance(fallbacks, (str, bytes)) or not isinstance(fallbacks, Sequence):
        report.error(CODE_INVALID_TYPE, "fallbacks must be a sequence", f"{path}.fallbacks")
    else:
        for index, entry in enumerate(fallbacks):
            if not isinstance(entry, str):
                report.error(
                    CODE_INVALID_TYPE,
                    "Fallback locales must be strings",
                    f"{path}.fallbacks[{index}]",
                )
    if "label" in raw and not isinstance(raw["label"], str):
        report.error(CODE_INVALID_TYPE, "label must be a string", f"{path}.label")
    if report.ok:
        try:
            LocaleCatalog(
                locale=str(raw["locale"]),
                messages={str(k): str(v) for k, v in messages.items()},
                fallbacks=tuple(str(entry) for entry in fallbacks),
                label=str(raw.get("label", "")),
            )
        except ValueError as error:
            report.error(CODE_INVALID_VALUE, str(error), path)
    return report


def validate_catalog_messages(catalog: object) -> ValidationReport:
    """Validate plural coverage and placeholders of a built catalog."""
    report = ValidationReport()
    if not isinstance(catalog, LocaleCatalog):
        return report.error(CODE_INVALID_TYPE, "Catalog must be a LocaleCatalog", "catalog")
    for issue in catalog_issues(catalog):
        location = f"messages.{issue.key}" if issue.key else "messages"
        report.error(issue.code, issue.message, location)
    return report


def validate_contrast_payload(raw: object, path: str = "pair") -> ValidationReport:
    """Validate a foreground/background contrast request."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Contrast pair must be a mapping", path)
    allowed = {"label", "foreground", "background", "large", "minimum"}
    for key in sorted(set(raw) - allowed):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown contrast field: {key}", f"{path}.{key}")
    for required in ("foreground", "background"):
        value = raw.get(required)
        if required not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {required}", f"{path}.{required}")
            continue
        if not isinstance(value, str):
            report.error(CODE_INVALID_TYPE, f"{required} must be a string", f"{path}.{required}")
            continue
        try:
            parse_hex_color(value)
        except ContrastError as error:
            report.error(CODE_INVALID_VALUE, str(error), f"{path}.{required}")
    if "label" in raw and not isinstance(raw["label"], str):
        report.error(CODE_INVALID_TYPE, "label must be a string", f"{path}.label")
    if "large" in raw and not isinstance(raw["large"], bool):
        report.error(CODE_INVALID_TYPE, "large must be a boolean", f"{path}.large")
    if "minimum" in raw:
        minimum = raw["minimum"]
        if isinstance(minimum, bool) or not isinstance(minimum, (int, float)):
            report.error(CODE_INVALID_TYPE, "minimum must be numeric", f"{path}.minimum")
        elif not 1 <= float(minimum) <= 21:
            report.error(
                CODE_INVALID_VALUE,
                "minimum must be between 1 and 21",
                f"{path}.minimum",
            )
    return report


def validate_palette_payload(raw: object, path: str = "palette") -> ValidationReport:
    """Validate a named palette of hex colors."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Palette must be a mapping", path)
    if len(raw) < 2:
        report.error(CODE_INVALID_VALUE, "Palette needs at least two colors", path)
    if len(raw) > 64:
        report.error(CODE_INVALID_VALUE, "Palette supports at most 64 colors", path)
    for name in sorted(raw):
        if not isinstance(name, str) or not name.strip():
            report.error(CODE_INVALID_VALUE, "Palette names must be non-empty", path)
            continue
        value = raw[name]
        if not isinstance(value, str):
            report.error(CODE_INVALID_TYPE, "Palette colors must be strings", f"{path}.{name}")
            continue
        try:
            parse_hex_color(value)
        except ContrastError as error:
            report.error(CODE_INVALID_VALUE, str(error), f"{path}.{name}")
    return report


def validate_shortcut_payload(raw: object, path: str = "shortcut") -> ValidationReport:
    """Validate one keyboard shortcut payload."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Shortcut must be a mapping", path)
    allowed = {"id", "title", "chord", "scope", "description", "allow_in_editable"}
    for key in sorted(set(raw) - allowed):
        report.error(CODE_UNKNOWN_FIELD, f"Unknown shortcut field: {key}", f"{path}.{key}")
    for required in ("id", "title", "chord"):
        if required not in raw:
            report.error(CODE_MISSING_FIELD, f"Missing field: {required}", f"{path}.{required}")
    if report.ok:
        try:
            ShortcutSpec(
                id=str(raw["id"]),
                title=str(raw["title"]),
                chord=chord_from_payload(raw["chord"]),
                scope=str(raw.get("scope", "global")),
                description=str(raw.get("description", "")),
                allow_in_editable=bool(raw.get("allow_in_editable", False)),
            )
        except (KeyboardError, ValueError) as error:
            report.error(CODE_INVALID_VALUE, str(error), path)
    return report


def validate_keyboard_payload(raw: object, path: str = "keyboard") -> ValidationReport:
    """Validate a shortcut list payload."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Keyboard payload must be a mapping", path)
    shortcuts = raw.get("shortcuts")
    if shortcuts is None:
        return report.error(CODE_MISSING_FIELD, "Missing field: shortcuts", f"{path}.shortcuts")
    if isinstance(shortcuts, (str, bytes)) or not isinstance(shortcuts, Sequence):
        return report.error(
            CODE_INVALID_TYPE,
            "shortcuts must be a sequence",
            f"{path}.shortcuts",
        )
    seen: set[str] = set()
    for index, entry in enumerate(shortcuts):
        child = validate_shortcut_payload(entry, f"{path}.shortcuts[{index}]")
        report.merge(child)
        if isinstance(entry, Mapping) and isinstance(entry.get("id"), str):
            if entry["id"] in seen:
                report.error(
                    CODE_INVALID_VALUE,
                    f"Duplicate shortcut id: {entry['id']}",
                    f"{path}.shortcuts[{index}].id",
                )
            seen.add(entry["id"])
    return report


def translation_issues(result: TranslationResult) -> tuple[ValidationIssue, ...]:
    """Convert translation issues into foundation validation issues."""
    return tuple(
        ValidationIssue(
            code=issue.code,
            message=issue.message,
            path=issue.key or result.key,
        )
        for issue in result.issues
    )


def resolve_checked(
    catalogs: Mapping[str, LocaleCatalog],
    key: str,
    *,
    locale: str,
    params: Mapping[str, object] | None = None,
    count: int | None = None,
) -> TranslationResult:
    """Resolve a message and attach validation issues for missing content."""
    result = resolve_message(
        catalogs,
        key,
        locale=locale,
        params=params,
        count=count,
    )
    if result.found:
        return result
    issue = MessageIssue(
        code="missing_message",
        message=f"No catalog entry for {key} in {locale}",
        key=key,
        locale=locale,
    )
    return TranslationResult(
        key=result.key,
        text=result.text,
        locale=result.locale,
        key_used=result.key_used,
        found=False,
        issues=(*result.issues, issue),
    )
