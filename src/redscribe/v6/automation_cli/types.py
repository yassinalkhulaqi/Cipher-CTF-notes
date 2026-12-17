"""Immutable value types for the v6 automation command language.

The automation CLI is a data-only toolkit: command specifications describe a
small command language, a shell-like tokenizer feeds a validating parser, and
invocations are either formatted as text or dispatched against a simulated
in-memory context. Nothing in this package executes a process, imports a shell
or reads the wall clock; identifiers and request ids are monotonic integers so
that every output is reproducible.

All models are frozen slotted dataclasses. Collections are stored as tuples or
immutable mappings, and JSON is always canonical (sorted keys, compact
separators, ASCII only).
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Generic, TypeVar, cast

T = TypeVar("T")

API_VERSION = "6.0"

MAX_COMMAND_NAME = 64
MAX_SUMMARY = 240
MAX_ALIASES = 8
MAX_POSITIONALS = 16
MAX_FLAGS = 32
MAX_CHOICES = 64
MAX_EXAMPLES = 12
MAX_ARGV = 4096
MAX_TOKENS = 512
MAX_MACROS = 128
MAX_MACRO_STEPS = 64
MAX_MACRO_VARIABLES = 32
MAX_MACRO_DEPTH = 8
MAX_TABLE_ROWS = 1000
MAX_TABLE_COLUMNS = 24
MAX_TABLE_WIDTH = 240
MAX_COMPLETIONS = 24
MAX_HELP_WIDTH = 120

_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$")
_SHORT_PATTERN = re.compile(r"^[A-Za-z]$")
_VARIABLE_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_CHOICE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")

FLAG_TYPES: frozenset[str] = frozenset({"string", "integer", "boolean", "choice"})
OUTPUT_FORMATS: frozenset[str] = frozenset({"table", "json", "csv", "markdown", "plain"})

# Stable issue codes shared by every validator and the API.
CODE_INVALID_TYPE = "invalid_type"
CODE_INVALID_VALUE = "invalid_value"
CODE_INVALID_NAME = "invalid_name"
CODE_MISSING_FIELD = "missing_field"
CODE_UNKNOWN_FIELD = "unknown_field"
CODE_DUPLICATE = "duplicate"
CODE_TOO_LONG = "too_long"
CODE_TOO_MANY = "too_many"
CODE_EMPTY = "empty"
CODE_CYCLE = "cyclic_reference"

TOKEN_UNTERMINATED_QUOTE = "unterminated_quote"
TOKEN_DANGLING_ESCAPE = "dangling_escape"
TOKEN_TOO_LONG = "argv_too_long"
TOKEN_TOO_MANY = "too_many_tokens"

PARSE_EMPTY = "empty_command"
PARSE_UNKNOWN_COMMAND = "unknown_command"
PARSE_UNKNOWN_FLAG = "unknown_flag"
PARSE_MISSING_FLAG_VALUE = "missing_flag_value"
PARSE_INVALID_FLAG_VALUE = "invalid_flag_value"
PARSE_INVALID_CHOICE = "invalid_choice"
PARSE_MISSING_POSITIONAL = "missing_positional"
PARSE_UNEXPECTED_POSITIONAL = "unexpected_positional"
PARSE_MISSING_REQUIRED_FLAG = "missing_required_flag"
PARSE_DUPLICATE_FLAG = "duplicate_flag"

MACRO_UNKNOWN_VARIABLE = "unknown_variable"
MACRO_MISSING_VARIABLE = "missing_variable"
MACRO_UNKNOWN_BINDING = "unknown_binding"
MACRO_CYCLE = "macro_cycle"
MACRO_TOO_DEEP = "macro_too_deep"
MACRO_TOO_MANY_STEPS = "macro_too_many_steps"

DISPATCH_UNKNOWN_COMMAND = "dispatch_unknown_command"
DISPATCH_NOT_FOUND = "resource_not_found"
DISPATCH_CONFLICT = "resource_conflict"
DISPATCH_INVALID_STATE = "invalid_state"


def canonical_json(value: object) -> str:
    """Serialize a value deterministically for checksums and previews."""
    return json.dumps(
        to_jsonable(value),
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def to_jsonable(value: object) -> object:
    """Convert dataclasses, enums and mappings into JSON-native values."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        rendered = [to_jsonable(item) for item in value]
        if isinstance(value, (set, frozenset)):
            rendered.sort(key=lambda item: canonical_json(item))
        return rendered
    if hasattr(value, "as_dict"):
        return to_jsonable(cast("Any", value).as_dict())
    return value


