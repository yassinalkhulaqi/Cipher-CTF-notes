"""Immutable contracts for the v6 integrations framework.

The integration layer never executes third-party code. It describes local
adapters with manifests, brokers their capabilities behind explicit consent,
and hands data to registered pure Python handlers through a validated
request/response protocol. Every value in this module is deterministic:
ordering uses monotonic integer sequences and identity strings derived from
those sequences, never wall-clock time or randomness.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from redscribe.v6.foundation.types import ValidationIssue, canonical_json

MAX_ID_LENGTH = 128
MAX_NAME_LENGTH = 120
MAX_DESCRIPTION_LENGTH = 500
MAX_COMMANDS = 32
MAX_CONFIG_FIELDS = 32
MAX_SCHEMA_FIELDS = 64
MAX_CAPABILITIES = 4
MAX_CHOICES = 32
MAX_TAGS = 12
MAX_TEXT_VALUE = 8192
MAX_SHORT_VALUE = 512
PROTOCOL_VERSION = "1.0.0"
MANIFEST_VERSION = "1.0"
API_VERSION = "6.0"

_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,127}$")
_COMMAND_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_FIELD_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_HANDLER_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_VERSION_PATTERN = re.compile(r"^(\d{1,6})\.(\d{1,6})\.(\d{1,6})$")
_CONSENT_PATTERN = re.compile(r"^consent-\d{6}$")
_HANDOFF_PATTERN = re.compile(r"^handoff-\d{6}$")


class AdapterCapability(str, Enum):
    """Capability tokens an adapter may request from the broker."""

    READ = "read"
    WRITE = "write"
    EXPORT = "export"
    IMPORT = "import"

    @classmethod
    def parse(cls, value: AdapterCapability | str) -> AdapterCapability:
        """Parse a capability from enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown adapter capability: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


ALL_CAPABILITIES: frozenset[AdapterCapability] = frozenset(AdapterCapability)


class FieldType(str, Enum):
    """Scalar and structured field types used by config and data schemas."""

    STRING = "string"
    TEXT = "text"
    INTEGER = "integer"
    NUMBER = "number"
    BOOLEAN = "boolean"
    ENUM = "enum"
    SECRET = "secret"
    JSON = "json"

    @classmethod
    def parse(cls, value: FieldType | str) -> FieldType:
        """Parse a field type from enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown field type: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class ConsentDecision(str, Enum):
    """Explicit user decision recorded for an adapter's capability request."""

    GRANTED = "granted"
    DENIED = "denied"
    REVOKED = "revoked"

    @classmethod
    def parse(cls, value: ConsentDecision | str) -> ConsentDecision:
        """Parse a consent decision from enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown consent decision: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class AuditOutcome(str, Enum):
    """Outcome classification attached to every audit entry."""

    OK = "ok"
    DENIED = "denied"
    FAILED = "failed"
    INFO = "info"

    @classmethod
    def parse(cls, value: AuditOutcome | str) -> AuditOutcome:
        """Parse an audit outcome from enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown audit outcome: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class AuditAction(str, Enum):
    """Actions recorded in the append-only integration audit log."""

    INSTALL = "install"
    UNINSTALL = "uninstall"
    ENABLE = "enable"
    DISABLE = "disable"
    CONFIGURE = "configure"
    CONSENT_GRANTED = "consent_granted"
    CONSENT_DENIED = "consent_denied"
    CONSENT_REVOKED = "consent_revoked"
    GRANT = "grant"
    REVOKE = "revoke"
    INVOKE = "invoke"
    INVOKE_DENIED = "invoke_denied"
    INVOKE_FAILED = "invoke_failed"

    @classmethod
    def parse(cls, value: AuditAction | str) -> AuditAction:
        """Parse an audit action from enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown audit action: {value}")

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


class HandoffStatus(str, Enum):
    """Terminal status of one adapter handoff invocation."""

    OK = "ok"
    DENIED = "denied"
    INVALID_INPUT = "invalid_input"
    INVALID_OUTPUT = "invalid_output"
    FAILED = "failed"
    UNKNOWN_ADAPTER = "unknown_adapter"
    UNKNOWN_COMMAND = "unknown_command"
    DISABLED = "disabled"

    @classmethod
    def parse(cls, value: HandoffStatus | str) -> HandoffStatus:
        """Parse a handoff status from enum member or text."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().casefold()
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown handoff status: {value}")

    @property
    def ok(self) -> bool:
        """Return whether the handoff completed successfully."""
        return self is HandoffStatus.OK

    def as_dict(self) -> str:
        """Return the wire value."""
        return self.value


def sequence_id(prefix: str, number: int) -> str:
    """Render a deterministic identifier such as ``consent-000001``."""
    if not prefix or not prefix.replace("_", "").isalnum():
        raise ValueError(f"Invalid sequence prefix: {prefix}")
    if not isinstance(number, int) or isinstance(number, bool) or number < 1:
        raise ValueError("Sequence number must be a positive integer")
    return f"{prefix}-{number:06d}"


def sequence_number(identifier: str, prefix: str) -> int:
    """Extract the numeric part of a sequence identifier, or zero."""
    match = re.match(rf"^{re.escape(prefix)}-(\d{{6}})$", identifier)
    return int(match.group(1)) if match else 0


@dataclass(frozen=True, slots=True)
class SemanticVersion:
    """A strict ``major.minor.patch`` version with deterministic ordering."""

    major: int
    minor: int = 0
    patch: int = 0

    def __post_init__(self) -> None:
        for name in ("major", "minor", "patch"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"Version {name} must be a non-negative integer")

    @classmethod
    def parse(cls, raw: SemanticVersion | str) -> SemanticVersion:
        """Parse a version from text or return an existing value."""
        if isinstance(raw, cls):
            return raw
        if not isinstance(raw, str):
            raise ValueError(f"Version must be text: {raw}")
        match = _VERSION_PATTERN.match(raw.strip())
        if match is None:
            raise ValueError(f"Invalid semantic version: {raw}")
        return cls(int(match.group(1)), int(match.group(2)), int(match.group(3)))

    @property
    def precedence(self) -> tuple[int, int, int]:
        """Return the comparable precedence tuple."""
        return (self.major, self.minor, self.patch)

    def at_least(self, other: SemanticVersion | str) -> bool:
        """Return whether this version is greater than or equal to another."""
        return self.precedence >= SemanticVersion.parse(other).precedence

    def is_compatible_with(self, other: SemanticVersion | str) -> bool:
        """Return whether both versions share a major generation."""
        return self.major == SemanticVersion.parse(other).major

    def __str__(self) -> str:
        """Render the canonical version string."""
        return f"{self.major}.{self.minor}.{self.patch}"

    def as_dict(self) -> str:
        """Return a JSON-safe representation."""
        return str(self)


