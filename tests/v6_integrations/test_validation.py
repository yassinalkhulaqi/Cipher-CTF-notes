"""Tests for integration validators."""

from __future__ import annotations

from typing import Any

import pytest

from redscribe.v6.foundation.validation import ValidationReport
from redscribe.v6.integrations.service import markdown_exporter_manifest
from redscribe.v6.integrations.types import (
    AdapterCapability,
    AdapterManifest,
    ConfigField,
    FieldType,
    SchemaField,
    SchemaSpec,
    SemanticVersion,
    VersionRange,
)
from redscribe.v6.integrations.validation import (
    CODE_CAPABILITY_NOT_ALLOWED,
    CODE_DUPLICATE,
    CODE_INCOMPATIBLE_VERSION,
    CODE_INVALID_CAPABILITY,
    CODE_INVALID_ID,
    CODE_INVALID_TYPE,
    CODE_MISSING_FIELD,
    CODE_NOT_IN_CHOICES,
    CODE_OUT_OF_RANGE,
    CODE_SECRET_DEFAULT,
    CODE_UNKNOWN_FIELD,
    coerce_field_value,
    command_schema,
    describe_report,
    ensure_json_value,
    redact_config,
    require_valid,
    resolve_config,
    schema_issue_paths,
    split_secrets,
    validate_capability_values,
    validate_config_field,
    validate_config_values,
    validate_consent_payload,
    validate_grant_payload,
    validate_invoke_payload,
    validate_manifest,
    validate_manifest_payload,
    validate_manifest_roundtrip,
    validate_protocol_compatibility,
    validate_schema_field,
    validate_schema_spec,
    validate_schema_value,
    validate_semantic_version,
    validate_version_range,
)


def codes(report: ValidationReport) -> list[str]:
    return [entry.code for entry in report.issues]


def manifest_payload() -> dict[str, Any]:
    return markdown_exporter_manifest().as_dict()


