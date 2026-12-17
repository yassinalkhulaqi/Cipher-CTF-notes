"""Immutable block model for the v6 editor engine.

The editor is a pure document engine: a document is an ordered tuple of blocks,
each block carries inline rich text (or raw literal text for code), and every
value object is a frozen slotted dataclass. Nothing in this package reads the
clock, generates random identifiers or performs I/O, so documents, snapshots
and diffs are fully reproducible.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from types import MappingProxyType
from typing import Any, TypeVar

T = TypeVar("T")

API_VERSION = "6.0"
EDITOR_SCHEMA = "editor.v1"

MAX_BLOCKS = 2000
MAX_BLOCK_ID = 64
MAX_INLINE_DEPTH = 8
MAX_INLINE_CHILDREN = 512
MAX_INDENT = 8
MAX_TABLE_COLUMNS = 12
MAX_TABLE_ROWS = 200
MAX_CODE_LENGTH = 100_000
MAX_TITLE_LENGTH = 200
MAX_HISTORY = 100
MAX_SNAPSHOTS = 200
MAX_LABEL_LENGTH = 80

_BLOCK_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
_LANGUAGE = re.compile(r"^[A-Za-z0-9_+.-]{0,32}$")


def canonical_json(value: object) -> str:
    """Serialize a value deterministically for checksums and ETags."""
    return json.dumps(
        render_value(value),
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def render_value(value: object) -> object:
    """Convert dataclasses, enums, mappings and tuples into JSON-native values."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): render_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [render_value(item) for item in value]
    if hasattr(value, "as_dict"):
        rendered = value.as_dict()
        return render_value(rendered)
    return value


def checksum(value: object) -> str:
    """Return a SHA-256 checksum of the canonical JSON form of a value."""
    import hashlib

    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def clamp(value: int, low: int, high: int) -> int:
    """Clamp an integer into an inclusive range."""
    return max(low, min(high, value))


def as_int(value: object, default: int = 0) -> int:
    """Coerce a JSON value into an integer, falling back on a default."""
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return default
    return default


def parse_block_id(raw: str) -> str:
    """Validate a block identifier and return it unchanged."""
    if not isinstance(raw, str) or not _BLOCK_ID.match(raw):
        raise ValueError(f"Invalid block id: {raw!r}")
    return raw