@dataclass(frozen=True, slots=True)
class VersionRange:
    """An inclusive/exclusive interval over semantic versions."""

    minimum: SemanticVersion
    maximum: SemanticVersion | None = None
    minimum_inclusive: bool = True
    maximum_inclusive: bool = True

    def __post_init__(self) -> None:
        if self.maximum is not None:
            lower = self.minimum.precedence
            upper = self.maximum.precedence
            if lower > upper or (
                lower == upper and not (self.minimum_inclusive and self.maximum_inclusive)
            ):
                raise ValueError("Version range maximum precedes its minimum")
        if not isinstance(self.minimum_inclusive, bool) or not isinstance(
            self.maximum_inclusive, bool
        ):
            raise ValueError("Version range bounds must be booleans")

    @classmethod
    def parse(cls, raw: VersionRange | Mapping[str, Any] | str) -> VersionRange:
        """Parse a range from a model, mapping or ``min..max`` text."""
        if isinstance(raw, cls):
            return raw
        if isinstance(raw, str):
            text = raw.strip()
            if ".." not in text:
                version = SemanticVersion.parse(text)
                return cls(minimum=version, maximum=version)
            lower, upper = text.split("..", 1)
            return cls(
                minimum=SemanticVersion.parse(lower),
                maximum=SemanticVersion.parse(upper) if upper else None,
            )
        if isinstance(raw, Mapping):
            return cls.from_dict(raw)
        raise ValueError(f"Invalid version range: {raw}")

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> VersionRange:
        """Build a range from a decoded mapping."""
        if "minimum" not in raw:
            raise ValueError("Version range requires a minimum")
        maximum = raw.get("maximum")
        return cls(
            minimum=SemanticVersion.parse(str(raw["minimum"])),
            maximum=None if maximum in (None, "") else SemanticVersion.parse(str(maximum)),
            minimum_inclusive=bool(raw.get("minimum_inclusive", True)),
            maximum_inclusive=bool(raw.get("maximum_inclusive", True)),
        )

    @classmethod
    def exactly(cls, version: SemanticVersion | str) -> VersionRange:
        """Return a range matching one exact version."""
        parsed = SemanticVersion.parse(version)
        return cls(minimum=parsed, maximum=parsed)

    @classmethod
    def major(cls, major: int) -> VersionRange:
        """Return the range covering one major generation."""
        return cls(
            minimum=SemanticVersion(major, 0, 0),
            maximum=SemanticVersion(major + 1, 0, 0),
            maximum_inclusive=False,
        )

    def contains(self, version: SemanticVersion | str) -> bool:
        """Return whether a version falls inside the range."""
        candidate = SemanticVersion.parse(version).precedence
        lower = self.minimum.precedence
        if candidate < lower or (candidate == lower and not self.minimum_inclusive):
            return False
        if self.maximum is None:
            return True
        upper = self.maximum.precedence
        return not (candidate > upper or (candidate == upper and not self.maximum_inclusive))

    def allows_point(self, point: tuple[int, int, int]) -> bool:
        """Return whether one precedence tuple falls inside the range."""
        lower = self.minimum.precedence
        if point < lower or (point == lower and not self.minimum_inclusive):
            return False
        if self.maximum is None:
            return True
        upper = self.maximum.precedence
        return point < upper or (point == upper and self.maximum_inclusive)

    def intersects(self, other: VersionRange) -> bool:
        """Return whether two ranges share at least one version."""
        lower = max(self.minimum.precedence, other.minimum.precedence)
        upper_candidates = [
            bound.maximum.precedence for bound in (self, other) if bound.maximum is not None
        ]
        if not upper_candidates:
            return True
        upper = min(upper_candidates)
        if lower < upper:
            return True
        if lower > upper:
            return False
        return self.allows_point(lower) and other.allows_point(lower)

    def describe(self) -> str:
        """Render a compact human-readable range."""
        if self.maximum is None:
            operator = ">=" if self.minimum_inclusive else ">"
            return f"{operator}{self.minimum}"
        if self.minimum == self.maximum and self.minimum_inclusive and self.maximum_inclusive:
            return str(self.minimum)
        lower = ">=" if self.minimum_inclusive else ">"
        upper = "<=" if self.maximum_inclusive else "<"
        return f"{lower}{self.minimum} {upper}{self.maximum}"

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "minimum": str(self.minimum),
            "maximum": None if self.maximum is None else str(self.maximum),
            "minimum_inclusive": self.minimum_inclusive,
            "maximum_inclusive": self.maximum_inclusive,
        }


PROTOCOL_RANGE: VersionRange = VersionRange.major(1)


