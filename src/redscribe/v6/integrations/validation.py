"""Deterministic validators for integration manifests, config and handoffs.

Every validator returns a :class:`ValidationReport` instead of raising, so API
routes can surface every problem in a payload at once. Codes and paths are
stable strings that the frontend mirrors.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence

from redscribe.v6.foundation.types import ValidationIssue, canonical_json
from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.integrations.types import (
    MAX_CAPABILITIES,
    MAX_COMMANDS,
    MAX_CONFIG_FIELDS,
    MAX_DESCRIPTION_LENGTH,
    MAX_NAME_LENGTH,
    MAX_SCHEMA_FIELDS,
    MAX_TEXT_VALUE,
    PROTOCOL_VERSION,
    AdapterCapability,
    AdapterCommand,
    AdapterManifest,
    ConfigField,
    ConsentDecision,
    FieldType,
    SchemaField,
    SchemaSpec,
    SemanticVersion,
    VersionRange,
    capability_names,
    is_adapter_id,
    is_command_id,
    is_field_name,
)

CODE_INVALID_TYPE = "invalid_type"
CODE_INVALID_VALUE = "invalid_value"
CODE_INVALID_ID = "invalid_id"
CODE_INVALID_NAME = "invalid_name"
CODE_INVALID_VERSION = "invalid_version"
CODE_INVALID_VERSION_RANGE = "invalid_version_range"
CODE_INCOMPATIBLE_VERSION = "incompatible_version"
CODE_INVALID_CAPABILITY = "invalid_capability"
CODE_CAPABILITY_NOT_ALLOWED = "capability_not_allowed"
CODE_MISSING_FIELD = "missing_field"
CODE_UNKNOWN_FIELD = "unknown_field"
CODE_DUPLICATE = "duplicate"
CODE_TOO_MANY = "too_many"
CODE_TOO_LONG = "too_long"
CODE_OUT_OF_RANGE = "out_of_range"
CODE_NOT_IN_CHOICES = "not_in_choices"
CODE_INVALID_SCHEMA = "invalid_schema"
CODE_INVALID_CONFIG = "invalid_config"
CODE_SECRET_DEFAULT = "secret_default"
CODE_UNKNOWN_ADAPTER = "unknown_adapter"
CODE_UNKNOWN_COMMAND = "unknown_command"
CODE_CAPABILITY_DENIED = "capability_denied"
CODE_CONSENT_REQUIRED = "consent_required"
CODE_OUTPUT_VIOLATION = "output_violation"

MANIFEST_REQUIRED: tuple[str, ...] = ("id", "name", "version")
MANIFEST_ALLOWED: frozenset[str] = frozenset(
    {
        "id",
        "name",
        "version",
        "description",
        "capabilities",
        "input_schema",
        "output_schema",
        "config_fields",
        "commands",
        "protocol_range",
        "tags",
    }
)
SCHEMA_FIELD_ALLOWED: frozenset[str] = frozenset(
    {"name", "field_type", "required", "description", "choices", "minimum", "maximum"}
)
CONFIG_FIELD_ALLOWED: frozenset[str] = frozenset(
    {
        "name",
        "field_type",
        "required",
        "default",
        "secret",
        "description",
        "choices",
        "minimum",
        "maximum",
    }
)
COMMAND_ALLOWED: frozenset[str] = frozenset(
    {"id", "name", "summary", "input_schema", "output_schema", "requires", "handler"}
)
SCHEMA_ALLOWED: frozenset[str] = frozenset({"name", "fields", "description", "allow_unknown"})
CONSENT_ALLOWED: frozenset[str] = frozenset({"adapter_id", "capabilities", "decision", "reason"})
GRANT_ALLOWED: frozenset[str] = frozenset({"adapter_id", "capability", "consent_id"})
INVOKE_ALLOWED: frozenset[str] = frozenset(
    {"request_id", "adapter_id", "command_id", "payload", "config", "requested"}
)


def issue(code: str, message: str, path: str = "") -> ValidationIssue:
    """Build one validation issue."""
    return ValidationIssue(code=code, message=message, path=path)


def _type_issue(expected: str, raw: object, path: str) -> ValidationIssue:
    return issue(CODE_INVALID_TYPE, f"Expected {expected}, got {type(raw).__name__}", path)


def _unknown_keys(
    raw: Mapping[str, object],
    allowed: frozenset[str],
    path: str,
) -> tuple[ValidationIssue, ...]:
    issues: list[ValidationIssue] = []
    for key in sorted(set(raw) - allowed):
        issues.append(issue(CODE_UNKNOWN_FIELD, f"Unknown field: {key}", f"{path}.{key}"))
    return tuple(issues)


def _required_keys(
    raw: Mapping[str, object],
    required: Iterable[str],
    path: str,
) -> tuple[ValidationIssue, ...]:
    issues: list[ValidationIssue] = []
    for name in sorted(set(required) - set(raw)):
        issues.append(issue(CODE_MISSING_FIELD, f"Missing field: {name}", f"{path}.{name}"))
    return tuple(issues)


def validate_adapter_id(raw: object, path: str = "id") -> tuple[ValidationIssue, ...]:
    """Validate an adapter identifier without raising."""
    if not isinstance(raw, str):
        return (_type_issue("a string", raw, path),)
    if not is_adapter_id(raw):
        return (
            issue(
                CODE_INVALID_ID,
                "Adapter id must be lowercase alphanumeric with dots, dashes or underscores",
                path,
            ),
        )
    return ()


def validate_command_id(raw: object, path: str = "id") -> tuple[ValidationIssue, ...]:
    """Validate a command identifier without raising."""
    if not isinstance(raw, str):
        return (_type_issue("a string", raw, path),)
    if not is_command_id(raw):
        return (
            issue(
                CODE_INVALID_ID,
                "Command id must be lowercase alphanumeric with dots, dashes or underscores",
                path,
            ),
        )
    return ()


def validate_field_name(raw: object, path: str = "name") -> tuple[ValidationIssue, ...]:
    """Validate a schema or config field name."""
    if not isinstance(raw, str):
        return (_type_issue("a string", raw, path),)
    if not is_field_name(raw):
        return (
            issue(
                CODE_INVALID_NAME,
                "Field names start with a lowercase letter and use snake_case",
                path,
            ),
        )
    return ()


def validate_display_text(
    raw: object,
    path: str,
    *,
    maximum: int = MAX_NAME_LENGTH,
    required: bool = False,
) -> tuple[ValidationIssue, ...]:
    """Validate a human-readable string with an optional blankness rule."""
    if raw is None:
        if required:
            return (issue(CODE_MISSING_FIELD, "Value is required", path),)
        return ()
    if not isinstance(raw, str):
        return (_type_issue("a string", raw, path),)
    if required and not raw.strip():
        return (issue(CODE_INVALID_VALUE, "Value cannot be blank", path),)
    if len(raw) > maximum:
        return (issue(CODE_TOO_LONG, f"Value exceeds {maximum} characters", path),)
    return ()


def validate_semantic_version(raw: object, path: str = "version") -> tuple[ValidationIssue, ...]:
    """Validate a semantic version value."""
    if isinstance(raw, SemanticVersion):
        return ()
    if not isinstance(raw, str):
        return (_type_issue("a version string", raw, path),)
    try:
        SemanticVersion.parse(raw)
    except ValueError:
        return (
            issue(
                CODE_INVALID_VERSION,
                "Version must use major.minor.patch form",
                path,
            ),
        )
    return ()


def validate_version_range(
    raw: object, path: str = "protocol_range"
) -> tuple[ValidationIssue, ...]:
    """Validate a version range mapping, string or model."""
    if isinstance(raw, VersionRange):
        return ()
    if isinstance(raw, str):
        try:
            VersionRange.parse(raw)
        except ValueError as error:
            return (issue(CODE_INVALID_VERSION_RANGE, str(error), path),)
        return ()
    if not isinstance(raw, Mapping):
        return (_type_issue("a version range", raw, path),)
    issues: list[ValidationIssue] = []
    if "minimum" not in raw:
        issues.append(issue(CODE_MISSING_FIELD, "Missing field: minimum", f"{path}.minimum"))
        return tuple(issues)
    issues.extend(validate_semantic_version(raw.get("minimum"), f"{path}.minimum"))
    maximum = raw.get("maximum")
    if maximum not in (None, ""):
        issues.extend(validate_semantic_version(maximum, f"{path}.maximum"))
    for flag in ("minimum_inclusive", "maximum_inclusive"):
        if flag in raw and not isinstance(raw[flag], bool):
            issues.append(_type_issue("a boolean", raw[flag], f"{path}.{flag}"))
    if not issues:
        try:
            VersionRange.from_dict(raw)
        except ValueError as error:
            issues.append(issue(CODE_INVALID_VERSION_RANGE, str(error), path))
    return tuple(issues)


def validate_capability_values(
    raw: object,
    path: str = "capabilities",
    *,
    allowed: Iterable[AdapterCapability] | None = None,
    require_unique: bool = True,
) -> tuple[ValidationIssue, ...]:
    """Validate capability names against the allow-list."""
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        return (_type_issue("a sequence of capabilities", raw, path),)
    permit = None if allowed is None else frozenset(allowed)
    issues: list[ValidationIssue] = []
    seen: list[str] = []
    for position, entry in enumerate(raw):
        child = f"{path}[{position}]"
        if not isinstance(entry, (str, AdapterCapability)):
            issues.append(_type_issue("a capability name", entry, child))
            continue
        try:
            parsed = AdapterCapability.parse(entry)
        except ValueError:
            issues.append(
                issue(
                    CODE_INVALID_CAPABILITY,
                    f"Unknown capability: {entry}. Allowed: {', '.join(capability_names())}",
                    child,
                )
            )
            continue
        if permit is not None and parsed not in permit:
            issues.append(
                issue(
                    CODE_CAPABILITY_NOT_ALLOWED,
                    f"Capability {parsed.value} is not on the allow-list",
                    child,
                )
            )
        if parsed.value in seen and require_unique:
            issues.append(issue(CODE_DUPLICATE, f"Duplicate capability: {parsed.value}", child))
        seen.append(parsed.value)
    if len(seen) > MAX_CAPABILITIES:
        issues.append(
            issue(
                CODE_TOO_MANY,
                f"At most {MAX_CAPABILITIES} capabilities are supported",
                path,
            )
        )
    return tuple(issues)


def validate_schema_field(
    raw: object,
    path: str = "field",
    *,
    allow_secret: bool = True,
) -> tuple[ValidationIssue, ...]:
    """Validate one schema field mapping."""
    if not isinstance(raw, Mapping):
        return (_type_issue("a mapping", raw, path),)
    issues: list[ValidationIssue] = []
    issues.extend(_unknown_keys(raw, SCHEMA_FIELD_ALLOWED, path))
    issues.extend(_required_keys(raw, ("name", "field_type"), path))
    issues.extend(validate_field_name(raw.get("name"), f"{path}.name"))
    field_type_raw = raw.get("field_type")
    if field_type_raw is not None:
        try:
            field_type = FieldType.parse(str(field_type_raw))
        except ValueError:
            issues.append(
                issue(
                    CODE_INVALID_VALUE,
                    f"Unknown field type: {field_type_raw}",
                    f"{path}.field_type",
                )
            )
            field_type = None
        if field_type is FieldType.SECRET and not allow_secret:
            issues.append(
                issue(
                    CODE_CAPABILITY_NOT_ALLOWED,
                    "Secret fields are not allowed in this schema",
                    f"{path}.field_type",
                )
            )
        choices = raw.get("choices", ())
        if field_type is FieldType.ENUM and not choices:
            issues.append(
                issue(
                    CODE_MISSING_FIELD,
                    "Enum fields require choices",
                    f"{path}.choices",
                )
            )
    if "required" in raw and not isinstance(raw["required"], bool):
        issues.append(_type_issue("a boolean", raw["required"], f"{path}.required"))
    issues.extend(
        validate_display_text(
            raw.get("description"),
            f"{path}.description",
            maximum=MAX_DESCRIPTION_LENGTH,
        )
    )
    issues.extend(validate_choices(raw.get("choices"), f"{path}.choices"))
    issues.extend(validate_numeric_bounds(raw, path))
    if not issues:
        try:
            SchemaField(
                name=str(raw["name"]),
                field_type=FieldType.parse(str(raw["field_type"])),
                required=bool(raw.get("required", False)),
                description=str(raw.get("description", "")),
                choices=tuple(str(entry) for entry in raw.get("choices", ())),
                minimum=raw.get("minimum"),
                maximum=raw.get("maximum"),
            )
        except ValueError as error:
            issues.append(issue(CODE_INVALID_VALUE, str(error), path))
    return tuple(issues)


def validate_choices(raw: object, path: str) -> tuple[ValidationIssue, ...]:
    """Validate a choices sequence."""
    if raw is None:
        return ()
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        return (_type_issue("a sequence of choices", raw, path),)
    issues: list[ValidationIssue] = []
    seen: set[str] = set()
    for position, entry in enumerate(raw):
        if not isinstance(entry, str) or not entry.strip():
            issues.append(
                issue(
                    CODE_INVALID_VALUE, "Choices must be non-empty strings", f"{path}[{position}]"
                )
            )
            continue
        if entry in seen:
            issues.append(
                issue(CODE_DUPLICATE, f"Duplicate choice: {entry}", f"{path}[{position}]")
            )
        seen.add(entry)
    return tuple(issues)


def validate_numeric_bounds(raw: Mapping[str, object], path: str) -> tuple[ValidationIssue, ...]:
    """Validate optional minimum/maximum numeric bounds."""
    issues: list[ValidationIssue] = []
    values: dict[str, float] = {}
    for label in ("minimum", "maximum"):
        bound = raw.get(label)
        if bound is None:
            continue
        if (
            not isinstance(bound, (int, float))
            or isinstance(bound, bool)
            or not math.isfinite(float(bound))
        ):
            issues.append(_type_issue("a finite number", bound, f"{path}.{label}"))
            continue
        values[label] = float(bound)
    if "minimum" in values and "maximum" in values and values["minimum"] > values["maximum"]:
        issues.append(issue(CODE_INVALID_VALUE, "Minimum exceeds maximum", f"{path}.minimum"))
    return tuple(issues)


def validate_schema_spec(
    raw: object,
    path: str = "schema",
    *,
    allow_secret: bool = True,
) -> tuple[ValidationIssue, ...]:
    """Validate a schema mapping with its field list."""
    if not isinstance(raw, Mapping):
        return (_type_issue("a mapping", raw, path),)
    issues: list[ValidationIssue] = []
    issues.extend(_unknown_keys(raw, SCHEMA_ALLOWED, path))
    issues.extend(validate_display_text(raw.get("name"), f"{path}.name", required=True))
    fields = raw.get("fields", ())
    if isinstance(fields, (str, bytes)) or not isinstance(fields, Sequence):
        issues.append(_type_issue("a sequence of fields", fields, f"{path}.fields"))
        return tuple(issues)
    if len(fields) > MAX_SCHEMA_FIELDS:
        issues.append(
            issue(
                CODE_TOO_MANY, f"At most {MAX_SCHEMA_FIELDS} fields are supported", f"{path}.fields"
            )
        )
    seen: set[str] = set()
    for position, entry in enumerate(fields):
        child = f"{path}.fields[{position}]"
        issues.extend(validate_schema_field(entry, child, allow_secret=allow_secret))
        if isinstance(entry, Mapping):
            name = entry.get("name")
            if isinstance(name, str):
                if name in seen:
                    issues.append(issue(CODE_DUPLICATE, f"Duplicate field: {name}", child))
                seen.add(name)
    if "allow_unknown" in raw and not isinstance(raw["allow_unknown"], bool):
        issues.append(_type_issue("a boolean", raw["allow_unknown"], f"{path}.allow_unknown"))
    issues.extend(
        validate_display_text(
            raw.get("description"),
            f"{path}.description",
            maximum=MAX_DESCRIPTION_LENGTH,
        )
    )
    return tuple(issues)


def validate_config_field(raw: object, path: str = "config_field") -> tuple[ValidationIssue, ...]:
    """Validate one configuration field mapping."""
    if not isinstance(raw, Mapping):
        return (_type_issue("a mapping", raw, path),)
    issues: list[ValidationIssue] = []
    issues.extend(_unknown_keys(raw, CONFIG_FIELD_ALLOWED, path))
    issues.extend(_required_keys(raw, ("name", "field_type"), path))
    issues.extend(validate_field_name(raw.get("name"), f"{path}.name"))
    field_type: FieldType | None = None
    if "field_type" in raw:
        try:
            field_type = FieldType.parse(str(raw["field_type"]))
        except ValueError:
            issues.append(
                issue(
                    CODE_INVALID_VALUE,
                    f"Unknown field type: {raw['field_type']}",
                    f"{path}.field_type",
                )
            )
    for flag in ("required", "secret"):
        if flag in raw and not isinstance(raw[flag], bool):
            issues.append(_type_issue("a boolean", raw[flag], f"{path}.{flag}"))
    secret = bool(raw.get("secret", False)) or field_type is FieldType.SECRET
    if secret and raw.get("default") not in (None, ""):
        issues.append(
            issue(
                CODE_SECRET_DEFAULT,
                "Secret fields cannot declare a default value",
                f"{path}.default",
            )
        )
    issues.extend(validate_choices(raw.get("choices"), f"{path}.choices"))
    issues.extend(validate_numeric_bounds(raw, path))
    issues.extend(
        validate_display_text(
            raw.get("description"),
            f"{path}.description",
            maximum=MAX_DESCRIPTION_LENGTH,
        )
    )
    if field_type is FieldType.ENUM and not raw.get("choices"):
        issues.append(issue(CODE_MISSING_FIELD, "Enum fields require choices", f"{path}.choices"))
    if not issues:
        try:
            ConfigField(
                name=str(raw["name"]),
                field_type=FieldType.parse(str(raw["field_type"])),
                required=bool(raw.get("required", False)),
                default=raw.get("default"),
                secret=bool(raw.get("secret", False)),
                description=str(raw.get("description", "")),
                choices=tuple(str(entry) for entry in raw.get("choices", ())),
                minimum=raw.get("minimum"),
                maximum=raw.get("maximum"),
            )
        except ValueError as error:
            issues.append(issue(CODE_INVALID_VALUE, str(error), path))
    return tuple(issues)


def validate_command(
    raw: object,
    path: str = "command",
    *,
    manifest_capabilities: Iterable[AdapterCapability] = (),
) -> tuple[ValidationIssue, ...]:
    """Validate one command mapping, including least-privilege bounds."""
    if not isinstance(raw, Mapping):
        return (_type_issue("a mapping", raw, path),)
    issues: list[ValidationIssue] = []
    issues.extend(_unknown_keys(raw, COMMAND_ALLOWED, path))
    issues.extend(_required_keys(raw, ("id", "name"), path))
    issues.extend(validate_command_id(raw.get("id"), f"{path}.id"))
    issues.extend(validate_display_text(raw.get("name"), f"{path}.name", required=True))
    issues.extend(
        validate_display_text(
            raw.get("summary"),
            f"{path}.summary",
            maximum=MAX_DESCRIPTION_LENGTH,
        )
    )
    if "input_schema" in raw and raw["input_schema"] is not None:
        issues.extend(validate_schema_spec(raw["input_schema"], f"{path}.input_schema"))
    if "output_schema" in raw and raw["output_schema"] is not None:
        issues.extend(
            validate_schema_spec(
                raw["output_schema"],
                f"{path}.output_schema",
                allow_secret=False,
            )
        )
    if "requires" in raw:
        issues.extend(
            validate_capability_values(
                raw["requires"],
                f"{path}.requires",
                allowed=manifest_capabilities,
            )
        )
    if "handler" in raw:
        handler = raw["handler"]
        if not isinstance(handler, str) or not handler.strip():
            issues.append(issue(CODE_INVALID_VALUE, "Handler cannot be blank", f"{path}.handler"))
    return tuple(issues)


def validate_manifest_payload(raw: object, path: str = "manifest") -> ValidationReport:
    """Validate the structural schema of a manifest mapping."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Manifest must be a mapping", path)
    for entry in _unknown_keys(raw, MANIFEST_ALLOWED, path):
        report.add(entry)
    for entry in _required_keys(raw, MANIFEST_REQUIRED, path):
        report.add(entry)
    report.extend(validate_adapter_id(raw.get("id"), f"{path}.id"))
    report.extend(validate_display_text(raw.get("name"), f"{path}.name", required=True))
    report.extend(validate_semantic_version(raw.get("version"), f"{path}.version"))
    report.extend(
        validate_display_text(
            raw.get("description"),
            f"{path}.description",
            maximum=MAX_DESCRIPTION_LENGTH,
        )
    )
    capabilities: tuple[AdapterCapability, ...] = ()
    if "capabilities" in raw:
        capability_issues = validate_capability_values(raw["capabilities"], f"{path}.capabilities")
        report.extend(capability_issues)
        parsed: list[AdapterCapability] = []
        for entry in raw["capabilities"] if isinstance(raw["capabilities"], Sequence) else ():
            try:
                parsed.append(AdapterCapability.parse(entry))
            except (ValueError, TypeError):
                continue
        capabilities = tuple(parsed)
    for section, allow_secret in (("input_schema", True), ("output_schema", False)):
        if section in raw:
            report.extend(
                validate_schema_spec(raw[section], f"{path}.{section}", allow_secret=allow_secret)
            )
    config_fields = raw.get("config_fields", ())
    if isinstance(config_fields, (str, bytes)) or not isinstance(config_fields, Sequence):
        report.error(CODE_INVALID_TYPE, "Config fields must be a sequence", f"{path}.config_fields")
    else:
        if len(config_fields) > MAX_CONFIG_FIELDS:
            report.error(
                CODE_TOO_MANY,
                f"At most {MAX_CONFIG_FIELDS} config fields are supported",
                f"{path}.config_fields",
            )
        names: set[str] = set()
        for position, entry in enumerate(config_fields):
            child = f"{path}.config_fields[{position}]"
            report.extend(validate_config_field(entry, child))
            if isinstance(entry, Mapping) and isinstance(entry.get("name"), str):
                if entry["name"] in names:
                    report.error(CODE_DUPLICATE, f"Duplicate config field: {entry['name']}", child)
                names.add(entry["name"])
    commands = raw.get("commands", ())
    if isinstance(commands, (str, bytes)) or not isinstance(commands, Sequence):
        report.error(CODE_INVALID_TYPE, "Commands must be a sequence", f"{path}.commands")
    else:
        if len(commands) > MAX_COMMANDS:
            report.error(
                CODE_TOO_MANY,
                f"At most {MAX_COMMANDS} commands are supported",
                f"{path}.commands",
            )
        command_ids: set[str] = set()
        for position, entry in enumerate(commands):
            child = f"{path}.commands[{position}]"
            report.extend(validate_command(entry, child, manifest_capabilities=capabilities))
            if isinstance(entry, Mapping) and isinstance(entry.get("id"), str):
                if entry["id"] in command_ids:
                    report.error(CODE_DUPLICATE, f"Duplicate command: {entry['id']}", child)
                command_ids.add(entry["id"])
    if "protocol_range" in raw:
        report.extend(validate_version_range(raw["protocol_range"], f"{path}.protocol_range"))
    tags = raw.get("tags", ())
    if tags and (isinstance(tags, (str, bytes)) or not isinstance(tags, Sequence)):
        report.error(CODE_INVALID_TYPE, "Tags must be a sequence", f"{path}.tags")
    return report