class BlockKind(str, Enum):
    """The block types understood by the editor."""

    PARAGRAPH = "paragraph"
    HEADING = "heading"
    LIST_ITEM = "list_item"
    CODE = "code"
    QUOTE = "quote"
    TABLE = "table"
    DIVIDER = "divider"
    CALLOUT = "callout"

    @classmethod
    def parse(cls, value: BlockKind | str) -> BlockKind:
        """Parse a block kind from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold().replace("-", "_").replace(" ", "_")
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown block kind: {value}")

    @property
    def is_rich(self) -> bool:
        """Return whether the block stores inline rich text."""
        return self in _RICH_KINDS

    @property
    def is_textual(self) -> bool:
        """Return whether the block carries editable text of any form."""
        return self.is_rich or self is BlockKind.CODE

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class InlineKind(str, Enum):
    """Inline token types produced by the shared tokenizer."""

    TEXT = "text"
    BOLD = "bold"
    ITALIC = "italic"
    CODE = "code"
    LINK = "link"
    STRIKETHROUGH = "strikethrough"

    @classmethod
    def parse(cls, value: InlineKind | str) -> InlineKind:
        """Parse an inline kind from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown inline kind: {value}")

    @property
    def is_mark(self) -> bool:
        """Return whether the token wraps children instead of text."""
        return self in (InlineKind.BOLD, InlineKind.ITALIC, InlineKind.STRIKETHROUGH)

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class CalloutTone(str, Enum):
    """Tone of a callout block, matching the GitHub alert vocabulary."""

    NOTE = "note"
    TIP = "tip"
    IMPORTANT = "important"
    WARNING = "warning"
    CAUTION = "caution"

    @classmethod
    def parse(cls, value: CalloutTone | str) -> CalloutTone:
        """Parse a callout tone from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown callout tone: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class OperationKind(str, Enum):
    """Block editing operations understood by the operation engine."""

    INSERT = "insert"
    SPLIT = "split"
    MERGE = "merge"
    MOVE = "move"
    INDENT = "indent"
    OUTDENT = "outdent"
    TRANSFORM = "transform"
    DELETE = "delete"
    SET_TEXT = "set_text"

    @classmethod
    def parse(cls, value: OperationKind | str) -> OperationKind:
        """Parse an operation kind from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold().replace("-", "_").replace(" ", "_")
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown operation kind: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class ChangeKind(str, Enum):
    """Classification of one block-level difference."""

    ADDED = "added"
    REMOVED = "removed"
    CHANGED = "changed"
    MOVED = "moved"

    @classmethod
    def parse(cls, value: ChangeKind | str) -> ChangeKind:
        """Parse a change kind from an enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown change kind: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


_RICH_KINDS: frozenset[BlockKind] = frozenset(
    {
        BlockKind.PARAGRAPH,
        BlockKind.HEADING,
        BlockKind.LIST_ITEM,
        BlockKind.QUOTE,
        BlockKind.CALLOUT,
    }
)

DEFAULT_ATTRIBUTES: Mapping[BlockKind, Mapping[str, object]] = {
    BlockKind.PARAGRAPH: {},
    BlockKind.HEADING: {"level": 1},
    BlockKind.LIST_ITEM: {"ordered": False, "checked": None, "indent": 0},
    BlockKind.CODE: {"language": ""},
    BlockKind.QUOTE: {},
    BlockKind.TABLE: {"columns": (), "rows": ()},
    BlockKind.DIVIDER: {},
    BlockKind.CALLOUT: {"tone": "note"},
}

ALLOWED_ATTRIBUTES: Mapping[BlockKind, frozenset[str]] = {
    BlockKind.PARAGRAPH: frozenset(),
    BlockKind.HEADING: frozenset({"level"}),
    BlockKind.LIST_ITEM: frozenset({"ordered", "checked", "indent"}),
    BlockKind.CODE: frozenset({"language"}),
    BlockKind.QUOTE: frozenset(),
    BlockKind.TABLE: frozenset({"columns", "rows"}),
    BlockKind.DIVIDER: frozenset(),
    BlockKind.CALLOUT: frozenset({"tone"}),
}


def default_attributes(kind: BlockKind | str) -> dict[str, object]:
    """Return a fresh copy of the default attributes for a block kind."""
    resolved = BlockKind.parse(kind)
    return dict(DEFAULT_ATTRIBUTES[resolved])


def _freeze_attribute(value: object) -> object:
    """Freeze one attribute value into an immutable JSON-safe form."""
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_attribute(item) for item in value)
    raise ValueError(f"Unsupported attribute value: {type(value).__name__}")


def freeze_attributes(attributes: Mapping[str, object]) -> Mapping[str, object]:
    """Validate and freeze an attribute mapping into a read-only view."""
    if not isinstance(attributes, Mapping):
        raise ValueError("Attributes must be a mapping")
    frozen: dict[str, object] = {}
    for key, value in attributes.items():
        if not isinstance(key, str) or not key:
            raise ValueError("Attribute keys must be non-empty strings")
        frozen[key] = _freeze_attribute(value)
    return MappingProxyType(frozen)


@dataclass(frozen=True, slots=True)
class Inline:
    """One inline token: literal text, a mark wrapping children, or a link."""

    kind: InlineKind
    text: str = ""
    href: str = ""
    children: tuple[Inline, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", InlineKind.parse(self.kind))
        object.__setattr__(self, "children", tuple(self.children))
        if not isinstance(self.text, str):
            raise ValueError("Inline text must be a string")
        if not isinstance(self.href, str):
            raise ValueError("Inline href must be a string")
        if self.kind in (InlineKind.TEXT, InlineKind.CODE):
            if not self.text:
                raise ValueError("Text and code tokens require text")
            if self.children:
                raise ValueError("Text and code tokens cannot have children")
            if self.href:
                raise ValueError("Only link tokens carry an href")
            return
        if self.kind is InlineKind.LINK:
            if not self.href:
                raise ValueError("Link tokens require an href")
            if not self.children and not self.text:
                raise ValueError("Link tokens require text or children")
            return
        if not self.children:
            raise ValueError("Mark tokens require children")
        if self.text or self.href:
            raise ValueError("Mark tokens cannot carry text or href")

    @classmethod
    def text_token(cls, text: str) -> Inline:
        """Build a plain text token."""
        return cls(kind=InlineKind.TEXT, text=text)

    @classmethod
    def code(cls, text: str) -> Inline:
        """Build an inline code token."""
        return cls(kind=InlineKind.CODE, text=text)

    @classmethod
    def link(cls, href: str, children: Sequence[Inline]) -> Inline:
        """Build a link token around child tokens."""
        return cls(kind=InlineKind.LINK, href=href, children=tuple(children))

    @classmethod
    def mark(cls, kind: InlineKind | str, children: Sequence[Inline]) -> Inline:
        """Build an emphasis token around child tokens."""
        return cls(kind=InlineKind.parse(kind), children=tuple(children))

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> Inline:
        """Rebuild a token from its JSON-safe representation."""
        children = raw.get("children", ())
        if isinstance(children, str) or not isinstance(children, Sequence):
            children = ()
        return cls(
            kind=InlineKind.parse(str(raw.get("kind", ""))),
            text=str(raw.get("text", "")),
            href=str(raw.get("href", "")),
            children=tuple(
                Inline.from_dict(item) for item in children if isinstance(item, Mapping)
            ),
        )

    @property
    def is_leaf(self) -> bool:
        """Return whether the token has no children."""
        return not self.children

    def plain_text(self) -> str:
        """Return the readable text of this token and its descendants."""
        if self.children:
            return "".join(child.plain_text() for child in self.children)
        return self.text

    def depth(self) -> int:
        """Return the nesting depth of the token tree."""
        if not self.children:
            return 1
        return 1 + max(child.depth() for child in self.children)

    def descendants(self) -> tuple[Inline, ...]:
        """Return every descendant token in document order."""
        found: list[Inline] = []
        for child in self.children:
            found.append(child)
            found.extend(child.descendants())
        return tuple(found)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        payload: dict[str, object] = {"kind": self.kind.value}
        if self.text:
            payload["text"] = self.text
        if self.href:
            payload["href"] = self.href
        if self.children:
            payload["children"] = [child.as_dict() for child in self.children]
        return payload


def plain_text(tokens: Iterable[Inline]) -> str:
    """Flatten inline tokens into readable text."""
    return "".join(token.plain_text() for token in tokens)


def text_token(text: str) -> Inline:
    """Build a plain text token."""
    return Inline.text_token(text)


@dataclass(frozen=True, slots=True)
class Block:
    """One editable block with an id, a kind, content and attributes."""

    id: str
    kind: BlockKind
    inlines: tuple[Inline, ...] = ()
    literal: str = ""
    attributes: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", parse_block_id(self.id))
        object.__setattr__(self, "kind", BlockKind.parse(self.kind))
        object.__setattr__(self, "inlines", tuple(self.inlines))
        if not isinstance(self.literal, str):
            raise ValueError("Block literal must be a string")
        if len(self.literal) > MAX_CODE_LENGTH:
            raise ValueError(f"Block literal exceeds {MAX_CODE_LENGTH} characters")
        object.__setattr__(self, "attributes", freeze_attributes(self.attributes))

    @classmethod
    def paragraph(cls, block_id: str, text: str = "") -> Block:
        """Build a paragraph block from plain text."""
        inlines = () if not text else (Inline.text_token(text),)
        return cls(id=block_id, kind=BlockKind.PARAGRAPH, inlines=inlines)

    @classmethod
    def heading(cls, block_id: str, text: str, level: int = 1) -> Block:
        """Build a heading block at a clamped level."""
        return cls(
            id=block_id,
            kind=BlockKind.HEADING,
            inlines=() if not text else (Inline.text_token(text),),
            attributes={"level": clamp(int(level), 1, 6)},
        )

    @classmethod
    def code(cls, block_id: str, literal: str, language: str = "") -> Block:
        """Build a fenced code block."""
        return cls(
            id=block_id,
            kind=BlockKind.CODE,
            literal=literal,
            attributes={"language": language},
        )

    @classmethod
    def divider(cls, block_id: str) -> Block:
        """Build a horizontal divider block."""
        return cls(id=block_id, kind=BlockKind.DIVIDER)

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> Block:
        """Rebuild a block from its JSON-safe representation."""
        raw_inlines = raw.get("inlines", ())
        if isinstance(raw_inlines, str) or not isinstance(raw_inlines, Sequence):
            raw_inlines = ()
        attributes = raw.get("attributes", {})
        return cls(
            id=str(raw.get("id", "")),
            kind=BlockKind.parse(str(raw.get("kind", ""))),
            inlines=tuple(
                Inline.from_dict(item) for item in raw_inlines if isinstance(item, Mapping)
            ),
            literal=str(raw.get("literal", "")),
            attributes=freeze_attributes(attributes if isinstance(attributes, Mapping) else {}),
        )

    @property
    def text(self) -> str:
        """Return the readable text of the block."""
        if self.kind is BlockKind.CODE:
            return self.literal
        if self.kind is BlockKind.TABLE:
            columns = self.attribute("columns", ())
            rows = self.attribute("rows", ())
            cells = [str(cell) for cell in columns]
            for row in rows:
                cells.extend(str(cell) for cell in row)
            return " ".join(cells)
        return plain_text(self.inlines)

    @property
    def is_empty(self) -> bool:
        """Return whether the block carries no content."""
        if self.kind in (BlockKind.DIVIDER, BlockKind.CALLOUT):
            return False
        if self.kind is BlockKind.TABLE:
            return not self.attribute("columns", ())
        return not self.inlines and not self.literal

    def attribute(self, name: str, default: Any = None) -> Any:
        """Return one attribute value or a default."""
        return self.attributes.get(name, default)

    def with_inlines(self, inlines: Sequence[Inline]) -> Block:
        """Return a copy with new inline content."""
        return Block(
            id=self.id,
            kind=self.kind,
            inlines=tuple(inlines),
            literal=self.literal,
            attributes=self.attributes,
        )

    def with_literal(self, literal: str) -> Block:
        """Return a copy with new literal content."""
        return Block(
            id=self.id,
            kind=self.kind,
            inlines=self.inlines,
            literal=literal,
            attributes=self.attributes,
        )

    def with_attributes(self, updates: Mapping[str, object]) -> Block:
        """Return a copy with merged attributes."""
        merged = dict(self.attributes)
        merged.update(updates)
        return Block(
            id=self.id,
            kind=self.kind,
            inlines=self.inlines,
            literal=self.literal,
            attributes=merged,
        )

    def with_kind(self, kind: BlockKind | str) -> Block:
        """Return a copy retyped with default attributes for the new kind."""
        resolved = BlockKind.parse(kind)
        return Block(
            id=self.id,
            kind=resolved,
            inlines=self.inlines,
            literal=self.literal,
            attributes=default_attributes(resolved),
        )

    def renamed(self, block_id: str) -> Block:
        """Return a copy under a new identifier."""
        return Block(
            id=block_id,
            kind=self.kind,
            inlines=self.inlines,
            literal=self.literal,
            attributes=self.attributes,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "kind": self.kind.value,
            "inlines": [token.as_dict() for token in self.inlines],
            "literal": self.literal,
            "attributes": render_value(dict(self.attributes)),
        }


def next_block_id(document: BlockDocument, prefix: str = "b") -> str:
    """Return the next deterministic block identifier for a document."""
    pattern = re.compile(rf"^{re.escape(prefix)}(\d+)$")
    highest = 0
    for block in document.blocks:
        match = pattern.match(block.id)
        if match:
            highest = max(highest, int(match.group(1)))
    return f"{prefix}{highest + 1}"


@dataclass(frozen=True, slots=True)
class BlockDocument:
    """An ordered, immutable sequence of blocks with a title and revision."""

    blocks: tuple[Block, ...] = ()
    title: str = ""
    revision: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "blocks", tuple(self.blocks))
        if not isinstance(self.title, str):
            raise ValueError("Document title must be a string")
        if len(self.title) > MAX_TITLE_LENGTH:
            raise ValueError(f"Document title exceeds {MAX_TITLE_LENGTH} characters")
        if not isinstance(self.revision, int) or isinstance(self.revision, bool):
            raise ValueError("Document revision must be an integer")
        if self.revision < 0:
            raise ValueError("Document revision cannot be negative")

    @classmethod
    def of(cls, blocks: Iterable[Block], title: str = "", revision: int = 0) -> BlockDocument:
        """Build a document from an iterable of blocks."""
        return cls(blocks=tuple(blocks), title=title, revision=revision)

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> BlockDocument:
        """Rebuild a document from its JSON-safe representation."""
        raw_blocks = raw.get("blocks", ())
        if isinstance(raw_blocks, str) or not isinstance(raw_blocks, Sequence):
            raw_blocks = ()
        return cls(
            blocks=tuple(Block.from_dict(item) for item in raw_blocks if isinstance(item, Mapping)),
            title=str(raw.get("title", "")),
            revision=as_int(raw.get("revision", 0)),
        )

    def block(self, block_id: str) -> Block | None:
        """Return a block by identifier."""
        for block in self.blocks:
            if block.id == block_id:
                return block
        return None

    def require(self, block_id: str) -> Block:
        """Return a block by identifier or raise ``KeyError``."""
        found = self.block(block_id)
        if found is None:
            raise KeyError(f"Unknown block: {block_id}")
        return found

    def index_of(self, block_id: str) -> int:
        """Return a block position or ``-1`` when absent."""
        for position, block in enumerate(self.blocks):
            if block.id == block_id:
                return position
        return -1

    def with_blocks(self, blocks: Sequence[Block], revision: int | None = None) -> BlockDocument:
        """Return a copy with new blocks and an optional revision."""
        return BlockDocument(
            blocks=tuple(blocks),
            title=self.title,
            revision=self.revision if revision is None else revision,
        )

    def with_revision(self, revision: int) -> BlockDocument:
        """Return a copy stamped with a revision."""
        return BlockDocument(blocks=self.blocks, title=self.title, revision=revision)

    def with_title(self, title: str) -> BlockDocument:
        """Return a copy with a new title."""
        return BlockDocument(blocks=self.blocks, title=title, revision=self.revision)

    def ids(self) -> tuple[str, ...]:
        """Return block identifiers in document order."""
        return tuple(block.id for block in self.blocks)

    def checksum(self) -> str:
        """Return a deterministic checksum of the document content."""
        return checksum(
            {
                "schema": EDITOR_SCHEMA,
                "title": self.title,
                "blocks": [block.as_dict() for block in self.blocks],
            }
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "blocks": [block.as_dict() for block in self.blocks],
            "title": self.title,
            "revision": self.revision,
        }


@dataclass(frozen=True, slots=True)
class EditorSnapshot:
    """A checksummed autosave snapshot with a monotonic revision."""

    revision: int
    document: BlockDocument
    label: str = ""
    checksum: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.revision, int) or isinstance(self.revision, bool):
            raise ValueError("Snapshot revision must be an integer")
        if self.revision < 1:
            raise ValueError("Snapshot revision must be positive")
        if not isinstance(self.label, str) or len(self.label) > MAX_LABEL_LENGTH:
            raise ValueError(f"Snapshot label must be at most {MAX_LABEL_LENGTH} characters")
        expected = self.compute_checksum()
        if self.checksum and self.checksum != expected:
            raise ValueError(f"Snapshot checksum mismatch at revision {self.revision}")
        object.__setattr__(self, "checksum", self.checksum or expected)

    @classmethod
    def of(cls, revision: int, document: BlockDocument, label: str = "") -> EditorSnapshot:
        """Record a snapshot, stamping the document with its revision."""
        return cls(
            revision=revision,
            document=document.with_revision(revision),
            label=label,
        )

    def compute_checksum(self) -> str:
        """Return the checksum this snapshot should carry."""
        return checksum(
            {
                "revision": self.revision,
                "label": self.label,
                "document": self.document.as_dict(),
            }
        )

    def verify(self) -> bool:
        """Return whether the snapshot still matches its checksum."""
        return self.checksum == self.compute_checksum()

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "revision": self.revision,
            "label": self.label,
            "checksum": self.checksum,
            "document": self.document.as_dict(),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> EditorSnapshot:
        """Rebuild a snapshot from its JSON-safe representation."""
        document = raw.get("document", {})
        if not isinstance(document, Mapping):
            raise ValueError("Snapshot document must be a mapping")
        return cls(
            revision=as_int(raw.get("revision", 0)),
            document=BlockDocument.from_dict(document),
            label=str(raw.get("label", "")),
            checksum=str(raw.get("checksum", "")),
        )


@dataclass(frozen=True, slots=True)
class SaveReceipt:
    """Outcome of an autosave call."""

    revision: int
    changed: bool
    label: str = ""
    checksum: str = ""

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "revision": self.revision,
            "changed": self.changed,
            "label": self.label,
            "checksum": self.checksum,
        }


@dataclass(frozen=True, slots=True)
class HistoryEntry:
    """A labelled document state kept on an undo or redo stack."""

    label: str
    document: BlockDocument

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe summary of the entry."""
        return {
            "label": self.label,
            "revision": self.document.revision,
            "checksum": self.document.checksum(),
            "blocks": len(self.document.blocks),
        }