@dataclass(frozen=True, slots=True)
class SchemaField:
    """One typed field in an adapter input or output schema."""

    name: str
    field_type: FieldType
    required: bool = False
    description: str = ""
    choices: tuple[str, ...] = ()
    minimum: float | None = None
    maximum: float | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _FIELD_PATTERN.match(self.name):
            raise ValueError(f"Invalid schema field name: {self.name}")
        object.__setattr__(self, "field_type", FieldType.parse(self.field_type))
        if not isinstance(self.required, bool):
            raise ValueError("Schema field required flag must be a boolean")
        if len(self.description) > MAX_DESCRIPTION_LENGTH:
            raise ValueError(f"Field description exceeds {MAX_DESCRIPTION_LENGTH} characters")
        choices = tuple(str(choice) for choice in self.choices)
        if self.field_type is FieldType.ENUM and not choices:
            raise ValueError(f"Enum field {self.name} requires choices")
        if len(choices) > MAX_CHOICES:
            raise ValueError(f"Field supports at most {MAX_CHOICES} choices")
        object.__setattr__(self, "choices", choices)
        for label, bound in (("minimum", self.minimum), ("maximum", self.maximum)):
            if bound is not None and (
                not isinstance(bound, (int, float))
                or isinstance(bound, bool)
                or not math.isfinite(float(bound))
            ):
                raise ValueError(f"Field {label} must be a finite number")
        if (
            self.minimum is not None
            and self.maximum is not None
            and float(self.minimum) > float(self.maximum)
        ):
            raise ValueError("Field minimum exceeds maximum")

    @property
    def is_secret(self) -> bool:
        """Return whether values must be redacted."""
        return self.field_type is FieldType.SECRET

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "field_type": self.field_type.value,
            "required": self.required,
            "description": self.description,
            "choices": list(self.choices),
            "minimum": self.minimum,
            "maximum": self.maximum,
        }


@dataclass(frozen=True, slots=True)
class SchemaSpec:
    """A named, ordered collection of typed fields."""

    name: str
    fields: tuple[SchemaField, ...] = ()
    description: str = ""
    allow_unknown: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Schema name cannot be blank")
        if len(self.name) > MAX_NAME_LENGTH:
            raise ValueError(f"Schema name exceeds {MAX_NAME_LENGTH} characters")
        fields = tuple(self.fields)
        if len(fields) > MAX_SCHEMA_FIELDS:
            raise ValueError(f"Schema supports at most {MAX_SCHEMA_FIELDS} fields")
        names = [entry.name for entry in fields]
        if len(set(names)) != len(names):
            raise ValueError("Schema field names must be unique")
        for entry in fields:
            if not isinstance(entry, SchemaField):
                raise ValueError("Schema fields must be SchemaField values")
        object.__setattr__(self, "fields", fields)
        if not isinstance(self.allow_unknown, bool):
            raise ValueError("Schema allow_unknown flag must be a boolean")

    @classmethod
    def empty(cls, name: str) -> SchemaSpec:
        """Return an empty schema with a name."""
        return cls(name=name)

    def field(self, name: str) -> SchemaField | None:
        """Return one field by name."""
        for entry in self.fields:
            if entry.name == name:
                return entry
        return None

    @property
    def required_names(self) -> tuple[str, ...]:
        """Return required field names in declaration order."""
        return tuple(entry.name for entry in self.fields if entry.required)

    @property
    def names(self) -> tuple[str, ...]:
        """Return all field names in declaration order."""
        return tuple(entry.name for entry in self.fields)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "fields": [entry.as_dict() for entry in self.fields],
            "description": self.description,
            "allow_unknown": self.allow_unknown,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> SchemaSpec:
        """Build a schema from a decoded mapping."""
        fields = tuple(SchemaField(**dict(entry)) for entry in raw.get("fields", ()))
        return cls(
            name=str(raw.get("name", "")),
            fields=fields,
            description=str(raw.get("description", "")),
            allow_unknown=bool(raw.get("allow_unknown", False)),
        )


