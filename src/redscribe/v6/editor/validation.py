"""Structured validation for editor documents, operations and snapshots.

Every validator is deterministic and reports :class:`ValidationIssue` values
with stable codes and dotted paths instead of raising. The model constructors
still enforce type-level invariants; this module adds the semantic rules that
editors, APIs and the Markdown codec rely on.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from urllib.parse import urlparse

from redscribe.v6.editor.types import (
    ALLOWED_ATTRIBUTES,
    MAX_BLOCKS,
    MAX_CODE_LENGTH,
    MAX_INLINE_CHILDREN,
    MAX_INLINE_DEPTH,
    MAX_TABLE_COLUMNS,
    MAX_TABLE_ROWS,
    MAX_TITLE_LENGTH,
    Block,
    BlockDocument,
    BlockKind,
    BlockOperation,
    CalloutTone,
    EditorReport,
    EditorSnapshot,
    Inline,
    InlineKind,
    OperationKind,
    SlashCommand,
    ValidationIssue,
    default_attributes,
)

CODE_INVALID_ID = "invalid_id"
CODE_DUPLICATE_ID = "duplicate_id"
CODE_INVALID_KIND = "invalid_kind"
CODE_INVALID_TYPE = "invalid_type"
CODE_INVALID_VALUE = "invalid_value"
CODE_UNKNOWN_ATTRIBUTE = "unknown_attribute"
CODE_MISSING_ATTRIBUTE = "missing_attribute"
CODE_TOO_MANY = "too_many"
CODE_TOO_DEEP = "too_deep"
CODE_EMPTY = "empty"
CODE_INVALID_INLINE = "invalid_inline"
CODE_INVALID_LINK = "invalid_link"
CODE_UNSAFE_LINK = "unsafe_link"
CODE_INVALID_OPERATION = "invalid_operation"
CODE_INVALID_CHECKSUM = "invalid_checksum"
CODE_INVALID_TABLE = "invalid_table"
CODE_CONTROL_CHARACTER = "control_character"

_ALLOWED_HREF_SCHEMES: frozenset[str] = frozenset({"http", "https", "mailto"})
_MAX_HREF_LENGTH = 2048


def issue(code: str, message: str, path: str = "") -> ValidationIssue:
    """Build one validation issue."""
    return ValidationIssue(code=code, message=message, path=path)


def report_of(issues: Iterable[ValidationIssue]) -> EditorReport:
    """Build a report from an iterable of issues."""
    return EditorReport.of(issues)


def _has_control_characters(text: str) -> bool:
    """Return whether text contains characters that break single-line Markdown."""
    return any(ord(char) < 32 and char != "\t" for char in text) or "\n" in text


def validate_inline(token: Inline, path: str = "", depth: int = 1) -> tuple[ValidationIssue, ...]:
    """Validate one inline token and its descendants."""
    issues: list[ValidationIssue] = []
    prefix = path or "inline"
    if depth > MAX_INLINE_DEPTH:
        issues.append(issue(CODE_TOO_DEEP, f"Inline nesting exceeds {MAX_INLINE_DEPTH}", prefix))
        return tuple(issues)
    if len(token.children) > MAX_INLINE_CHILDREN:
        issues.append(
            issue(
                CODE_TOO_MANY,
                f"Inline token exceeds {MAX_INLINE_CHILDREN} children",
                prefix,
            )
        )
    if _has_control_characters(token.text):
        issues.append(issue(CODE_CONTROL_CHARACTER, "Inline text must be single-line", prefix))
    if token.kind in (InlineKind.TEXT, InlineKind.CODE):
        if not token.text:
            issues.append(issue(CODE_EMPTY, "Inline text cannot be empty", prefix))
    elif token.kind is InlineKind.LINK:
        issues.extend(validate_href(token.href, f"{prefix}.href"))
        if not token.children and not token.text:
            issues.append(issue(CODE_EMPTY, "Link requires a label", prefix))
    else:
        if not token.children:
            issues.append(issue(CODE_EMPTY, "Emphasis requires children", prefix))
        elif all(child.kind is InlineKind.TEXT and not child.text for child in token.children):
            issues.append(issue(CODE_EMPTY, "Emphasis children cannot be empty", prefix))
    for position, child in enumerate(token.children):
        issues.extend(validate_inline(child, f"{prefix}.children[{position}]", depth + 1))
    return tuple(issues)


def validate_href(href: str, path: str = "href") -> tuple[ValidationIssue, ...]:
    """Validate a link destination for length, controls and safe schemes."""
    if not href:
        return (issue(CODE_INVALID_LINK, "Link href cannot be blank", path),)
    if len(href) > _MAX_HREF_LENGTH:
        return (issue(CODE_INVALID_LINK, f"Link href exceeds {_MAX_HREF_LENGTH} characters", path),)
    if _has_control_characters(href):
        return (issue(CODE_CONTROL_CHARACTER, "Link href must be single-line", path),)
    parsed = urlparse(href)
    if parsed.scheme and parsed.scheme.casefold() not in _ALLOWED_HREF_SCHEMES:
        return (
            issue(
                CODE_UNSAFE_LINK,
                f"Unsupported link scheme: {parsed.scheme}",
                path,
            ),
        )
    if parsed.scheme and not parsed.netloc and parsed.scheme != "mailto":
        return (issue(CODE_INVALID_LINK, "Absolute links require a host", path),)
    return ()


def validate_inlines(
    tokens: Sequence[Inline],
    path: str = "inlines",
) -> tuple[ValidationIssue, ...]:
    """Validate an ordered sequence of inline tokens."""
    issues: list[ValidationIssue] = []
    for position, token in enumerate(tokens):
        issues.extend(validate_inline(token, f"{path}[{position}]"))
    return tuple(issues)


def _attribute_issues(block: Block, path: str) -> list[ValidationIssue]:
    """Validate the attribute set of one block."""
    issues: list[ValidationIssue] = []
    allowed = ALLOWED_ATTRIBUTES[block.kind]
    for key in sorted(block.attributes):
        if key not in allowed:
            issues.append(
                issue(
                    CODE_UNKNOWN_ATTRIBUTE,
                    f"Attribute {key!r} is not allowed on {block.kind.value}",
                    f"{path}.attributes.{key}",
                )
            )
    for key in sorted(allowed - set(block.attributes)):
        issues.append(
            issue(
                CODE_MISSING_ATTRIBUTE,
                f"Missing attribute: {key}",
                f"{path}.attributes.{key}",
            )
        )
    if block.kind is BlockKind.HEADING and "level" in block.attributes:
        level = block.attribute("level")
        if not isinstance(level, int) or isinstance(level, bool) or not 1 <= level <= 6:
            issues.append(
                issue(
                    CODE_INVALID_VALUE,
                    "Heading level must be an integer between 1 and 6",
                    f"{path}.attributes.level",
                )
            )
    if block.kind is BlockKind.LIST_ITEM:
        ordered = block.attribute("ordered")
        if not isinstance(ordered, bool):
            issues.append(
                issue(
                    CODE_INVALID_VALUE,
                    "ordered must be a boolean",
                    f"{path}.attributes.ordered",
                )
            )
        checked = block.attribute("checked")
        if checked is not None and not isinstance(checked, bool):
            issues.append(
                issue(
                    CODE_INVALID_VALUE,
                    "checked must be a boolean or null",
                    f"{path}.attributes.checked",
                )
            )
        indent = block.attribute("indent")
        if not isinstance(indent, int) or isinstance(indent, bool) or not 0 <= indent <= 8:
            issues.append(
                issue(
                    CODE_INVALID_VALUE,
                    "indent must be an integer between 0 and 8",
                    f"{path}.attributes.indent",
                )
            )
    if block.kind is BlockKind.CODE and "language" in block.attributes:
        language = block.attribute("language")
        if not isinstance(language, str):
            issues.append(
                issue(
                    CODE_INVALID_VALUE,
                    "language must be a string",
                    f"{path}.attributes.language",
                )
            )
        elif len(language) > 32 or any(char.isspace() for char in language):
            issues.append(
                issue(
                    CODE_INVALID_VALUE,
                    "language must be a short token without spaces",
                    f"{path}.attributes.language",
                )
            )
    if block.kind is BlockKind.CALLOUT and "tone" in block.attributes:
        try:
            CalloutTone.parse(str(block.attribute("tone")))
        except ValueError:
            issues.append(
                issue(
                    CODE_INVALID_VALUE,
                    f"Unknown callout tone: {block.attribute('tone')}",
                    f"{path}.attributes.tone",
                )
            )
    if block.kind is BlockKind.TABLE:
        issues.extend(_table_issues(block, path))
    return issues


def _table_issues(block: Block, path: str) -> list[ValidationIssue]:
    """Validate table column and row structure."""
    issues: list[ValidationIssue] = []
    columns = block.attribute("columns", ())
    rows = block.attribute("rows", ())
    if not isinstance(columns, tuple) or not all(isinstance(cell, str) for cell in columns):
        return [issue(CODE_INVALID_TABLE, "columns must be a tuple of strings", f"{path}.columns")]
    if not isinstance(rows, tuple):
        return [issue(CODE_INVALID_TABLE, "rows must be a tuple", f"{path}.rows")]
    if len(columns) > MAX_TABLE_COLUMNS:
        issues.append(
            issue(
                CODE_TOO_MANY,
                f"Table exceeds {MAX_TABLE_COLUMNS} columns",
                f"{path}.attributes.columns",
            )
        )
    if len(set(columns)) != len(columns):
        issues.append(
            issue(CODE_INVALID_TABLE, "Table columns must be unique", f"{path}.attributes.columns")
        )
    if len(rows) > MAX_TABLE_ROWS:
        issues.append(
            issue(
                CODE_TOO_MANY,
                f"Table exceeds {MAX_TABLE_ROWS} rows",
                f"{path}.attributes.rows",
            )
        )
    for position, row in enumerate(rows):
        row_path = f"{path}.attributes.rows[{position}]"
        if not isinstance(row, tuple) or not all(isinstance(cell, str) for cell in row):
            issues.append(issue(CODE_INVALID_TABLE, "Row must be a tuple of strings", row_path))
            continue
        if len(row) != len(columns):
            issues.append(
                issue(
                    CODE_INVALID_TABLE,
                    f"Row has {len(row)} cells but the table has {len(columns)} columns",
                    row_path,
                )
            )
    return issues


def validate_block(block: Block, path: str = "block") -> tuple[ValidationIssue, ...]:
    """Validate one block's content invariants for its kind."""
    issues: list[ValidationIssue] = []
    try:
        BlockKind.parse(block.kind)
    except ValueError:
        return (issue(CODE_INVALID_KIND, f"Unknown block kind: {block.kind}", path),)
    if not block.id:
        issues.append(issue(CODE_INVALID_ID, "Block id cannot be blank", f"{path}.id"))
    if len(block.literal) > MAX_CODE_LENGTH:
        issues.append(issue(CODE_TOO_MANY, "Block literal is too large", f"{path}.literal"))
    if block.kind.is_rich:
        if block.literal:
            issues.append(
                issue(
                    CODE_INVALID_VALUE,
                    f"{block.kind.value} blocks cannot carry literal text",
                    f"{path}.literal",
                )
            )
        issues.extend(validate_inlines(block.inlines, f"{path}.inlines"))
    elif block.kind is BlockKind.CODE:
        if block.inlines:
            issues.append(
                issue(
                    CODE_INVALID_VALUE,
                    "Code blocks cannot carry inline tokens",
                    f"{path}.inlines",
                )
            )
    else:
        if block.inlines:
            issues.append(
                issue(
                    CODE_INVALID_VALUE,
                    f"{block.kind.value} blocks cannot carry inline tokens",
                    f"{path}.inlines",
                )
            )
        if block.literal:
            issues.append(
                issue(
                    CODE_INVALID_VALUE,
                    f"{block.kind.value} blocks cannot carry literal text",
                    f"{path}.literal",
                )
            )
    issues.extend(_attribute_issues(block, path))
    return tuple(issues)


