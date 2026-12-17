"""Tests for the capability broker, adapter registry, handoff runtime and service."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest

from redscribe.v6.foundation.types import canonical_json
from redscribe.v6.integrations.service import (
    AdapterDisabledError,
    AdapterRegistry,
    CapabilityDeniedError,
    ConsentRequiredError,
    DuplicateAdapterError,
    IntegrationsError,
    IntegrationService,
    UnknownAdapterError,
    audit_line,
    build_example_service,
    capability_matrix,
    csv_importer_manifest,
    default_config,
    describe_adapter,
    example_handlers,
    example_manifests,
    export_markdown,
    grant_all,
    handoff_line,
    import_csv,
    installation_summary,
    json_transformer_manifest,
    manifest_summary,
    markdown_exporter_manifest,
    transform_json,
)
from redscribe.v6.integrations.storage import IntegrationStore
from redscribe.v6.integrations.types import (
    AdapterCapability,
    AdapterCommand,
    AdapterManifest,
    AuditAction,
    ConfigField,
    ConsentDecision,
    FieldType,
    HandoffRequest,
    HandoffStatus,
    SchemaField,
    SchemaSpec,
    SemanticVersion,
    VersionRange,
)


def make_service() -> IntegrationService:
    return build_example_service()


def grant(service: IntegrationService, adapter_id: str) -> None:
    grant_all(service, adapter_id)


def secret_manifest() -> AdapterManifest:
    return AdapterManifest(
        id="secret-adapter",
        name="Secret adapter",
        version=SemanticVersion(1, 0, 0),
        description="Echoes nothing but keeps a secret.",
        capabilities=frozenset({AdapterCapability.READ, AdapterCapability.WRITE}),
        input_schema=SchemaSpec(
            "in",
            (SchemaField("text", FieldType.STRING, required=True),),
        ),
        output_schema=SchemaSpec(
            "out",
            (SchemaField("length", FieldType.INTEGER, required=True),),
        ),
        config_fields=(
            ConfigField("token", FieldType.SECRET, required=True),
            ConfigField("mode", FieldType.STRING, default="fast"),
        ),
        commands=(
            AdapterCommand(
                "run",
                "Run",
                requires=frozenset({AdapterCapability.READ}),
                handler="run_secret",
            ),
        ),
    )


class TestBroker:
    def setup_method(self) -> None:
        self.service = make_service()
        self.broker = self.service.broker

    def test_unknown_adapter(self) -> None:
        with pytest.raises(UnknownAdapterError):
            self.broker.record_consent("ghost", ["read"])

    def test_least_privilege_rejects_unrequested(self) -> None:
        with pytest.raises(IntegrationsError) as info:
            self.broker.record_consent("markdown-exporter", ["import"])
        assert info.value.code == "capability_denied"

    def test_consent_records_sequence_and_audit(self) -> None:
        record = self.broker.record_consent(
            "markdown-exporter",
            ["read"],
            ConsentDecision.GRANTED,
            reason="needed for export",
        )
        assert record.consent_id == "consent-000001"
        assert record.sequence == 4
        assert record.decision is ConsentDecision.GRANTED
        assert self.broker.consents("markdown-exporter") == (record,)
        entries = self.service.audit("markdown-exporter")
        assert entries[-1].action is AuditAction.CONSENT_GRANTED
        assert entries[-1].outcome.value == "ok"

    def test_consent_denied_audited(self) -> None:
        self.broker.record_consent("markdown-exporter", ["read"], "denied")
        entry = self.service.audit("markdown-exporter")[-1]
        assert entry.action is AuditAction.CONSENT_DENIED
        assert entry.outcome.value == "denied"

    def test_empty_consent_rejected(self) -> None:
        with pytest.raises(IntegrationsError, match="at least one capability"):
            self.broker.record_consent("markdown-exporter", [])

    def test_grant_requires_consent(self) -> None:
        with pytest.raises(ConsentRequiredError):
            self.broker.grant("markdown-exporter", "read")

    def test_grant_after_consent(self) -> None:
        record = self.broker.record_consent("markdown-exporter", ["read"])
        grant = self.broker.grant("markdown-exporter", "read", record.consent_id)
        assert grant.granted
        assert grant.consent_id == record.consent_id
        assert self.broker.granted("markdown-exporter") == {AdapterCapability.READ}
        assert self.service.audit("markdown-exporter")[-1].action is AuditAction.GRANT

    def test_grant_uses_latest_consent(self) -> None:
        self.broker.record_consent("markdown-exporter", ["read"], "granted")
        grant = self.broker.grant("markdown-exporter", "read")
        assert grant.consent_id == "consent-000001"

    def test_grant_requires_matching_consent(self) -> None:
        record = self.broker.record_consent("markdown-exporter", ["read"])
        with pytest.raises(ConsentRequiredError):
            self.broker.grant("markdown-exporter", "export", record.consent_id)

    def test_grant_rejects_denied_consent(self) -> None:
        record = self.broker.record_consent("markdown-exporter", ["read"], "denied")
        with pytest.raises(ConsentRequiredError):
            self.broker.grant("markdown-exporter", "read", record.consent_id)

    def test_apply_consent_grants(self) -> None:
        record, grants = self.service.consent(
            "markdown-exporter",
            ["read", "export"],
        )
        assert record.decision is ConsentDecision.GRANTED
        assert len(grants) == 2
        assert self.broker.granted("markdown-exporter") == {
            AdapterCapability.READ,
            AdapterCapability.EXPORT,
        }

    def test_apply_denied_revokes_existing(self) -> None:
        self.service.consent("markdown-exporter", ["read"])
        assert self.broker.granted("markdown-exporter")
        self.service.consent("markdown-exporter", ["read"], decision="denied")
        assert self.broker.granted("markdown-exporter") == frozenset()

    def test_revoke(self) -> None:
        self.service.consent("markdown-exporter", ["read"])
        assert self.service.revoke("markdown-exporter", "read", "no longer needed")
        assert not self.service.revoke("markdown-exporter", "read")
        assert self.service.audit("markdown-exporter")[-1].action is AuditAction.REVOKE

    def test_revoke_all(self) -> None:
        self.service.consent("markdown-exporter", ["read", "export"])
        revoked = self.broker.revoke_all("markdown-exporter")
        assert set(revoked) == {AdapterCapability.READ, AdapterCapability.EXPORT}
        assert self.broker.granted("markdown-exporter") == frozenset()

    def test_check_decisions(self) -> None:
        missing = self.broker.check("markdown-exporter", "read")
        assert not missing.allowed
        assert missing.reason == "No active grant"
        unknown = self.broker.check("ghost", "read")
        assert not unknown.allowed
        assert "not installed" in unknown.reason
        self.service.consent("markdown-exporter", ["read"])
        allowed = self.broker.check("markdown-exporter", "read")
        assert allowed.allowed
        assert allowed.consent_id == "consent-000001"

    def test_check_after_newer_denial(self) -> None:
        self.service.consent("markdown-exporter", ["read"])
        self.broker.record_consent("markdown-exporter", ["read"], "denied")
        decision = self.broker.check("markdown-exporter", "read")
        assert not decision.allowed
        assert decision.reason == "Consent is no longer granted"

    def test_pending(self) -> None:
        assert self.broker.pending("markdown-exporter") == {
            AdapterCapability.READ,
            AdapterCapability.EXPORT,
        }
        self.service.consent("markdown-exporter", ["read"])
        assert self.broker.pending("markdown-exporter") == {AdapterCapability.EXPORT}

    def test_summary(self) -> None:
        summary = self.broker.summary("markdown-exporter")
        assert summary["requested"] == ("export", "read")
        assert summary["granted"] == ()
        assert summary["requires_consent"] is False
        assert summary["latest_consent"] is None
        self.service.consent("markdown-exporter", ["read"])
        summary = self.broker.summary("markdown-exporter")
        assert summary["granted"] == ("read",)
        assert isinstance(summary["latest_consent"], dict)

    def test_consent_check_all(self) -> None:
        decisions = self.broker.check_all("markdown-exporter", ["read", "export"])
        assert [entry.allowed for entry in decisions] == [False, False]


class TestRegistry:
    def setup_method(self) -> None:
        self.registry = AdapterRegistry(IntegrationStore())

    def test_install(self) -> None:
        installation = self.registry.install(markdown_exporter_manifest())
        assert installation.revision == 1
        assert installation.enabled
        assert installation.installed_sequence == 1
        assert self.registry.count() == 1
        assert self.registry.get("markdown-exporter") == installation
        assert self.registry.manifest("markdown-exporter") is not None
        assert self.registry.revision("markdown-exporter") == 1
        assert self.registry.summaries()[0].id == "markdown-exporter"

    def test_install_from_mapping(self) -> None:
        installation = self.registry.install(markdown_exporter_manifest().as_dict())
        assert installation.adapter_id == "markdown-exporter"

    def test_install_invalid_mapping(self) -> None:
        with pytest.raises(IntegrationsError) as info:
            self.registry.install({"id": "Bad Id"})
        assert info.value.code == "invalid_manifest"
        assert "issues" in info.value.details

    def test_install_non_mapping(self) -> None:
        with pytest.raises(IntegrationsError, match="mapping"):
            self.registry.install(42)  # type: ignore[arg-type]

    def test_install_invalid_model(self) -> None:
        manifest = AdapterManifest(
            "plain",
            "Plain",
            SemanticVersion(1, 0, 0),
            protocol_range=VersionRange.major(2),
        )
        with pytest.raises(IntegrationsError) as info:
            self.registry.install(manifest)
        assert info.value.code == "invalid_manifest"

    def test_duplicate(self) -> None:
        self.registry.install(markdown_exporter_manifest())
        with pytest.raises(DuplicateAdapterError):
            self.registry.install(markdown_exporter_manifest())

    def test_require_unknown(self) -> None:
        with pytest.raises(UnknownAdapterError):
            self.registry.require("ghost")

    def test_enable_disable_revisions(self) -> None:
        self.registry.install(markdown_exporter_manifest())
        disabled = self.registry.disable("markdown-exporter")
        assert not disabled.enabled
        assert disabled.revision == 2
        assert self.registry.enabled() == ()
        same = self.registry.disable("markdown-exporter")
        assert same.revision == 2
        enabled = self.registry.enable("markdown-exporter")
        assert enabled.enabled
        assert enabled.revision == 3
        assert self.registry.enabled() == (enabled,)
        actions = [entry.action for entry in self.registry.store.audit_entries()]
        assert actions == [AuditAction.INSTALL, AuditAction.DISABLE, AuditAction.ENABLE]

    def test_configure(self) -> None:
        self.registry.install(markdown_exporter_manifest())
        updated = self.registry.configure("markdown-exporter", {"heading": "h2"})
        assert updated.config["heading"] == "h2"
        assert updated.revision == 2
        assert self.registry.store.audit_entries()[-1].action is AuditAction.CONFIGURE

    def test_configure_invalid(self) -> None:
        self.registry.install(markdown_exporter_manifest())
        with pytest.raises(IntegrationsError) as info:
            self.registry.configure("markdown-exporter", {"heading": "h9"})
        assert info.value.code == "invalid_config"

    def test_configure_unknown_secret(self) -> None:
        self.registry.install(markdown_exporter_manifest())
        with pytest.raises(IntegrationsError) as info:
            self.registry.configure("markdown-exporter", {}, secrets={"nope": "x"})
        assert info.value.code == "invalid_config"

    def test_install_with_secret(self) -> None:
        installation = self.registry.install(
            secret_manifest(),
            secrets={"token": "hidden-value"},
        )
        assert installation.secret_refs == ("token",)
        assert self.registry.store.get_secret("secret-adapter", "token") == "hidden-value"
        assert "hidden-value" not in canonical_json(self.registry.store.snapshot())

    def test_install_requires_secret(self) -> None:
        with pytest.raises(IntegrationsError, match="Missing secret config value"):
            self.registry.install(secret_manifest())

    def test_install_unknown_secret(self) -> None:
        with pytest.raises(IntegrationsError, match="Unknown config"):
            self.registry.install(
                markdown_exporter_manifest(),
                secrets={"token": "x"},
            )

    def test_uninstall(self) -> None:
        self.registry.install(secret_manifest(), secrets={"token": "x"})
        assert self.registry.uninstall("secret-adapter")
        assert not self.registry.uninstall("secret-adapter")
        assert self.registry.get("secret-adapter") is None
        assert self.registry.store.get_secret("secret-adapter", "token") is None
        assert self.registry.store.audit_entries()[-1].action is AuditAction.UNINSTALL

    def test_by_capability(self) -> None:
        self.registry.install(markdown_exporter_manifest())
        self.registry.install(csv_importer_manifest())
        assert [entry.adapter_id for entry in self.registry.by_capability("export")] == [
            "markdown-exporter"
        ]
        assert [entry.adapter_id for entry in self.registry.by_capability("import")] == [
            "csv-importer"
        ]
        assert self.registry.by_capability("write") == ()

    def test_requested_capabilities(self) -> None:
        self.registry.install(markdown_exporter_manifest())
        assert self.registry.requested_capabilities("markdown-exporter") == {
            AdapterCapability.READ,
            AdapterCapability.EXPORT,
        }
        assert self.registry.requested_capabilities("ghost") is None

    def test_all_and_enable_all(self) -> None:
        self.registry.install(markdown_exporter_manifest(), enable=False)
        self.registry.install(json_transformer_manifest(), enable=False)
        assert len(self.registry.all()) == 2
        enabled = self.registry.enable_all()
        assert all(entry.enabled for entry in enabled)
        assert len(self.registry.enabled()) == 2


class TestRuntime:
    def setup_method(self) -> None:
        self.service = make_service()
        self.runtime = self.service.runtime

    def test_handlers_registered(self) -> None:
        assert self.runtime.handlers() == (
            "csv-importer:import",
            "json-transformer:transform",
            "markdown-exporter:export",
        )
        assert self.runtime.missing_handlers() == ()
        assert self.runtime.handler("csv-importer", "import") is not None

    def test_register_unknown_adapter(self) -> None:
        with pytest.raises(UnknownAdapterError):
            self.runtime.register("ghost", "run", lambda payload, config: {})

    def test_register_unknown_command(self) -> None:
        with pytest.raises(IntegrationsError, match="no command"):
            self.runtime.register("csv-importer", "missing", lambda payload, config: {})

    def test_unregister(self) -> None:
        assert self.runtime.unregister("csv-importer", "import")
        assert not self.runtime.unregister("csv-importer", "import")
        assert self.runtime.missing_handlers() == ("csv-importer:import",)

    def test_unknown_adapter(self) -> None:
        response = self.runtime.dispatch("ghost", "run", {})
        assert response.status is HandoffStatus.UNKNOWN_ADAPTER
        assert response.error_code == "unknown_adapter"

    def test_disabled_adapter(self) -> None:
        self.service.registry.disable("markdown-exporter")
        response = self.runtime.dispatch("markdown-exporter", "export", {"title": "x"})
        assert response.status is HandoffStatus.DISABLED
        assert response.error_code == "adapter_disabled"

    def test_unknown_command(self) -> None:
        response = self.runtime.dispatch("markdown-exporter", "missing", {})
        assert response.status is HandoffStatus.UNKNOWN_COMMAND

    def test_denied_without_grant(self) -> None:
        response = self.runtime.dispatch("markdown-exporter", "export", {"title": "x"})
        assert response.status is HandoffStatus.DENIED
        assert response.error_code == "capability_denied"
        assert response.audit_sequence >= 1
        entry = self.service.store.audit_entries()[-1]
        assert entry.action is AuditAction.INVOKE_DENIED
        assert set(entry.fields["missing"]) == {"export", "read"}

    def test_markdown_success(self) -> None:
        grant(self.service, "markdown-exporter")
        response = self.runtime.dispatch(
            "markdown-exporter",
            "export",
            {"title": "Hello", "body": "World", "tags": ["a", "b"]},
        )
        assert response.ok, response.error_message
        assert response.output is not None
        assert response.output["tag_count"] == 2
        assert response.output["markdown"].startswith("# Hello")
        assert response.adapter_revision == 1
        assert self.service.store.audit_entries()[-1].action is AuditAction.INVOKE

    def test_json_success(self) -> None:
        grant(self.service, "json-transformer")
        response = self.runtime.dispatch(
            "json-transformer",
            "transform",
            {"document": {"b": 2, "a": 1}, "operation": "uppercase_keys"},
        )
        assert response.ok, response.error_message
        assert response.output is not None
        assert response.output["changed_keys"] == 2

    def test_csv_success(self) -> None:
        grant(self.service, "csv-importer")
        response = self.runtime.dispatch(
            "csv-importer",
            "import",
            {"csv": "a,b\n1,2\n3,4\n", "has_header": True},
        )
        assert response.ok, response.error_message
        assert response.output is not None
        assert response.output["row_count"] == 2
        assert response.output["column_count"] == 2

    def test_invalid_input(self) -> None:
        grant(self.service, "markdown-exporter")
        response = self.runtime.dispatch("markdown-exporter", "export", {})
        assert response.status is HandoffStatus.INVALID_INPUT
        assert response.error_code == "invalid_input"
        assert response.issues[0].code == "missing_field"

    def test_invalid_request_mapping(self) -> None:
        response = self.runtime.invoke({"adapter_id": "Bad Id", "command_id": "run"})
        assert response.status is HandoffStatus.INVALID_INPUT
        assert response.error_code == "invalid_request"

    def test_non_mapping_request(self) -> None:
        response = self.runtime.invoke(42)
        assert response.status is HandoffStatus.INVALID_INPUT

    def test_missing_handler(self) -> None:
        grant(self.service, "markdown-exporter")
        self.runtime.unregister("markdown-exporter", "export")
        response = self.runtime.dispatch("markdown-exporter", "export", {"title": "x"})
        assert response.status is HandoffStatus.FAILED
        assert response.error_code == "handler_missing"

    def test_handler_value_error_mapped(self) -> None:
        grant(self.service, "markdown-exporter")

        def broken(payload: Mapping[str, Any], config: Mapping[str, Any]) -> object:
            raise ValueError("bad data")

        self.runtime.register("markdown-exporter", "export", broken)
        response = self.runtime.dispatch("markdown-exporter", "export", {"title": "x"})
        assert response.status is HandoffStatus.FAILED
        assert response.error_code == "handoff_failed"
        assert "bad data" in response.error_message
        assert self.service.store.audit_entries()[-1].action is AuditAction.INVOKE_FAILED

    def test_handler_integrations_error_mapped(self) -> None:
        grant(self.service, "markdown-exporter")

        def broken(payload: Mapping[str, Any], config: Mapping[str, Any]) -> object:
            raise IntegrationsError("custom failure", code="custom_code")

        self.runtime.register("markdown-exporter", "export", broken)
        response = self.runtime.dispatch("markdown-exporter", "export", {"title": "x"})
        assert response.status is HandoffStatus.FAILED
        assert response.error_code == "custom_code"

    def test_handler_non_mapping_output(self) -> None:
        grant(self.service, "markdown-exporter")
        self.runtime.register(
            "markdown-exporter",
            "export",
            lambda payload, config: ["not", "a", "mapping"],
        )
        response = self.runtime.dispatch("markdown-exporter", "export", {"title": "x"})
        assert response.status is HandoffStatus.INVALID_OUTPUT
        assert response.error_code == "invalid_output"

    def test_output_schema_violation(self) -> None:
        grant(self.service, "markdown-exporter")
        self.runtime.register(
            "markdown-exporter",
            "export",
            lambda payload, config: {"markdown": 42},
        )
        response = self.runtime.dispatch("markdown-exporter", "export", {"title": "x"})
        assert response.status is HandoffStatus.INVALID_OUTPUT
        assert response.issues

    def test_config_validation(self) -> None:
        grant(self.service, "markdown-exporter")
        response = self.runtime.dispatch(
            "markdown-exporter",
            "export",
            {"title": "x"},
            config={"heading": "h9"},
        )
        assert response.status is HandoffStatus.INVALID_INPUT
        assert response.error_code == "invalid_config"

    def test_config_values_reach_handler(self) -> None:
        grant(self.service, "markdown-exporter")
        seen: dict[str, Any] = {}

        def capture(payload: Mapping[str, Any], config: Mapping[str, Any]) -> object:
            seen.update(config)
            return {"markdown": "x", "line_count": 1, "tag_count": 0}

        self.runtime.register("markdown-exporter", "export", capture)
        self.runtime.dispatch(
            "markdown-exporter",
            "export",
            {"title": "x"},
            config={"heading": "h2", "include_tags": False},
        )
        assert seen["heading"] == "h2"
        assert seen["include_tags"] is False

    def test_secret_config_reaches_handler_and_audit_is_redacted(self) -> None:
        self.service.install(secret_manifest(), secrets={"token": "top-secret-value"})
        grant(self.service, "secret-adapter")
        seen: dict[str, Any] = {}

        def capture(payload: Mapping[str, Any], config: Mapping[str, Any]) -> object:
            seen.update(config)
            return {"length": len(str(payload.get("text", "")))}

        self.runtime.register("secret-adapter", "run", capture)
        response = self.runtime.dispatch("secret-adapter", "run", {"text": "hello"})
        assert response.ok, response.error_message
        assert seen["token"] == "top-secret-value"
        assert "top-secret-value" not in canonical_json(
            [entry.as_dict() for entry in self.service.audit()]
        )

    def test_request_id_monotonic(self) -> None:
        grant(self.service, "markdown-exporter")
        first = self.runtime.dispatch("markdown-exporter", "export", {"title": "x"})
        second = self.runtime.dispatch("markdown-exporter", "export", {"title": "y"})
        assert first.request_id == "handoff-000001"
        assert second.request_id == "handoff-000002"

    def test_explicit_request_id_preserved(self) -> None:
        grant(self.service, "markdown-exporter")
        response = self.runtime.invoke(
            HandoffRequest(
                "handoff-000042",
                "markdown-exporter",
                "export",
                payload={"title": "x"},
            )
        )
        assert response.request_id == "handoff-000042"
        assert response.ok

    def test_invoke_mapping_with_request_id(self) -> None:
        grant(self.service, "markdown-exporter")
        response = self.runtime.invoke(
            {
                "request_id": "handoff-000007",
                "adapter_id": "markdown-exporter",
                "command_id": "export",
                "payload": {"title": "x"},
            }
        )
        assert response.request_id == "handoff-000007"
        assert response.ok

    def test_snapshot_of_request(self) -> None:
        grant(self.service, "markdown-exporter")
        response = self.runtime.dispatch("markdown-exporter", "export", {"title": "x"})
        decoded = response.as_dict()
        assert decoded["status"] == "ok"
        assert decoded["output"] is not None


class TestExamples:
    def test_manifests(self) -> None:
        manifests = example_manifests()
        assert [entry.id for entry in manifests] == [
            "markdown-exporter",
            "json-transformer",
            "csv-importer",
        ]
        assert len({entry.checksum() for entry in manifests}) == 3

    def test_handlers(self) -> None:
        bindings = example_handlers()
        assert {(adapter, command) for adapter, command, _ in bindings} == {
            ("markdown-exporter", "export"),
            ("json-transformer", "transform"),
            ("csv-importer", "import"),
        }

    def test_export_markdown(self) -> None:
        output = export_markdown({"title": "T", "body": "B"}, {})
        assert output["markdown"] == "# T\n\nB\n"
        assert output["line_count"] == 3
        assert export_markdown({"title": "T", "tags": ["x"]}, {"heading": "h2"})[
            "markdown"
        ].startswith("## T")

    def test_export_markdown_requires_title(self) -> None:
        with pytest.raises(ValueError, match="Title is required"):
            export_markdown({}, {})

    def test_transform_json(self) -> None:
        output = transform_json(
            {"document": {"b": {"z": 1, "a": 2}, "a": 3}, "operation": "sort_keys"},
            {},
        )
        assert list(output["result"]) == ["a", "b"]  # type: ignore[arg-type]
        assert output["changed_keys"] == 0

    def test_transform_json_uppercase(self) -> None:
        output = transform_json(
            {"document": {"a": {"b": 1}}, "operation": "uppercase_keys"},
            {},
        )
        assert output["result"] == {"A": {"B": 1}}
        assert output["changed_keys"] == 2

    def test_transform_json_compact(self) -> None:
        output = transform_json(
            {"document": {"b": 1, "a": 2}, "operation": "compact"},
            {},
        )
        assert output["result"] == '{"a":2,"b":1}'

    def test_transform_json_rejects_operation(self) -> None:
        with pytest.raises(ValueError, match="Unsupported operation"):
            transform_json({"document": {}, "operation": "shout"}, {})

    def test_import_csv(self) -> None:
        output = import_csv(
            {"csv": "name,age\nada,36\ngrace,45\n"},
            {},
        )
        assert output["row_count"] == 2
        assert output["column_count"] == 2
        assert output["rows"] == [
            {"name": "ada", "age": "36"},
            {"name": "grace", "age": "45"},
        ]

    def test_import_csv_without_header(self) -> None:
        output = import_csv({"csv": "1,2\n3\n", "has_header": False}, {})
        assert output["rows"] == [
            {"column_1": "1", "column_2": "2"},
            {"column_1": "3"},
        ]
        assert output["column_count"] == 2

    def test_import_csv_skips_empty_rows(self) -> None:
        output = import_csv({"csv": "a\n\n1\n\n"}, {})
        assert output["row_count"] == 1

    def test_import_csv_delimiter(self) -> None:
        output = import_csv({"csv": "a;b\n1;2\n"}, {"delimiter": ";"})
        assert output["rows"] == [{"a": "1", "b": "2"}]

    def test_import_csv_rejects_empty(self) -> None:
        with pytest.raises(ValueError, match="empty"):
            import_csv({"csv": "  "}, {})

    def test_import_csv_rejects_long_delimiter(self) -> None:
        with pytest.raises(ValueError, match="single character"):
            import_csv({"csv": "a\n1\n"}, {"delimiter": "::"})


class TestService:
    def test_install_examples_idempotent(self) -> None:
        service = IntegrationService()
        first = service.install_examples()
        second = service.install_examples()
        assert [entry.adapter_id for entry in first] == [entry.adapter_id for entry in second]
        assert service.registry.count() == 3
        assert service.runtime.missing_handlers() == ()

    def test_build_example_service(self) -> None:
        service = build_example_service()
        assert service.registry.count() == 3
        assert len(service.audit()) == 3

    def test_health_report_ok(self) -> None:
        service = make_service()
        report = service.health_report()
        assert report["status"] == "ok"
        assert report["protocol"] == "1.0.0"
        counts = report["counts"]
        assert isinstance(counts, dict)
        assert counts["adapters"] == 3

    def test_health_degraded_without_handlers(self) -> None:
        service = IntegrationService()
        manifest = markdown_exporter_manifest()
        service.install(manifest)
        report = service.health_report()
        assert report["status"] == "degraded"
        assert report["missing_handlers"] == ["markdown-exporter:export"]

    def test_validate_clean(self) -> None:
        service = make_service()
        report = service.validate()
        assert report.ok, report.issues

    def test_validate_secret_warning_after_restore(self) -> None:
        service = IntegrationService()
        manifest = markdown_exporter_manifest()
        service.install(manifest, secrets={})
        service.registry.store.set_secret(manifest.id, "phantom", "x")
        installation = service.registry.require(manifest.id)
        service.registry.store.put_installation(installation.bumped(secret_refs=("phantom",)))
        service.registry.store.drop_secret(manifest.id, "phantom")
        report = service.validate()
        assert any(entry.code == "warning" for entry in report.issues)

    def test_uninstall_revokes(self) -> None:
        service = make_service()
        grant(service, "markdown-exporter")
        assert service.broker.granted("markdown-exporter")
        assert service.uninstall("markdown-exporter")
        assert service.broker.granted("markdown-exporter") == frozenset()
        assert service.registry.get("markdown-exporter") is None

    def test_snapshot_restore(self) -> None:
        service = make_service()
        grant(service, "markdown-exporter")
        snapshot = service.snapshot()
        restored = IntegrationService()
        restored.restore(snapshot)
        assert restored.snapshot() == snapshot
        assert restored.registry.count() == 3
        assert restored.broker.granted("markdown-exporter") == {
            AdapterCapability.READ,
            AdapterCapability.EXPORT,
        }

    def test_audit_limits(self) -> None:
        service = make_service()
        assert len(service.audit(limit=1)) == 1
        assert service.audit(limit=0) == ()
        assert len(service.audit()) == 3
        assert len(service.audit("markdown-exporter")) == 1

    def test_invoke_through_service(self) -> None:
        service = make_service()
        grant(service, "csv-importer")
        response = service.invoke_command(
            "csv-importer",
            "import",
            {"csv": "a\n1\n"},
        )
        assert response.ok
        assert handoff_line(response).startswith("handoff-")

    def test_register_handler(self) -> None:
        service = IntegrationService()
        manifest = markdown_exporter_manifest()
        service.install(manifest)
        handler = service.register_handler(
            manifest.id,
            "export",
            lambda payload, config: {"markdown": "x", "line_count": 1, "tag_count": 0},
        )
        assert callable(handler)
        assert service.runtime.handler(manifest.id, "export") is handler

    def test_example_manifests_accessor(self) -> None:
        service = IntegrationService()
        assert service.example_manifests() == example_manifests()

    def test_adapter_disabled_error_is_integrations_error(self) -> None:
        assert issubclass(AdapterDisabledError, IntegrationsError)
        assert issubclass(CapabilityDeniedError, IntegrationsError)
        assert issubclass(ConsentRequiredError, IntegrationsError)
        assert issubclass(DuplicateAdapterError, IntegrationsError)


class TestRenderHelpers:
    def setup_method(self) -> None:
        self.service = make_service()

    def test_describe_adapter(self) -> None:
        installation = self.service.registry.require("markdown-exporter")
        line = describe_adapter(installation)
        assert "Markdown exporter" in line
        assert "enabled" in line
        assert "read" in line

    def test_manifest_summary(self) -> None:
        manifest = self.service.registry.require("csv-importer").manifest
        summary = manifest_summary(manifest)
        assert summary["id"] == "csv-importer"
        assert summary["command_ids"] == ["import"]
        assert summary["config_fields"] == ["delimiter", "skip_empty"]
        assert isinstance(summary["checksum"], str)

    def test_installation_summary(self) -> None:
        installation = self.service.registry.require("json-transformer")
        summary = installation_summary(installation)
        assert summary["adapter_id"] == "json-transformer"
        assert summary["revision"] == 1
        nested = summary["manifest"]
        assert isinstance(nested, dict)
        assert nested["id"] == "json-transformer"

    def test_capability_matrix(self) -> None:
        matrix = capability_matrix(self.service.registry.all())
        assert matrix["export"] == ("markdown-exporter",)
        assert matrix["import"] == ("csv-importer",)
        assert matrix["write"] == ("json-transformer",)
        assert matrix["read"] == (
            "csv-importer",
            "json-transformer",
            "markdown-exporter",
        )

    def test_default_config(self) -> None:
        manifest = markdown_exporter_manifest()
        assert default_config(manifest.config_fields) == {
            "heading": "h1",
            "include_tags": True,
        }

    def test_audit_line(self) -> None:
        grant(self.service, "markdown-exporter")
        line = audit_line(self.service.audit()[-1])
        assert line.startswith("#")
        assert "grant" in line

    def test_handoff_line(self) -> None:
        grant(self.service, "markdown-exporter")
        response = self.service.invoke_command(
            "markdown-exporter",
            "export",
            {"title": "x"},
        )
        assert "markdown-exporter:export ok" in handoff_line(response)