@dataclass(frozen=True, slots=True)
class ConfigField:
    """One configuration field an adapter accepts at install time."""

    name: str
    field_type: FieldType
    required: bool = False
    default: object = None
    secret: bool = False
    description: str = ""
    choices: tuple[str, ...] = ()
    minimum: float | None = None
    maximum: float | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _FIELD_PATTERN.match(self.name):
            raise ValueError(f"Invalid config field name: {self.name}")
        object.__setattr__(self, "field_type", FieldType.parse(self.field_type))
        if not isinstance(self.required, bool) or not isinstance(self.secret, bool):
            raise ValueError("Config field flags must be booleans")
        if self.field_type is FieldType.SECRET and not self.secret:
            object.__setattr__(self, "secret", True)
        if len(self.description) > MAX_DESCRIPTION_LENGTH:
            raise ValueError(f"Config description exceeds {MAX_DESCRIPTION_LENGTH} characters")
        choices = tuple(str(choice) for choice in self.choices)
        if self.field_type is FieldType.ENUM and not choices:
            raise ValueError(f"Enum config field {self.name} requires choices")
        if len(choices) > MAX_CHOICES:
            raise ValueError(f"Config field supports at most {MAX_CHOICES} choices")
        object.__setattr__(self, "choices", choices)
        if self.is_secret and self.default not in (None, ""):
            raise ValueError(f"Secret config field {self.name} cannot declare a default")
        for label, bound in (("minimum", self.minimum), ("maximum", self.maximum)):
            if bound is not None and (
                not isinstance(bound, (int, float))
                or isinstance(bound, bool)
                or not math.isfinite(float(bound))
            ):
                raise ValueError(f"Config field {label} must be a finite number")

    @property
    def is_secret(self) -> bool:
        """Return whether the value must never be persisted in clear text."""
        return self.secret or self.field_type is FieldType.SECRET

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation with secret defaults masked."""
        return {
            "name": self.name,
            "field_type": self.field_type.value,
            "required": self.required,
            "default": None if self.is_secret else self.default,
            "secret": self.is_secret,
            "description": self.description,
            "choices": list(self.choices),
            "minimum": self.minimum,
            "maximum": self.maximum,
        }


@dataclass(frozen=True, slots=True)
class AdapterCommand:
    """One command exposed by an adapter manifest."""

    id: str
    name: str
    summary: str = ""
    input_schema: SchemaSpec | None = None
    output_schema: SchemaSpec | None = None
    requires: frozenset[AdapterCapability] = frozenset()
    handler: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not _COMMAND_PATTERN.match(self.id):
            raise ValueError(f"Invalid command id: {self.id}")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Command name cannot be blank")
        if len(self.name) > MAX_NAME_LENGTH:
            raise ValueError(f"Command name exceeds {MAX_NAME_LENGTH} characters")
        if len(self.summary) > MAX_DESCRIPTION_LENGTH:
            raise ValueError(f"Command summary exceeds {MAX_DESCRIPTION_LENGTH} characters")
        if self.input_schema is not None and not isinstance(self.input_schema, SchemaSpec):
            raise ValueError("Command input schema must be a SchemaSpec")
        if self.output_schema is not None and not isinstance(self.output_schema, SchemaSpec):
            raise ValueError("Command output schema must be a SchemaSpec")
        requires = frozenset(AdapterCapability.parse(value) for value in self.requires)
        object.__setattr__(self, "requires", requires)
        handler = self.handler or self.id.replace(".", "_").replace("-", "_")
        if not _HANDLER_PATTERN.match(handler):
            raise ValueError(f"Invalid command handler name: {self.handler}")
        object.__setattr__(self, "handler", handler)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "name": self.name,
            "summary": self.summary,
            "input_schema": None if self.input_schema is None else self.input_schema.as_dict(),
            "output_schema": None if self.output_schema is None else self.output_schema.as_dict(),
            "requires": sorted(capability.value for capability in self.requires),
            "handler": self.handler,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> AdapterCommand:
        """Build a command from a decoded mapping."""
        input_schema = raw.get("input_schema")
        output_schema = raw.get("output_schema")
        return cls(
            id=str(raw.get("id", "")),
            name=str(raw.get("name", "")),
            summary=str(raw.get("summary", "")),
            input_schema=(
                None if input_schema is None else SchemaSpec.from_dict(_as_mapping(input_schema))
            ),
            output_schema=(
                None if output_schema is None else SchemaSpec.from_dict(_as_mapping(output_schema))
            ),
            requires=frozenset(
                AdapterCapability.parse(str(entry)) for entry in raw.get("requires", ())
            ),
            handler=str(raw.get("handler", "")),
        )


@dataclass(frozen=True, slots=True)
class AdapterManifest:
    """Declarative description of a local tool adapter.

    A manifest is data only: it names capabilities, schemas, configuration and
    commands, but contains no executable code. The runtime binds commands to
    pure Python handlers separately, which keeps installation inert.
    """

    id: str
    name: str
    version: SemanticVersion
    description: str = ""
    capabilities: frozenset[AdapterCapability] = frozenset()
    input_schema: SchemaSpec = field(default_factory=lambda: SchemaSpec.empty("input"))
    output_schema: SchemaSpec = field(default_factory=lambda: SchemaSpec.empty("output"))
    config_fields: tuple[ConfigField, ...] = ()
    commands: tuple[AdapterCommand, ...] = ()
    protocol_range: VersionRange = field(default_factory=lambda: PROTOCOL_RANGE)
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not _ID_PATTERN.match(self.id):
            raise ValueError(f"Invalid adapter id: {self.id}")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Adapter name cannot be blank")
        if len(self.name) > MAX_NAME_LENGTH:
            raise ValueError(f"Adapter name exceeds {MAX_NAME_LENGTH} characters")
        if len(self.description) > MAX_DESCRIPTION_LENGTH:
            raise ValueError(f"Adapter description exceeds {MAX_DESCRIPTION_LENGTH} characters")
        object.__setattr__(self, "version", SemanticVersion.parse(self.version))
        capabilities = frozenset(AdapterCapability.parse(value) for value in self.capabilities)
        if len(capabilities) > MAX_CAPABILITIES:
            raise ValueError(f"Adapter requests at most {MAX_CAPABILITIES} capabilities")
        object.__setattr__(self, "capabilities", capabilities)
        if not isinstance(self.input_schema, SchemaSpec) or not isinstance(
            self.output_schema, SchemaSpec
        ):
            raise ValueError("Manifest schemas must be SchemaSpec values")
        config_fields = tuple(self.config_fields)
        if len(config_fields) > MAX_CONFIG_FIELDS:
            raise ValueError(f"Adapter supports at most {MAX_CONFIG_FIELDS} config fields")
        if len({entry.name for entry in config_fields}) != len(config_fields):
            raise ValueError("Config field names must be unique")
        object.__setattr__(self, "config_fields", config_fields)
        commands = tuple(self.commands)
        if len(commands) > MAX_COMMANDS:
            raise ValueError(f"Adapter supports at most {MAX_COMMANDS} commands")
        if len({entry.id for entry in commands}) != len(commands):
            raise ValueError("Command ids must be unique")
        for command in commands:
            extra = command.requires - capabilities
            if extra:
                rendered = ", ".join(sorted(value.value for value in extra))
                raise ValueError(
                    f"Command {command.id} requires undeclared capabilities: {rendered}"
                )
        object.__setattr__(self, "commands", commands)
        tags = tuple(str(tag).strip() for tag in self.tags)
        if len(tags) > MAX_TAGS:
            raise ValueError(f"Adapter supports at most {MAX_TAGS} tags")
        object.__setattr__(self, "tags", tuple(tag for tag in tags if tag))

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> AdapterManifest:
        """Build a manifest from a decoded mapping."""
        protocol_range = raw.get("protocol_range")
        return cls(
            id=str(raw.get("id", "")),
            name=str(raw.get("name", "")),
            version=SemanticVersion.parse(str(raw.get("version", "0.0.0"))),
            description=str(raw.get("description", "")),
            capabilities=frozenset(
                AdapterCapability.parse(str(entry)) for entry in raw.get("capabilities", ())
            ),
            input_schema=SchemaSpec.from_dict(
                _as_mapping(raw.get("input_schema", {"name": "input"}))
            ),
            output_schema=SchemaSpec.from_dict(
                _as_mapping(raw.get("output_schema", {"name": "output"}))
            ),
            config_fields=tuple(
                ConfigField(**dict(entry)) for entry in raw.get("config_fields", ())
            ),
            commands=tuple(
                AdapterCommand.from_dict(_as_mapping(entry)) for entry in raw.get("commands", ())
            ),
            protocol_range=(
                PROTOCOL_RANGE if protocol_range is None else VersionRange.parse(protocol_range)
            ),
            tags=tuple(str(tag) for tag in raw.get("tags", ())),
        )

    def command(self, command_id: str) -> AdapterCommand | None:
        """Return one command by id."""
        for entry in self.commands:
            if entry.id == command_id:
                return entry
        return None

    def config_field(self, name: str) -> ConfigField | None:
        """Return one config field by name."""
        for entry in self.config_fields:
            if entry.name == name:
                return entry
        return None

    @property
    def capability_values(self) -> tuple[AdapterCapability, ...]:
        """Return capabilities in stable declaration order."""
        return tuple(sorted(self.capabilities, key=lambda entry: entry.value))

    @property
    def command_ids(self) -> tuple[str, ...]:
        """Return command ids in declaration order."""
        return tuple(entry.id for entry in self.commands)

    @property
    def secret_fields(self) -> tuple[str, ...]:
        """Return names of config fields that carry secrets."""
        return tuple(entry.name for entry in self.config_fields if entry.is_secret)

    def requires(self, command_id: str) -> frozenset[AdapterCapability]:
        """Return the capabilities a command needs."""
        command = self.command(command_id)
        return frozenset() if command is None else command.requires

    def checksum(self) -> str:
        """Return a deterministic checksum of the manifest content."""
        return hashlib.sha256(canonical_json(self).encode("utf-8")).hexdigest()

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "name": self.name,
            "version": str(self.version),
            "description": self.description,
            "capabilities": [entry.value for entry in self.capability_values],
            "input_schema": self.input_schema.as_dict(),
            "output_schema": self.output_schema.as_dict(),
            "config_fields": [entry.as_dict() for entry in self.config_fields],
            "commands": [entry.as_dict() for entry in self.commands],
            "protocol_range": self.protocol_range.as_dict(),
            "tags": list(self.tags),
        }


@dataclass(frozen=True, slots=True)
class ConsentRecord:
    """An explicit user decision about an adapter's capability request."""

    consent_id: str
    adapter_id: str
    capabilities: frozenset[AdapterCapability]
    decision: ConsentDecision
    reason: str = ""
    sequence: int = 0
    revision: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.consent_id, str) or not _CONSENT_PATTERN.match(self.consent_id):
            raise ValueError(f"Invalid consent id: {self.consent_id}")
        if not isinstance(self.adapter_id, str) or not _ID_PATTERN.match(self.adapter_id):
            raise ValueError(f"Invalid consent adapter id: {self.adapter_id}")
        capabilities = frozenset(AdapterCapability.parse(value) for value in self.capabilities)
        if not capabilities:
            raise ValueError("Consent must cover at least one capability")
        object.__setattr__(self, "capabilities", capabilities)
        object.__setattr__(self, "decision", ConsentDecision.parse(self.decision))
        if len(self.reason) > MAX_DESCRIPTION_LENGTH:
            raise ValueError(f"Consent reason exceeds {MAX_DESCRIPTION_LENGTH} characters")
        for label, value in (("sequence", self.sequence), ("revision", self.revision)):
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"Consent {label} must be a non-negative integer")

    def covers(self, capability: AdapterCapability | str) -> bool:
        """Return whether this consent names a capability."""
        return AdapterCapability.parse(capability) in self.capabilities

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "consent_id": self.consent_id,
            "adapter_id": self.adapter_id,
            "capabilities": sorted(entry.value for entry in self.capabilities),
            "decision": self.decision.value,
            "reason": self.reason,
            "sequence": self.sequence,
            "revision": self.revision,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> ConsentRecord:
        """Build a consent record from a decoded mapping."""
        return cls(
            consent_id=str(raw.get("consent_id", "")),
            adapter_id=str(raw.get("adapter_id", "")),
            capabilities=frozenset(
                AdapterCapability.parse(str(entry)) for entry in raw.get("capabilities", ())
            ),
            decision=ConsentDecision.parse(str(raw.get("decision", "denied"))),
            reason=str(raw.get("reason", "")),
            sequence=int(raw.get("sequence", 0)),
            revision=int(raw.get("revision", 1)),
        )


