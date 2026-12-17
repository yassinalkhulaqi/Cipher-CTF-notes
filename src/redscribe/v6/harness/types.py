"""Immutable contracts for the v6 testing harness.

The harness is a self-testing toolkit for the RedScribe codebase. Everything in
this module is deterministic: randomness comes from an explicit splitmix64
state that callers thread through generators, durations are abstract integer
ticks, and every identifier is derived from a monotonic sequence or a stable
checksum. No wall-clock value or process-global random source is ever used.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, TypeVar

from redscribe.v6.foundation.types import ValidationIssue, canonical_json

T = TypeVar("T")

HARNESS_VERSION = "1.0"
API_VERSION = "6.0"
DEFAULT_SEED = 20_260_101
MAX_SEED = 2**64 - 1
MAX_EXAMPLES = 500
MAX_SHRINK_STEPS = 200
MAX_FIXTURE_COUNT = 200
MAX_SUITE_CASES = 400
MAX_GENERATOR_DEPTH = 6
MAX_ALPHABET = 96
MAX_TEXT_LENGTH = 64
MAX_LIST_SIZE = 32
MAX_CHOICE_OPTIONS = 32
MAX_MAPPING_FIELDS = 16
MAX_PATH_LENGTH = 200
MAX_NAME_LENGTH = 96
MAX_TAGS = 8
MAX_DIFF_LINES = 200
MAX_SHRINK_CANDIDATES = 8
DEFAULT_EXAMPLES = 50
DEFAULT_SHRINK_LIMIT = 100

_MASK = 2**64 - 1
_GOLDEN = 0x9E3779B97F4A7C15
_MIX_ONE = 0xBF58476D1CE4E5B9
_MIX_TWO = 0x94D049BB133111EB

_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$")
_PATH_SEGMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_PRINTABLE = re.compile(r"^[\x20-\x7e]+$")
_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


class GeneratorKind(str, Enum):
    """Discriminators for the built-in value generators."""

    INT_RANGE = "int_range"
    TEXT = "text"
    LIST = "list"
    CHOICE = "choice"
    MAPPING = "mapping"
    CONSTANT = "constant"

    @classmethod
    def parse(cls, value: GeneratorKind | str) -> GeneratorKind:
        """Parse a generator kind from text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown generator kind: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class FixtureKind(str, Enum):
    """Record shapes understood by the fixture factory."""

    ENTITY = "entity"
    EVENT = "event"
    DOCUMENT = "document"
    COMMAND = "command"
    FINDING = "finding"

    @classmethod
    def parse(cls, value: FixtureKind | str) -> FixtureKind:
        """Parse a fixture kind from text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown fixture kind: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class CaseStatus(str, Enum):
    """Terminal status of one harness case."""

    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"
    ERROR = "error"

    @classmethod
    def parse(cls, value: CaseStatus | str) -> CaseStatus:
        """Parse a case status from text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown case status: {value}")

    @property
    def rank(self) -> int:
        """Return a severity rank where errors dominate passes."""
        return {
            CaseStatus.PASSED: 0,
            CaseStatus.SKIPPED: 1,
            CaseStatus.FAILED: 2,
            CaseStatus.ERROR: 3,
        }[self]

    def worst(self, other: CaseStatus | str) -> CaseStatus:
        """Return the louder of two statuses."""
        candidate = CaseStatus.parse(other)
        return self if self.rank >= candidate.rank else candidate

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class CaseKind(str, Enum):
    """Execution strategies for suite cases."""

    ASSERTION = "assertion"
    FIXTURE = "fixture"
    PROPERTY = "property"

    @classmethod
    def parse(cls, value: CaseKind | str) -> CaseKind:
        """Parse a case kind from text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown case kind: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class GoldenStatus(str, Enum):
    """Outcome of comparing an output against a golden file."""

    MATCH = "match"
    MISMATCH = "mismatch"
    MISSING = "missing"
    STALE = "stale"
    UPDATED = "updated"

    @classmethod
    def parse(cls, value: GoldenStatus | str) -> GoldenStatus:
        """Parse a golden status from text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown golden status: {value}")

    @property
    def ok(self) -> bool:
        """Return whether the status is acceptable."""
        return self in {GoldenStatus.MATCH, GoldenStatus.UPDATED}

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class ApprovalStatus(str, Enum):
    """Outcome of one snapshot assertion."""

    APPROVED = "approved"
    RECEIVED = "received"
    MISSING = "missing"
    STALE = "stale"

    @classmethod
    def parse(cls, value: ApprovalStatus | str) -> ApprovalStatus:
        """Parse an approval status from text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown approval status: {value}")

    @property
    def ok(self) -> bool:
        """Return whether the snapshot is approved."""
        return self is ApprovalStatus.APPROVED

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class ReportFormat(str, Enum):
    """Supported renderings of a harness report."""

    TEXT = "text"
    JSON = "json"
    MARKDOWN = "markdown"

    @classmethod
    def parse(cls, value: ReportFormat | str) -> ReportFormat:
        """Parse a report format from text."""
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown report format: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


@dataclass(frozen=True, slots=True)
class PrngState:
    """An explicit splitmix64 state that is threaded through generators.

    The state carries its own seed and a monotonic counter. Every draw returns
    a new state, so callers can snapshot, fork and replay sequences without
    relying on the process-global ``random`` module.
    """

    seed: int = DEFAULT_SEED
    counter: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.seed, int) or isinstance(self.seed, bool):
            raise ValueError("PRNG seed must be an integer")
        if not 0 <= self.seed <= MAX_SEED:
            raise ValueError(f"PRNG seed must be between 0 and {MAX_SEED}")
        if not isinstance(self.counter, int) or isinstance(self.counter, bool):
            raise ValueError("PRNG counter must be an integer")
        if self.counter < 0:
            raise ValueError("PRNG counter cannot be negative")

    def next_u64(self) -> tuple[PrngState, int]:
        """Return the next unsigned 64-bit draw and the advanced state."""
        position = self.counter + 1
        mixed = (self.seed + position * _GOLDEN) & _MASK
        mixed = ((mixed ^ (mixed >> 30)) * _MIX_ONE) & _MASK
        mixed = ((mixed ^ (mixed >> 27)) * _MIX_TWO) & _MASK
        mixed = (mixed ^ (mixed >> 31)) & _MASK
        return PrngState(seed=self.seed, counter=position), mixed

    def next_below(self, bound: int) -> tuple[PrngState, int]:
        """Return a draw in ``[0, bound)`` using a deterministic modulus."""
        if not isinstance(bound, int) or isinstance(bound, bool) or bound < 1:
            raise ValueError("Bound must be a positive integer")
        state, value = self.next_u64()
        return state, value % bound

    def next_int(self, minimum: int, maximum: int) -> tuple[PrngState, int]:
        """Return a draw in the inclusive integer range."""
        if minimum > maximum:
            raise ValueError("Minimum cannot exceed maximum")
        state, offset = self.next_below(maximum - minimum + 1)
        return state, minimum + offset

    def choice(self, options: Sequence[T]) -> tuple[PrngState, T]:
        """Return one option and the advanced state."""
        if not options:
            raise ValueError("Cannot choose from an empty sequence")
        state, index = self.next_below(len(options))
        return state, options[index]

    def shuffle(self, values: Sequence[T]) -> tuple[PrngState, tuple[T, ...]]:
        """Return a deterministically shuffled copy of a sequence."""
        items = list(values)
        state = self
        for position in range(len(items) - 1, 0, -1):
            state, index = state.next_below(position + 1)
            items[position], items[index] = items[index], items[position]
        return state, tuple(items)

    def fork(self, stream: int) -> PrngState:
        """Derive an independent state for a numbered stream."""
        if not isinstance(stream, int) or isinstance(stream, bool) or stream < 0:
            raise ValueError("Stream must be a non-negative integer")
        _, mixed = self.next_u64()
        derived = (mixed ^ ((stream + 1) * _GOLDEN)) & _MASK
        return PrngState(seed=derived, counter=0)

    def as_dict(self) -> dict[str, int]:
        """Return a JSON-safe representation."""
        return {"seed": self.seed, "counter": self.counter}


@dataclass(frozen=True, slots=True)
class IntRange:
    """Inclusive integer generator that shrinks toward its lower bound."""

    minimum: int = 0
    maximum: int = 100

    def __post_init__(self) -> None:
        for value in (self.minimum, self.maximum):
            if not isinstance(value, int) or isinstance(value, bool):
                raise ValueError("Int range bounds must be integers")
        if self.minimum > self.maximum:
            raise ValueError("Int range minimum cannot exceed maximum")

    @property
    def span(self) -> int:
        """Return the number of representable values."""
        return self.maximum - self.minimum + 1

    def generate(self, rng: PrngState) -> tuple[PrngState, int]:
        """Draw one value."""
        return rng.next_int(self.minimum, self.maximum)

    def shrink(self, value: int) -> tuple[int, ...]:
        """Return smaller candidates, the lower bound first, then halving steps."""
        if not self.minimum <= value <= self.maximum:
            return ()
        if value == self.minimum:
            return ()
        candidates: list[int] = [self.minimum]
        step = value - self.minimum
        while step > 1:
            step //= 2
            candidate = value - step
            if candidate != self.minimum:
                candidates.append(candidate)
        return tuple(candidates[:MAX_SHRINK_CANDIDATES])

    def describe(self) -> str:
        """Return a compact human label."""
        return f"int[{self.minimum}..{self.maximum}]"

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {"kind": self.kind.value, "minimum": self.minimum, "maximum": self.maximum}

    @property
    def kind(self) -> GeneratorKind:
        """Return the generator discriminator."""
        return GeneratorKind.INT_RANGE


@dataclass(frozen=True, slots=True)
class TextGen:
    """String generator drawing characters from an explicit alphabet."""

    alphabet: str = "abcdefghijklmnopqrstuvwxyz"
    min_length: int = 0
    max_length: int = 12

    def __post_init__(self) -> None:
        if not isinstance(self.alphabet, str) or not _PRINTABLE.match(self.alphabet):
            raise ValueError("Alphabet must be printable ASCII text")
        if len(set(self.alphabet)) != len(self.alphabet):
            raise ValueError("Alphabet characters must be unique")
        if len(self.alphabet) > MAX_ALPHABET:
            raise ValueError(f"Alphabet supports at most {MAX_ALPHABET} characters")
        for value in (self.min_length, self.max_length):
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError("Text lengths must be non-negative integers")
        if self.min_length > self.max_length:
            raise ValueError("Text minimum length cannot exceed maximum")
        if self.max_length > MAX_TEXT_LENGTH:
            raise ValueError(f"Text length cannot exceed {MAX_TEXT_LENGTH}")

    def generate(self, rng: PrngState) -> tuple[PrngState, str]:
        """Draw one string."""
        state, length = rng.next_int(self.min_length, self.max_length)
        characters: list[str] = []
        for _ in range(length):
            state, index = state.next_below(len(self.alphabet))
            characters.append(self.alphabet[index])
        return state, "".join(characters)

    def shrink(self, value: str) -> tuple[str, ...]:
        """Return shorter and simpler strings."""
        candidates: list[str] = []
        for length in (self.min_length, len(value) // 2, len(value) - 1):
            if self.min_length <= length < len(value):
                candidates.append(value[:length])
        first = self.alphabet[0]
        for index, character in enumerate(value):
            if character != first:
                candidates.append(value[:index] + first + value[index + 1 :])
        return tuple(dict.fromkeys(candidates[:MAX_SHRINK_CANDIDATES]))

    def describe(self) -> str:
        """Return a compact human label."""
        return f"text[{self.min_length}..{self.max_length}] of {len(self.alphabet)} chars"

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind.value,
            "alphabet": self.alphabet,
            "min_length": self.min_length,
            "max_length": self.max_length,
        }

    @property
    def kind(self) -> GeneratorKind:
        """Return the generator discriminator."""
        return GeneratorKind.TEXT


@dataclass(frozen=True, slots=True)
class ChoiceGen:
    """Generator picking one entry from a fixed ordered tuple."""

    options: tuple[str, ...] = ("alpha", "beta")

    def __post_init__(self) -> None:
        if not self.options:
            raise ValueError("Choice generator requires at least one option")
        if len(self.options) > MAX_CHOICE_OPTIONS:
            raise ValueError(f"Choice supports at most {MAX_CHOICE_OPTIONS} options")
        if len(set(self.options)) != len(self.options):
            raise ValueError("Choice options must be unique")
        for option in self.options:
            if not isinstance(option, str) or not option:
                raise ValueError("Choice options must be non-empty strings")

    def generate(self, rng: PrngState) -> tuple[PrngState, str]:
        """Draw one option."""
        return rng.choice(self.options)

    def shrink(self, value: str) -> tuple[str, ...]:
        """Return earlier options as simpler candidates."""
        if value not in self.options:
            return ()
        return self.options[: self.options.index(value)]

    def describe(self) -> str:
        """Return a compact human label."""
        return f"choice[{len(self.options)}]"

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {"kind": self.kind.value, "options": list(self.options)}

    @property
    def kind(self) -> GeneratorKind:
        """Return the generator discriminator."""
        return GeneratorKind.CHOICE


@dataclass(frozen=True, slots=True)
class ConstantGen:
    """Generator that always yields the same text value."""

    value: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.value, str):
            raise ValueError("Constant generator value must be text")

    def generate(self, rng: PrngState) -> tuple[PrngState, str]:
        """Return the constant without advancing the state."""
        return rng, self.value

    def shrink(self, value: str) -> tuple[str, ...]:
        """Constants have no simpler form."""
        return ()

    def describe(self) -> str:
        """Return a compact human label."""
        return f"const({self.value!r})"

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {"kind": self.kind.value, "value": self.value}

    @property
    def kind(self) -> GeneratorKind:
        """Return the generator discriminator."""
        return GeneratorKind.CONSTANT


@dataclass(frozen=True, slots=True)
class ListGen:
    """Homogeneous list generator with bounded size."""

    element: Generator = field(default_factory=ConstantGen)
    min_size: int = 0
    max_size: int = 5

    def __post_init__(self) -> None:
        if not is_generator(self.element):
            raise ValueError("List element must be a generator")
        for value in (self.min_size, self.max_size):
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError("List sizes must be non-negative integers")
        if self.min_size > self.max_size:
            raise ValueError("List minimum size cannot exceed maximum")
        if self.max_size > MAX_LIST_SIZE:
            raise ValueError(f"List size cannot exceed {MAX_LIST_SIZE}")

    def generate(self, rng: PrngState) -> tuple[PrngState, list[Any]]:
        """Draw one list."""
        state, size = rng.next_int(self.min_size, self.max_size)
        items: list[Any] = []
        for _ in range(size):
            state, item = generate(self.element, state)
            items.append(item)
        return state, items

    def shrink(self, value: Sequence[Any]) -> tuple[list[Any], ...]:
        """Return shorter lists and lists with a simpler first element."""
        items = list(value)
        candidates: list[list[Any]] = []
        if len(items) > self.min_size:
            for target in (max(self.min_size, len(items) // 2), len(items) - 1):
                if target < len(items) and target >= self.min_size:
                    candidates.append(items[:target])
            if self.min_size < len(items) - 1:
                candidates.append(items[self.min_size :])
        for index, item in enumerate(items):
            shrunk = shrink_candidates(self.element, item)
            if shrunk:
                candidates.append([*items[:index], shrunk[0], *items[index + 1 :]])
                break
        return tuple(candidates[:MAX_SHRINK_CANDIDATES])

    def describe(self) -> str:
        """Return a compact human label."""
        return f"list[{self.min_size}..{self.max_size}] of {describe_generator(self.element)}"

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind.value,
            "element": self.element.as_dict(),
            "min_size": self.min_size,
            "max_size": self.max_size,
        }

    @property
    def kind(self) -> GeneratorKind:
        """Return the generator discriminator."""
        return GeneratorKind.LIST


@dataclass(frozen=True, slots=True)
class MappingGen:
    """Record generator combining named field generators in sorted order."""

    fields: tuple[tuple[str, Generator], ...] = ()

    def __post_init__(self) -> None:
        if not self.fields:
            raise ValueError("Mapping generator requires at least one field")
        if len(self.fields) > MAX_MAPPING_FIELDS:
            raise ValueError(f"Mapping supports at most {MAX_MAPPING_FIELDS} fields")
        names = [name for name, _ in self.fields]
        if len(set(names)) != len(names):
            raise ValueError("Mapping field names must be unique")
        for name, spec in self.fields:
            if not isinstance(name, str) or not _NAME_PATTERN.match(name.replace("-", "_")):
                raise ValueError(f"Invalid mapping field name: {name}")
            if not is_generator(spec):
                raise ValueError(f"Field {name} must hold a generator")

    def generate(self, rng: PrngState) -> tuple[PrngState, dict[str, Any]]:
        """Draw one record."""
        state = rng
        record: dict[str, Any] = {}
        for name, spec in self.fields:
            state, record[name] = generate(spec, state)
        return state, record

    def shrink(self, value: Mapping[str, Any]) -> tuple[dict[str, Any], ...]:
        """Return records with one field simplified at a time."""
        candidates: list[dict[str, Any]] = []
        for name, spec in self.fields:
            if name not in value:
                continue
            for shrunk in shrink_candidates(spec, value[name])[:1]:
                candidate = dict(value)
                candidate[name] = shrunk
                candidates.append(candidate)
        return tuple(candidates[:MAX_SHRINK_CANDIDATES])

    def describe(self) -> str:
        """Return a compact human label."""
        names = ",".join(name for name, _ in self.fields)
        return f"mapping{{{names}}}"

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "kind": self.kind.value,
            "fields": {name: spec.as_dict() for name, spec in self.fields},
        }

    @property
    def kind(self) -> GeneratorKind:
        """Return the generator discriminator."""
        return GeneratorKind.MAPPING


Generator = IntRange | TextGen | ListGen | ChoiceGen | MappingGen | ConstantGen

_GENERATOR_TYPES: tuple[type[Any], ...] = (
    IntRange,
    TextGen,
    ListGen,
    ChoiceGen,
    MappingGen,
    ConstantGen,
)


def is_generator(value: object) -> bool:
    """Return whether a value is a supported generator."""
    return isinstance(value, _GENERATOR_TYPES)


def generate(spec: Generator, rng: PrngState) -> tuple[PrngState, Any]:
    """Draw one value from any generator, returning the advanced state."""
    if isinstance(spec, IntRange):
        return spec.generate(rng)
    if isinstance(spec, TextGen):
        return spec.generate(rng)
    if isinstance(spec, ListGen):
        return spec.generate(rng)
    if isinstance(spec, ChoiceGen):
        return spec.generate(rng)
    if isinstance(spec, MappingGen):
        return spec.generate(rng)
    return spec.generate(rng)


def shrink_candidates(spec: Generator, value: Any) -> tuple[Any, ...]:
    """Return simpler values for a generated value, closest first."""
    if isinstance(spec, IntRange) and isinstance(value, int) and not isinstance(value, bool):
        return spec.shrink(value)
    if isinstance(spec, TextGen) and isinstance(value, str):
        return spec.shrink(value)
    if isinstance(spec, ListGen) and isinstance(value, list):
        return spec.shrink(value)
    if isinstance(spec, ChoiceGen) and isinstance(value, str):
        return spec.shrink(value)
    if isinstance(spec, MappingGen) and isinstance(value, Mapping):
        return spec.shrink(value)
    return ()


def generator_depth(spec: Generator) -> int:
    """Return the nesting depth of a generator tree."""
    if isinstance(spec, ListGen):
        return 1 + generator_depth(spec.element)
    if isinstance(spec, MappingGen):
        deepest = 0
        for _, child in spec.fields:
            deepest = max(deepest, generator_depth(child))
        return 1 + deepest
    return 1


def describe_generator(spec: Generator) -> str:
    """Return a compact human label for a generator."""
    return spec.describe()


def generator_from_mapping(raw: Mapping[str, Any]) -> Generator:
    """Build a generator from a declarative mapping.

    Raises:
        ValueError: when the mapping is malformed or names an unknown kind.
    """
    if not isinstance(raw, Mapping):
        raise ValueError("Generator must be a mapping")
    kind = GeneratorKind.parse(str(raw.get("kind", "")))
    if kind is GeneratorKind.INT_RANGE:
        return IntRange(
            minimum=_int_field(raw, "minimum", 0),
            maximum=_int_field(raw, "maximum", 100),
        )
    if kind is GeneratorKind.TEXT:
        return TextGen(
            alphabet=_text_field(raw, "alphabet", "abcdefghijklmnopqrstuvwxyz"),
            min_length=_int_field(raw, "min_length", 0),
            max_length=_int_field(raw, "max_length", 12),
        )
    if kind is GeneratorKind.CHOICE:
        options = raw.get("options", ())
        if isinstance(options, (str, bytes)) or not isinstance(options, Sequence):
            raise ValueError("Choice options must be a sequence")
        return ChoiceGen(options=tuple(str(option) for option in options))
    if kind is GeneratorKind.CONSTANT:
        return ConstantGen(value=_text_field(raw, "value", ""))
    if kind is GeneratorKind.LIST:
        element = raw.get("element")
        if not isinstance(element, Mapping):
            raise ValueError("List generator requires an element generator")
        return ListGen(
            element=generator_from_mapping(element),
            min_size=_int_field(raw, "min_size", 0),
            max_size=_int_field(raw, "max_size", 5),
        )
    fields = raw.get("fields", {})
    if not isinstance(fields, Mapping) or not fields:
        raise ValueError("Mapping generator requires a fields mapping")
    pairs: list[tuple[str, Generator]] = []
    for name in sorted(fields):
        child = fields[name]
        if not isinstance(child, Mapping):
            raise ValueError(f"Mapping field {name} must be a generator mapping")
        pairs.append((str(name), generator_from_mapping(child)))
    return MappingGen(fields=tuple(pairs))


def _int_field(raw: Mapping[str, Any], key: str, default: int) -> int:
    """Read an integer field from a declarative mapping."""
    value = raw.get(key, default)
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"Generator field {key} must be an integer")
    return value


def _text_field(raw: Mapping[str, Any], key: str, default: str) -> str:
    """Read a text field from a declarative mapping."""
    value = raw.get(key, default)
    if not isinstance(value, str):
        raise ValueError(f"Generator field {key} must be text")
    return value


def normalize_relative_path(raw: str) -> str:
    """Normalize a relative repository path used for golden and snapshot files.

    Raises:
        ValueError: for absolute paths, parent traversal or invalid segments.
    """
    if not isinstance(raw, str):
        raise ValueError("Path must be a string")
    text = raw.strip().replace("\\", "/")
    if not text:
        raise ValueError("Path cannot be blank")
    if text.startswith("/") or re.match(r"^[A-Za-z]:", text):
        raise ValueError("Path must be relative")
    parts = [part for part in text.split("/") if part not in ("", ".")]
    if not parts:
        raise ValueError("Path must name a file")
    for part in parts:
        if part == "..":
            raise ValueError("Path cannot contain '..'")
        if not _PATH_SEGMENT.match(part):
            raise ValueError(f"Invalid path segment: {part}")
    normalized = "/".join(parts)
    if len(normalized) > MAX_PATH_LENGTH:
        raise ValueError(f"Path exceeds {MAX_PATH_LENGTH} characters")
    return normalized


def stable_checksum(value: object) -> str:
    """Return the SHA-256 checksum of the canonical JSON form of a value."""
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def text_checksum(text: str) -> str:
    """Return the SHA-256 checksum of raw text."""
    if not isinstance(text, str):
        raise ValueError("Checksum input must be text")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sequence_id(prefix: str, value: int, *, width: int = 4) -> str:
    """Render a deterministic ``prefix-0001`` identifier."""
    if not isinstance(prefix, str) or not prefix:
        raise ValueError("Sequence prefix cannot be blank")
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError("Sequence value must be a non-negative integer")
    return f"{prefix}-{value:0{width}d}"


@dataclass(frozen=True, slots=True)
class FixtureSpec:
    """A declarative recipe for a deterministic set of fixture records."""

    name: str
    kind: FixtureKind = FixtureKind.ENTITY
    count: int = 1
    start: int = 1
    template: Mapping[str, Any] = field(default_factory=dict)
    overrides: Mapping[str, Any] = field(default_factory=dict)
    pinned: tuple[tuple[int, Mapping[str, Any]], ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _NAME_PATTERN.match(self.name):
            raise ValueError(f"Invalid fixture name: {self.name}")
        if isinstance(self.kind, str):
            object.__setattr__(self, "kind", FixtureKind.parse(self.kind))
        if not isinstance(self.count, int) or isinstance(self.count, bool):
            raise ValueError("Fixture count must be an integer")
        if not 1 <= self.count <= MAX_FIXTURE_COUNT:
            raise ValueError(f"Fixture count must be between 1 and {MAX_FIXTURE_COUNT}")
        if not isinstance(self.start, int) or isinstance(self.start, bool) or self.start < 1:
            raise ValueError("Fixture start must be a positive integer")
        for label, value in (("template", self.template), ("overrides", self.overrides)):
            if not isinstance(value, Mapping):
                raise ValueError(f"Fixture {label} must be a mapping")
            for key in value:
                if not isinstance(key, str) or not key:
                    raise ValueError(f"Fixture {label} keys must be non-empty strings")
            object.__setattr__(self, label, dict(value))
        resolved: list[tuple[int, dict[str, Any]]] = []
        seen: set[int] = set()
        for entry in self.pinned:
            if not isinstance(entry, tuple) or len(entry) != 2:
                raise ValueError("Pinned overrides must be (index, mapping) pairs")
            index, updates = entry
            if not isinstance(index, int) or isinstance(index, bool):
                raise ValueError("Pinned override index must be an integer")
            if not self.start <= index < self.start + self.count:
                raise ValueError(f"Pinned override index out of range: {index}")
            if index in seen:
                raise ValueError(f"Duplicate pinned override index: {index}")
            if not isinstance(updates, Mapping):
                raise ValueError("Pinned override must be a mapping")
            seen.add(index)
            resolved.append((index, dict(updates)))
        object.__setattr__(self, "pinned", tuple(resolved))

    @property
    def end(self) -> int:
        """Return the last sequence number produced by this spec."""
        return self.start + self.count - 1

    def overrides_for(self, sequence: int) -> dict[str, Any]:
        """Return merged template, pinned and shared overrides for one record."""
        merged = dict(self.template)
        merged.update(self.overrides)
        for index, updates in self.pinned:
            if index == sequence:
                merged.update(updates)
        return merged

    def ids(self) -> tuple[str, ...]:
        """Return the deterministic identifiers this spec produces."""
        return tuple(
            sequence_id(self.kind.value, sequence) for sequence in range(self.start, self.end + 1)
        )

    def with_override(self, key: str, value: Any) -> FixtureSpec:
        """Return a copy with one extra shared override."""
        merged = dict(self.overrides)
        merged[key] = value
        return FixtureSpec(
            name=self.name,
            kind=self.kind,
            count=self.count,
            start=self.start,
            template=dict(self.template),
            overrides=merged,
            pinned=self.pinned,
        )

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "kind": self.kind.value,
            "count": self.count,
            "start": self.start,
            "template": dict(self.template),
            "overrides": dict(self.overrides),
            "pinned": [
                {"index": index, "overrides": dict(updates)} for index, updates in self.pinned
            ],
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> FixtureSpec:
        """Build a spec from its declarative mapping form."""
        if not isinstance(raw, Mapping):
            raise ValueError("Fixture spec must be a mapping")
        name = raw.get("name")
        if not isinstance(name, str):
            raise ValueError("Fixture spec requires a name")
        kind = FixtureKind.parse(str(raw.get("kind", FixtureKind.ENTITY.value)))
        template = raw.get("template", {})
        overrides = raw.get("overrides", {})
        if not isinstance(template, Mapping) or not isinstance(overrides, Mapping):
            raise ValueError("Fixture template and overrides must be mappings")
        pinned_raw = raw.get("pinned", ())
        if isinstance(pinned_raw, (str, bytes)) or not isinstance(pinned_raw, Sequence):
            raise ValueError("Fixture pinned overrides must be a sequence")
        pinned: list[tuple[int, Mapping[str, Any]]] = []
        for entry in pinned_raw:
            if not isinstance(entry, Mapping):
                raise ValueError("Pinned overrides must be mappings")
            index = entry.get("index")
            updates = entry.get("overrides", {})
            if not isinstance(index, int) or isinstance(index, bool):
                raise ValueError("Pinned override requires an integer index")
            if not isinstance(updates, Mapping):
                raise ValueError("Pinned override updates must be a mapping")
            pinned.append((index, dict(updates)))
        return cls(
            name=name,
            kind=kind,
            count=_as_int(raw.get("count", 1), "count"),
            start=_as_int(raw.get("start", 1), "start"),
            template=dict(template),
            overrides=dict(overrides),
            pinned=tuple(pinned),
        )


@dataclass(frozen=True, slots=True)
class FixtureRecord:
    """One deterministic fixture record with a sequence-derived identity."""

    id: str
    sequence: int
    kind: FixtureKind
    fields: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not _IDENTIFIER.match(self.id):
            raise ValueError(f"Invalid fixture record id: {self.id}")
        if not isinstance(self.sequence, int) or isinstance(self.sequence, bool):
            raise ValueError("Fixture sequence must be an integer")
        if self.sequence < 1:
            raise ValueError("Fixture sequence must be positive")
        if isinstance(self.kind, str):
            object.__setattr__(self, "kind", FixtureKind.parse(self.kind))
        if not isinstance(self.fields, Mapping):
            raise ValueError("Fixture fields must be a mapping")
        object.__setattr__(self, "fields", dict(self.fields))

    def value(self, key: str, default: Any = None) -> Any:
        """Return one field value."""
        return self.fields.get(key, default)

    def with_field(self, key: str, value: Any) -> FixtureRecord:
        """Return a copy with one field replaced."""
        merged = dict(self.fields)
        merged[key] = value
        return FixtureRecord(id=self.id, sequence=self.sequence, kind=self.kind, fields=merged)

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "sequence": self.sequence,
            "kind": self.kind.value,
            "fields": dict(self.fields),
        }


@dataclass(frozen=True, slots=True)
class FixtureSet:
    """The records produced by one fixture spec."""

    spec: FixtureSpec
    records: tuple[FixtureRecord, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.spec, FixtureSpec):
            raise ValueError("FixtureSet requires a FixtureSpec")
        object.__setattr__(self, "records", tuple(self.records))
        identifiers = [record.id for record in self.records]
        if len(set(identifiers)) != len(identifiers):
            raise ValueError("Fixture records must have unique ids")
        for record in self.records:
            if record.kind is not self.spec.kind:
                raise ValueError("Fixture record kind must match its spec")

    def ids(self) -> tuple[str, ...]:
        """Return record identifiers in sequence order."""
        return tuple(record.id for record in self.records)

    def by_id(self, identifier: str) -> FixtureRecord | None:
        """Return one record by identifier."""
        for record in self.records:
            if record.id == identifier:
                return record
        return None

    def by_kind(self, kind: FixtureKind | str) -> tuple[FixtureRecord, ...]:
        """Return records matching a kind."""
        resolved = FixtureKind.parse(kind)
        return tuple(record for record in self.records if record.kind is resolved)

    def checksum(self) -> str:
        """Return a stable checksum of every record."""
        return stable_checksum([record.as_dict() for record in self.records])

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "spec": self.spec.as_dict(),
            "records": [record.as_dict() for record in self.records],
            "checksum": self.checksum(),
        }


@dataclass(frozen=True, slots=True)
class GoldenEntry:
    """One canonical golden file with a content checksum."""

    path: str
    content: str
    checksum: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", normalize_relative_path(self.path))
        if not isinstance(self.content, str):
            raise ValueError("Golden content must be text")
        expected = text_checksum(self.content)
        if self.checksum and self.checksum != expected:
            raise ValueError(f"Golden checksum mismatch for {self.path}")
        object.__setattr__(self, "checksum", expected)

    @classmethod
    def of(cls, path: str, value: object) -> GoldenEntry:
        """Build an entry by canonically serializing a value."""
        return cls(path=path, content=canonical_json(value))

    def value(self) -> Any:
        """Decode the canonical content back into a value."""
        return json.loads(self.content)

    def matches(self, content: str) -> bool:
        """Return whether new content equals the stored content."""
        return self.content == content

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {"path": self.path, "content": self.content, "checksum": self.checksum}


@dataclass(frozen=True, slots=True)
class DiffLine:
    """One line of a stable golden-file diff."""

    change: str
    text: str

    def __post_init__(self) -> None:
        if self.change not in {" ", "-", "+", "@"}:
            raise ValueError(f"Invalid diff marker: {self.change}")

    @property
    def kind(self) -> str:
        """Return a named marker for rendering."""
        return {
            " ": "context",
            "-": "removed",
            "+": "added",
            "@": "header",
        }[self.change]

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {"change": self.change, "text": self.text}


@dataclass(frozen=True, slots=True)
class GoldenDiff:
    """A deterministic line diff between expected and received content."""

    path: str
    lines: tuple[DiffLine, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "lines", tuple(self.lines))

    @property
    def empty(self) -> bool:
        """Return whether no line differs."""
        return not any(line.change in {"-", "+"} for line in self.lines)

    @property
    def added(self) -> int:
        """Return the number of added lines."""
        return sum(1 for line in self.lines if line.change == "+")

    @property
    def removed(self) -> int:
        """Return the number of removed lines."""
        return sum(1 for line in self.lines if line.change == "-")

    def render(self) -> str:
        """Render the diff as stable unified-style text."""
        body = [f"{line.change}{line.text}" for line in self.lines]
        return "\n".join([f"@@ {self.path} @@", *body])

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "path": self.path,
            "lines": [line.as_dict() for line in self.lines],
            "added": self.added,
            "removed": self.removed,
        }


def diff_lines(path: str, expected: str, received: str) -> GoldenDiff:
    """Compute a stable line diff with removals ordered before additions."""
    left = expected.splitlines()
    right = received.splitlines()
    if len(left) > MAX_DIFF_LINES:
        left = [*left[:MAX_DIFF_LINES], "… (truncated)"]
    if len(right) > MAX_DIFF_LINES:
        right = [*right[:MAX_DIFF_LINES], "… (truncated)"]
    table: list[list[int]] = [[0] * (len(right) + 1) for _ in range(len(left) + 1)]
    for i in range(len(left) - 1, -1, -1):
        for j in range(len(right) - 1, -1, -1):
            if left[i] == right[j]:
                table[i][j] = table[i + 1][j + 1] + 1
            else:
                table[i][j] = max(table[i + 1][j], table[i][j + 1])
    lines: list[DiffLine] = []
    i = 0
    j = 0
    while i < len(left) and j < len(right):
        if left[i] == right[j]:
            lines.append(DiffLine(" ", left[i]))
            i += 1
            j += 1
        elif table[i + 1][j] >= table[i][j + 1]:
            lines.append(DiffLine("-", left[i]))
            i += 1
        else:
            lines.append(DiffLine("+", right[j]))
            j += 1
    lines.extend(DiffLine("-", line) for line in left[i:])
    lines.extend(DiffLine("+", line) for line in right[j:])
    return GoldenDiff(path=path, lines=tuple(lines))


@dataclass(frozen=True, slots=True)
class GoldenResult:
    """The outcome of checking one output against its golden file."""

    path: str
    status: GoldenStatus
    received: str
    expected: str | None = None
    diff: GoldenDiff | None = None

    def __post_init__(self) -> None:
        if isinstance(self.status, str):
            object.__setattr__(self, "status", GoldenStatus.parse(self.status))
        object.__setattr__(self, "path", normalize_relative_path(self.path))

    @property
    def ok(self) -> bool:
        """Return whether the check is acceptable."""
        return self.status.ok

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "path": self.path,
            "status": self.status.value,
            "ok": self.ok,
            "expected": self.expected,
            "received": self.received,
            "diff": None if self.diff is None else self.diff.as_dict(),
        }


@dataclass(frozen=True, slots=True)
class SnapshotApproval:
    """One path-based snapshot assertion with approved and received content."""

    path: str
    received: str
    status: ApprovalStatus
    approved: str | None = None
    diff: GoldenDiff | None = None

    def __post_init__(self) -> None:
        if isinstance(self.status, str):
            object.__setattr__(self, "status", ApprovalStatus.parse(self.status))
        object.__setattr__(self, "path", normalize_relative_path(self.path))

    @property
    def ok(self) -> bool:
        """Return whether the snapshot is approved."""
        return self.status.ok

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "path": self.path,
            "status": self.status.value,
            "ok": self.ok,
            "approved": self.approved,
            "received": self.received,
            "diff": None if self.diff is None else self.diff.as_dict(),
        }


@dataclass(frozen=True, slots=True)
class TestFailure:
    """Structured failure detail attached to a case."""

    message: str
    expected: str = ""
    actual: str = ""
    path: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.message, str) or not self.message.strip():
            raise ValueError("Failure message cannot be blank")

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-safe representation."""
        return {
            "message": self.message,
            "expected": self.expected,
            "actual": self.actual,
            "path": self.path,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> TestFailure:
        """Build a failure from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Failure must be a mapping")
        return cls(
            message=str(raw.get("message", "")),
            expected=str(raw.get("expected", "")),
            actual=str(raw.get("actual", "")),
            path=str(raw.get("path", "")),
        )


@dataclass(frozen=True, slots=True)
class TestCaseResult:
    """The recorded outcome of one suite case."""

    id: str
    suite: str
    name: str
    status: CaseStatus
    ticks: int = 0
    failure: TestFailure | None = None

    def __post_init__(self) -> None:
        if isinstance(self.status, str):
            object.__setattr__(self, "status", CaseStatus.parse(self.status))
        if not isinstance(self.id, str) or not _IDENTIFIER.match(self.id):
            raise ValueError(f"Invalid case id: {self.id}")
        if not isinstance(self.suite, str) or not self.suite:
            raise ValueError("Case suite cannot be blank")
        if not isinstance(self.name, str) or not self.name:
            raise ValueError("Case name cannot be blank")
        if not isinstance(self.ticks, int) or isinstance(self.ticks, bool) or self.ticks < 0:
            raise ValueError("Case ticks must be a non-negative integer")
        if self.status is CaseStatus.PASSED and self.failure is not None:
            raise ValueError("Passed cases cannot carry a failure")
        if self.failure is not None and not isinstance(self.failure, TestFailure):
            raise ValueError("Case failure must be a TestFailure")

    @property
    def passed(self) -> bool:
        """Return whether the case passed."""
        return self.status is CaseStatus.PASSED

    @property
    def failed(self) -> bool:
        """Return whether the case failed."""
        return self.status is CaseStatus.FAILED

    @property
    def skipped(self) -> bool:
        """Return whether the case was skipped."""
        return self.status is CaseStatus.SKIPPED

    @property
    def errored(self) -> bool:
        """Return whether the case raised unexpectedly."""
        return self.status is CaseStatus.ERROR

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "suite": self.suite,
            "name": self.name,
            "status": self.status.value,
            "ticks": self.ticks,
            "failure": None if self.failure is None else self.failure.as_dict(),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> TestCaseResult:
        """Build a case result from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Case result must be a mapping")
        failure = raw.get("failure")
        return cls(
            id=str(raw.get("id", "")),
            suite=str(raw.get("suite", "")),
            name=str(raw.get("name", "")),
            status=CaseStatus.parse(str(raw.get("status", ""))),
            ticks=_as_int(raw.get("ticks", 0), "ticks"),
            failure=None if failure is None else TestFailure.from_dict(failure),
        )


@dataclass(frozen=True, slots=True)
class SuiteReport:
    """The results of every case in one suite, in declaration order."""

    id: str
    name: str
    cases: tuple[TestCaseResult, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id:
            raise ValueError("Suite id cannot be blank")
        if not isinstance(self.name, str) or not self.name:
            raise ValueError("Suite name cannot be blank")
        object.__setattr__(self, "cases", tuple(self.cases))
        for case in self.cases:
            if case.suite != self.id:
                raise ValueError(f"Case {case.id} does not belong to suite {self.id}")

    @property
    def ticks(self) -> int:
        """Return the sum of case ticks."""
        return sum(case.ticks for case in self.cases)

    @property
    def passed(self) -> int:
        """Return the number of passing cases."""
        return sum(1 for case in self.cases if case.passed)

    @property
    def failed(self) -> int:
        """Return the number of failing cases."""
        return sum(1 for case in self.cases if case.failed)

    @property
    def skipped(self) -> int:
        """Return the number of skipped cases."""
        return sum(1 for case in self.cases if case.skipped)

    @property
    def errors(self) -> int:
        """Return the number of errored cases."""
        return sum(1 for case in self.cases if case.errored)

    @property
    def ok(self) -> bool:
        """Return whether every case passed or was skipped."""
        return self.failed == 0 and self.errors == 0

    @property
    def status(self) -> CaseStatus:
        """Return the worst case status."""
        status = CaseStatus.PASSED
        for case in self.cases:
            status = status.worst(case.status)
        return status

    def case(self, case_id: str) -> TestCaseResult | None:
        """Return one case by identifier."""
        for case in self.cases:
            if case.id == case_id:
                return case
        return None

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "name": self.name,
            "cases": [case.as_dict() for case in self.cases],
            "ticks": self.ticks,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> SuiteReport:
        """Build a suite report from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Suite report must be a mapping")
        cases = raw.get("cases", ())
        if isinstance(cases, (str, bytes)) or not isinstance(cases, Sequence):
            raise ValueError("Suite cases must be a sequence")
        return cls(
            id=str(raw.get("id", "")),
            name=str(raw.get("name", "")),
            cases=tuple(TestCaseResult.from_dict(case) for case in cases),
        )


@dataclass(frozen=True, slots=True)
class ReportSummary:
    """Aggregate counts over a test report."""

    suites: int = 0
    cases: int = 0
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    errors: int = 0
    ticks: int = 0

    def __post_init__(self) -> None:
        for name in (
            "suites",
            "cases",
            "passed",
            "failed",
            "skipped",
            "errors",
            "ticks",
        ):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"Summary {name} must be a non-negative integer")

    @property
    def ok(self) -> bool:
        """Return whether nothing failed or errored."""
        return self.failed == 0 and self.errors == 0

    @property
    def pass_ratio(self) -> float:
        """Return the share of cases that passed, as a rounded ratio."""
        if self.cases == 0:
            return 1.0
        return round(self.passed / self.cases, 4)

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "suites": self.suites,
            "cases": self.cases,
            "passed": self.passed,
            "failed": self.failed,
            "skipped": self.skipped,
            "errors": self.errors,
            "ticks": self.ticks,
            "ok": self.ok,
            "pass_ratio": self.pass_ratio,
        }


@dataclass(frozen=True, slots=True)
class TestReport:
    """An ordered collection of suite reports sharing one seed."""

    sequence: int
    seed: int = DEFAULT_SEED
    suites: tuple[SuiteReport, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.sequence, int) or isinstance(self.sequence, bool):
            raise ValueError("Report sequence must be an integer")
        if self.sequence < 1:
            raise ValueError("Report sequence must be positive")
        if not isinstance(self.seed, int) or isinstance(self.seed, bool):
            raise ValueError("Report seed must be an integer")
        if not 0 <= self.seed <= MAX_SEED:
            raise ValueError(f"Report seed must be between 0 and {MAX_SEED}")
        object.__setattr__(self, "suites", tuple(self.suites))
        identifiers = [suite.id for suite in self.suites]
        if len(set(identifiers)) != len(identifiers):
            raise ValueError("Report suites must be unique")

    @property
    def summary(self) -> ReportSummary:
        """Return aggregate counts across every suite."""
        cases = [case for suite in self.suites for case in suite.cases]
        return ReportSummary(
            suites=len(self.suites),
            cases=len(cases),
            passed=sum(1 for case in cases if case.passed),
            failed=sum(1 for case in cases if case.failed),
            skipped=sum(1 for case in cases if case.skipped),
            errors=sum(1 for case in cases if case.errored),
            ticks=sum(suite.ticks for suite in self.suites),
        )

    @property
    def ok(self) -> bool:
        """Return whether the whole report passes."""
        return self.summary.ok

    def suite(self, suite_id: str) -> SuiteReport | None:
        """Return one suite by identifier."""
        for suite in self.suites:
            if suite.id == suite_id:
                return suite
        return None

    def case(self, case_id: str) -> TestCaseResult | None:
        """Return one case by identifier across suites."""
        for suite in self.suites:
            found = suite.case(case_id)
            if found is not None:
                return found
        return None

    def failures(self) -> tuple[TestCaseResult, ...]:
        """Return every case that failed or errored."""
        return tuple(
            case for suite in self.suites for case in suite.cases if case.failed or case.errored
        )

    def merged(self, other: TestReport) -> TestReport:
        """Return a report combining suites, keeping the later sequence."""
        suites = list(self.suites)
        known = {suite.id for suite in suites}
        suites.extend(suite for suite in other.suites if suite.id not in known)
        return TestReport(
            sequence=max(self.sequence, other.sequence),
            seed=other.seed,
            suites=tuple(suites),
        )

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "seed": self.seed,
            "suites": [suite.as_dict() for suite in self.suites],
            "summary": self.summary.as_dict(),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> TestReport:
        """Build a report from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Report must be a mapping")
        suites = raw.get("suites", ())
        if isinstance(suites, (str, bytes)) or not isinstance(suites, Sequence):
            raise ValueError("Report suites must be a sequence")
        return cls(
            sequence=_as_int(raw.get("sequence", 1), "sequence"),
            seed=_as_int(raw.get("seed", DEFAULT_SEED), "seed"),
            suites=tuple(SuiteReport.from_dict(suite) for suite in suites),
        )


@dataclass(frozen=True, slots=True)
class ModuleLines:
    """Line counts for one module feeding the coverage budget."""

    module: str
    total: int
    covered: int

    def __post_init__(self) -> None:
        if not isinstance(self.module, str) or not _NAME_PATTERN.match(self.module):
            raise ValueError(f"Invalid module name: {self.module}")
        for name in ("total", "covered"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"Module {name} must be a non-negative integer")
        if self.covered > self.total:
            raise ValueError("Covered lines cannot exceed total lines")

    @property
    def uncovered(self) -> int:
        """Return the number of uncovered lines."""
        return self.total - self.covered

    @property
    def ratio(self) -> float:
        """Return the covered share, rounded to four decimals."""
        if self.total == 0:
            return 1.0
        return round(self.covered / self.total, 4)

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "module": self.module,
            "total": self.total,
            "covered": self.covered,
            "uncovered": self.uncovered,
            "ratio": self.ratio,
        }


@dataclass(frozen=True, slots=True)
class CoverageShare:
    """One module's share of the covered lines in a budget."""

    module: str
    total: int
    covered: int
    share: float
    ratio: float
    within_floor: bool

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "module": self.module,
            "total": self.total,
            "covered": self.covered,
            "share": self.share,
            "ratio": self.ratio,
            "within_floor": self.within_floor,
        }