def validate_protocol_compatibility(
    version_range: VersionRange | Mapping[str, object] | str,
    protocol: str = PROTOCOL_VERSION,
    path: str = "protocol_range",
) -> tuple[ValidationIssue, ...]:
    """Validate that a manifest's protocol range accepts this build."""
    range_issues = validate_version_range(version_range, path)
    if range_issues:
        return range_issues
    parsed = VersionRange.parse(version_range)
    if not parsed.contains(SemanticVersion.parse(protocol)):
        return (
            issue(
                CODE_INCOMPATIBLE_VERSION,
                f"Adapter supports {parsed.describe()} but protocol is {protocol}",
                path,
            ),
        )
    return ()


def validate_manifest(
    manifest: AdapterManifest,
    *,
    protocol: str = PROTOCOL_VERSION,
    allowed_capabilities: Iterable[AdapterCapability] | None = None,
) -> ValidationReport:
    """Validate a constructed manifest against the protocol and allow-list."""
    report = ValidationReport()
    report.extend(
        validate_capability_values(
            [entry.value for entry in manifest.capabilities],
            "capabilities",
            allowed=allowed_capabilities,
        )
    )
    report.extend(validate_protocol_compatibility(manifest.protocol_range, protocol))
    for command in manifest.commands:
        extra = command.requires - manifest.capabilities
        if extra:
            report.error(
                CODE_CAPABILITY_NOT_ALLOWED,
                f"Command {command.id} requires undeclared capabilities",
                f"commands.{command.id}.requires",
            )
    for config_field in manifest.config_fields:
        if config_field.is_secret and config_field.required and not config_field.default:
            report.warning(
                f"Secret field {config_field.name} must be supplied at install time",
                f"config_fields.{config_field.name}",
            )
    if not manifest.commands:
        report.warning("Adapter exposes no commands", "commands")
    return report