@dataclass(frozen=True, slots=True)
class GrantRecord:
    """A single granted or revoked capability backed by a consent record."""

    adapter_id: str
    capability: AdapterCapability
    granted: bool
    consent_id: str
    sequence: int = 0
    revision: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.adapter_id, str) or not _ID_PATTERN.match(self.adapter_id):
            raise ValueError(f"Invalid grant adapter id: {self.adapter_id}")
        object.__setattr__(self, "capability", AdapterCapability.parse(self.capability))
        if not isinstance(self.granted, bool):
            raise ValueError("Grant flag must be a boolean")
        if not isinstance(self.consent_id, str) or not _CONSENT_PATTERN.match(self.consent_id):
            raise ValueError(f"Invalid grant consent id: {self.consent_id}")
        for label, value in (("sequence", self.sequence), ("revision", self.revision)):
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"Grant {label} must be a non-negative integer")

    @property
    def key(self) -> tuple[str, str]:
        """Return the lookup key."""
        return (self.adapter_id, self.capability.value)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "adapter_id": self.adapter_id,
            "capability": self.capability.value,
            "granted": self.granted,
            "consent_id": self.consent_id,
            "sequence": self.sequence,
            "revision": self.revision,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> GrantRecord:
        """Build a grant record from a decoded mapping."""
        return cls(
            adapter_id=str(raw.get("adapter_id", "")),
            capability=AdapterCapability.parse(str(raw.get("capability", ""))),
            granted=bool(raw.get("granted", False)),
            consent_id=str(raw.get("consent_id", "")),
            sequence=int(raw.get("sequence", 0)),
            revision=int(raw.get("revision", 1)),
        )