@dataclass(frozen=True, slots=True)
class CoverageBudget:
    """A line-count budget with a global floor and per-module shares."""

    total_budget: int
    minimum_ratio: float = 0.8
    modules: tuple[ModuleLines, ...] = ()

    def __post_init__(self) -> None:
        if (
            not isinstance(self.total_budget, int)
            or isinstance(self.total_budget, bool)
            or self.total_budget < 0
        ):
            raise ValueError("Coverage budget must be a non-negative integer")
        if not isinstance(self.minimum_ratio, (int, float)) or isinstance(self.minimum_ratio, bool):
            raise ValueError("Coverage minimum ratio must be numeric")
        if not 0.0 <= float(self.minimum_ratio) <= 1.0:
            raise ValueError("Coverage minimum ratio must be between 0 and 1")
        object.__setattr__(self, "minimum_ratio", float(self.minimum_ratio))
        object.__setattr__(self, "modules", tuple(self.modules))
        names = [module.module for module in self.modules]
        if len(set(names)) != len(names):
            raise ValueError("Coverage modules must be unique")

    @property
    def total(self) -> int:
        """Return the total measured lines."""
        return sum(module.total for module in self.modules)

    @property
    def covered(self) -> int:
        """Return the total covered lines."""
        return sum(module.covered for module in self.modules)

    @property
    def uncovered(self) -> int:
        """Return the total uncovered lines."""
        return self.total - self.covered

    @property
    def ratio(self) -> float:
        """Return the measured covered share."""
        if self.total == 0:
            return 1.0
        return round(self.covered / self.total, 4)

    @property
    def remaining(self) -> int:
        """Return how many covered lines the budget still allows."""
        return max(0, self.total_budget - self.covered)

    @property
    def over_budget(self) -> bool:
        """Return whether covered lines exceed the budget."""
        return self.covered > self.total_budget

    @property
    def meets_floor(self) -> bool:
        """Return whether the measured ratio meets the minimum."""
        return self.ratio >= self.minimum_ratio

    def shares(self) -> tuple[CoverageShare, ...]:
        """Return per-module shares ordered by descending share then name."""
        covered = self.covered
        shares = [
            CoverageShare(
                module=module.module,
                total=module.total,
                covered=module.covered,
                share=0.0 if covered == 0 else round(module.covered / covered, 4),
                ratio=module.ratio,
                within_floor=module.ratio >= self.minimum_ratio,
            )
            for module in self.modules
        ]
        return tuple(sorted(shares, key=lambda entry: (-entry.share, entry.module)))

    def violations(self) -> tuple[str, ...]:
        """Return stable messages for every budget violation."""
        messages: list[str] = []
        if self.over_budget:
            messages.append(f"covered lines {self.covered} exceed budget {self.total_budget}")
        if not self.meets_floor:
            messages.append(f"ratio {self.ratio} is below the floor {round(self.minimum_ratio, 4)}")
        for module in sorted(self.modules, key=lambda item: item.module):
            if module.ratio < self.minimum_ratio:
                messages.append(f"module {module.module} ratio {module.ratio} is below floor")
        return tuple(messages)

    def ranked(self) -> tuple[ModuleLines, ...]:
        """Return modules ordered by uncovered lines, worst first."""
        return tuple(sorted(self.modules, key=lambda item: (-item.uncovered, item.module)))

    def with_module(self, module: ModuleLines) -> CoverageBudget:
        """Return a budget with one module replaced or added."""
        modules = [entry for entry in self.modules if entry.module != module.module]
        modules.append(module)
        return CoverageBudget(
            total_budget=self.total_budget,
            minimum_ratio=self.minimum_ratio,
            modules=tuple(modules),
        )

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "total_budget": self.total_budget,
            "minimum_ratio": self.minimum_ratio,
            "total": self.total,
            "covered": self.covered,
            "uncovered": self.uncovered,
            "ratio": self.ratio,
            "modules": [module.as_dict() for module in self.modules],
            "remaining": self.remaining,
            "over_budget": self.over_budget,
            "meets_floor": self.meets_floor,
            "shares": [entry.as_dict() for entry in self.shares()],
            "violations": list(self.violations()),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> CoverageBudget:
        """Build a budget from a declarative mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Coverage budget must be a mapping")
        modules = raw.get("modules", ())
        if isinstance(modules, (str, bytes)) or not isinstance(modules, Sequence):
            raise ValueError("Coverage modules must be a sequence")
        parsed: list[ModuleLines] = []
        for entry in modules:
            if not isinstance(entry, Mapping):
                raise ValueError("Coverage module entries must be mappings")
            parsed.append(
                ModuleLines(
                    module=str(entry.get("module", "")),
                    total=_as_int(entry.get("total", 0), "total"),
                    covered=_as_int(entry.get("covered", 0), "covered"),
                )
            )
        minimum = raw.get("minimum_ratio", 0.8)
        if not isinstance(minimum, (int, float)) or isinstance(minimum, bool):
            raise ValueError("Coverage minimum ratio must be numeric")
        return cls(
            total_budget=_as_int(raw.get("total_budget", 0), "total_budget"),
            minimum_ratio=float(minimum),
            modules=tuple(parsed),
        )


@dataclass(frozen=True, slots=True)
class PropertySpec:
    """A declarative property: a target predicate plus parameter generators."""

    name: str
    target: str
    generators: tuple[tuple[str, Generator], ...]
    max_examples: int = DEFAULT_EXAMPLES
    seed: int = DEFAULT_SEED
    shrink_limit: int = DEFAULT_SHRINK_LIMIT
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _NAME_PATTERN.match(self.name):
            raise ValueError(f"Invalid property name: {self.name}")
        if not isinstance(self.target, str) or not _NAME_PATTERN.match(self.target):
            raise ValueError(f"Invalid property target: {self.target}")
        object.__setattr__(self, "generators", tuple(self.generators))
        if not self.generators:
            raise ValueError("Property requires at least one generator")
        names = [name for name, _ in self.generators]
        if len(set(names)) != len(names):
            raise ValueError("Property parameter names must be unique")
        for name, spec in self.generators:
            if not isinstance(name, str) or not _NAME_PATTERN.match(name):
                raise ValueError(f"Invalid property parameter: {name}")
            if not is_generator(spec):
                raise ValueError(f"Parameter {name} must hold a generator")
        if not 1 <= self.max_examples <= MAX_EXAMPLES:
            raise ValueError(f"Property examples must be between 1 and {MAX_EXAMPLES}")
        if not isinstance(self.seed, int) or isinstance(self.seed, bool):
            raise ValueError("Property seed must be an integer")
        if not 0 <= self.seed <= MAX_SEED:
            raise ValueError(f"Property seed must be between 0 and {MAX_SEED}")
        if not 0 <= self.shrink_limit <= MAX_SHRINK_STEPS:
            raise ValueError(f"Shrink limit must be between 0 and {MAX_SHRINK_STEPS}")
        object.__setattr__(self, "tags", tuple(dict.fromkeys(self.tags)))
        if len(self.tags) > MAX_TAGS:
            raise ValueError(f"Property supports at most {MAX_TAGS} tags")

    @property
    def parameter_names(self) -> tuple[str, ...]:
        """Return generator names in declaration order."""
        return tuple(name for name, _ in self.generators)

    def generator(self, name: str) -> Generator | None:
        """Return one parameter generator by name."""
        for key, spec in self.generators:
            if key == name:
                return spec
        return None

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "target": self.target,
            "generators": {name: spec.as_dict() for name, spec in self.generators},
            "max_examples": self.max_examples,
            "seed": self.seed,
            "shrink_limit": self.shrink_limit,
            "tags": list(self.tags),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> PropertySpec:
        """Build a property spec from a declarative mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Property spec must be a mapping")
        generators = raw.get("generators", {})
        if not isinstance(generators, Mapping) or not generators:
            raise ValueError("Property requires a generators mapping")
        pairs: list[tuple[str, Generator]] = []
        for name in sorted(generators):
            entry = generators[name]
            if not isinstance(entry, Mapping):
                raise ValueError(f"Generator {name} must be a mapping")
            pairs.append((str(name), generator_from_mapping(entry)))
        return cls(
            name=str(raw.get("name", "")),
            target=str(raw.get("target", "")),
            generators=tuple(pairs),
            max_examples=_as_int(raw.get("max_examples", DEFAULT_EXAMPLES), "max_examples"),
            seed=_as_int(raw.get("seed", DEFAULT_SEED), "seed"),
            shrink_limit=_as_int(raw.get("shrink_limit", DEFAULT_SHRINK_LIMIT), "shrink_limit"),
            tags=tuple(str(tag) for tag in _as_sequence(raw.get("tags", ()), "tags")),
        )