def validate_manifest_roundtrip(
    raw: Mapping[str, object],
    *,
    protocol: str = PROTOCOL_VERSION,
) -> ValidationReport:
    """Validate a manifest mapping and its constructed model in one pass."""
    report = validate_manifest_payload(raw)
    if report.ok:
        try:
            manifest = AdapterManifest.from_dict(raw)
        except (ValueError, TypeError, KeyError) as error:
            report.error(CODE_INVALID_VALUE, str(error), "manifest")
            return report
        report.merge(validate_manifest(manifest, protocol=protocol))
    return report


def coerce_field_value(
    field_type: FieldType | str,
    raw: object,
    *,
    choices: Sequence[str] = (),
    minimum: float | None = None,
    maximum: float | None = None,
    path: str = "value",
) -> tuple[object, tuple[ValidationIssue, ...]]:
    """Check one value against a field type and return it unchanged."""
    resolved = FieldType.parse(field_type)
    issues: list[ValidationIssue] = []
    value: object = raw
    if resolved is FieldType.STRING:
        if not isinstance(raw, str):
            issues.append(_type_issue("a string", raw, path))
        elif len(raw) > MAX_NAME_LENGTH * 4:
            issues.append(issue(CODE_TOO_LONG, "String value is too long", path))
    elif resolved is FieldType.TEXT:
        if not isinstance(raw, str):
            issues.append(_type_issue("a string", raw, path))
        elif len(raw) > MAX_TEXT_VALUE:
            issues.append(issue(CODE_TOO_LONG, f"Text exceeds {MAX_TEXT_VALUE} characters", path))
    elif resolved is FieldType.INTEGER:
        if not isinstance(raw, int) or isinstance(raw, bool):
            issues.append(_type_issue("an integer", raw, path))
    elif resolved is FieldType.NUMBER:
        if not isinstance(raw, (int, float)) or isinstance(raw, bool):
            issues.append(_type_issue("a number", raw, path))
        elif not math.isfinite(float(raw)):
            issues.append(issue(CODE_INVALID_VALUE, "Number must be finite", path))
    elif resolved is FieldType.BOOLEAN:
        if not isinstance(raw, bool):
            issues.append(_type_issue("a boolean", raw, path))
    elif resolved is FieldType.ENUM:
        if not isinstance(raw, str):
            issues.append(_type_issue("a string", raw, path))
        elif raw not in choices:
            issues.append(
                issue(CODE_NOT_IN_CHOICES, f"Value must be one of: {', '.join(choices)}", path)
            )
    elif resolved is FieldType.SECRET:
        if not isinstance(raw, str) or not raw:
            issues.append(issue(CODE_INVALID_VALUE, "Secret must be a non-empty string", path))
    else:
        try:
            canonical_json(raw)
        except (TypeError, ValueError):
            issues.append(issue(CODE_INVALID_VALUE, "Value is not JSON serializable", path))
    if (
        not issues
        and isinstance(value, (int, float))
        and not isinstance(value, bool)
        and (minimum is not None or maximum is not None)
    ):
        number = float(value)
        if minimum is not None and number < float(minimum):
            issues.append(issue(CODE_OUT_OF_RANGE, f"Value must be at least {minimum}", path))
        if maximum is not None and number > float(maximum):
            issues.append(issue(CODE_OUT_OF_RANGE, f"Value must be at most {maximum}", path))
    return value, tuple(issues)


