"""The slash-command registry: searchable, categorized editor commands.

Commands are data only. The registry never executes anything; it ranks
matches for a typed prefix and exposes the block kind plus preset attributes a
frontend needs to turn a selection into a block transformation.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from redscribe.v6.editor.operations import convert_block
from redscribe.v6.editor.types import (
    Block,
    BlockKind,
    CalloutTone,
    EditorReport,
    SlashCommand,
    SlashMatch,
    default_attributes,
    freeze_attributes,
)
from redscribe.v6.editor.validation import validate_slash_registry

MAX_SLASH_RESULTS = 12
FIELD_RANK: Mapping[str, int] = {"id": 5, "title": 4, "alias": 3, "keyword": 2}


class SlashError(RuntimeError):
    """Raised for conflicting command registrations."""


def normalize_prefix(prefix: str) -> str:
    """Normalize a typed slash prefix into a lowercase query."""
    if not isinstance(prefix, str):
        raise SlashError("Slash prefix must be a string")
    text = prefix.strip()
    if text.startswith("/"):
        text = text[1:]
    return " ".join(text.casefold().split())


def score_term(term: str, query: str) -> int:
    """Score one search term against a normalized query."""
    if not query:
        return 0
    lowered = term.casefold()
    if lowered == query:
        return 100
    if lowered.startswith(query):
        return 60 + min(len(query), 20)
    if query in lowered:
        return 20
    return 0


def match_command(command: SlashCommand, query: str) -> SlashMatch | None:
    """Return the best match of one command for a query, if any."""
    if not query:
        return SlashMatch(command=command, score=command.priority, field="all")
    best: SlashMatch | None = None
    groups = (
        ("id", (command.id,)),
        ("title", (command.title,)),
        ("alias", command.aliases),
        ("keyword", command.keywords),
    )
    for field_name, terms in groups:
        for term in terms:
            score = score_term(term, query)
            if score == 0:
                continue
            total = score + command.priority
            if best is None or total > best.score:
                best = SlashMatch(command=command, score=total, field=field_name)
    return best


DEFAULT_SLASH_COMMANDS: tuple[SlashCommand, ...] = (
    SlashCommand(
        id="text",
        title="Text",
        category="basic",
        block_kind=BlockKind.PARAGRAPH,
        description="Plain paragraph text",
        aliases=("p", "paragraph"),
        keywords=("plain", "body"),
        priority=5,
    ),
    SlashCommand(
        id="heading-1",
        title="Heading 1",
        category="basic",
        block_kind=BlockKind.HEADING,
        description="Top-level section heading",
        aliases=("h1",),
        keywords=("title", "section"),
        preset={"level": 1},
        priority=8,
    ),
    SlashCommand(
        id="heading-2",
        title="Heading 2",
        category="basic",
        block_kind=BlockKind.HEADING,
        description="Second-level heading",
        aliases=("h2",),
        keywords=("subtitle", "section"),
        preset={"level": 2},
        priority=7,
    ),
    SlashCommand(
        id="heading-3",
        title="Heading 3",
        category="basic",
        block_kind=BlockKind.HEADING,
        description="Third-level heading",
        aliases=("h3",),
        keywords=("section",),
        preset={"level": 3},
        priority=6,
    ),
    SlashCommand(
        id="bullet-list",
        title="Bullet list",
        category="lists",
        block_kind=BlockKind.LIST_ITEM,
        description="Unordered list item",
        aliases=("ul", "bullet"),
        keywords=("list", "item"),
        preset={"ordered": False},
        priority=5,
    ),
    SlashCommand(
        id="numbered-list",
        title="Numbered list",
        category="lists",
        block_kind=BlockKind.LIST_ITEM,
        description="Ordered list item",
        aliases=("ol", "number"),
        keywords=("list", "item"),
        preset={"ordered": True},
        priority=5,
    ),
    SlashCommand(
        id="checklist",
        title="Checklist",
        category="lists",
        block_kind=BlockKind.LIST_ITEM,
        description="Task list item with a checkbox",
        aliases=("todo", "task"),
        keywords=("check", "done"),
        preset={"checked": False},
        priority=4,
    ),
    SlashCommand(
        id="quote",
        title="Quote",
        category="basic",
        block_kind=BlockKind.QUOTE,
        description="Block quote",
        aliases=("blockquote",),
        keywords=("cite", "excerpt"),
        priority=4,
    ),
    SlashCommand(
        id="callout-note",
        title="Callout: note",
        category="callouts",
        block_kind=BlockKind.CALLOUT,
        description="Neutral note callout",
        aliases=("note",),
        keywords=("info", "callout"),
        preset={"tone": CalloutTone.NOTE.value},
        priority=3,
    ),
    SlashCommand(
        id="callout-tip",
        title="Callout: tip",
        category="callouts",
        block_kind=BlockKind.CALLOUT,
        description="Helpful tip callout",
        aliases=("tip",),
        keywords=("hint", "callout"),
        preset={"tone": CalloutTone.TIP.value},
        priority=3,
    ),
    SlashCommand(
        id="callout-warning",
        title="Callout: warning",
        category="callouts",
        block_kind=BlockKind.CALLOUT,
        description="Warning callout",
        aliases=("warning", "warn"),
        keywords=("caution", "callout"),
        preset={"tone": CalloutTone.WARNING.value},
        priority=3,
    ),
    SlashCommand(
        id="code",
        title="Code block",
        category="basic",
        block_kind=BlockKind.CODE,
        description="Fenced code block",
        aliases=("pre", "fence"),
        keywords=("snippet", "mono"),
        priority=6,
    ),
    SlashCommand(
        id="table",
        title="Table",
        category="advanced",
        block_kind=BlockKind.TABLE,
        description="Pipe table with a header row",
        aliases=("grid",),
        keywords=("rows", "columns"),
        priority=4,
    ),
    SlashCommand(
        id="divider",
        title="Divider",
        category="basic",
        block_kind=BlockKind.DIVIDER,
        description="Horizontal rule",
        aliases=("hr", "rule"),
        keywords=("separator", "break"),
        priority=2,
    ),
)


class SlashRegistry:
    """A deterministic registry of slash commands with prefix search."""

    def __init__(self, commands: Iterable[SlashCommand] = DEFAULT_SLASH_COMMANDS) -> None:
        self._commands: dict[str, SlashCommand] = {}
        for command in commands:
            self.register(command, replace=False)

    def __len__(self) -> int:
        """Return the number of registered commands."""
        return len(self._commands)

    def register(self, command: SlashCommand, *, replace: bool = True) -> SlashCommand:
        """Register a command, optionally rejecting duplicates."""
        if not isinstance(command, SlashCommand):
            raise SlashError("Only SlashCommand values can be registered")
        if not replace and command.id in self._commands:
            raise SlashError(f"Duplicate slash command: {command.id}")
        self._commands[command.id] = command
        return command

    def unregister(self, command_id: str) -> bool:
        """Remove a command and report whether it existed."""
        return self._commands.pop(command_id, None) is not None

    def get(self, command_id: str) -> SlashCommand | None:
        """Return a command by id."""
        return self._commands.get(command_id)

    def all(self) -> tuple[SlashCommand, ...]:
        """Return every command ordered by category then priority."""
        return tuple(
            sorted(
                self._commands.values(),
                key=lambda command: (
                    command.category,
                    -command.priority,
                    command.id,
                ),
            )
        )

    def categories(self) -> tuple[str, ...]:
        """Return the distinct categories in stable order."""
        return tuple(sorted({command.category for command in self._commands.values()}))

    def by_category(self, category: str) -> tuple[SlashCommand, ...]:
        """Return commands of one category in priority order."""
        normalized = category.strip().casefold()
        return tuple(command for command in self.all() if command.category.casefold() == normalized)

    def for_kind(self, kind: BlockKind | str) -> tuple[SlashCommand, ...]:
        """Return commands that produce a block kind."""
        resolved = BlockKind.parse(kind)
        return tuple(command for command in self.all() if command.block_kind is resolved)

    def search(
        self,
        prefix: str,
        *,
        category: str | None = None,
        limit: int = MAX_SLASH_RESULTS,
    ) -> tuple[SlashMatch, ...]:
        """Rank commands for a typed prefix, optionally filtered by category."""
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise SlashError("limit must be a positive integer")
        query = normalize_prefix(prefix)
        normalized_category = None if category is None else category.strip().casefold()
        matches: list[SlashMatch] = []
        for command in self._commands.values():
            if normalized_category is not None and command.category.casefold() != (
                normalized_category
            ):
                continue
            match = match_command(command, query)
            if match is not None:
                matches.append(match)
        matches.sort(key=lambda match: (-match.score, match.command.category, match.command.id))
        return tuple(matches[:limit])

    def best(self, prefix: str) -> SlashCommand | None:
        """Return the top-ranked command for a prefix, if any."""
        matches = self.search(prefix, limit=1)
        return matches[0].command if matches else None

    def validate(self) -> EditorReport:
        """Validate every registered command."""
        return validate_slash_registry(self._commands)

    def as_dicts(self) -> tuple[dict[str, object], ...]:
        """Return every command as a JSON-safe mapping."""
        return tuple(command.as_dict() for command in self.all())


def command_attributes(command: SlashCommand) -> Mapping[str, object]:
    """Return the full attribute set a command applies to a block."""
    attributes = default_attributes(command.block_kind)
    attributes.update(dict(command.preset))
    return freeze_attributes(attributes)


def preset_of(command: SlashCommand) -> dict[str, object]:
    """Return a mutable copy of a command's preset attributes."""
    return dict(command.preset)


def apply_slash_command(block: Block, command: SlashCommand) -> Block:
    """Transform a block into the kind and preset attributes of a command."""
    return convert_block(block, command.block_kind, command_attributes(command))