@dataclass(frozen=True, slots=True)
class ShrinkStep:
    """One successful shrink attempt recorded on a counterexample."""

    attempt: int
    params: Mapping[str, Any]
    message: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.attempt, int) or isinstance(self.attempt, bool):
            raise ValueError("Shrink attempt must be an integer")
        if self.attempt < 1:
            raise ValueError("Shrink attempt must be positive")
        if not isinstance(self.params, Mapping):
            raise ValueError("Shrink params must be a mapping")
        object.__setattr__(self, "params", dict(self.params))

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {"attempt": self.attempt, "params": dict(self.params), "message": self.message}


@dataclass(frozen=True, slots=True)
class Counterexample:
    """The minimal failing input discovered by shrinking."""

    params: Mapping[str, Any]
    example_index: int
    shrink_steps: tuple[ShrinkStep, ...] = ()
    message: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.params, Mapping):
            raise ValueError("Counterexample params must be a mapping")
        object.__setattr__(self, "params", dict(self.params))
        if not isinstance(self.example_index, int) or isinstance(self.example_index, bool):
            raise ValueError("Counterexample index must be an integer")
        if self.example_index < 1:
            raise ValueError("Counterexample index must be positive")
        object.__setattr__(self, "shrink_steps", tuple(self.shrink_steps))
        for step in self.shrink_steps:
            if not isinstance(step, ShrinkStep):
                raise ValueError("Counterexample steps must be ShrinkStep values")

    @property
    def shrink_count(self) -> int:
        """Return how many successful shrinks produced this example."""
        return len(self.shrink_steps)

    @property
    def minimal_params(self) -> dict[str, Any]:
        """Return a copy of the minimal parameter mapping."""
        return dict(self.params)

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "params": dict(self.params),
            "example_index": self.example_index,
            "shrink_steps": [step.as_dict() for step in self.shrink_steps],
            "shrink_count": self.shrink_count,
            "message": self.message,
        }