def validate_schema_value(
    value: object,
    schema: SchemaSpec,
    path: str = "payload",
) -> ValidationReport:
    """Validate a mapping value against a typed schema."""
    report = ValidationReport()
    if not isinstance(value, Mapping):
        return report.error(CODE_INVALID_TYPE, "Value must be a mapping", path)
    known = set(schema.names)
    for key in sorted(set(value) - known):
        if not schema.allow_unknown:
            report.error(CODE_UNKNOWN_FIELD, f"Unknown field: {key}", f"{path}.{key}")
    for entry in schema.fields:
        if entry.name not in value:
            if entry.required:
                report.error(
                    CODE_MISSING_FIELD,
                    f"Missing field: {entry.name}",
                    f"{path}.{entry.name}",
                )
            continue
        _, issues = coerce_field_value(
            entry.field_type,
            value[entry.name],
            choices=entry.choices,
            minimum=entry.minimum,
            maximum=entry.maximum,
            path=f"{path}.{entry.name}",
        )
        report.extend(issues)
    return report


def validate_config_values(
    values: object,
    fields: Sequence[ConfigField],
    path: str = "config",
    *,
    require_known: bool = True,
) -> ValidationReport:
    """Validate supplied configuration values against manifest fields."""
    report = ValidationReport()
    if not isinstance(values, Mapping):
        return report.error(CODE_INVALID_TYPE, "Config must be a mapping", path)
    known = {entry.name: entry for entry in fields}
    if require_known:
        for key in sorted(set(values) - set(known)):
            report.error(CODE_UNKNOWN_FIELD, f"Unknown config field: {key}", f"{path}.{key}")
    for entry in fields:
        if entry.name not in values:
            if entry.required and not entry.is_secret and entry.default is None:
                report.error(
                    CODE_MISSING_FIELD,
                    f"Missing config value: {entry.name}",
                    f"{path}.{entry.name}",
                )
            continue
        _, issues = coerce_field_value(
            entry.field_type,
            values[entry.name],
            choices=entry.choices,
            minimum=entry.minimum,
            maximum=entry.maximum,
            path=f"{path}.{entry.name}",
        )
        report.extend(issues)
    return report