@dataclass(frozen=True, slots=True)
class AuditEntry:
    """One immutable entry in the append-only integration audit log."""

    sequence: int
    action: AuditAction
    outcome: AuditOutcome = AuditOutcome.INFO
    adapter_id: str = ""
    command_id: str = ""
    message: str = ""
    fields: Mapping[str, Any] = field(default_factory=dict)
    revision: int = 1

    def __post_init__(self) -> None:
        if (
            not isinstance(self.sequence, int)
            or isinstance(self.sequence, bool)
            or self.sequence < 1
        ):
            raise ValueError("Audit sequence must be a positive integer")
        object.__setattr__(self, "action", AuditAction.parse(self.action))
        object.__setattr__(self, "outcome", AuditOutcome.parse(self.outcome))
        for label, value in (("adapter_id", self.adapter_id), ("command_id", self.command_id)):
            if value and len(value) > MAX_ID_LENGTH:
                raise ValueError(f"Audit {label} exceeds {MAX_ID_LENGTH} characters")
        if len(self.message) > MAX_DESCRIPTION_LENGTH:
            raise ValueError(f"Audit message exceeds {MAX_DESCRIPTION_LENGTH} characters")
        if not isinstance(self.fields, Mapping):
            raise ValueError("Audit fields must be a mapping")
        object.__setattr__(self, "fields", dict(self.fields))
        if not isinstance(self.revision, int) or self.revision < 1:
            raise ValueError("Audit revision must be a positive integer")

    def checksum(self) -> str:
        """Return a deterministic checksum of the entry content."""
        return hashlib.sha256(canonical_json(self.as_dict()).encode("utf-8")).hexdigest()

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "action": self.action.value,
            "outcome": self.outcome.value,
            "adapter_id": self.adapter_id,
            "command_id": self.command_id,
            "message": self.message,
            "fields": dict(self.fields),
            "revision": self.revision,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> AuditEntry:
        """Build an audit entry from a decoded mapping."""
        fields = raw.get("fields", {})
        return cls(
            sequence=int(raw.get("sequence", 0)),
            action=AuditAction.parse(str(raw.get("action", "invoke"))),
            outcome=AuditOutcome.parse(str(raw.get("outcome", "info"))),
            adapter_id=str(raw.get("adapter_id", "")),
            command_id=str(raw.get("command_id", "")),
            message=str(raw.get("message", "")),
            fields=_as_mapping(fields),
            revision=int(raw.get("revision", 1)),
        )