@dataclass(frozen=True, slots=True)
class PropertyStats:
    """Deterministic counters for one property run."""

    examples: int = 0
    passed: int = 0
    failed: int = 0
    discarded: int = 0
    shrink_attempts: int = 0
    ticks: int = 0

    def __post_init__(self) -> None:
        for name in (
            "examples",
            "passed",
            "failed",
            "discarded",
            "shrink_attempts",
            "ticks",
        ):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"Property stat {name} must be a non-negative integer")

    @property
    def ok(self) -> bool:
        """Return whether no example failed."""
        return self.failed == 0

    @property
    def attempts(self) -> int:
        """Return primary examples plus discarded inputs."""
        return self.examples + self.discarded

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "examples": self.examples,
            "passed": self.passed,
            "failed": self.failed,
            "discarded": self.discarded,
            "shrink_attempts": self.shrink_attempts,
            "ticks": self.ticks,
            "ok": self.ok,
        }


@dataclass(frozen=True, slots=True)
class PropertyOutcome:
    """The result of running one property to completion."""

    spec: PropertySpec
    status: CaseStatus
    stats: PropertyStats
    counterexample: Counterexample | None = None
    trace: tuple[Mapping[str, Any], ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.spec, PropertySpec):
            raise ValueError("Property outcome requires a PropertySpec")
        if isinstance(self.status, str):
            object.__setattr__(self, "status", CaseStatus.parse(self.status))
        if self.status is CaseStatus.PASSED and self.counterexample is not None:
            raise ValueError("Passing properties cannot carry a counterexample")
        object.__setattr__(self, "trace", tuple(dict(entry) for entry in self.trace))

    @property
    def ok(self) -> bool:
        """Return whether the property held."""
        return self.status is CaseStatus.PASSED

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "spec": self.spec.as_dict(),
            "status": self.status.value,
            "ok": self.ok,
            "stats": self.stats.as_dict(),
            "counterexample": (
                None if self.counterexample is None else self.counterexample.as_dict()
            ),
            "trace": [dict(entry) for entry in self.trace],
        }