@dataclass(frozen=True, slots=True)
class BlockOperation:
    """A declarative edit applied by the operation engine."""

    kind: OperationKind
    block_id: str = ""
    index: int = -1
    block: Block | None = None
    offset: int = 0
    target_kind: BlockKind | None = None
    text: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", OperationKind.parse(self.kind))
        if self.target_kind is not None:
            object.__setattr__(self, "target_kind", BlockKind.parse(self.target_kind))

    @classmethod
    def insert(cls, index: int, block: Block) -> BlockOperation:
        """Build an insert operation."""
        return cls(kind=OperationKind.INSERT, index=index, block=block)

    @classmethod
    def split(cls, block_id: str, offset: int) -> BlockOperation:
        """Build a split operation at an inline or character offset."""
        return cls(kind=OperationKind.SPLIT, block_id=block_id, offset=offset)

    @classmethod
    def merge(cls, block_id: str) -> BlockOperation:
        """Build a merge-with-next operation."""
        return cls(kind=OperationKind.MERGE, block_id=block_id)

    @classmethod
    def move(cls, block_id: str, index: int) -> BlockOperation:
        """Build a move operation to a final index."""
        return cls(kind=OperationKind.MOVE, block_id=block_id, index=index)

    @classmethod
    def indent(cls, block_id: str, delta: int = 1) -> BlockOperation:
        """Build an indent (or outdent when negative) operation."""
        kind = OperationKind.INDENT if delta >= 0 else OperationKind.OUTDENT
        return cls(kind=kind, block_id=block_id, offset=abs(delta))

    @classmethod
    def transform(cls, block_id: str, target: BlockKind) -> BlockOperation:
        """Build a block-type transformation."""
        return cls(kind=OperationKind.TRANSFORM, block_id=block_id, target_kind=target)

    @classmethod
    def delete(cls, block_id: str) -> BlockOperation:
        """Build a delete operation."""
        return cls(kind=OperationKind.DELETE, block_id=block_id)

    @classmethod
    def set_text(cls, block_id: str, text: str) -> BlockOperation:
        """Build a text replacement operation."""
        return cls(kind=OperationKind.SET_TEXT, block_id=block_id, text=text)

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> BlockOperation:
        """Rebuild an operation from its JSON-safe representation."""
        raw_block = raw.get("block")
        target = raw.get("target_kind")
        return cls(
            kind=OperationKind.parse(str(raw.get("kind", ""))),
            block_id=str(raw.get("block_id", "")),
            index=as_int(raw.get("index", -1), -1),
            block=Block.from_dict(raw_block) if isinstance(raw_block, Mapping) else None,
            offset=as_int(raw.get("offset", 0)),
            target_kind=BlockKind.parse(str(target)) if target else None,
            text=str(raw.get("text", "")),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind.value,
            "block_id": self.block_id,
            "index": self.index,
            "block": None if self.block is None else self.block.as_dict(),
            "offset": self.offset,
            "target_kind": None if self.target_kind is None else self.target_kind.value,
            "text": self.text,
        }


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    """One deterministic validation finding with a stable code and path."""

    code: str
    message: str
    path: str = ""

    def __post_init__(self) -> None:
        if not self.code or not self.message:
            raise ValueError("Validation issue code and message cannot be blank")

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {"code": self.code, "message": self.message, "path": self.path}