def resolve_config(
    values: Mapping[str, object],
    fields: Sequence[ConfigField],
) -> tuple[dict[str, object], ValidationReport]:
    """Apply defaults and validate a configuration mapping."""
    resolved: dict[str, object] = {}
    for entry in fields:
        if entry.name in values:
            resolved[entry.name] = values[entry.name]
        elif entry.default is not None:
            resolved[entry.name] = entry.default
    report = validate_config_values(values, fields)
    for entry in fields:
        if entry.required and entry.name not in resolved:
            report.error(
                CODE_MISSING_FIELD,
                f"Missing config value: {entry.name}",
                f"config.{entry.name}",
            )
    return resolved, report


def redact_config(
    values: Mapping[str, object],
    fields: Sequence[ConfigField],
    replacement: str = "[REDACTED]",
) -> dict[str, object]:
    """Return a config copy with secret field values masked."""
    secret = {entry.name for entry in fields if entry.is_secret}
    return {str(key): replacement if str(key) in secret else value for key, value in values.items()}


def split_secrets(
    values: Mapping[str, object],
    fields: Sequence[ConfigField],
) -> tuple[dict[str, object], dict[str, str]]:
    """Split a configuration into persistable values and secret strings."""
    secret_names = {entry.name for entry in fields if entry.is_secret}
    public: dict[str, object] = {}
    secrets: dict[str, str] = {}
    for key, value in values.items():
        name = str(key)
        if name in secret_names:
            if isinstance(value, str) and value:
                secrets[name] = value
            continue
        public[name] = value
    return public, secrets