@dataclass(frozen=True, slots=True)
class CaseSpec:
    """One declarative suite case bound to a registered target."""

    name: str
    target: str
    mode: CaseKind = CaseKind.ASSERTION
    fixture: str = ""
    property_name: str = ""
    ticks: int = 1
    skip: bool = False
    expected: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _NAME_PATTERN.match(self.name):
            raise ValueError(f"Invalid case name: {self.name}")
        if not isinstance(self.target, str) or not _NAME_PATTERN.match(self.target):
            raise ValueError(f"Invalid case target: {self.target}")
        if isinstance(self.mode, str):
            object.__setattr__(self, "mode", CaseKind.parse(self.mode))
        if not isinstance(self.ticks, int) or isinstance(self.ticks, bool) or self.ticks < 1:
            raise ValueError("Case ticks must be a positive integer")
        if self.mode is CaseKind.FIXTURE and not self.fixture:
            raise ValueError("Fixture cases require a fixture name")
        if self.mode is CaseKind.PROPERTY and not self.property_name:
            raise ValueError("Property cases require a property name")
        if self.mode is CaseKind.ASSERTION and (self.fixture or self.property_name):
            raise ValueError("Assertion cases cannot name fixtures or properties")

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "target": self.target,
            "mode": self.mode.value,
            "fixture": self.fixture,
            "property": self.property_name,
            "ticks": self.ticks,
            "skip": self.skip,
            "expected": self.expected,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> CaseSpec:
        """Build a case spec from a declarative mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Case spec must be a mapping")
        return cls(
            name=str(raw.get("name", "")),
            target=str(raw.get("target", "")),
            mode=CaseKind.parse(str(raw.get("mode", CaseKind.ASSERTION.value))),
            fixture=str(raw.get("fixture", "")),
            property_name=str(raw.get("property", "")),
            ticks=_as_int(raw.get("ticks", 1), "ticks"),
            skip=bool(raw.get("skip", False)),
            expected=str(raw.get("expected", "")),
        )


@dataclass(frozen=True, slots=True)
class SuiteSpec:
    """An ordered collection of cases that the runner executes verbatim."""

    id: str
    name: str
    cases: tuple[CaseSpec, ...]
    seed: int = DEFAULT_SEED
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not _NAME_PATTERN.match(self.id):
            raise ValueError(f"Invalid suite id: {self.id}")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Suite name cannot be blank")
        object.__setattr__(self, "cases", tuple(self.cases))
        if not self.cases:
            raise ValueError("Suite requires at least one case")
        if len(self.cases) > MAX_SUITE_CASES:
            raise ValueError(f"Suite supports at most {MAX_SUITE_CASES} cases")
        names = [case.name for case in self.cases]
        if len(set(names)) != len(names):
            raise ValueError("Suite case names must be unique")
        if not isinstance(self.seed, int) or isinstance(self.seed, bool):
            raise ValueError("Suite seed must be an integer")
        if not 0 <= self.seed <= MAX_SEED:
            raise ValueError(f"Suite seed must be between 0 and {MAX_SEED}")
        object.__setattr__(self, "tags", tuple(dict.fromkeys(self.tags)))

    @property
    def ticks(self) -> int:
        """Return the declared ticks of every case."""
        return sum(case.ticks for case in self.cases)

    def case(self, name: str) -> CaseSpec | None:
        """Return one case by name."""
        for entry in self.cases:
            if entry.name == name:
                return entry
        return None

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "name": self.name,
            "cases": [case.as_dict() for case in self.cases],
            "seed": self.seed,
            "tags": list(self.tags),
            "ticks": self.ticks,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> SuiteSpec:
        """Build a suite spec from a declarative mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Suite spec must be a mapping")
        cases = raw.get("cases", ())
        if isinstance(cases, (str, bytes)) or not isinstance(cases, Sequence):
            raise ValueError("Suite cases must be a sequence")
        return cls(
            id=str(raw.get("id", "")),
            name=str(raw.get("name", "")),
            cases=tuple(CaseSpec.from_dict(case) for case in cases),
            seed=_as_int(raw.get("seed", DEFAULT_SEED), "seed"),
            tags=tuple(str(tag) for tag in _as_sequence(raw.get("tags", ()), "tags")),
        )