@dataclass(frozen=True, slots=True)
class EditorReport:
    """An immutable collection of validation issues."""

    issues: tuple[ValidationIssue, ...] = ()

    @classmethod
    def of(cls, issues: Iterable[ValidationIssue]) -> EditorReport:
        """Build a report from an iterable of issues."""
        return cls(issues=tuple(issues))

    @property
    def ok(self) -> bool:
        """Return whether the report carries no issues."""
        return not self.issues

    def first(self) -> ValidationIssue | None:
        """Return the first issue, if any."""
        return self.issues[0] if self.issues else None

    def codes(self) -> tuple[str, ...]:
        """Return issue codes in order."""
        return tuple(issue.code for issue in self.issues)

    def merge(self, other: EditorReport) -> EditorReport:
        """Return a report combining both issue sets."""
        return EditorReport(issues=self.issues + other.issues)

    def as_error(self, code: str = "validation_failed") -> ApiErrorBody:
        """Convert the report into a structured error body."""
        message = self.issues[0].message if self.issues else "Validation failed"
        return ApiErrorBody(
            code=code,
            message=message,
            details={"issues": [issue.as_dict() for issue in self.issues]},
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "ok": self.ok,
            "count": len(self.issues),
            "codes": list(self.codes()),
            "issues": [issue.as_dict() for issue in self.issues],
        }