@dataclass(frozen=True, slots=True)
class HandoffRequest:
    """A request to invoke one adapter command against supplied data."""

    request_id: str
    adapter_id: str
    command_id: str
    payload: Mapping[str, Any] = field(default_factory=dict)
    config: Mapping[str, Any] = field(default_factory=dict)
    requested: frozenset[AdapterCapability] = frozenset()

    def __post_init__(self) -> None:
        if not isinstance(self.request_id, str) or not _HANDOFF_PATTERN.match(self.request_id):
            raise ValueError(f"Invalid handoff request id: {self.request_id}")
        if not isinstance(self.adapter_id, str) or not _ID_PATTERN.match(self.adapter_id):
            raise ValueError(f"Invalid handoff adapter id: {self.adapter_id}")
        if not isinstance(self.command_id, str) or not _COMMAND_PATTERN.match(self.command_id):
            raise ValueError(f"Invalid handoff command id: {self.command_id}")
        if not isinstance(self.payload, Mapping):
            raise ValueError("Handoff payload must be a mapping")
        if not isinstance(self.config, Mapping):
            raise ValueError("Handoff config must be a mapping")
        object.__setattr__(self, "payload", dict(self.payload))
        object.__setattr__(self, "config", dict(self.config))
        object.__setattr__(
            self,
            "requested",
            frozenset(AdapterCapability.parse(value) for value in self.requested),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation with secret config values masked."""
        return {
            "request_id": self.request_id,
            "adapter_id": self.adapter_id,
            "command_id": self.command_id,
            "payload": dict(self.payload),
            "config_keys": sorted(self.config),
            "requested": sorted(entry.value for entry in self.requested),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> HandoffRequest:
        """Build a request from a decoded mapping."""
        payload = raw.get("payload", {})
        config = raw.get("config", {})
        return cls(
            request_id=str(raw.get("request_id", "")),
            adapter_id=str(raw.get("adapter_id", "")),
            command_id=str(raw.get("command_id", "")),
            payload=_as_mapping(payload),
            config=_as_mapping(config),
            requested=frozenset(
                AdapterCapability.parse(str(entry)) for entry in raw.get("requested", ())
            ),
        )


@dataclass(frozen=True, slots=True)
class HandoffResponse:
    """The validated result of one adapter handoff invocation."""

    request_id: str
    adapter_id: str
    command_id: str
    status: HandoffStatus
    output: Mapping[str, Any] | None = None
    issues: tuple[ValidationIssue, ...] = ()
    error_code: str = ""
    error_message: str = ""
    adapter_revision: int = 0
    audit_sequence: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.request_id, str) or not _HANDOFF_PATTERN.match(self.request_id):
            raise ValueError(f"Invalid handoff response id: {self.request_id}")
        object.__setattr__(self, "status", HandoffStatus.parse(self.status))
        if self.output is not None and not isinstance(self.output, Mapping):
            raise ValueError("Handoff output must be a mapping or None")
        if self.output is not None:
            object.__setattr__(self, "output", dict(self.output))
        object.__setattr__(self, "issues", tuple(self.issues))
        if self.status is HandoffStatus.OK and self.output is None:
            raise ValueError("Successful handoff responses carry output")
        if self.status is not HandoffStatus.OK and not self.error_code:
            object.__setattr__(self, "error_code", self.status.value)
        for label, value in (
            ("adapter_revision", self.adapter_revision),
            ("audit_sequence", self.audit_sequence),
        ):
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"Handoff {label} must be a non-negative integer")

    @property
    def ok(self) -> bool:
        """Return whether the handoff completed successfully."""
        return self.status is HandoffStatus.OK

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "request_id": self.request_id,
            "adapter_id": self.adapter_id,
            "command_id": self.command_id,
            "status": self.status.value,
            "output": None if self.output is None else dict(self.output),
            "issues": [entry.as_dict() for entry in self.issues],
            "error_code": self.error_code,
            "error_message": self.error_message,
            "adapter_revision": self.adapter_revision,
            "audit_sequence": self.audit_sequence,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> HandoffResponse:
        """Build a response from a decoded mapping."""
        output = raw.get("output")
        issues = raw.get("issues", ())
        return cls(
            request_id=str(raw.get("request_id", "")),
            adapter_id=str(raw.get("adapter_id", "")),
            command_id=str(raw.get("command_id", "")),
            status=HandoffStatus.parse(str(raw.get("status", "failed"))),
            output=None if output is None else _as_mapping(output),
            issues=tuple(
                ValidationIssue(
                    code=str(entry.get("code", "")),
                    message=str(entry.get("message", "")),
                    path=str(entry.get("path", "")),
                )
                for entry in issues
                if isinstance(entry, Mapping)
            ),
            error_code=str(raw.get("error_code", "")),
            error_message=str(raw.get("error_message", "")),
            adapter_revision=int(raw.get("adapter_revision", 0)),
            audit_sequence=int(raw.get("audit_sequence", 0)),
        )


@dataclass(frozen=True, slots=True)
class AdapterInstallation:
    """An installed adapter with its mutable registry metadata."""

    adapter_id: str
    manifest: AdapterManifest
    enabled: bool = True
    revision: int = 1
    installed_sequence: int = 0
    config: Mapping[str, Any] = field(default_factory=dict)
    secret_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.manifest, AdapterManifest):
            raise ValueError("Installation manifest must be an AdapterManifest")
        if self.adapter_id != self.manifest.id:
            raise ValueError("Installation id must match its manifest")
        if not isinstance(self.enabled, bool):
            raise ValueError("Installation enabled flag must be a boolean")
        if (
            not isinstance(self.revision, int)
            or isinstance(self.revision, bool)
            or self.revision < 1
        ):
            raise ValueError("Installation revision must be a positive integer")
        if (
            not isinstance(self.installed_sequence, int)
            or isinstance(self.installed_sequence, bool)
            or self.installed_sequence < 0
        ):
            raise ValueError("Installation sequence must be a non-negative integer")
        if not isinstance(self.config, Mapping):
            raise ValueError("Installation config must be a mapping")
        object.__setattr__(self, "config", dict(self.config))
        object.__setattr__(self, "secret_refs", tuple(sorted(set(self.secret_refs))))

    def bumped(
        self,
        *,
        enabled: bool | None = None,
        config: Mapping[str, Any] | None = None,
        secret_refs: Iterable[str] | None = None,
    ) -> AdapterInstallation:
        """Return a copy with a new revision and optional changes."""
        return AdapterInstallation(
            adapter_id=self.adapter_id,
            manifest=self.manifest,
            enabled=self.enabled if enabled is None else enabled,
            revision=self.revision + 1,
            installed_sequence=self.installed_sequence,
            config=self.config if config is None else config,
            secret_refs=(self.secret_refs if secret_refs is None else tuple(secret_refs)),
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation without secret values."""
        return {
            "adapter_id": self.adapter_id,
            "manifest": self.manifest.as_dict(),
            "enabled": self.enabled,
            "revision": self.revision,
            "installed_sequence": self.installed_sequence,
            "config": dict(self.config),
            "secret_refs": list(self.secret_refs),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> AdapterInstallation:
        """Build an installation from a decoded mapping."""
        return cls(
            adapter_id=str(raw.get("adapter_id", "")),
            manifest=AdapterManifest.from_dict(_as_mapping(raw.get("manifest", {}))),
            enabled=bool(raw.get("enabled", True)),
            revision=int(raw.get("revision", 1)),
            installed_sequence=int(raw.get("installed_sequence", 0)),
            config=_as_mapping(raw.get("config", {})),
            secret_refs=tuple(str(entry) for entry in raw.get("secret_refs", ())),
        )


@dataclass(frozen=True, slots=True)
class AdapterSummary:
    """A compact adapter card used by galleries and list routes."""

    id: str
    name: str
    version: str
    description: str
    capabilities: tuple[str, ...]
    enabled: bool
    revision: int
    command_ids: tuple[str, ...]
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not _ID_PATTERN.match(self.id):
            raise ValueError(f"Invalid adapter summary id: {self.id}")
        if not isinstance(self.enabled, bool):
            raise ValueError("Adapter summary enabled flag must be a boolean")
        if not isinstance(self.revision, int) or self.revision < 1:
            raise ValueError("Adapter summary revision must be positive")
        object.__setattr__(self, "capabilities", tuple(self.capabilities))
        object.__setattr__(self, "command_ids", tuple(self.command_ids))
        object.__setattr__(self, "tags", tuple(self.tags))

    @classmethod
    def from_installation(
        cls,
        installation: AdapterInstallation,
        secrets: Iterable[str] = (),
    ) -> AdapterSummary:
        """Build a summary card from an installation."""
        manifest = installation.manifest
        return cls(
            id=manifest.id,
            name=manifest.name,
            version=str(manifest.version),
            description=manifest.description,
            capabilities=tuple(entry.value for entry in manifest.capability_values),
            enabled=installation.enabled,
            revision=installation.revision,
            command_ids=manifest.command_ids,
            tags=manifest.tags,
        )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "capabilities": list(self.capabilities),
            "enabled": self.enabled,
            "revision": self.revision,
            "command_ids": list(self.command_ids),
            "tags": list(self.tags),
        }


@dataclass(frozen=True, slots=True)
class CapabilityDecision:
    """The broker's answer to a single capability check."""

    adapter_id: str
    capability: AdapterCapability
    allowed: bool
    reason: str = ""
    consent_id: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.adapter_id, str) or not _ID_PATTERN.match(self.adapter_id):
            raise ValueError(f"Invalid decision adapter id: {self.adapter_id}")
        object.__setattr__(self, "capability", AdapterCapability.parse(self.capability))
        if not isinstance(self.allowed, bool):
            raise ValueError("Decision allowed flag must be a boolean")

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "adapter_id": self.adapter_id,
            "capability": self.capability.value,
            "allowed": self.allowed,
            "reason": self.reason,
            "consent_id": self.consent_id,
        }


