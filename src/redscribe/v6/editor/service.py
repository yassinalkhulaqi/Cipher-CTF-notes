"""The editor service: operations, history, autosave and slash search.

:class:`EditorService` owns one working document. Every successful mutation is
pushed onto a bounded undo stack (and clears the redo stack), autosave writes
checksummed snapshots with monotonic revisions, and restore re-opens any stored
revision while keeping the history coherent. The service composes the pure
modules and adds no I/O of its own.
"""

from __future__ import annotations

from collections.abc import Iterable

from redscribe.v6.editor.diff import diff_documents
from redscribe.v6.editor.markdown import parse_markdown, render_markdown
from redscribe.v6.editor.operations import apply_operation
from redscribe.v6.editor.slash import SlashRegistry
from redscribe.v6.editor.storage import SnapshotStore
from redscribe.v6.editor.types import (
    MAX_HISTORY,
    Block,
    BlockDocument,
    BlockKind,
    BlockOperation,
    DocumentDiff,
    EditorReport,
    EditorSnapshot,
    HistoryEntry,
    OperationResult,
    SaveReceipt,
    SlashCommand,
    SlashMatch,
)
from redscribe.v6.editor.validation import validate_document


class EditorError(RuntimeError):
    """Raised when the service is asked to open an invalid document."""


