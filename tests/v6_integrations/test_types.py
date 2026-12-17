"""Tests for immutable integration primitives."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from redscribe.v6.integrations.types import (
    ALL_CAPABILITIES,
    MANIFEST_VERSION,
    PROTOCOL_RANGE,
    PROTOCOL_VERSION,
    AdapterCapability,
    AdapterCommand,
    AdapterInstallation,
    AdapterManifest,
    AdapterSummary,
    AuditAction,
    AuditEntry,
    AuditOutcome,
    CapabilityDecision,
    ConfigField,
    ConsentDecision,
    ConsentRecord,
    FieldType,
    GrantRecord,
    HandoffRequest,
    HandoffResponse,
    HandoffStatus,
    SchemaField,
    SchemaSpec,
    SemanticVersion,
    VersionRange,
    capability_names,
    capability_rank,
    capability_values,
    consent_names,
    default_protocol_range,
    describe_capabilities,
    describe_version_range,
    distinct,
    field_type_names,
    freeze_mapping,
    handoff_status_names,
    is_adapter_id,
    is_command_id,
    is_consent_id,
    is_field_name,
    is_handoff_id,
    is_supported_capability,
    is_supported_field_type,
    manifest_checksum,
    parse_capability_set,
    protocol_version,
    redact_value,
    requires_consent,
    sequence_id,
    sequence_number,
    sorted_capabilities,
)


class TestCapabilityEnum:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("read", AdapterCapability.READ),
            ("WRITE", AdapterCapability.WRITE),
            (" export ", AdapterCapability.EXPORT),
            ("Import", AdapterCapability.IMPORT),
        ],
    )
    def test_parse(self, raw: str, expected: AdapterCapability) -> None:
        assert AdapterCapability.parse(raw) is expected
        assert AdapterCapability.parse(expected) is expected
        assert expected.as_dict() == expected.value

    @pytest.mark.parametrize("raw", ["", "execute", "admin", "read.write"])
    def test_parse_rejects_unknown(self, raw: str) -> None:
        with pytest.raises(ValueError, match="Unknown adapter capability"):
            AdapterCapability.parse(raw)

    def test_allow_list(self) -> None:
        assert frozenset(AdapterCapability) == ALL_CAPABILITIES
        assert capability_names() == ("read", "write", "export", "import")

    def test_rank_orders_capabilities(self) -> None:
        assert capability_rank("read") < capability_rank("write")
        assert capability_rank(AdapterCapability.IMPORT) == 3

    def test_sorted_and_described(self) -> None:
        values = {AdapterCapability.WRITE, AdapterCapability.READ}
        assert sorted_capabilities(values) == (AdapterCapability.READ, AdapterCapability.WRITE)
        assert capability_values(values) == ("read", "write")
        assert describe_capabilities(values) == "read, write"
        assert describe_capabilities(()) == "none"

    def test_requires_consent(self) -> None:
        assert requires_consent({AdapterCapability.WRITE})
        assert requires_consent({AdapterCapability.IMPORT})
        assert not requires_consent({AdapterCapability.READ, AdapterCapability.EXPORT})

    def test_parse_capability_set(self) -> None:
        assert parse_capability_set(["read", "READ", "export"]) == {
            AdapterCapability.READ,
            AdapterCapability.EXPORT,
        }


class TestFieldType:
    def test_values(self) -> None:
        assert field_type_names() == (
            "string",
            "text",
            "integer",
            "number",
            "boolean",
            "enum",
            "secret",
            "json",
        )

    def test_parse_and_reject(self) -> None:
        assert FieldType.parse("JSON") is FieldType.JSON
        assert FieldType.parse(FieldType.SECRET) is FieldType.SECRET
        with pytest.raises(ValueError, match="Unknown field type"):
            FieldType.parse("array")

    def test_supported_check(self) -> None:
        assert is_supported_field_type("integer")
        assert not is_supported_field_type("tuple")
        assert is_supported_capability("import")
        assert not is_supported_capability("admin")


class TestSequenceHelpers:
    def test_sequence_id(self) -> None:
        assert sequence_id("consent", 7) == "consent-000007"
        assert sequence_id("handoff", 123456) == "handoff-123456"
        assert sequence_number("handoff-000042", "handoff") == 42
        assert sequence_number("nope", "handoff") == 0

    @pytest.mark.parametrize("number", [0, -1])
    def test_sequence_id_rejects_non_positive(self, number: int) -> None:
        with pytest.raises(ValueError, match="positive integer"):
            sequence_id("consent", number)

    def test_sequence_id_rejects_bad_prefix(self) -> None:
        with pytest.raises(ValueError, match="Invalid sequence prefix"):
            sequence_id("bad prefix!", 1)

    def test_id_predicates(self) -> None:
        assert is_adapter_id("markdown-exporter")
        assert not is_adapter_id("Markdown Exporter")
        assert is_command_id("import")
        assert not is_command_id("Im-port")
        assert is_field_name("has_header")
        assert not is_field_name("HasHeader")
        assert is_consent_id("consent-000001")
        assert not is_consent_id("consent-1")
        assert is_handoff_id("handoff-000012")
        assert not is_handoff_id("request-000012")


class TestSemanticVersion:
    def test_parse(self) -> None:
        version = SemanticVersion.parse("1.2.3")
        assert version == SemanticVersion(1, 2, 3)
        assert str(version) == "1.2.3"
        assert version.as_dict() == "1.2.3"
        assert SemanticVersion.parse(version) is version

    @pytest.mark.parametrize("raw", ["1.2", "1", "v1.2.3", "1.2.3.4", "1.a.3", ""])
    def test_parse_rejects(self, raw: str) -> None:
        with pytest.raises(ValueError, match="Invalid semantic version"):
            SemanticVersion.parse(raw)

    def test_parse_rejects_non_text(self) -> None:
        with pytest.raises(ValueError, match="must be text"):
            SemanticVersion.parse(1)

    @pytest.mark.parametrize("name", ["major", "minor", "patch"])
    def test_rejects_negative_parts(self, name: str) -> None:
        values = {"major": 1, "minor": 0, "patch": 0, name: -1}
        with pytest.raises(ValueError, match="non-negative"):
            SemanticVersion(**values)

    def test_ordering(self) -> None:
        assert SemanticVersion(1, 2, 3).precedence == (1, 2, 3)
        assert SemanticVersion(1, 2, 3).at_least("1.2.0")
        assert not SemanticVersion(1, 2, 3).at_least("2.0.0")
        assert SemanticVersion(1, 9, 9).is_compatible_with("1.0.0")
        assert not SemanticVersion(2, 0, 0).is_compatible_with("1.9.9")


class TestVersionRange:
    def test_major_range(self) -> None:
        version_range = VersionRange.major(1)
        assert version_range.contains("1.0.0")
        assert version_range.contains("1.99.5")
        assert not version_range.contains("2.0.0")
        assert not version_range.contains("0.9.9")
        assert version_range.describe() == ">=1.0.0 <2.0.0"

    def test_exact_range(self) -> None:
        version_range = VersionRange.exactly("1.2.3")
        assert version_range.contains("1.2.3")
        assert not version_range.contains("1.2.4")
        assert version_range.describe() == "1.2.3"

    def test_open_range(self) -> None:
        version_range = VersionRange(minimum=SemanticVersion(1, 5, 0))
        assert version_range.contains("99.0.0")
        assert version_range.describe() == ">=1.5.0"

    def test_exclusive_bounds(self) -> None:
        version_range = VersionRange(
            minimum=SemanticVersion(1, 0, 0),
            maximum=SemanticVersion(2, 0, 0),
            minimum_inclusive=False,
            maximum_inclusive=False,
        )
        assert not version_range.contains("1.0.0")
        assert version_range.contains("1.5.0")
        assert not version_range.contains("2.0.0")

    def test_invalid_bounds(self) -> None:
        with pytest.raises(ValueError, match="precedes"):
            VersionRange(
                minimum=SemanticVersion(2, 0, 0),
                maximum=SemanticVersion(1, 0, 0),
            )

    def test_intersects(self) -> None:
        left = VersionRange.major(1)
        right = VersionRange(minimum=SemanticVersion(1, 5, 0))
        assert left.intersects(right)
        assert not left.intersects(VersionRange.major(2))
        assert left.intersects(VersionRange(minimum=SemanticVersion(3, 0, 0))) is False
        open_range = VersionRange(minimum=SemanticVersion(0, 1, 0))
        assert open_range.intersects(left)

    def test_parse_forms(self) -> None:
        assert VersionRange.parse("1.0.0..2.0.0").maximum == SemanticVersion(2, 0, 0)
        assert VersionRange.parse("1.2.3") == VersionRange.exactly("1.2.3")
        assert VersionRange.parse("1.0.0..") == VersionRange(minimum=SemanticVersion(1, 0, 0))
        existing = VersionRange.major(1)
        assert VersionRange.parse(existing) is existing
        with pytest.raises(ValueError, match="Invalid version range"):
            VersionRange.parse(12)

    def test_from_dict(self) -> None:
        version_range = VersionRange.from_dict(
            {
                "minimum": "1.0.0",
                "maximum": "2.0.0",
                "maximum_inclusive": False,
            }
        )
        assert version_range.contains("1.9.0")
        assert not version_range.contains("2.0.0")
        assert version_range.as_dict()["maximum"] == "2.0.0"

    def test_from_dict_requires_minimum(self) -> None:
        with pytest.raises(ValueError, match="minimum"):
            VersionRange.from_dict({"maximum": "2.0.0"})

    def test_protocol_range(self) -> None:
        assert PROTOCOL_RANGE.contains(PROTOCOL_VERSION)
        assert default_protocol_range() == PROTOCOL_RANGE
        assert protocol_version() == SemanticVersion(1, 0, 0)
        assert MANIFEST_VERSION == "1.0"
        assert describe_version_range(PROTOCOL_RANGE) == ">=1.0.0 <2.0.0"


class TestSchemaField:
    def test_defaults(self) -> None:
        entry = SchemaField("title", FieldType.STRING)
        assert entry.required is False
        assert entry.choices == ()
        assert entry.is_secret is False
        payload = entry.as_dict()
        assert payload["field_type"] == "string"

    def test_enum_requires_choices(self) -> None:
        with pytest.raises(ValueError, match="requires choices"):
            SchemaField("mode", FieldType.ENUM)
        entry = SchemaField("mode", "enum", choices=("fast", "slow"))
        assert entry.field_type is FieldType.ENUM
        assert entry.choices == ("fast", "slow")

    def test_invalid_name(self) -> None:
        with pytest.raises(ValueError, match="Invalid schema field name"):
            SchemaField("Bad-Name", FieldType.STRING)

    def test_invalid_bounds(self) -> None:
        with pytest.raises(ValueError, match="minimum exceeds maximum"):
            SchemaField("count", FieldType.INTEGER, minimum=5, maximum=1)
        with pytest.raises(ValueError, match="finite number"):
            SchemaField("count", FieldType.INTEGER, minimum=float("nan"))

    def test_description_limit(self) -> None:
        with pytest.raises(ValueError, match="exceeds"):
            SchemaField("count", FieldType.INTEGER, description="x" * 501)

    def test_secret_flag(self) -> None:
        assert SchemaField("token", FieldType.SECRET).is_secret


class TestSchemaSpec:
    def test_empty(self) -> None:
        schema = SchemaSpec.empty("input")
        assert schema.name == "input"
        assert schema.fields == ()
        assert schema.required_names == ()
        assert schema.names == ()
        assert schema.field("x") is None

    def test_fields_and_lookup(self) -> None:
        schema = SchemaSpec(
            "input",
            fields=(
                SchemaField("title", FieldType.STRING, required=True),
                SchemaField("body", FieldType.TEXT),
            ),
        )
        assert schema.names == ("title", "body")
        assert schema.required_names == ("title",)
        assert schema.field("body").field_type is FieldType.TEXT

    def test_duplicate_names(self) -> None:
        with pytest.raises(ValueError, match="unique"):
            SchemaSpec(
                "input",
                fields=(
                    SchemaField("title", FieldType.STRING),
                    SchemaField("title", FieldType.TEXT),
                ),
            )

    def test_blank_name(self) -> None:
        with pytest.raises(ValueError, match="blank"):
            SchemaSpec(" ")

    def test_from_dict(self) -> None:
        schema = SchemaSpec.from_dict(
            {
                "name": "payload",
                "description": "demo",
                "fields": [
                    {"name": "count", "field_type": "integer", "required": True},
                ],
            }
        )
        assert schema.name == "payload"
        assert schema.fields[0].name == "count"
        assert schema.as_dict()["description"] == "demo"


class TestConfigField:
    def test_defaults(self) -> None:
        entry = ConfigField("delimiter", FieldType.STRING, default=",")
        assert entry.is_secret is False
        assert entry.as_dict()["default"] == ","

    def test_secret_type(self) -> None:
        entry = ConfigField("token", FieldType.SECRET)
        assert entry.is_secret
        assert entry.as_dict()["default"] is None

    def test_secret_flag_on_string(self) -> None:
        entry = ConfigField("password", FieldType.STRING, secret=True)
        assert entry.is_secret

    def test_secret_default_rejected(self) -> None:
        with pytest.raises(ValueError, match="cannot declare a default"):
            ConfigField("token", FieldType.STRING, secret=True, default="abc")

    def test_enum_choices_required(self) -> None:
        with pytest.raises(ValueError, match="requires choices"):
            ConfigField("mode", FieldType.ENUM)

    def test_invalid_name(self) -> None:
        with pytest.raises(ValueError, match="Invalid config field name"):
            ConfigField("1bad", FieldType.STRING)


class TestAdapterCommand:
    def test_defaults(self) -> None:
        command = AdapterCommand("export", "Export")
        assert command.handler == "export"
        assert command.requires == frozenset()
        assert command.as_dict()["handler"] == "export"

    def test_requires_parsed(self) -> None:
        command = AdapterCommand(
            "export",
            "Export",
            requires=frozenset({"read", "export"}),
        )
        assert command.requires == {AdapterCapability.READ, AdapterCapability.EXPORT}

    def test_invalid_id(self) -> None:
        with pytest.raises(ValueError, match="Invalid command id"):
            AdapterCommand("Export Now", "Export")

    def test_blank_name(self) -> None:
        with pytest.raises(ValueError, match="name cannot be blank"):
            AdapterCommand("export", "  ")

    def test_round_trip(self) -> None:
        command = AdapterCommand(
            "import",
            "Import",
            summary="Parse text",
            input_schema=SchemaSpec("in", (SchemaField("text", FieldType.TEXT),)),
            output_schema=SchemaSpec("out", (SchemaField("rows", FieldType.JSON),)),
            requires=frozenset({"read", "import"}),
        )
        decoded = AdapterCommand.from_dict(command.as_dict())
        assert decoded == command


def make_manifest(**overrides: object) -> AdapterManifest:
    values: dict[str, object] = {
        "id": "demo-adapter",
        "name": "Demo adapter",
        "version": SemanticVersion(1, 0, 0),
        "description": "A demo adapter",
        "capabilities": frozenset({"read", "export"}),
        "input_schema": SchemaSpec("in", (SchemaField("text", FieldType.TEXT),)),
        "output_schema": SchemaSpec("out", (SchemaField("size", FieldType.INTEGER),)),
        "commands": (
            AdapterCommand(
                "run",
                "Run",
                requires=frozenset({"read"}),
                handler="run_demo",
            ),
        ),
        "tags": ("demo",),
    }
    values.update(overrides)
    return AdapterManifest(**values)  # type: ignore[arg-type]


class TestAdapterManifest:
    def test_defaults(self) -> None:
        manifest = AdapterManifest("simple", "Simple", SemanticVersion(0, 1, 0))
        assert manifest.capabilities == frozenset()
        assert manifest.commands == ()
        assert manifest.protocol_range == PROTOCOL_RANGE
        assert manifest.secret_fields == ()

    def test_full_manifest(self) -> None:
        manifest = make_manifest()
        assert manifest.command("run") is not None
        assert manifest.command("missing") is None
        assert manifest.command_ids == ("run",)
        assert manifest.capability_values == (
            AdapterCapability.EXPORT,
            AdapterCapability.READ,
        )
        assert manifest.requires("run") == {AdapterCapability.READ}
        assert manifest.requires("missing") == frozenset()
        assert manifest.config_field("x") is None
        assert manifest.checksum() == manifest_checksum(manifest)

    def test_checksum_is_stable(self) -> None:
        assert make_manifest().checksum() == make_manifest().checksum()
        changed = make_manifest(description="other")
        assert changed.checksum() != make_manifest().checksum()

    def test_round_trip(self) -> None:
        manifest = make_manifest(
            config_fields=(ConfigField("token", FieldType.SECRET),),
        )
        decoded = AdapterManifest.from_dict(manifest.as_dict())
        assert decoded == manifest
        assert decoded.checksum() == manifest.checksum()

    def test_invalid_id(self) -> None:
        with pytest.raises(ValueError, match="Invalid adapter id"):
            AdapterManifest("Bad Id", "Bad", SemanticVersion(1, 0, 0))

    def test_blank_name(self) -> None:
        with pytest.raises(ValueError, match="name cannot be blank"):
            AdapterManifest("demo", " ", SemanticVersion(1, 0, 0))

    def test_duplicate_commands(self) -> None:
        with pytest.raises(ValueError, match="Command ids must be unique"):
            make_manifest(
                commands=(
                    AdapterCommand("run", "Run"),
                    AdapterCommand("run", "Run again"),
                )
            )

    def test_undeclared_command_capability(self) -> None:
        with pytest.raises(ValueError, match="undeclared capabilities"):
            make_manifest(
                capabilities=frozenset({"read"}),
                commands=(AdapterCommand("run", "Run", requires=frozenset({"write"})),),
            )

    def test_duplicate_config_fields(self) -> None:
        with pytest.raises(ValueError, match="Config field names must be unique"):
            make_manifest(
                config_fields=(
                    ConfigField("mode", FieldType.STRING),
                    ConfigField("mode", FieldType.STRING),
                )
            )

    def test_capability_limit(self) -> None:
        manifest = make_manifest(capabilities=frozenset(AdapterCapability))
        assert manifest.capabilities == ALL_CAPABILITIES

    def test_tags_trimmed_and_bounded(self) -> None:
        manifest = make_manifest(tags=(" demo ", ""))
        assert manifest.tags == ("demo",)
        with pytest.raises(ValueError, match="at most"):
            make_manifest(tags=tuple(f"tag{index}" for index in range(13)))

    def test_frozen(self) -> None:
        manifest = make_manifest()
        with pytest.raises(FrozenInstanceError):
            manifest.name = "other"  # type: ignore[misc]


class TestConsentAndGrant:
    def test_consent_record(self) -> None:
        record = ConsentRecord(
            "consent-000001",
            "demo-adapter",
            frozenset({"read"}),
            ConsentDecision.GRANTED,
            reason="needed",
            sequence=1,
        )
        assert record.covers("read")
        assert not record.covers("write")
        payload = record.as_dict()
        assert payload["decision"] == "granted"
        assert ConsentRecord.from_dict(payload) == record

    def test_consent_requires_capabilities(self) -> None:
        with pytest.raises(ValueError, match="at least one capability"):
            ConsentRecord(
                "consent-000001",
                "demo-adapter",
                frozenset(),
                ConsentDecision.GRANTED,
            )

    def test_consent_invalid_id(self) -> None:
        with pytest.raises(ValueError, match="Invalid consent id"):
            ConsentRecord(
                "consent-1",
                "demo-adapter",
                frozenset({"read"}),
                ConsentDecision.GRANTED,
            )

    def test_consent_decisions(self) -> None:
        assert ConsentDecision.parse("GRANTED") is ConsentDecision.GRANTED
        assert ConsentDecision.parse("denied") is ConsentDecision.DENIED
        assert ConsentDecision.parse(ConsentDecision.REVOKED) is ConsentDecision.REVOKED
        assert consent_names() == ("granted", "denied", "revoked")
        with pytest.raises(ValueError, match="Unknown consent decision"):
            ConsentDecision.parse("maybe")

    def test_grant_record(self) -> None:
        record = GrantRecord(
            "demo-adapter",
            AdapterCapability.READ,
            True,
            "consent-000001",
            sequence=2,
        )
        assert record.key == ("demo-adapter", "read")
        assert GrantRecord.from_dict(record.as_dict()) == record

    def test_grant_invalid(self) -> None:
        with pytest.raises(ValueError, match="Invalid grant consent id"):
            GrantRecord("demo-adapter", "read", True, "bad")
        with pytest.raises(ValueError, match="boolean"):
            GrantRecord("demo-adapter", "read", "yes", "consent-000001")  # type: ignore[arg-type]


class TestAuditEntry:
    def test_defaults(self) -> None:
        entry = AuditEntry(1, AuditAction.INSTALL)
        assert entry.outcome is AuditOutcome.INFO
        assert entry.fields == {}
        assert len(entry.checksum()) == 64

    def test_round_trip(self) -> None:
        entry = AuditEntry(
            2,
            "invoke",
            outcome="ok",
            adapter_id="demo-adapter",
            command_id="run",
            message="done",
            fields={"capability": "read"},
        )
        assert AuditEntry.from_dict(entry.as_dict()) == entry

    def test_checksum_changes_with_content(self) -> None:
        base = AuditEntry(1, AuditAction.INSTALL)
        changed = AuditEntry(1, AuditAction.INSTALL, message="extra")
        assert base.checksum() != changed.checksum()

    def test_invalid_sequence(self) -> None:
        with pytest.raises(ValueError, match="positive integer"):
            AuditEntry(0, AuditAction.INSTALL)

    def test_invalid_action(self) -> None:
        with pytest.raises(ValueError, match="Unknown audit action"):
            AuditEntry(1, "teleport")

    def test_outcomes(self) -> None:
        assert AuditOutcome.parse("DENIED") is AuditOutcome.DENIED
        assert AuditOutcome.parse(AuditOutcome.FAILED) is AuditOutcome.FAILED
        with pytest.raises(ValueError, match="Unknown audit outcome"):
            AuditOutcome.parse("broken")


class TestHandoffModels:
    def test_request(self) -> None:
        request = HandoffRequest(
            "handoff-000001",
            "demo-adapter",
            "run",
            payload={"text": "hi"},
            config={"token": "secret"},
            requested=frozenset({"read"}),
        )
        payload = request.as_dict()
        assert payload["config_keys"] == ["token"]
        assert "config" not in payload
        assert payload["requested"] == ["read"]
        decoded = HandoffRequest.from_dict(
            {
                "request_id": "handoff-000001",
                "adapter_id": "demo-adapter",
                "command_id": "run",
                "payload": {"text": "hi"},
                "config": {"token": "secret"},
            }
        )
        assert decoded.request_id == request.request_id

    def test_request_invalid(self) -> None:
        with pytest.raises(ValueError, match="Invalid handoff request id"):
            HandoffRequest("handoff-1", "demo-adapter", "run")
        with pytest.raises(ValueError, match="payload must be a mapping"):
            HandoffRequest("handoff-000001", "demo-adapter", "run", payload=[])  # type: ignore[arg-type]

    def test_response_ok(self) -> None:
        response = HandoffResponse(
            "handoff-000001",
            "demo-adapter",
            "run",
            HandoffStatus.OK,
            output={"size": 2},
            adapter_revision=3,
            audit_sequence=9,
        )
        assert response.ok
        assert response.error_code == ""
        assert HandoffResponse.from_dict(response.as_dict()) == response

    def test_response_failure_defaults_code(self) -> None:
        response = HandoffResponse(
            "handoff-000002",
            "demo-adapter",
            "run",
            HandoffStatus.DENIED,
        )
        assert not response.ok
        assert response.error_code == "denied"

    def test_response_ok_requires_output(self) -> None:
        with pytest.raises(ValueError, match="carry output"):
            HandoffResponse(
                "handoff-000003",
                "demo-adapter",
                "run",
                HandoffStatus.OK,
            )

    def test_status_names(self) -> None:
        assert HandoffStatus.parse("OK") is HandoffStatus.OK
        assert HandoffStatus.OK.ok
        assert not HandoffStatus.FAILED.ok
        assert handoff_status_names()[0] == "ok"
        with pytest.raises(ValueError, match="Unknown handoff status"):
            HandoffStatus.parse("done")


class TestInstallationAndSummary:
    def test_installation(self) -> None:
        installation = AdapterInstallation(
            "demo-adapter",
            make_manifest(),
            revision=2,
            installed_sequence=5,
            config={"mode": "fast"},
            secret_refs=("token", "token"),
        )
        assert installation.secret_refs == ("token",)
        assert installation.as_dict()["config"] == {"mode": "fast"}
        decoded = AdapterInstallation.from_dict(installation.as_dict())
        assert decoded == installation
        bumped = installation.bumped(enabled=False)
        assert bumped.revision == 3
        assert not bumped.enabled
        assert bumped.config == installation.config

    def test_installation_mismatch(self) -> None:
        with pytest.raises(ValueError, match="must match"):
            AdapterInstallation("other", make_manifest())

    def test_summary(self) -> None:
        installation = AdapterInstallation("demo-adapter", make_manifest())
        summary = AdapterSummary.from_installation(installation)
        assert summary.id == "demo-adapter"
        assert summary.capabilities == ("export", "read")
        assert summary.command_ids == ("run",)
        assert summary.as_dict()["enabled"] is True

    def test_decision(self) -> None:
        decision = CapabilityDecision("demo-adapter", "read", True, "Granted", "consent-000001")
        assert decision.as_dict()["capability"] == "read"
        with pytest.raises(ValueError, match="Invalid decision adapter id"):
            CapabilityDecision("Bad Id", "read", True)


class TestRedaction:
    def test_masks_secret_names(self) -> None:
        value = {
            "api_key": "abc",
            "nested": {"password": "p", "keep": 1},
            "items": [{"token": "t"}],
        }
        assert redact_value(value) == {
            "api_key": "[REDACTED]",
            "nested": {"password": "[REDACTED]", "keep": 1},
            "items": [{"token": "[REDACTED]"}],
        }

    def test_custom_replacement(self) -> None:
        assert redact_value({"secret": "x"}, "<hidden>") == {"secret": "<hidden>"}

    def test_leaves_plain_values(self) -> None:
        assert redact_value({"name": "demo", "count": 2}) == {"name": "demo", "count": 2}


class TestMappingHelpers:
    def test_freeze_mapping(self) -> None:
        source = {"a": 1}
        frozen = freeze_mapping(source)
        source["a"] = 2
        assert frozen == {"a": 1}

    def test_distinct(self) -> None:
        assert distinct(["b", "a", "b", "c"]) == ("b", "a", "c")