def checksum(value: object) -> str:
    """Return the SHA-256 hex digest of the canonical JSON form of a value."""
    import hashlib

    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def quote_etag(value: object) -> str:
    """Return a weak ETag for a value."""
    return f'W/"{checksum(value)}"'


def parse_enum(enum_type: type[Enum], raw: object, label: str) -> Any:
    """Parse an enum member from a member or case-insensitive text."""
    if isinstance(raw, enum_type):
        return raw
    if isinstance(raw, str):
        normalized = raw.strip().casefold()
        for member in enum_type:
            if str(member.value) == normalized:
                return member
    raise ValueError(f"Unknown {label}: {raw}")


def require_text(value: object, label: str, *, limit: int = MAX_SUMMARY) -> str:
    """Validate a non-blank string field and return it."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-blank string")
    text = value.strip()
    if len(text) > limit:
        raise ValueError(f"{label} exceeds {limit} characters")
    return text


def require_int(value: object, label: str, *, minimum: int = 0) -> int:
    """Validate an integer field, rejecting booleans."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{label} must be an integer")
    if value < minimum:
        raise ValueError(f"{label} must be >= {minimum}")
    return value


def clamp_int(value: object, minimum: int, maximum: int, fallback: int) -> int:
    """Coerce a value into an integer range with a deterministic fallback."""
    if isinstance(value, bool) or not isinstance(value, int):
        return fallback
    return max(minimum, min(maximum, value))


def paginate(
    items: Sequence[T],
    *,
    page: int = 1,
    per_page: int = 50,
) -> tuple[tuple[T, ...], int]:
    """Return one page of a sequence and the total item count."""
    if isinstance(page, bool) or not isinstance(page, int) or page < 1:
        raise ValueError("Page must be a positive integer")
    if isinstance(per_page, bool) or not isinstance(per_page, int) or per_page < 1:
        raise ValueError("per_page must be a positive integer")
    total = len(items)
    start = (page - 1) * per_page
    return tuple(items[start : start + per_page]), total


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    """One deterministic validation finding with a stable code and path."""

    code: str
    message: str
    path: str = ""

    def __post_init__(self) -> None:
        if not self.code or not self.message:
            raise ValueError("Validation issue code and message cannot be blank")

    def at(self, path: str) -> ValidationIssue:
        """Return a copy anchored at another path."""
        return ValidationIssue(code=self.code, message=self.message, path=path)

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {"code": self.code, "message": self.message, "path": self.path}