class TestManifestPayload:
    def test_valid_example(self) -> None:
        report = validate_manifest_payload(manifest_payload())
        assert report.ok, report.issues

    def test_non_mapping(self) -> None:
        report = validate_manifest_payload([])
        assert codes(report) == [CODE_INVALID_TYPE]

    def test_required_fields(self) -> None:
        report = validate_manifest_payload({})
        assert set(codes(report)) >= {CODE_MISSING_FIELD}
        assert {entry.path for entry in report.issues} >= {
            "manifest.id",
            "manifest.name",
            "manifest.version",
        }

    def test_unknown_field(self) -> None:
        payload = manifest_payload()
        payload["surprise"] = True
        report = validate_manifest_payload(payload)
        assert CODE_UNKNOWN_FIELD in codes(report)

    @pytest.mark.parametrize("raw", ["Bad Id", "", "UPPER", "-lead"])
    def test_invalid_id(self, raw: str) -> None:
        payload = manifest_payload()
        payload["id"] = raw
        report = validate_manifest_payload(payload)
        assert CODE_INVALID_ID in codes(report)

    def test_invalid_version(self) -> None:
        payload = manifest_payload()
        payload["version"] = "1.0"
        report = validate_manifest_payload(payload)
        assert "invalid_version" in codes(report)

    def test_invalid_capability(self) -> None:
        payload = manifest_payload()
        payload["capabilities"] = ["read", "teleport"]
        report = validate_manifest_payload(payload)
        assert CODE_INVALID_CAPABILITY in codes(report)

    def test_duplicate_capability(self) -> None:
        payload = manifest_payload()
        payload["capabilities"] = ["read", "read"]
        report = validate_manifest_payload(payload)
        assert CODE_DUPLICATE in codes(report)

    def test_too_many_capabilities(self) -> None:
        payload = manifest_payload()
        payload["capabilities"] = ["read", "write", "export", "import", "read"]
        report = validate_manifest_payload(payload)
        assert "too_many" in codes(report)

    def test_invalid_schema_sections(self) -> None:
        payload = manifest_payload()
        payload["input_schema"] = {"name": "in", "fields": [{"name": "x"}]}
        payload["output_schema"] = {
            "name": "out",
            "fields": [{"name": "secret_out", "field_type": "secret"}],
        }
        report = validate_manifest_payload(payload)
        assert CODE_MISSING_FIELD in codes(report)
        assert CODE_CAPABILITY_NOT_ALLOWED in codes(report)

    def test_duplicate_schema_fields(self) -> None:
        payload = manifest_payload()
        payload["input_schema"] = {
            "name": "in",
            "fields": [
                {"name": "same", "field_type": "string"},
                {"name": "same", "field_type": "text"},
            ],
        }
        report = validate_manifest_payload(payload)
        assert CODE_DUPLICATE in codes(report)

    def test_invalid_config_fields(self) -> None:
        payload = manifest_payload()
        payload["config_fields"] = [
            {"name": "token", "field_type": "string", "secret": True, "default": "x"},
            {"name": "token", "field_type": "string"},
        ]
        report = validate_manifest_payload(payload)
        assert CODE_SECRET_DEFAULT in codes(report)
        assert CODE_DUPLICATE in codes(report)

    def test_invalid_commands(self) -> None:
        payload = manifest_payload()
        payload["commands"] = [
            {"id": "Bad Command", "name": "", "requires": ["admin"]},
        ]
        report = validate_manifest_payload(payload)
        assert CODE_INVALID_ID in codes(report)
        assert CODE_INVALID_CAPABILITY in codes(report)

    def test_command_requires_undeclared_capability(self) -> None:
        payload = manifest_payload()
        payload["capabilities"] = ["read"]
        payload["commands"] = [{"id": "run", "name": "Run", "requires": ["write"]}]
        report = validate_manifest_payload(payload)
        assert CODE_CAPABILITY_NOT_ALLOWED in codes(report)

    def test_invalid_protocol_range(self) -> None:
        payload = manifest_payload()
        payload["protocol_range"] = {"minimum": "2.0.0", "maximum": "1.0.0"}
        report = validate_manifest_payload(payload)
        assert "invalid_version_range" in codes(report)

    def test_tags_must_be_sequence(self) -> None:
        payload = manifest_payload()
        payload["tags"] = "demo"
        report = validate_manifest_payload(payload)
        assert CODE_INVALID_TYPE in codes(report)


class TestManifestModel:
    def test_valid(self) -> None:
        manifest = markdown_exporter_manifest()
        report = validate_manifest(manifest)
        assert report.ok, report.issues

    def test_capability_allow_list(self) -> None:
        manifest = markdown_exporter_manifest()
        report = validate_manifest(
            manifest,
            allowed_capabilities=(AdapterCapability.READ,),
        )
        assert CODE_CAPABILITY_NOT_ALLOWED in codes(report)

    def test_incompatible_protocol(self) -> None:
        manifest = markdown_exporter_manifest()
        report = validate_manifest(manifest, protocol="2.0.0")
        assert CODE_INCOMPATIBLE_VERSION in codes(report)

    def test_protocol_compatibility_direct(self) -> None:
        assert validate_protocol_compatibility(VersionRange.major(1)) == ()
        assert validate_protocol_compatibility(VersionRange.major(2))[0].code == (
            CODE_INCOMPATIBLE_VERSION
        )

    def test_protocol_compatibility_invalid_range(self) -> None:
        issues = validate_protocol_compatibility({"maximum": "1.0.0"})
        assert issues[0].code == CODE_MISSING_FIELD

    def test_no_commands_warns(self) -> None:
        manifest = AdapterManifest("plain", "Plain", SemanticVersion(1, 0, 0))
        report = validate_manifest(manifest)
        assert not report.ok
        assert report.warnings

    def test_roundtrip(self) -> None:
        report = validate_manifest_roundtrip(manifest_payload())
        assert report.ok, report.issues

    def test_roundtrip_rejects_bad_payload(self) -> None:
        payload = manifest_payload()
        payload["id"] = "BAD"
        report = validate_manifest_roundtrip(payload)
        assert not report.ok

    def test_semantic_version_validator(self) -> None:
        assert validate_semantic_version("1.2.3") == ()
        assert validate_semantic_version(SemanticVersion(1, 2, 3)) == ()
        assert validate_semantic_version(1)[0].code == CODE_INVALID_TYPE
        assert validate_semantic_version("1.2")[0].code == "invalid_version"

    def test_version_range_validator(self) -> None:
        assert validate_version_range({"minimum": "1.0.0"}) == ()
        assert validate_version_range("1.0.0..2.0.0") == ()
        assert validate_version_range(12)[0].code == CODE_INVALID_TYPE
        assert validate_version_range({"maximum": "1.0.0"})[0].code == CODE_MISSING_FIELD
        assert validate_version_range({"minimum": "bad"})[0].code == "invalid_version"


