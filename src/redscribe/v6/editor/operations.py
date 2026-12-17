"""Declarative block operations with structural validation.

Every operation is a plain value (:class:`BlockOperation`) and every application
returns an :class:`OperationResult` carrying the new document plus any issues.
The engine never mutates its input and never raises for user-level mistakes:
unknown blocks, unsupported merges or non-list indentation become structured
issues while the document is returned unchanged.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from redscribe.v6.editor.inline import tokenize_inline
from redscribe.v6.editor.types import (
    MAX_INDENT,
    Block,
    BlockDocument,
    BlockKind,
    BlockOperation,
    Inline,
    OperationKind,
    OperationResult,
    ValidationIssue,
    clamp,
    default_attributes,
    next_block_id,
    plain_text,
)
from redscribe.v6.editor.validation import (
    CODE_INVALID_OPERATION,
    issue,
    normalize_block_attributes,
    validate_operation,
)

CODE_UNSUPPORTED = "unsupported_operation"
CODE_MISSING_BLOCK = "missing_block"


def _unchanged(document: BlockDocument, issues: Iterable[ValidationIssue]) -> OperationResult:
    """Return an unchanged result carrying issues."""
    return OperationResult(document=document, issues=tuple(issues), changed=False)


def _changed(document: BlockDocument, label: str) -> OperationResult:
    """Return a changed result with an incremented revision."""
    return OperationResult(
        document=document.with_revision(document.revision + 1),
        changed=True,
        label=label,
    )


def _replace(blocks: Sequence[Block], index: int, block: Block) -> tuple[Block, ...]:
    """Return a block tuple with one position replaced."""
    values = list(blocks)
    values[index] = block
    return tuple(values)


def _text_lines(block: Block) -> tuple[str, ...]:
    """Return the block content as plain lines for kind conversions."""
    if block.kind is BlockKind.CODE:
        return tuple(block.literal.split("\n")) if block.literal else ()
    if block.kind is BlockKind.TABLE:
        rows = block.attribute("rows", ())
        lines = [" ".join(str(cell) for cell in block.attribute("columns", ()))]
        for row in rows:
            lines.append(" ".join(str(cell) for cell in row))
        return tuple(lines)
    text = plain_text(block.inlines)
    return tuple(text.split("\n")) if text else ()


def convert_block(
    block: Block,
    target: BlockKind,
    attributes: Mapping[str, object] | None = None,
) -> Block:
    """Convert a block to another kind, mapping its content where possible."""
    if target is block.kind and not attributes:
        return block
    lines = _text_lines(block)
    joined = "\n".join(lines)
    merged = dict(block.attributes)
    if attributes:
        merged.update(attributes)
    if target is BlockKind.CODE:
        return Block(
            id=block.id,
            kind=target,
            literal=joined,
            attributes=normalize_block_attributes(target, merged),
        )
    if target is BlockKind.TABLE:
        rows = tuple((line,) for line in lines if line)
        return Block(
            id=block.id,
            kind=target,
            attributes={"columns": ("Text",), "rows": rows},
        )
    if target is BlockKind.DIVIDER:
        return Block(id=block.id, kind=target)
    inlines: tuple[Inline, ...] = ()
    if target.is_rich and joined:
        inlines = tokenize_inline(joined.replace("\n", " ").strip())
    return Block(
        id=block.id,
        kind=target,
        inlines=inlines,
        attributes=normalize_block_attributes(target, merged),
    )


def _insert(document: BlockDocument, operation: BlockOperation) -> OperationResult:
    """Insert a block at a clamped index."""
    block = operation.block
    if block is None:
        return _unchanged(document, [issue(CODE_INVALID_OPERATION, "Insert requires a block")])
    index = (
        len(document.blocks)
        if operation.index < 0
        else clamp(operation.index, 0, len(document.blocks))
    )
    blocks = list(document.blocks)
    blocks.insert(index, block)
    return _changed(document.with_blocks(blocks), operation.kind.value)


def _split(document: BlockDocument, operation: BlockOperation) -> OperationResult:
    """Split a block into two at an inline (or character) offset."""
    index = document.index_of(operation.block_id)
    if index < 0:
        return _unchanged(document, [issue(CODE_MISSING_BLOCK, "Unknown block", "block_id")])
    block = document.blocks[index]
    if block.kind in (BlockKind.TABLE, BlockKind.DIVIDER):
        return _unchanged(
            document,
            [issue(CODE_UNSUPPORTED, f"Cannot split a {block.kind.value} block", "block_id")],
        )
    new_id = next_block_id(document)
    if block.kind is BlockKind.CODE:
        offset = clamp(operation.offset, 0, len(block.literal))
        left = block.with_literal(block.literal[:offset])
        right = Block(
            id=new_id,
            kind=block.kind,
            literal=block.literal[offset:],
            attributes=block.attributes,
        )
    else:
        offset = clamp(operation.offset, 0, len(block.inlines))
        left = block.with_inlines(block.inlines[:offset])
        right = Block(
            id=new_id,
            kind=block.kind,
            inlines=block.inlines[offset:],
            attributes=block.attributes,
        )
    blocks = list(document.blocks)
    blocks[index] = left
    blocks.insert(index + 1, right)
    return _changed(document.with_blocks(blocks), operation.kind.value)


def _merge(document: BlockDocument, operation: BlockOperation) -> OperationResult:
    """Merge a block with the block that follows it."""
    index = document.index_of(operation.block_id)
    if index < 0:
        return _unchanged(document, [issue(CODE_MISSING_BLOCK, "Unknown block", "block_id")])
    if index + 1 >= len(document.blocks):
        return _unchanged(
            document,
            [issue(CODE_INVALID_OPERATION, "No following block to merge", "block_id")],
        )
    left = document.blocks[index]
    right = document.blocks[index + 1]
    if left.kind.is_rich and right.kind.is_rich:
        merged = left.with_inlines(left.inlines + right.inlines)
    elif left.kind is BlockKind.CODE and right.kind is BlockKind.CODE:
        if not left.literal:
            literal = right.literal
        elif not right.literal:
            literal = left.literal
        else:
            literal = f"{left.literal}\n{right.literal}"
        merged = left.with_literal(literal)
    else:
        return _unchanged(
            document,
            [
                issue(
                    CODE_UNSUPPORTED,
                    f"Cannot merge {left.kind.value} with {right.kind.value}",
                    "block_id",
                )
            ],
        )
    blocks = list(document.blocks)
    blocks[index] = merged
    del blocks[index + 1]
    return _changed(document.with_blocks(blocks), operation.kind.value)


def _move(document: BlockDocument, operation: BlockOperation) -> OperationResult:
    """Move a block to a final index."""
    index = document.index_of(operation.block_id)
    if index < 0:
        return _unchanged(document, [issue(CODE_MISSING_BLOCK, "Unknown block", "block_id")])
    target = clamp(operation.index, 0, len(document.blocks) - 1)
    if target == index:
        return _unchanged(document, [])
    blocks = list(document.blocks)
    block = blocks.pop(index)
    blocks.insert(target, block)
    return _changed(document.with_blocks(blocks), operation.kind.value)


def _indent(document: BlockDocument, operation: BlockOperation) -> OperationResult:
    """Adjust the indentation of a list item."""
    index = document.index_of(operation.block_id)
    if index < 0:
        return _unchanged(document, [issue(CODE_MISSING_BLOCK, "Unknown block", "block_id")])
    block = document.blocks[index]
    if block.kind is not BlockKind.LIST_ITEM:
        return _unchanged(
            document,
            [issue(CODE_UNSUPPORTED, "Only list items can be indented", "block_id")],
        )
    step = max(1, operation.offset)
    current = int(block.attribute("indent", 0))
    delta = step if operation.kind is OperationKind.INDENT else -step
    target = clamp(current + delta, 0, MAX_INDENT)
    if target == current:
        return _unchanged(document, [])
    updated = block.with_attributes({"indent": target})
    return _changed(
        document.with_blocks(_replace(document.blocks, index, updated)),
        operation.kind.value,
    )


def _transform(document: BlockDocument, operation: BlockOperation) -> OperationResult:
    """Change a block's kind while preserving convertible content."""
    index = document.index_of(operation.block_id)
    if index < 0:
        return _unchanged(document, [issue(CODE_MISSING_BLOCK, "Unknown block", "block_id")])
    target = operation.target_kind
    if target is None:
        return _unchanged(
            document, [issue(CODE_INVALID_OPERATION, "Transform requires a target kind")]
        )
    block = document.blocks[index]
    if target is block.kind:
        return _unchanged(document, [])
    converted = convert_block(block, target)
    return _changed(
        document.with_blocks(_replace(document.blocks, index, converted)),
        operation.kind.value,
    )