class FlagType(str, Enum):
    """Value type accepted by a flag or positional argument."""

    STRING = "string"
    INTEGER = "integer"
    BOOLEAN = "boolean"
    CHOICE = "choice"

    @classmethod
    def parse(cls, value: FlagType | str) -> FlagType:
        """Parse a flag type from a member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown flag type: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class TokenKind(str, Enum):
    """Lexical classes produced by the argument tokenizer."""

    WORD = "word"
    SEPARATOR = "separator"

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class OutputFormat(str, Enum):
    """Supported renderers for tabular command output."""

    TABLE = "table"
    JSON = "json"
    CSV = "csv"
    MARKDOWN = "markdown"
    PLAIN = "plain"

    @classmethod
    def parse(cls, value: OutputFormat | str) -> OutputFormat:
        """Parse an output format from a member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown output format: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class CompletionKind(str, Enum):
    """Categories of completion suggestions."""

    COMMAND = "command"
    FLAG = "flag"
    CHOICE = "choice"
    POSITIONAL = "positional"

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class DispatchStatus(str, Enum):
    """Outcome of one simulated invocation."""

    OK = "ok"
    ERROR = "error"

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class Alignment(str, Enum):
    """Column alignment used by the table renderer."""

    LEFT = "left"
    RIGHT = "right"
    CENTER = "center"

    @classmethod
    def parse(cls, value: Alignment | str) -> Alignment:
        """Parse an alignment from a member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown alignment: {value}")


@dataclass(frozen=True, slots=True)
class FlagSpec:
    """Declarative description of one command-line flag."""

    name: str
    type: FlagType = FlagType.STRING
    short: str = ""
    summary: str = ""
    required: bool = False
    default: object = None
    choices: tuple[str, ...] = ()
    repeatable: bool = False
    metavar: str = ""
    hidden: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _NAME_PATTERN.match(self.name):
            raise ValueError(f"Invalid flag name: {self.name}")
        if len(self.name) > MAX_COMMAND_NAME:
            raise ValueError(f"Flag name exceeds {MAX_COMMAND_NAME} characters")
        object.__setattr__(self, "type", FlagType.parse(self.type))
        if self.short and not _SHORT_PATTERN.match(self.short):
            raise ValueError(f"Invalid short flag: {self.short}")
        if self.summary:
            object.__setattr__(self, "summary", require_text(self.summary, "Flag summary"))
        object.__setattr__(self, "choices", _normalize_choices(self.choices, self.type))
        if self.required and self.default is not None:
            raise ValueError(f"Required flag {self.name} cannot have a default")
        if self.default is not None:
            _coerce_flag_value(self, self.default)
        if self.metavar and not re.match(r"^[A-Za-z][A-Za-z0-9_-]*$", self.metavar):
            raise ValueError(f"Invalid metavar: {self.metavar}")

    @property
    def long_form(self) -> str:
        """Return the ``--name`` spelling."""
        return f"--{self.name}"

    @property
    def short_form(self) -> str:
        """Return the ``-x`` spelling, or an empty string."""
        return f"-{self.short}" if self.short else ""

    @property
    def display(self) -> str:
        """Return the metavar shown in help output."""
        if self.metavar:
            return self.metavar
        if self.type is FlagType.CHOICE:
            return "|".join(self.choices)
        return str(self.type.value).upper()

    @property
    def takes_value(self) -> bool:
        """Return whether the flag consumes a following value."""
        return self.type is not FlagType.BOOLEAN

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "type": self.type.value,
            "short": self.short,
            "summary": self.summary,
            "required": self.required,
            "default": to_jsonable(self.default),
            "choices": list(self.choices),
            "repeatable": self.repeatable,
            "metavar": self.metavar,
            "hidden": self.hidden,
        }


def _normalize_choices(choices: Iterable[str], flag_type: FlagType) -> tuple[str, ...]:
    """Validate and canonicalize a choice list."""
    normalized: list[str] = []
    for choice in choices:
        if not isinstance(choice, str) or not _CHOICE_PATTERN.match(choice):
            raise ValueError(f"Invalid choice: {choice!r}")
        if choice in normalized:
            raise ValueError(f"Duplicate choice: {choice}")
        normalized.append(choice)
    if len(normalized) > MAX_CHOICES:
        raise ValueError(f"At most {MAX_CHOICES} choices are supported")
    if flag_type is FlagType.CHOICE and not normalized:
        raise ValueError("Choice flags require at least one choice")
    if flag_type is not FlagType.CHOICE and normalized:
        raise ValueError("Only choice flags may declare choices")
    return tuple(normalized)


def _coerce_flag_value(spec: FlagSpec, raw: object) -> object:
    """Coerce and validate one flag value against its specification."""
    if spec.type is FlagType.BOOLEAN:
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, str):
            lowered = raw.strip().casefold()
            if lowered in {"true", "yes", "1", "on"}:
                return True
            if lowered in {"false", "no", "0", "off"}:
                return False
        raise ValueError(f"Flag --{spec.name} expects a boolean")
    if spec.type is FlagType.INTEGER:
        if isinstance(raw, bool):
            raise ValueError(f"Flag --{spec.name} expects an integer")
        if isinstance(raw, int):
            return raw
        if isinstance(raw, str):
            try:
                return int(raw, 10)
            except ValueError as error:
                raise ValueError(f"Flag --{spec.name} expects an integer: {raw}") from error
        raise ValueError(f"Flag --{spec.name} expects an integer")
    if not isinstance(raw, str):
        raise ValueError(f"Flag --{spec.name} expects a string")
    if spec.type is FlagType.CHOICE and raw not in spec.choices:
        raise ValueError(f"Flag --{spec.name} must be one of: {', '.join(spec.choices)}")
    return raw


def coerce_flag_value(spec: FlagSpec, raw: object) -> object:
    """Public wrapper around flag value coercion."""
    return _coerce_flag_value(spec, raw)


@dataclass(frozen=True, slots=True)
class PositionalSpec:
    """Declarative description of one positional argument."""

    name: str
    summary: str = ""
    required: bool = True
    variadic: bool = False
    type: FlagType = FlagType.STRING
    choices: tuple[str, ...] = ()
    default: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _NAME_PATTERN.match(self.name):
            raise ValueError(f"Invalid positional name: {self.name}")
        object.__setattr__(self, "type", FlagType.parse(self.type))
        if self.summary:
            object.__setattr__(self, "summary", require_text(self.summary, "Positional summary"))
        object.__setattr__(self, "choices", _normalize_choices(self.choices, self.type))
        if self.variadic and self.required:
            raise ValueError("Variadic positionals cannot be required")
        if self.default and self.required:
            raise ValueError("Required positionals cannot have a default")

    @property
    def display(self) -> str:
        """Return the usage metavar."""
        if self.choices:
            return "|".join(self.choices)
        return self.name.upper()

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "summary": self.summary,
            "required": self.required,
            "variadic": self.variadic,
            "type": self.type.value,
            "choices": list(self.choices),
            "default": self.default,
        }


@dataclass(frozen=True, slots=True)
class ExampleSpec:
    """One documented example invocation."""

    argv: str
    summary: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "argv", require_text(self.argv, "Example argv", limit=MAX_ARGV))
        if self.summary:
            object.__setattr__(self, "summary", require_text(self.summary, "Example summary"))

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {"argv": self.argv, "summary": self.summary}


@dataclass(frozen=True, slots=True)
class CommandSpec:
    """A complete command definition used for parsing, help and completion."""

    name: str
    summary: str
    category: str = "general"
    aliases: tuple[str, ...] = ()
    positionals: tuple[PositionalSpec, ...] = ()
    flags: tuple[FlagSpec, ...] = ()
    examples: tuple[ExampleSpec, ...] = ()
    hidden: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _NAME_PATTERN.match(self.name):
            raise ValueError(f"Invalid command name: {self.name}")
        if len(self.name) > MAX_COMMAND_NAME:
            raise ValueError(f"Command name exceeds {MAX_COMMAND_NAME} characters")
        object.__setattr__(self, "summary", require_text(self.summary, "Command summary"))
        if self.category:
            object.__setattr__(self, "category", require_text(self.category, "Category", limit=48))
        aliases = tuple(self.aliases)
        if len(aliases) > MAX_ALIASES:
            raise ValueError(f"At most {MAX_ALIASES} aliases are supported")
        for alias in aliases:
            if not isinstance(alias, str) or not _NAME_PATTERN.match(alias):
                raise ValueError(f"Invalid alias: {alias}")
            if alias == self.name:
                raise ValueError(f"Alias duplicates command name: {alias}")
        if len(set(aliases)) != len(aliases):
            raise ValueError("Aliases must be unique")
        object.__setattr__(self, "aliases", aliases)
        positionals = tuple(self.positionals)
        if len(positionals) > MAX_POSITIONALS:
            raise ValueError(f"At most {MAX_POSITIONALS} positionals are supported")
        for index, positional in enumerate(positionals):
            if not isinstance(positional, PositionalSpec):
                raise ValueError("Positionals must be PositionalSpec values")
            if positional.variadic and index != len(positionals) - 1:
                raise ValueError("Only the last positional may be variadic")
        if len({positional.name for positional in positionals}) != len(positionals):
            raise ValueError("Positional names must be unique")
        object.__setattr__(self, "positionals", positionals)
        flags = tuple(self.flags)
        if len(flags) > MAX_FLAGS:
            raise ValueError(f"At most {MAX_FLAGS} flags are supported")
        long_names = [flag.name for flag in flags]
        short_names = [flag.short for flag in flags if flag.short]
        if len(set(long_names)) != len(long_names):
            raise ValueError("Flag names must be unique")
        if len(set(short_names)) != len(short_names):
            raise ValueError("Short flag names must be unique")
        for flag in flags:
            if not isinstance(flag, FlagSpec):
                raise ValueError("Flags must be FlagSpec values")
        object.__setattr__(self, "flags", flags)
        examples = tuple(self.examples)
        if len(examples) > MAX_EXAMPLES:
            raise ValueError(f"At most {MAX_EXAMPLES} examples are supported")
        for example in examples:
            if not isinstance(example, ExampleSpec):
                raise ValueError("Examples must be ExampleSpec values")
        object.__setattr__(self, "examples", examples)

    @property
    def qualified_name(self) -> str:
        """Return the canonical dotted name."""
        return self.name

    def flag(self, name: str) -> FlagSpec | None:
        """Return a flag by its long name."""
        for flag in self.flags:
            if flag.name == name:
                return flag
        return None

    def flag_by_short(self, short: str) -> FlagSpec | None:
        """Return a flag by its short name."""
        for flag in self.flags:
            if flag.short == short:
                return flag
        return None

    def positional(self, name: str) -> PositionalSpec | None:
        """Return a positional by name."""
        for positional in self.positionals:
            if positional.name == name:
                return positional
        return None

    @property
    def variadic(self) -> PositionalSpec | None:
        """Return the trailing variadic positional, if any."""
        if self.positionals and self.positionals[-1].variadic:
            return self.positionals[-1]
        return None

    def all_names(self) -> tuple[str, ...]:
        """Return the canonical name followed by aliases."""
        return (self.name, *self.aliases)

    def usage(self, prog: str = "redscribe") -> str:
        """Render a single-line usage string."""
        parts = [prog, self.name]
        if self.flags:
            parts.append("[options]")
        for positional in self.positionals:
            if positional.variadic:
                parts.append(f"[{positional.display}...]")
            elif positional.required:
                parts.append(f"<{positional.display}>")
            else:
                parts.append(f"[{positional.display}]")
        return " ".join(parts)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "summary": self.summary,
            "category": self.category,
            "aliases": list(self.aliases),
            "positionals": [positional.as_dict() for positional in self.positionals],
            "flags": [flag.as_dict() for flag in self.flags],
            "examples": [example.as_dict() for example in self.examples],
            "hidden": self.hidden,
            "usage": self.usage(),
        }


@dataclass(frozen=True, slots=True)
class Token:
    """One lexical unit produced by the tokenizer."""

    kind: TokenKind
    value: str
    raw: str
    position: int
    quoted: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", parse_enum(TokenKind, self.kind, "token kind"))
        if self.position < 0:
            raise ValueError("Token position cannot be negative")
        if self.kind is TokenKind.SEPARATOR and self.value not in {"\n", ";"}:
            raise ValueError(f"Invalid separator: {self.value!r}")

    @property
    def is_word(self) -> bool:
        """Return whether this token carries an argument value."""
        return self.kind is TokenKind.WORD

    @property
    def looks_like_flag(self) -> bool:
        """Return whether the token starts a flag (and was not quoted)."""
        return self.is_word and not self.quoted and self.value.startswith("-") and self.value != "-"

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind.value,
            "value": self.value,
            "raw": self.raw,
            "position": self.position,
            "quoted": self.quoted,
        }


@dataclass(frozen=True, slots=True)
class FlagValue:
    """One resolved flag assignment."""

    name: str
    value: object

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"name": self.name, "value": to_jsonable(self.value)}


@dataclass(frozen=True, slots=True)
class Invocation:
    """A fully resolved command invocation."""

    command: str
    positionals: tuple[str, ...] = ()
    flags: tuple[FlagValue, ...] = ()
    source: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.command, str) or not _NAME_PATTERN.match(self.command):
            raise ValueError(f"Invalid invocation command: {self.command}")
        positionals = tuple(self.positionals)
        for positional in positionals:
            if not isinstance(positional, str):
                raise ValueError("Positional values must be strings")
        object.__setattr__(self, "positionals", positionals)
        flags = tuple(self.flags)
        for entry in flags:
            if not isinstance(entry, FlagValue):
                raise ValueError("Flags must be FlagValue values")
        object.__setattr__(self, "flags", flags)
        if self.source:
            object.__setattr__(self, "source", require_text(self.source, "Source", limit=MAX_ARGV))

    def flag(self, name: str, default: object = None) -> object:
        """Return the last value assigned to a flag."""
        for entry in reversed(self.flags):
            if entry.name == name:
                return entry.value
        return default

    def flag_values(self, name: str) -> tuple[object, ...]:
        """Return every value assigned to a repeatable flag."""
        return tuple(entry.value for entry in self.flags if entry.name == name)

    def has_flag(self, name: str) -> bool:
        """Return whether a flag was assigned."""
        return any(entry.name == name for entry in self.flags)

    def flag_names(self) -> tuple[str, ...]:
        """Return assigned flag names in first-seen order."""
        seen: list[str] = []
        for entry in self.flags:
            if entry.name not in seen:
                seen.append(entry.name)
        return tuple(seen)

    def argument(self, index: int, default: str = "") -> str:
        """Return the positional at an index, or a default."""
        return self.positionals[index] if 0 <= index < len(self.positionals) else default

    def flag_map(self) -> dict[str, object]:
        """Return flags as a mapping, grouping repeated names into lists."""
        grouped: dict[str, list[object]] = {}
        for entry in self.flags:
            grouped.setdefault(entry.name, []).append(entry.value)
        return {
            name: values[0] if len(values) == 1 else list(values)
            for name, values in grouped.items()
        }

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "command": self.command,
            "positionals": list(self.positionals),
            "flags": self.flag_map(),
            "source": self.source,
        }


@dataclass(frozen=True, slots=True)
class ParseResult:
    """The outcome of parsing one command line."""

    tokens: tuple[Token, ...] = ()
    invocation: Invocation | None = None
    issues: tuple[ValidationIssue, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "tokens", tuple(self.tokens))
        object.__setattr__(self, "issues", tuple(self.issues))

    @property
    def ok(self) -> bool:
        """Return whether parsing produced a clean invocation."""
        return self.invocation is not None and not self.issues

    def first_issue(self) -> ValidationIssue | None:
        """Return the first issue, if any."""
        return self.issues[0] if self.issues else None

    def codes(self) -> tuple[str, ...]:
        """Return the issue codes in order."""
        return tuple(issue.code for issue in self.issues)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "ok": self.ok,
            "invocation": self.invocation.as_dict() if self.invocation else None,
            "issues": [issue.as_dict() for issue in self.issues],
            "tokens": [token.as_dict() for token in self.tokens],
        }


@dataclass(frozen=True, slots=True)
class MacroVariable:
    """One variable accepted by a macro definition."""

    name: str
    default: str | None = None
    summary: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _VARIABLE_PATTERN.match(self.name):
            raise ValueError(f"Invalid macro variable: {self.name}")
        if self.default is not None and not isinstance(self.default, str):
            raise ValueError("Macro variable defaults must be strings")
        if self.summary:
            object.__setattr__(self, "summary", require_text(self.summary, "Variable summary"))

    @property
    def required(self) -> bool:
        """Return whether a binding must be supplied."""
        return self.default is None

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"name": self.name, "default": self.default, "summary": self.summary}


@dataclass(frozen=True, slots=True)
class MacroDefinition:
    """A named sequence of command templates with variables."""

    name: str
    summary: str
    steps: tuple[str, ...]
    variables: tuple[MacroVariable, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _NAME_PATTERN.match(self.name):
            raise ValueError(f"Invalid macro name: {self.name}")
        object.__setattr__(self, "summary", require_text(self.summary, "Macro summary"))
        steps = tuple(self.steps)
        if not steps:
            raise ValueError("A macro needs at least one step")
        if len(steps) > MAX_MACRO_STEPS:
            raise ValueError(f"A macro supports at most {MAX_MACRO_STEPS} steps")
        for step in steps:
            require_text(step, "Macro step", limit=MAX_ARGV)
        object.__setattr__(self, "steps", steps)
        variables = tuple(self.variables)
        if len(variables) > MAX_MACRO_VARIABLES:
            raise ValueError(f"A macro supports at most {MAX_MACRO_VARIABLES} variables")
        names = [variable.name for variable in variables]
        if len(set(names)) != len(names):
            raise ValueError("Macro variable names must be unique")
        for variable in variables:
            if not isinstance(variable, MacroVariable):
                raise ValueError("Macro variables must be MacroVariable values")
        object.__setattr__(self, "variables", variables)

    @property
    def required_variables(self) -> tuple[str, ...]:
        """Return the names that must be bound."""
        return tuple(variable.name for variable in self.variables if variable.required)

    def variable(self, name: str) -> MacroVariable | None:
        """Return a variable by name."""
        for variable in self.variables:
            if variable.name == name:
                return variable
        return None

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "summary": self.summary,
            "steps": list(self.steps),
            "variables": [variable.as_dict() for variable in self.variables],
        }


@dataclass(frozen=True, slots=True)
class MacroExpansion:
    """The invocations produced by expanding a macro."""

    macro: str
    invocations: tuple[Invocation, ...] = ()
    issues: tuple[ValidationIssue, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "invocations", tuple(self.invocations))
        object.__setattr__(self, "issues", tuple(self.issues))

    @property
    def ok(self) -> bool:
        """Return whether expansion produced no issues."""
        return not self.issues

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "macro": self.macro,
            "ok": self.ok,
            "invocations": [invocation.as_dict() for invocation in self.invocations],
            "issues": [issue.as_dict() for issue in self.issues],
        }


@dataclass(frozen=True, slots=True)
class DispatchResult:
    """A typed record of one invocation against the simulated context."""

    sequence: int
    command: str
    status: DispatchStatus
    dry_run: bool
    payload: Mapping[str, object] = field(default_factory=dict)
    issues: tuple[ValidationIssue, ...] = ()

    def __post_init__(self) -> None:
        require_int(self.sequence, "Dispatch sequence", minimum=1)
        object.__setattr__(self, "status", parse_enum(DispatchStatus, self.status, "status"))
        object.__setattr__(self, "payload", dict(self.payload))
        object.__setattr__(self, "issues", tuple(self.issues))

    @property
    def ok(self) -> bool:
        """Return whether the invocation succeeded."""
        return self.status is DispatchStatus.OK and not self.issues

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "command": self.command,
            "status": self.status.value,
            "dry_run": self.dry_run,
            "ok": self.ok,
            "payload": to_jsonable(dict(self.payload)),
            "issues": [issue.as_dict() for issue in self.issues],
        }


@dataclass(frozen=True, slots=True)
class Completion:
    """One completion candidate for a partially typed argument."""

    kind: CompletionKind
    value: str
    label: str = ""
    detail: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", parse_enum(CompletionKind, self.kind, "completion kind"))
        if not self.value:
            raise ValueError("Completion value cannot be blank")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind.value,
            "value": self.value,
            "label": self.label or self.value,
            "detail": self.detail,
        }


@dataclass(frozen=True, slots=True)
class HelpSection:
    """One titled block inside a help page."""

    title: str
    lines: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "lines", tuple(self.lines))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"title": self.title, "lines": list(self.lines)}


@dataclass(frozen=True, slots=True)
class HelpPage:
    """A structured help document rendered from command specifications."""

    title: str
    usage: str = ""
    sections: tuple[HelpSection, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "sections", tuple(self.sections))

    def render(self) -> str:
        """Render the page as plain text."""
        lines = [self.title]
        if self.usage:
            lines.extend(["", f"Usage: {self.usage}"])
        for section in self.sections:
            lines.extend(["", section.title])
            lines.extend(f"  {line}" for line in section.lines)
        return "\n".join(lines)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "title": self.title,
            "usage": self.usage,
            "sections": [section.as_dict() for section in self.sections],
        }


@dataclass(frozen=True, slots=True)
class ApiMeta:
    """Metadata attached to every automation API envelope."""

    request_id: str = ""
    version: str = API_VERSION
    page: int = 1
    per_page: int = 50
    total: int = 0
    etag: str = ""

    def __post_init__(self) -> None:
        if self.page < 1 or self.per_page < 1:
            raise ValueError("Page and per_page must be positive")
        if self.total < 0:
            raise ValueError("Total cannot be negative")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "request_id": self.request_id,
            "version": self.version,
            "page": self.page,
            "per_page": self.per_page,
            "total": self.total,
            "etag": self.etag,
        }


@dataclass(frozen=True, slots=True)
class ApiEnvelope(Generic[T]):
    """A success envelope carrying typed data and metadata."""

    data: T
    meta: ApiMeta = field(default_factory=ApiMeta)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"data": to_jsonable(self.data), "meta": self.meta.as_dict()}


@dataclass(frozen=True, slots=True)
class ApiErrorBody:
    """A structured error payload returned by failed routes."""

    code: str
    message: str
    details: Mapping[str, object] = field(default_factory=dict)
    issues: tuple[ValidationIssue, ...] = ()

    def __post_init__(self) -> None:
        if not self.code or not self.message:
            raise ValueError("Error code and message cannot be blank")
        object.__setattr__(self, "details", dict(self.details))
        object.__setattr__(self, "issues", tuple(self.issues))

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "code": self.code,
            "message": self.message,
            "details": to_jsonable(dict(self.details)),
            "issues": [issue.as_dict() for issue in self.issues],
        }


@dataclass(frozen=True, slots=True)
class ApiReply:
    """A status code paired with an envelope body."""

    status: int
    body: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.status, int) or not 100 <= self.status <= 599:
            raise ValueError(f"Invalid HTTP status: {self.status}")
        if not isinstance(self.body, Mapping):
            raise ValueError("Reply body must be a mapping")
        object.__setattr__(self, "body", dict(self.body))

    @property
    def ok(self) -> bool:
        """Return whether the reply indicates success."""
        return 200 <= self.status < 300

    @property
    def request_id(self) -> str:
        """Return the request id from the envelope metadata."""
        meta = self.body.get("meta")
        if isinstance(meta, Mapping):
            return str(meta.get("request_id", ""))
        return ""

    @property
    def etag(self) -> str:
        """Return the entity tag from the envelope metadata."""
        meta = self.body.get("meta")
        if isinstance(meta, Mapping):
            return str(meta.get("etag", ""))
        return ""

    def data(self) -> object:
        """Return the success payload, or ``None`` for an error reply."""
        return self.body.get("data") if self.ok else None

    def error(self) -> dict[str, object]:
        """Return the error payload, or an empty mapping for a success reply."""
        value = self.body.get("error")
        return dict(value) if isinstance(value, Mapping) else {}

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {"status": self.status, "body": dict(self.body)}