def validate_document(document: BlockDocument, path: str = "document") -> EditorReport:
    """Validate a whole document, including identifier uniqueness."""
    issues: list[ValidationIssue] = []
    if len(document.blocks) > MAX_BLOCKS:
        issues.append(
            issue(
                CODE_TOO_MANY,
                f"Document exceeds {MAX_BLOCKS} blocks",
                f"{path}.blocks",
            )
        )
    if len(document.title) > MAX_TITLE_LENGTH:
        issues.append(issue(CODE_TOO_MANY, "Document title is too long", f"{path}.title"))
    if document.revision < 0:
        issues.append(issue(CODE_INVALID_VALUE, "Revision cannot be negative", f"{path}.revision"))
    seen: set[str] = set()
    for position, block in enumerate(document.blocks):
        block_path = f"{path}.blocks[{position}]"
        if block.id in seen:
            issues.append(
                issue(CODE_DUPLICATE_ID, f"Duplicate block id: {block.id}", f"{block_path}.id")
            )
        seen.add(block.id)
        issues.extend(validate_block(block, block_path))
    return report_of(issues)


def validate_operation(
    operation: BlockOperation,
    document: BlockDocument | None = None,
) -> EditorReport:
    """Validate the shape of an operation and, optionally, its target."""
    issues: list[ValidationIssue] = []
    kind = operation.kind
    if kind is OperationKind.INSERT:
        if operation.block is None:
            issues.append(
                issue(CODE_INVALID_OPERATION, "Insert requires a block", "operation.block")
            )
        elif document is not None and document.block(operation.block.id) is not None:
            issues.append(
                issue(
                    CODE_DUPLICATE_ID,
                    f"Block id already exists: {operation.block.id}",
                    "operation.block.id",
                )
            )
        if operation.index < -1:
            issues.append(
                issue(CODE_INVALID_OPERATION, "Insert index cannot be below -1", "operation.index")
            )
        return report_of(issues)
    if kind is OperationKind.MOVE and operation.index < 0:
        issues.append(
            issue(CODE_INVALID_OPERATION, "Move requires a target index", "operation.index")
        )
    if kind is OperationKind.TRANSFORM and operation.target_kind is None:
        issues.append(
            issue(
                CODE_INVALID_OPERATION,
                "Transform requires a target kind",
                "operation.target_kind",
            )
        )
    if kind is OperationKind.SET_TEXT and len(operation.text) > MAX_CODE_LENGTH:
        issues.append(issue(CODE_TOO_MANY, "Replacement text is too large", "operation.text"))
    if kind not in (OperationKind.INSERT,) and not operation.block_id:
        issues.append(
            issue(CODE_INVALID_OPERATION, "Operation requires a block id", "operation.block_id")
        )
    if document is not None and operation.block_id and document.block(operation.block_id) is None:
        issues.append(
            issue(
                CODE_INVALID_ID,
                f"Unknown block: {operation.block_id}",
                "operation.block_id",
            )
        )
    return report_of(issues)