class EditorService:
    """Facade over block operations, undo history and snapshot autosave."""

    def __init__(
        self,
        document: BlockDocument | None = None,
        *,
        store: SnapshotStore | None = None,
        slash: SlashRegistry | None = None,
        history_limit: int = MAX_HISTORY,
    ) -> None:
        if (
            not isinstance(history_limit, int)
            or isinstance(history_limit, bool)
            or (history_limit < 1)
        ):
            raise EditorError("history_limit must be a positive integer")
        self._document = BlockDocument() if document is None else document
        self._store = SnapshotStore() if store is None else store
        self._slash = SlashRegistry() if slash is None else slash
        self._history_limit = history_limit
        self._undo: list[HistoryEntry] = []
        self._redo: list[HistoryEntry] = []
        self._highest = max(self._document.revision, self._store_revision())
        report = validate_document(self._document)
        if not report.ok:
            raise EditorError(report.as_error("invalid_document").message)

    def _store_revision(self) -> int:
        latest = self._store.latest()
        return 0 if latest is None else latest.revision

    @property
    def document(self) -> BlockDocument:
        """Return the current working document."""
        return self._document

    @property
    def store(self) -> SnapshotStore:
        """Return the snapshot store used for autosave."""
        return self._store

    @property
    def slash(self) -> SlashRegistry:
        """Return the slash-command registry."""
        return self._slash

    @property
    def revision(self) -> int:
        """Return the working document revision."""
        return self._document.revision

    @property
    def can_undo(self) -> bool:
        """Return whether an undo entry exists."""
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        """Return whether a redo entry exists."""
        return bool(self._redo)

    def undo_depth(self) -> int:
        """Return the number of undoable steps."""
        return len(self._undo)

    def redo_depth(self) -> int:
        """Return the number of redoable steps."""
        return len(self._redo)

    def undo_labels(self) -> tuple[str, ...]:
        """Return undo labels, newest first."""
        return tuple(entry.label for entry in reversed(self._undo))

    def redo_labels(self) -> tuple[str, ...]:
        """Return redo labels, next first."""
        return tuple(entry.label for entry in reversed(self._redo))

    def _next_revision(self) -> int:
        """Return a fresh monotonic working revision."""
        self._highest += 1
        return self._highest

    def _push_undo(self, label: str) -> None:
        """Record the current document before a mutation."""
        self._undo.append(HistoryEntry(label=label, document=self._document))
        if len(self._undo) > self._history_limit:
            del self._undo[0]
        self._redo.clear()

    def load(self, document: BlockDocument) -> BlockDocument:
        """Open a document after validation, recording the previous one."""
        report = validate_document(document)
        if not report.ok:
            raise EditorError(report.as_error("invalid_document").message)
        self._push_undo("load")
        self._document = document
        self._highest = max(self._highest, document.revision)
        return self._document

    def load_markdown(self, text: str, *, title: str = "") -> BlockDocument:
        """Parse Markdown and open the resulting document."""
        return self.load(parse_markdown(text, title=title))

    def render_markdown(self) -> str:
        """Render the working document as canonical Markdown."""
        return render_markdown(self._document)

    def apply(self, operation: BlockOperation, *, label: str = "") -> OperationResult:
        """Apply one operation, recording history when it changes the document."""
        result = apply_operation(self._document, operation)
        if not result.changed or not result.ok:
            return result
        name = label or operation.kind.value
        self._push_undo(name)
        stamped = result.document.with_revision(self._next_revision())
        self._document = stamped
        return OperationResult(
            document=stamped,
            issues=result.issues,
            changed=True,
            label=name,
        )

    def apply_all(
        self,
        operations: Iterable[BlockOperation],
        *,
        label: str = "",
    ) -> OperationResult:
        """Apply operations in order, stopping at the first failure."""
        result = OperationResult(document=self._document)
        for operation in operations:
            result = self.apply(operation, label=label)
            if not result.ok:
                break
        return result

    def insert(self, index: int, block: Block) -> OperationResult:
        """Insert a block."""
        return self.apply(BlockOperation.insert(index, block))

    def split(self, block_id: str, offset: int) -> OperationResult:
        """Split a block."""
        return self.apply(BlockOperation.split(block_id, offset))

    def merge(self, block_id: str) -> OperationResult:
        """Merge a block with its successor."""
        return self.apply(BlockOperation.merge(block_id))

    def move(self, block_id: str, index: int) -> OperationResult:
        """Move a block."""
        return self.apply(BlockOperation.move(block_id, index))

    def indent(self, block_id: str, delta: int = 1) -> OperationResult:
        """Indent or outdent a list item."""
        return self.apply(BlockOperation.indent(block_id, delta))

    def transform(self, block_id: str, target: BlockKind | str) -> OperationResult:
        """Change a block's kind."""
        return self.apply(BlockOperation.transform(block_id, BlockKind.parse(target)))

    def delete(self, block_id: str) -> OperationResult:
        """Delete a block."""
        return self.apply(BlockOperation.delete(block_id))

    def set_text(self, block_id: str, text: str) -> OperationResult:
        """Replace a block's text."""
        return self.apply(BlockOperation.set_text(block_id, text))

    def undo(self) -> BlockDocument | None:
        """Undo one step and return the restored document, if any."""
        if not self._undo:
            return None
        entry = self._undo.pop()
        self._redo.append(HistoryEntry(label=entry.label, document=self._document))
        self._document = entry.document
        return self._document

    def redo(self) -> BlockDocument | None:
        """Redo one step and return the restored document, if any."""
        if not self._redo:
            return None
        entry = self._redo.pop()
        self._undo.append(HistoryEntry(label=entry.label, document=self._document))
        self._document = entry.document
        return self._document

    def clear_history(self) -> None:
        """Drop both history stacks."""
        self._undo.clear()
        self._redo.clear()

    def autosave(self, label: str = "") -> SaveReceipt:
        """Record a snapshot when the document changed since the last one."""
        latest = self._store.latest()
        if latest is not None and latest.document.checksum() == self._document.checksum():
            return SaveReceipt(
                revision=latest.revision,
                changed=False,
                label=latest.label,
                checksum=latest.checksum,
            )
        snapshot = self._store.record(self._document, label)
        self._document = snapshot.document
        self._highest = max(self._highest, snapshot.revision)
        return SaveReceipt(
            revision=snapshot.revision,
            changed=True,
            label=snapshot.label,
            checksum=snapshot.checksum,
        )

    def snapshots(self) -> tuple[EditorSnapshot, ...]:
        """Return stored snapshots in revision order."""
        return self._store.snapshots()

    def restore(self, revision: int) -> BlockDocument:
        """Restore a stored revision, recording the current document first."""
        snapshot = self._store.require(revision)
        self._push_undo(f"restore:{revision}")
        self._document = snapshot.document
        self._highest = max(self._highest, snapshot.revision)
        return self._document

    def diff_since(self, revision: int) -> DocumentDiff:
        """Diff the working document against a stored revision."""
        return diff_documents(self._store.require(revision).document, self._document)

    def diff_between(self, older: int, newer: int) -> DocumentDiff:
        """Diff two stored revisions."""
        return self._store.diff(older, newer)

    def diff_last(self) -> DocumentDiff:
        """Diff the working document against the most recent snapshot."""
        latest = self._store.latest()
        if latest is None:
            return DocumentDiff()
        return diff_documents(latest.document, self._document)

    def slash_search(
        self,
        prefix: str,
        *,
        category: str | None = None,
        limit: int = 12,
    ) -> tuple[SlashMatch, ...]:
        """Search the slash-command registry."""
        return self._slash.search(prefix, category=category, limit=limit)

    def slash_command(self, command_id: str) -> SlashCommand | None:
        """Return a slash command by id."""
        return self._slash.get(command_id)

    def validate(self) -> EditorReport:
        """Validate the document, snapshot history and slash registry."""
        report = validate_document(self._document)
        return report.merge(self._store.verify()).merge(self._slash.validate())

    def health(self) -> dict[str, object]:
        """Return a deterministic health report for the editor."""
        return {
            "blocks": len(self._document.blocks),
            "revision": self._document.revision,
            "snapshots": len(self._store),
            "slash_commands": len(self._slash),
            "undo_depth": len(self._undo),
            "redo_depth": len(self._redo),
            "checksum": self._document.checksum(),
            "valid": self.validate().ok,
        }

    def state(self) -> dict[str, object]:
        """Return the full editor state as a JSON-safe mapping."""
        return {
            "document": self._document.as_dict(),
            "revision": self._document.revision,
            "can_undo": self.can_undo,
            "can_redo": self.can_redo,
            "undo_labels": list(self.undo_labels()),
            "redo_labels": list(self.redo_labels()),
            "snapshots": [snapshot.revision for snapshot in self.snapshots()],
        }

    def snapshot_state(self) -> dict[str, object]:
        """Return the working document serialized for transport."""
        return self._document.as_dict()