@dataclass(frozen=True, slots=True)
class OperationResult:
    """The outcome of applying one block operation."""

    document: BlockDocument
    issues: tuple[ValidationIssue, ...] = ()
    changed: bool = True
    label: str = ""

    @property
    def ok(self) -> bool:
        """Return whether the operation applied cleanly."""
        return not self.issues

    def report(self) -> EditorReport:
        """Return the issues as a report."""
        return EditorReport.of(self.issues)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "changed": self.changed,
            "label": self.label,
            "document": self.document.as_dict(),
            "issues": [issue.as_dict() for issue in self.issues],
        }


@dataclass(frozen=True, slots=True)
class BlockChange:
    """One aligned block-level difference between two documents."""

    kind: ChangeKind
    block_id: str
    before_index: int = -1
    after_index: int = -1
    before: Block | None = None
    after: Block | None = None
    fields: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", ChangeKind.parse(self.kind))
        object.__setattr__(self, "fields", tuple(self.fields))

    @classmethod
    def added(cls, block: Block, index: int) -> BlockChange:
        """Build an added-block change."""
        return cls(kind=ChangeKind.ADDED, block_id=block.id, after_index=index, after=block)

    @classmethod
    def removed(cls, block: Block, index: int) -> BlockChange:
        """Build a removed-block change."""
        return cls(kind=ChangeKind.REMOVED, block_id=block.id, before_index=index, before=block)

    @classmethod
    def changed(cls, before: Block, after: Block, index: int, fields: Sequence[str]) -> BlockChange:
        """Build a changed-block change."""
        return cls(
            kind=ChangeKind.CHANGED,
            block_id=after.id,
            before_index=index,
            after_index=index,
            before=before,
            after=after,
            fields=tuple(fields),
        )

    @classmethod
    def moved(cls, block: Block, before_index: int, after_index: int) -> BlockChange:
        """Build a moved-block change."""
        return cls(
            kind=ChangeKind.MOVED,
            block_id=block.id,
            before_index=before_index,
            after_index=after_index,
            before=block,
            after=block,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind.value,
            "block_id": self.block_id,
            "before_index": self.before_index,
            "after_index": self.after_index,
            "before": None if self.before is None else self.before.as_dict(),
            "after": None if self.after is None else self.after.as_dict(),
            "fields": list(self.fields),
        }