def validate_snapshot(snapshot: EditorSnapshot, path: str = "snapshot") -> EditorReport:
    """Validate a snapshot and its embedded document."""
    issues: list[ValidationIssue] = []
    if snapshot.revision < 1:
        issues.append(issue(CODE_INVALID_VALUE, "Revision must be positive", f"{path}.revision"))
    if not snapshot.verify():
        issues.append(
            issue(CODE_INVALID_CHECKSUM, "Snapshot checksum does not match", f"{path}.checksum")
        )
    issues.extend(validate_document(snapshot.document, f"{path}.document").issues)
    return report_of(issues)


def validate_slash_command(
    command: SlashCommand,
    path: str = "command",
) -> tuple[ValidationIssue, ...]:
    """Validate one slash-command definition."""
    issues: list[ValidationIssue] = []
    if not command.id or any(char.isspace() for char in command.id):
        issues.append(issue(CODE_INVALID_ID, "Command id must be a single token", f"{path}.id"))
    if not command.title.strip():
        issues.append(issue(CODE_EMPTY, "Command title cannot be blank", f"{path}.title"))
    if not command.category.strip():
        issues.append(issue(CODE_EMPTY, "Command category cannot be blank", f"{path}.category"))
    for name, values in (("keywords", command.keywords), ("aliases", command.aliases)):
        lowered = [value.casefold() for value in values]
        if len(set(lowered)) != len(lowered):
            issues.append(issue(CODE_INVALID_VALUE, f"Duplicate {name} entry", f"{path}.{name}"))
        if any(not value.strip() for value in values):
            issues.append(issue(CODE_EMPTY, f"{name} entries cannot be blank", f"{path}.{name}"))
    return tuple(issues)