class TestCapabilityValidator:
    def test_valid(self) -> None:
        assert validate_capability_values(["read", "import"]) == ()

    def test_not_sequence(self) -> None:
        assert validate_capability_values("read")[0].code == CODE_INVALID_TYPE

    def test_non_text_entry(self) -> None:
        issues = validate_capability_values([1])
        assert issues[0].code == CODE_INVALID_TYPE

    def test_allow_list(self) -> None:
        issues = validate_capability_values(
            ["read", "write"],
            allowed=(AdapterCapability.READ,),
        )
        assert issues[0].code == CODE_CAPABILITY_NOT_ALLOWED


class TestSchemaValidation:
    def test_field_valid(self) -> None:
        raw = {"name": "title", "field_type": "string", "required": True}
        assert validate_schema_field(raw) == ()

    def test_field_unknown_and_missing(self) -> None:
        issues = validate_schema_field({"extra": 1})
        codes_found = {entry.code for entry in issues}
        assert CODE_UNKNOWN_FIELD in codes_found
        assert CODE_MISSING_FIELD in codes_found

    def test_field_enum_requires_choices(self) -> None:
        issues = validate_schema_field({"name": "mode", "field_type": "enum"})
        assert CODE_MISSING_FIELD in {entry.code for entry in issues}

    def test_field_secret_disallowed(self) -> None:
        issues = validate_schema_field(
            {"name": "token", "field_type": "secret"},
            allow_secret=False,
        )
        assert issues[0].code == CODE_CAPABILITY_NOT_ALLOWED

    def test_field_required_flag_type(self) -> None:
        issues = validate_schema_field({"name": "title", "field_type": "string", "required": "yes"})
        assert issues[0].code == CODE_INVALID_TYPE

    def test_schema_spec_valid(self) -> None:
        raw = {
            "name": "input",
            "fields": [{"name": "title", "field_type": "string", "required": True}],
            "allow_unknown": False,
        }
        assert validate_schema_spec(raw) == ()

    def test_schema_spec_invalid_fields(self) -> None:
        issues = validate_schema_spec({"name": "input", "fields": "nope"})
        assert issues[0].code == CODE_INVALID_TYPE

    def test_schema_spec_too_many_fields(self) -> None:
        fields = [{"name": f"f{index}", "field_type": "string"} for index in range(65)]
        issues = validate_schema_spec({"name": "input", "fields": fields})
        assert "too_many" in {entry.code for entry in issues}

    def test_schema_value(self) -> None:
        schema = SchemaSpec(
            "input",
            (
                SchemaField("title", FieldType.STRING, required=True),
                SchemaField("count", FieldType.INTEGER, minimum=1, maximum=3),
            ),
        )
        assert validate_schema_value({"title": "ok", "count": 2}, schema).ok
        missing = validate_schema_value({"count": 2}, schema)
        assert missing.first() is not None
        assert missing.first().code == CODE_MISSING_FIELD  # type: ignore[union-attr]
        unknown = validate_schema_value({"title": "ok", "extra": 1}, schema)
        assert unknown.first() is not None
        assert unknown.first().code == CODE_UNKNOWN_FIELD  # type: ignore[union-attr]
        wrong = validate_schema_value({"title": "ok", "count": "two"}, schema)
        assert wrong.first() is not None
        assert wrong.first().code == CODE_INVALID_TYPE  # type: ignore[union-attr]

    def test_schema_value_allows_unknown(self) -> None:
        schema = SchemaSpec("input", allow_unknown=True)
        assert validate_schema_value({"anything": 1}, schema).ok

    def test_schema_value_non_mapping(self) -> None:
        report = validate_schema_value([], SchemaSpec("input"))
        assert codes(report) == [CODE_INVALID_TYPE]