@dataclass(frozen=True, slots=True)
class DocumentDiff:
    """An aligned, ordered list of block changes between two documents."""

    changes: tuple[BlockChange, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "changes", tuple(self.changes))

    @property
    def is_empty(self) -> bool:
        """Return whether the documents are equivalent."""
        return not self.changes

    def of(self, kind: ChangeKind | str) -> tuple[BlockChange, ...]:
        """Return changes of one kind."""
        resolved = ChangeKind.parse(kind)
        return tuple(change for change in self.changes if change.kind is resolved)

    def counts(self) -> dict[str, int]:
        """Return per-kind change counts in a stable order."""
        return {kind.value: len(self.of(kind)) for kind in ChangeKind}

    def summary(self) -> str:
        """Return a compact human-readable summary."""
        counts = self.counts()
        parts = [f"{value} {name}" for name, value in counts.items() if value]
        return ", ".join(parts) if parts else "no changes"

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "changes": [change.as_dict() for change in self.changes],
            "counts": self.counts(),
        }


def _preset_mapping(value: object) -> Mapping[str, object]:
    """Coerce a JSON value into an attribute preset mapping."""
    return value if isinstance(value, Mapping) else {}


def _string_tuple(value: object) -> tuple[str, ...]:
    """Coerce a JSON value into a tuple of strings."""
    if isinstance(value, str) or not isinstance(value, Sequence):
        return ()
    return tuple(str(item) for item in value)