def validate_consent_payload(raw: object, path: str = "consent") -> ValidationReport:
    """Validate a consent request body."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Consent payload must be a mapping", path)
    for entry in _unknown_keys(raw, CONSENT_ALLOWED, path):
        report.add(entry)
    for entry in _required_keys(raw, ("adapter_id", "capabilities"), path):
        report.add(entry)
    report.extend(validate_adapter_id(raw.get("adapter_id"), f"{path}.adapter_id"))
    report.extend(validate_capability_values(raw.get("capabilities"), f"{path}.capabilities"))
    decision = raw.get("decision", ConsentDecision.GRANTED.value)
    try:
        ConsentDecision.parse(str(decision))
    except ValueError:
        report.error(CODE_INVALID_VALUE, f"Unknown decision: {decision}", f"{path}.decision")
    report.extend(
        validate_display_text(raw.get("reason"), f"{path}.reason", maximum=MAX_DESCRIPTION_LENGTH)
    )
    return report


def validate_grant_payload(raw: object, path: str = "grant") -> ValidationReport:
    """Validate a grant or revoke request body."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Grant payload must be a mapping", path)
    for entry in _unknown_keys(raw, GRANT_ALLOWED, path):
        report.add(entry)
    for entry in _required_keys(raw, ("adapter_id", "capability"), path):
        report.add(entry)
    report.extend(validate_adapter_id(raw.get("adapter_id"), f"{path}.adapter_id"))
    report.extend(validate_capability_values([raw.get("capability")], f"{path}.capability"))
    consent = raw.get("consent_id")
    if consent not in (None, "") and (not isinstance(consent, str) or not consent):
        report.error(CODE_INVALID_VALUE, "Consent id must be text", f"{path}.consent_id")
    return report