def _delete(document: BlockDocument, operation: BlockOperation) -> OperationResult:
    """Delete a block, keeping the document non-empty."""
    index = document.index_of(operation.block_id)
    if index < 0:
        return _unchanged(document, [issue(CODE_MISSING_BLOCK, "Unknown block", "block_id")])
    if len(document.blocks) == 1:
        replacement = Block(
            id=next_block_id(document),
            kind=BlockKind.PARAGRAPH,
            attributes=default_attributes(BlockKind.PARAGRAPH),
        )
        return _changed(document.with_blocks((replacement,)), operation.kind.value)
    blocks = list(document.blocks)
    del blocks[index]
    return _changed(document.with_blocks(blocks), operation.kind.value)


def _set_text(document: BlockDocument, operation: BlockOperation) -> OperationResult:
    """Replace a block's text content."""
    index = document.index_of(operation.block_id)
    if index < 0:
        return _unchanged(document, [issue(CODE_MISSING_BLOCK, "Unknown block", "block_id")])
    block = document.blocks[index]
    if block.kind is BlockKind.CODE:
        if block.literal == operation.text:
            return _unchanged(document, [])
        updated = block.with_literal(operation.text)
    elif block.kind.is_rich:
        inlines = tokenize_inline(operation.text)
        if inlines == block.inlines:
            return _unchanged(document, [])
        updated = block.with_inlines(inlines)
    else:
        return _unchanged(
            document,
            [
                issue(
                    CODE_UNSUPPORTED,
                    f"Cannot set text on a {block.kind.value} block",
                    "block_id",
                )
            ],
        )
    return _changed(
        document.with_blocks(_replace(document.blocks, index, updated)),
        operation.kind.value,
    )