@dataclass(frozen=True, slots=True)
class RunRecord:
    """One case outcome recorded during a harness run."""

    sequence: int
    suite: str
    case: str
    status: CaseStatus
    ticks: int = 0
    message: str = ""

    def __post_init__(self) -> None:
        for name in ("sequence", "ticks"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"Run record {name} must be a non-negative integer")
        if self.sequence < 1:
            raise ValueError("Run record sequence must be positive")
        if not isinstance(self.suite, str) or not self.suite:
            raise ValueError("Run record suite cannot be blank")
        if not isinstance(self.case, str) or not self.case:
            raise ValueError("Run record case cannot be blank")
        if isinstance(self.status, str):
            object.__setattr__(self, "status", CaseStatus.parse(self.status))

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "suite": self.suite,
            "case": self.case,
            "status": self.status.value,
            "ticks": self.ticks,
            "message": self.message,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> RunRecord:
        """Build a run record from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Run record must be a mapping")
        return cls(
            sequence=_as_int(raw.get("sequence", 0), "sequence"),
            suite=str(raw.get("suite", "")),
            case=str(raw.get("case", "")),
            status=CaseStatus.parse(str(raw.get("status", CaseStatus.PASSED.value))),
            ticks=_as_int(raw.get("ticks", 0), "ticks"),
            message=str(raw.get("message", "")),
        )


@dataclass(frozen=True, slots=True)
class HarnessRun:
    """A numbered execution of one suite with its report and case records."""

    sequence: int
    seed: int
    suite: str
    records: tuple[RunRecord, ...] = ()
    report: TestReport | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.sequence, int) or isinstance(self.sequence, bool):
            raise ValueError("Run sequence must be an integer")
        if self.sequence < 1:
            raise ValueError("Run sequence must be positive")
        if not isinstance(self.seed, int) or isinstance(self.seed, bool):
            raise ValueError("Run seed must be an integer")
        if not 0 <= self.seed <= MAX_SEED:
            raise ValueError(f"Run seed must be between 0 and {MAX_SEED}")
        if not isinstance(self.suite, str) or not self.suite:
            raise ValueError("Run suite cannot be blank")
        object.__setattr__(self, "records", tuple(self.records))
        for record in self.records:
            if record.suite != self.suite:
                raise ValueError(f"Record {record.case} does not belong to run suite")
        if self.report is not None and not isinstance(self.report, TestReport):
            raise ValueError("Run report must be a TestReport or None")

    @property
    def status(self) -> CaseStatus:
        """Return the worst recorded status."""
        status = CaseStatus.PASSED
        for record in self.records:
            status = status.worst(record.status)
        return status

    @property
    def ticks(self) -> int:
        """Return the sum of recorded ticks."""
        return sum(record.ticks for record in self.records)

    @property
    def ok(self) -> bool:
        """Return whether every record passed or was skipped."""
        return self.status in {CaseStatus.PASSED, CaseStatus.SKIPPED}

    def case(self, name: str) -> RunRecord | None:
        """Return one record by case name."""
        for record in self.records:
            if record.case == name:
                return record
        return None

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "seed": self.seed,
            "suite": self.suite,
            "status": self.status.value,
            "ok": self.ok,
            "ticks": self.ticks,
            "records": [record.as_dict() for record in self.records],
            "report": None if self.report is None else self.report.as_dict(),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> HarnessRun:
        """Build a run from a decoded mapping."""
        if not isinstance(raw, Mapping):
            raise ValueError("Run must be a mapping")
        records = raw.get("records", ())
        if isinstance(records, (str, bytes)) or not isinstance(records, Sequence):
            raise ValueError("Run records must be a sequence")
        report = raw.get("report")
        return cls(
            sequence=_as_int(raw.get("sequence", 0), "sequence"),
            seed=_as_int(raw.get("seed", DEFAULT_SEED), "seed"),
            suite=str(raw.get("suite", "")),
            records=tuple(RunRecord.from_dict(record) for record in records),
            report=None if report is None else TestReport.from_dict(report),
        )


def case_statuses() -> tuple[CaseStatus, ...]:
    """Return every case status in declaration order."""
    return tuple(CaseStatus)


def worst_status(values: Iterable[CaseStatus | str]) -> CaseStatus:
    """Return the loudest status in an iterable."""
    status = CaseStatus.PASSED
    for value in values:
        status = status.worst(value)
    return status


def issue(code: str, message: str, path: str = "") -> ValidationIssue:
    """Build one structured validation issue."""
    return ValidationIssue(code=code, message=message, path=path)


def _as_int(value: Any, label: str) -> int:
    """Coerce a JSON scalar to an integer, rejecting booleans."""
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{label} must be an integer")
    return value


def _as_sequence(value: Any, label: str) -> Sequence[Any]:
    """Coerce a JSON value to a non-text sequence."""
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ValueError(f"{label} must be a sequence")
    return value