class TestConfigValidation:
    fields = (
        ConfigField("delimiter", FieldType.STRING, default=","),
        ConfigField("indent", FieldType.INTEGER, default=0, minimum=0, maximum=8),
        ConfigField("mode", FieldType.ENUM, choices=("fast", "slow"), default="fast"),
        ConfigField("token", FieldType.SECRET, required=True),
    )

    def test_config_field_valid(self) -> None:
        raw = {"name": "delimiter", "field_type": "string", "default": ","}
        assert validate_config_field(raw) == ()

    def test_config_field_secret_default(self) -> None:
        issues = validate_config_field(
            {"name": "token", "field_type": "string", "secret": True, "default": "x"}
        )
        assert issues[0].code == CODE_SECRET_DEFAULT

    def test_config_field_bad_type(self) -> None:
        issues = validate_config_field({"name": "token", "field_type": "blob"})
        assert issues[0].code == "invalid_value"

    def test_valid_values(self) -> None:
        report = validate_config_values(
            {"delimiter": ";", "indent": 4, "mode": "slow", "token": "abc"},
            self.fields,
        )
        assert report.ok, report.issues

    def test_unknown_value(self) -> None:
        report = validate_config_values({"other": 1}, self.fields)
        assert CODE_UNKNOWN_FIELD in codes(report)

    def test_wrong_types(self) -> None:
        report = validate_config_values(
            {"delimiter": 3, "indent": True, "mode": "turbo", "token": ""},
            self.fields,
        )
        found = set(codes(report))
        assert CODE_INVALID_TYPE in found
        assert CODE_NOT_IN_CHOICES in found
        assert "invalid_value" in found

    def test_bounds(self) -> None:
        report = validate_config_values({"indent": 99, "token": "abc"}, self.fields)
        assert CODE_OUT_OF_RANGE in codes(report)

    def test_missing_required(self) -> None:
        fields = (
            ConfigField("mode", FieldType.STRING, required=True),
            ConfigField("token", FieldType.SECRET, required=True),
        )
        report = validate_config_values({}, fields)
        assert [entry.path for entry in report.issues] == ["config.mode"]

    def test_resolve_config_applies_defaults(self) -> None:
        resolved, report = resolve_config({"token": "abc"}, self.fields)
        assert report.ok, report.issues
        assert resolved == {"delimiter": ",", "indent": 0, "mode": "fast", "token": "abc"}

    def test_resolve_config_reports_invalid(self) -> None:
        resolved, report = resolve_config({"indent": -1}, self.fields)
        assert not report.ok
        assert "token" not in resolved

    def test_redact_config(self) -> None:
        values = {"delimiter": ",", "token": "super-secret"}
        assert redact_config(values, self.fields) == {
            "delimiter": ",",
            "token": "[REDACTED]",
        }

    def test_split_secrets(self) -> None:
        public, secrets = split_secrets({"delimiter": ";", "token": "abc"}, self.fields)
        assert public == {"delimiter": ";"}
        assert secrets == {"token": "abc"}
        empty_public, empty_secrets = split_secrets({"token": ""}, self.fields)
        assert empty_public == {}
        assert empty_secrets == {}