@dataclass(frozen=True, slots=True)
class SlashCommand:
    """One entry of the slash-command palette."""

    id: str
    title: str
    category: str
    block_kind: BlockKind
    description: str = ""
    keywords: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()
    priority: int = 0
    preset: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id:
            raise ValueError("Slash command id cannot be blank")
        if not isinstance(self.title, str) or not self.title:
            raise ValueError("Slash command title cannot be blank")
        if not isinstance(self.category, str) or not self.category:
            raise ValueError("Slash command category cannot be blank")
        object.__setattr__(self, "block_kind", BlockKind.parse(self.block_kind))
        object.__setattr__(self, "keywords", tuple(self.keywords))
        object.__setattr__(self, "aliases", tuple(self.aliases))
        if not isinstance(self.priority, int) or isinstance(self.priority, bool):
            raise ValueError("Slash command priority must be an integer")
        object.__setattr__(self, "preset", freeze_attributes(self.preset))

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> SlashCommand:
        """Rebuild a command from its JSON-safe representation."""
        keywords = raw.get("keywords", ())
        aliases = raw.get("aliases", ())
        return cls(
            id=str(raw.get("id", "")),
            title=str(raw.get("title", "")),
            category=str(raw.get("category", "")),
            block_kind=BlockKind.parse(str(raw.get("block_kind", ""))),
            description=str(raw.get("description", "")),
            keywords=_string_tuple(keywords),
            aliases=_string_tuple(aliases),
            priority=as_int(raw.get("priority", 0)),
            preset=_preset_mapping(raw.get("preset")),
        )

    def search_terms(self) -> tuple[str, ...]:
        """Return every text a query may match, in priority order."""
        return (self.id, self.title, *self.aliases, *self.keywords)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "title": self.title,
            "category": self.category,
            "block_kind": self.block_kind.value,
            "description": self.description,
            "keywords": list(self.keywords),
            "aliases": list(self.aliases),
            "priority": self.priority,
            "preset": render_value(dict(self.preset)),
        }


@dataclass(frozen=True, slots=True)
class SlashMatch:
    """A ranked slash-command search hit."""

    command: SlashCommand
    score: int
    field: str

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"command": self.command.as_dict(), "score": self.score, "field": self.field}


@dataclass(frozen=True, slots=True)
class ApiMeta:
    """Metadata attached to every editor API envelope."""

    request_id: str = ""
    revision: int = 0
    etag: str = ""
    version: str = API_VERSION

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "request_id": self.request_id,
            "revision": self.revision,
            "etag": self.etag,
            "version": self.version,
        }


@dataclass(frozen=True, slots=True)
class ApiEnvelope:
    """A success envelope carrying data and metadata."""

    data: object
    meta: ApiMeta = field(default_factory=ApiMeta)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"data": render_value(self.data), "meta": self.meta.as_dict()}


@dataclass(frozen=True, slots=True)
class ApiErrorBody:
    """A structured error body returned by failed editor routes."""

    code: str
    message: str
    details: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.code or not self.message:
            raise ValueError("Error code and message cannot be blank")
        object.__setattr__(self, "details", dict(self.details))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "details": render_value(dict(self.details)),
            }
        }
