"""Block-level alignment and diffing between two editor documents.

The aligner runs a longest-common-subsequence match over block identifiers
using the standard library's :class:`difflib.SequenceMatcher`. Identifiers that
survive but change position are reported as moves, identical identifiers with
edited content are reported as changes, and the rest become additions or
removals. The result is deterministic and ordered like a unified diff.
"""

from __future__ import annotations

import difflib
from collections.abc import Sequence

from redscribe.v6.editor.types import (
    Block,
    BlockChange,
    BlockDocument,
    ChangeKind,
    DocumentDiff,
    canonical_json,
)


def changed_fields(before: Block, after: Block) -> tuple[str, ...]:
    """Return the block fields that differ between two blocks."""
    fields: list[str] = []
    if before.kind is not after.kind:
        fields.append("kind")
    if before.inlines != after.inlines:
        fields.append("inlines")
    if before.literal != after.literal:
        fields.append("literal")
    if canonical_json(dict(before.attributes)) != canonical_json(dict(after.attributes)):
        fields.append("attributes")
    return tuple(fields)


def _equal_changes(
    before: BlockDocument,
    after: BlockDocument,
    old_start: int,
    new_start: int,
    length: int,
) -> list[BlockChange]:
    """Compare aligned blocks and report content changes."""
    changes: list[BlockChange] = []
    for step in range(length):
        old = before.blocks[old_start + step]
        new = after.blocks[new_start + step]
        fields = changed_fields(old, new)
        if fields:
            changes.append(BlockChange.changed(old, new, new_start + step, fields))
    return changes


def _replace_changes(
    before: BlockDocument,
    after: BlockDocument,
    old_start: int,
    old_end: int,
    new_start: int,
    new_end: int,
) -> list[BlockChange]:
    """Classify a replaced range into removals, moves and additions."""
    changes: list[BlockChange] = []
    old_range = range(old_start, old_end)
    new_range = range(new_start, new_end)
    old_positions = {before.blocks[index].id: index for index in old_range}
    new_ids = {after.blocks[index].id for index in new_range}
    for index in old_range:
        block = before.blocks[index]
        if block.id not in new_ids:
            changes.append(BlockChange.removed(block, index))
    for position in new_range:
        block = after.blocks[position]
        old_index = old_positions.get(block.id)
        if old_index is None:
            changes.append(BlockChange.added(block, position))
        else:
            changes.append(BlockChange.moved(block, old_index, position))
    return changes


def _fold_moves(changes: Sequence[BlockChange]) -> list[BlockChange]:
    """Pair an addition and a removal of the same id into one move."""
    removed = {change.block_id: change for change in changes if change.kind is ChangeKind.REMOVED}
    added = {change.block_id for change in changes if change.kind is ChangeKind.ADDED}
    paired = added & set(removed)
    if not paired:
        return list(changes)
    folded: list[BlockChange] = []
    for change in changes:
        if change.block_id in paired and change.kind is ChangeKind.REMOVED:
            continue
        if change.block_id in paired and change.kind is ChangeKind.ADDED:
            previous = removed[change.block_id]
            block = change.after
            if block is not None:
                folded.append(BlockChange.moved(block, previous.before_index, change.after_index))
            continue
        folded.append(change)
    return folded


def diff_documents(before: BlockDocument, after: BlockDocument) -> DocumentDiff:
    """Align two documents and return their ordered block differences."""
    if not isinstance(before, BlockDocument) or not isinstance(after, BlockDocument):
        raise TypeError("diff_documents requires two BlockDocument values")
    matcher = difflib.SequenceMatcher(
        a=[block.id for block in before.blocks],
        b=[block.id for block in after.blocks],
        autojunk=False,
    )
    changes: list[BlockChange] = []
    for tag, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        if tag == "equal":
            changes.extend(_equal_changes(before, after, old_start, new_start, old_end - old_start))
        elif tag == "delete":
            for index in range(old_start, old_end):
                changes.append(BlockChange.removed(before.blocks[index], index))
        elif tag == "insert":
            for index in range(new_start, new_end):
                changes.append(BlockChange.added(after.blocks[index], index))
        elif tag == "replace":
            changes.extend(_replace_changes(before, after, old_start, old_end, new_start, new_end))
    return DocumentDiff(changes=tuple(_fold_moves(changes)))


def changed_block_ids(diff: DocumentDiff) -> tuple[str, ...]:
    """Return the identifiers touched by a diff in order."""
    return tuple(change.block_id for change in diff.changes)


def added_blocks(diff: DocumentDiff) -> tuple[Block, ...]:
    """Return blocks present only in the newer document."""
    return tuple(change.after for change in diff.of(ChangeKind.ADDED) if change.after is not None)


def removed_blocks(diff: DocumentDiff) -> tuple[Block, ...]:
    """Return blocks present only in the older document."""
    return tuple(
        change.before for change in diff.of(ChangeKind.REMOVED) if change.before is not None
    )


def changed_blocks(diff: DocumentDiff) -> tuple[BlockChange, ...]:
    """Return content changes (not adds, removes or moves)."""
    return diff.of(ChangeKind.CHANGED)


def moved_blocks(diff: DocumentDiff) -> tuple[BlockChange, ...]:
    """Return pure position changes."""
    return diff.of(ChangeKind.MOVED)


def diff_is_empty(diff: DocumentDiff) -> bool:
    """Return whether two documents are equivalent."""
    return diff.is_empty


def change_at(diff: DocumentDiff, block_id: str) -> BlockChange | None:
    """Return the first change touching a block id."""
    for change in diff.changes:
        if change.block_id == block_id:
            return change
    return None


def summarize_changes(changes: Sequence[BlockChange]) -> str:
    """Summarize an arbitrary change sequence."""
    return DocumentDiff(changes=tuple(_fold_moves(changes))).summary()