def parse_capability_set(
    values: Iterable[AdapterCapability | str],
) -> frozenset[AdapterCapability]:
    """Parse and validate a collection of capability values."""
    return frozenset(AdapterCapability.parse(value) for value in values)


def capability_values(capabilities: Iterable[AdapterCapability]) -> tuple[str, ...]:
    """Return sorted capability wire values."""
    return tuple(sorted(entry.value for entry in capabilities))


def manifest_checksum(manifest: AdapterManifest) -> str:
    """Return a deterministic checksum for a manifest."""
    return manifest.checksum()


def audit_checksum(entry: AuditEntry) -> str:
    """Return a deterministic checksum for an audit entry."""
    return entry.checksum()


def redact_value(value: object, replacement: str = "[REDACTED]") -> object:
    """Return a copy of a JSON-like value with secret-looking strings masked."""
    if isinstance(value, Mapping):
        result: dict[str, object] = {}
        for key, entry in value.items():
            name = str(key)
            if _looks_secret(name):
                result[name] = replacement
            else:
                result[name] = redact_value(entry, replacement)
        return result
    if isinstance(value, (list, tuple)):
        return [redact_value(entry, replacement) for entry in value]
    return value


def _looks_secret(name: str) -> bool:
    """Return whether a field name suggests secret content."""
    lowered = name.casefold()
    tokens = ("secret", "token", "password", "passwd", "api_key", "apikey", "credential")
    return any(token in lowered for token in tokens)


def _as_mapping(value: object) -> Mapping[str, Any]:
    """Validate that a decoded value is a string-keyed mapping."""
    if not isinstance(value, Mapping):
        raise ValueError(f"Expected a mapping, got {type(value).__name__}")
    for key in value:
        if not isinstance(key, str):
            raise ValueError("Mapping keys must be strings")
    return value


def freeze_mapping(value: Mapping[str, Any]) -> Mapping[str, Any]:
    """Return a defensive copy of a mapping for storage in a frozen model."""
    return dict(value)


def as_sequence(values: Iterable[Any] | None) -> tuple[Any, ...]:
    """Freeze an optional iterable into a tuple."""
    return () if values is None else tuple(values)


def distinct(values: Iterable[str]) -> tuple[str, ...]:
    """Return unique strings preserving first-seen order."""
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return tuple(result)


def sorted_capabilities(
    capabilities: Iterable[AdapterCapability],
) -> tuple[AdapterCapability, ...]:
    """Return capabilities sorted by wire value."""
    return tuple(sorted(capabilities, key=lambda entry: entry.value))


def capability_rank(capability: AdapterCapability | str) -> int:
    """Return a stable ordering rank for a capability."""
    order = {
        AdapterCapability.READ: 0,
        AdapterCapability.WRITE: 1,
        AdapterCapability.EXPORT: 2,
        AdapterCapability.IMPORT: 3,
    }
    return order[AdapterCapability.parse(capability)]


def requires_consent(capabilities: Iterable[AdapterCapability]) -> bool:
    """Return whether any capability in a set needs an explicit decision."""
    risky = {AdapterCapability.WRITE, AdapterCapability.IMPORT}
    return any(entry in risky for entry in capabilities)


def default_protocol_range() -> VersionRange:
    """Return the protocol range supported by this build."""
    return PROTOCOL_RANGE


def protocol_version() -> SemanticVersion:
    """Return the protocol version as a semantic version."""
    return SemanticVersion.parse(PROTOCOL_VERSION)


def field_type_names() -> tuple[str, ...]:
    """Return every field type wire value."""
    return tuple(entry.value for entry in FieldType)


def capability_names() -> tuple[str, ...]:
    """Return every adapter capability wire value."""
    return tuple(entry.value for entry in AdapterCapability)


def consent_names() -> tuple[str, ...]:
    """Return every consent decision wire value."""
    return tuple(entry.value for entry in ConsentDecision)


def handoff_status_names() -> tuple[str, ...]:
    """Return every handoff status wire value."""
    return tuple(entry.value for entry in HandoffStatus)


def audit_action_names() -> tuple[str, ...]:
    """Return every audit action wire value."""
    return tuple(entry.value for entry in AuditAction)


def is_supported_field_type(value: object) -> bool:
    """Return whether a value names a supported field type."""
    try:
        FieldType.parse(str(value))
    except ValueError:
        return False
    return True


def is_supported_capability(value: object) -> bool:
    """Return whether a value names a supported capability."""
    try:
        AdapterCapability.parse(str(value))
    except ValueError:
        return False
    return True


def is_adapter_id(value: object) -> bool:
    """Return whether a value is a well-formed adapter id."""
    return isinstance(value, str) and _ID_PATTERN.match(value) is not None


def is_command_id(value: object) -> bool:
    """Return whether a value is a well-formed command id."""
    return isinstance(value, str) and _COMMAND_PATTERN.match(value) is not None


def is_field_name(value: object) -> bool:
    """Return whether a value is a well-formed schema field name."""
    return isinstance(value, str) and _FIELD_PATTERN.match(value) is not None


def is_consent_id(value: object) -> bool:
    """Return whether a value is a well-formed consent id."""
    return isinstance(value, str) and _CONSENT_PATTERN.match(value) is not None


def is_handoff_id(value: object) -> bool:
    """Return whether a value is a well-formed handoff id."""
    return isinstance(value, str) and _HANDOFF_PATTERN.match(value) is not None


def json_clone(value: object) -> object:
    """Round-trip a JSON-like value through canonical JSON."""
    import json

    decoded: object = json.loads(canonical_json(value))
    return decoded


def describe_capabilities(capabilities: Iterable[AdapterCapability]) -> str:
    """Render capabilities as a comma-separated, sorted label."""
    return ", ".join(capability_values(capabilities)) or "none"


def describe_version_range(version_range: VersionRange) -> str:
    """Render a version range for display."""
    return version_range.describe()


def sort_manifests(manifests: Sequence[AdapterManifest]) -> tuple[AdapterManifest, ...]:
    """Return manifests ordered by identifier."""
    return tuple(sorted(manifests, key=lambda entry: entry.id))