class TestCoerceFieldValue:
    @pytest.mark.parametrize(
        ("field_type", "value"),
        [
            ("string", "text"),
            ("text", "long text"),
            ("integer", 3),
            ("number", 2.5),
            ("boolean", True),
            ("secret", "token"),
            ("json", {"a": [1, 2]}),
        ],
    )
    def test_accepts(self, field_type: str, value: object) -> None:
        parsed, issues = coerce_field_value(field_type, value)
        assert issues == ()
        assert parsed == value

    @pytest.mark.parametrize(
        ("field_type", "value"),
        [
            ("string", 1),
            ("text", None),
            ("integer", True),
            ("integer", 1.5),
            ("number", "1.5"),
            ("number", float("inf")),
            ("boolean", 0),
            ("secret", ""),
            ("enum", "other"),
            ("json", object()),
        ],
    )
    def test_rejects(self, field_type: str, value: object) -> None:
        _, issues = coerce_field_value(field_type, value, choices=("fast", "slow"))
        assert issues

    def test_enum_choices(self) -> None:
        _, issues = coerce_field_value("enum", "fast", choices=("fast", "slow"))
        assert issues == ()
        _, bad = coerce_field_value("enum", "medium", choices=("fast", "slow"))
        assert bad[0].code == CODE_NOT_IN_CHOICES

    def test_bounds(self) -> None:
        _, issues = coerce_field_value("integer", 5, minimum=1, maximum=3)
        assert issues[0].code == CODE_OUT_OF_RANGE

    def test_text_limit(self) -> None:
        _, issues = coerce_field_value("text", "x" * 9000)
        assert issues[0].code == "too_long"


class TestRequestValidators:
    def test_consent_valid(self) -> None:
        report = validate_consent_payload({"adapter_id": "demo-adapter", "capabilities": ["read"]})
        assert report.ok

    def test_consent_invalid(self) -> None:
        report = validate_consent_payload(
            {"adapter_id": "Bad Id", "capabilities": ["nope"], "decision": "maybe"}
        )
        found = set(codes(report))
        assert CODE_INVALID_ID in found
        assert CODE_INVALID_CAPABILITY in found
        assert "invalid_value" in found

    def test_consent_unknown_field(self) -> None:
        report = validate_consent_payload(
            {"adapter_id": "demo-adapter", "capabilities": ["read"], "extra": 1}
        )
        assert CODE_UNKNOWN_FIELD in codes(report)

    def test_grant_valid(self) -> None:
        assert validate_grant_payload({"adapter_id": "demo-adapter", "capability": "read"}).ok

    def test_grant_missing(self) -> None:
        report = validate_grant_payload({})
        assert CODE_MISSING_FIELD in codes(report)

    def test_invoke_valid(self) -> None:
        report = validate_invoke_payload(
            {"adapter_id": "demo-adapter", "command_id": "run", "payload": {"x": 1}}
        )
        assert report.ok

    def test_invoke_invalid(self) -> None:
        report = validate_invoke_payload(
            {
                "adapter_id": "Bad Id",
                "command_id": "Bad Command",
                "payload": [],
                "config": "nope",
            }
        )
        found = set(codes(report))
        assert CODE_INVALID_ID in found
        assert CODE_INVALID_TYPE in found

    def test_invoke_unknown_field(self) -> None:
        report = validate_invoke_payload(
            {"adapter_id": "demo-adapter", "command_id": "run", "surprise": True}
        )
        assert CODE_UNKNOWN_FIELD in codes(report)


class TestReportHelpers:
    def test_describe_report(self) -> None:
        assert describe_report(ValidationReport()) == "Valid"
        report = ValidationReport().error("bad", "Broken", "field")
        assert describe_report(report) == "field: Broken"
        report_no_path = ValidationReport().error("bad", "Broken")
        assert describe_report(report_no_path) == "Broken"

    def test_require_valid(self) -> None:
        require_valid(ValidationReport())
        with pytest.raises(ValueError, match="Config"):
            require_valid(ValidationReport().error("bad", "Broken"), "Config")

    def test_schema_issue_paths(self) -> None:
        report = ValidationReport()
        report.error("a", "A", "x.y")
        report.error("b", "B", "x.z")
        report.error("c", "C")
        assert schema_issue_paths(report) == ("x.y", "x.z")

    def test_command_schema_falls_back(self) -> None:
        manifest = markdown_exporter_manifest()
        command = manifest.command("export")
        assert command is not None
        input_schema, output_schema = command_schema(manifest, command)
        assert input_schema.name == "markdown_input"
        assert output_schema.name == "markdown_output"

    def test_ensure_json_value(self) -> None:
        assert ensure_json_value({"a": [1, 2]}).ok
        assert not ensure_json_value({"a": object()}).ok