def validate_slash_registry(
    commands: Mapping[str, SlashCommand],
) -> EditorReport:
    """Validate a slash-command registry keyed by command id."""
    issues: list[ValidationIssue] = []
    seen: set[str] = set()
    for key in sorted(commands):
        command = commands[key]
        path = f"commands.{key}"
        if command.id != key:
            issues.append(
                issue(CODE_INVALID_ID, "Registry key must match command id", f"{path}.id")
            )
        if command.id in seen:
            issues.append(issue(CODE_DUPLICATE_ID, f"Duplicate command: {command.id}", path))
        seen.add(command.id)
        issues.extend(validate_slash_command(command, path))
    return report_of(issues)


def normalize_block_attributes(
    kind: BlockKind | str,
    attributes: Mapping[str, object],
) -> dict[str, object]:
    """Keep only attributes valid for a block kind, filling defaults."""
    resolved = BlockKind.parse(kind)
    allowed = ALLOWED_ATTRIBUTES[resolved]
    normalized = default_attributes(resolved)
    for key, value in attributes.items():
        if key in allowed:
            normalized[key] = value
    return normalized


def first_code(issues: Iterable[ValidationIssue]) -> str:
    """Return the code of the first issue, or an empty string."""
    for entry in issues:
        return entry.code
    return ""