def validate_invoke_payload(raw: object, path: str = "invoke") -> ValidationReport:
    """Validate a handoff invocation body before dispatch."""
    report = ValidationReport()
    if not isinstance(raw, Mapping):
        return report.error(CODE_INVALID_TYPE, "Invoke payload must be a mapping", path)
    for entry in _unknown_keys(raw, INVOKE_ALLOWED, path):
        report.add(entry)
    for entry in _required_keys(raw, ("adapter_id", "command_id"), path):
        report.add(entry)
    report.extend(validate_adapter_id(raw.get("adapter_id"), f"{path}.adapter_id"))
    report.extend(validate_command_id(raw.get("command_id"), f"{path}.command_id"))
    payload = raw.get("payload", {})
    if not isinstance(payload, Mapping):
        report.error(CODE_INVALID_TYPE, "Handoff payload must be a mapping", f"{path}.payload")
    config = raw.get("config", {})
    if not isinstance(config, Mapping):
        report.error(CODE_INVALID_TYPE, "Handoff config must be a mapping", f"{path}.config")
    if "requested" in raw:
        report.extend(validate_capability_values(raw["requested"], f"{path}.requested"))
    return report


def first_code(report: ValidationReport, fallback: str = CODE_INVALID_VALUE) -> str:
    """Return the first issue code of a report."""
    first = report.first()
    return fallback if first is None else first.code