_DISPATCH = {
    OperationKind.INSERT: _insert,
    OperationKind.SPLIT: _split,
    OperationKind.MERGE: _merge,
    OperationKind.MOVE: _move,
    OperationKind.INDENT: _indent,
    OperationKind.OUTDENT: _indent,
    OperationKind.TRANSFORM: _transform,
    OperationKind.DELETE: _delete,
    OperationKind.SET_TEXT: _set_text,
}


def apply_operation(document: BlockDocument, operation: BlockOperation) -> OperationResult:
    """Apply one operation, returning the new document and any issues."""
    if not isinstance(document, BlockDocument):
        raise TypeError("document must be a BlockDocument")
    if not isinstance(operation, BlockOperation):
        raise TypeError("operation must be a BlockOperation")
    report = validate_operation(operation, document)
    if not report.ok:
        return _unchanged(document, report.issues)
    handler = _DISPATCH[operation.kind]
    return handler(document, operation)


def apply_operations(
    document: BlockDocument,
    operations: Iterable[BlockOperation],
) -> OperationResult:
    """Fold a sequence of operations, stopping at the first failure."""
    current = OperationResult(document=document, changed=False)
    for operation in operations:
        result = apply_operation(current.document, operation)
        current = OperationResult(
            document=result.document,
            issues=current.issues + result.issues,
            changed=current.changed or result.changed,
            label=result.label or current.label,
        )
        if not result.ok:
            break
    return current


def insert_block(document: BlockDocument, block: Block, index: int = -1) -> OperationResult:
    """Convenience wrapper for an insert operation."""
    return apply_operation(document, BlockOperation.insert(index, block))


def split_block(document: BlockDocument, block_id: str, offset: int) -> OperationResult:
    """Convenience wrapper for a split operation."""
    return apply_operation(document, BlockOperation.split(block_id, offset))


def merge_blocks(document: BlockDocument, block_id: str) -> OperationResult:
    """Convenience wrapper for a merge operation."""
    return apply_operation(document, BlockOperation.merge(block_id))


def move_block(document: BlockDocument, block_id: str, index: int) -> OperationResult:
    """Convenience wrapper for a move operation."""
    return apply_operation(document, BlockOperation.move(block_id, index))


def transform_block(
    document: BlockDocument,
    block_id: str,
    target: BlockKind,
) -> OperationResult:
    """Convenience wrapper for a transform operation."""
    return apply_operation(document, BlockOperation.transform(block_id, target))


def delete_block(document: BlockDocument, block_id: str) -> OperationResult:
    """Convenience wrapper for a delete operation."""
    return apply_operation(document, BlockOperation.delete(block_id))