def describe_report(report: ValidationReport) -> str:
    """Render the first issue of a report as a message."""
    first = report.first()
    if first is None:
        return "Valid"
    return first.message if not first.path else f"{first.path}: {first.message}"


def require_valid(report: ValidationReport, label: str = "Value") -> None:
    """Raise a ValueError carrying the first issue of a report."""
    if report.ok:
        return
    first = report.first()
    raise ValueError(f"{label}: {first.message if first is not None else 'invalid'}")


def command_schema(
    manifest: AdapterManifest, command: AdapterCommand
) -> tuple[SchemaSpec, SchemaSpec]:
    """Return the effective input and output schema for a command."""
    input_schema = (
        command.input_schema if command.input_schema is not None else manifest.input_schema
    )
    output_schema = (
        command.output_schema if command.output_schema is not None else manifest.output_schema
    )
    return input_schema, output_schema


def schema_issue_paths(report: ValidationReport) -> tuple[str, ...]:
    """Return sorted issue paths from a report."""
    return tuple(sorted(entry.path for entry in report.issues if entry.path))


def ensure_json_value(value: object, path: str = "value") -> ValidationReport:
    """Validate that a value round-trips through canonical JSON."""
    report = ValidationReport()
    try:
        canonical_json(value)
    except (TypeError, ValueError) as error:
        report.error(CODE_INVALID_VALUE, f"Value is not JSON serializable: {error}", path)
    return report
