"""Tests for command-center payload validators."""

from __future__ import annotations

import pytest

from redscribe.v6.commands.types import ArgumentKind
from redscribe.v6.commands.validation import (
    validate_argument_value,
    validate_binding_payload,
    validate_center_snapshot,
    validate_command_catalog,
    validate_command_payload,
    validate_history_payload,
    validate_invocation_payload,
    validate_macro_catalog,
    validate_macro_payload,
    validate_platform,
)


def command_payload(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "id": "note.create",
        "title": "Create note",
        "category": "Notes",
        "keywords": ["new", "write"],
        "bindings": ["Mod+N"],
        "handler": {"kind": "route", "target": "note.create"},
    }
    values.update(overrides)
    return values


def macro_payload(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "name": "triage",
        "title": "Triage",
        "steps": [{"command_id": "note.create", "arguments": {"title": "x"}}],
    }
    values.update(overrides)
    return values


class TestCommandPayload:
    def test_valid(self) -> None:
        assert validate_command_payload(command_payload()).ok

    def test_minimal(self) -> None:
        assert validate_command_payload({"id": "a.b", "title": "A"}).ok

    @pytest.mark.parametrize("raw", [None, [], "command", 3])
    def test_rejects_non_mapping(self, raw: object) -> None:
        report = validate_command_payload(raw)
        assert not report.ok
        assert report.issues[0].code == "invalid_type"

    @pytest.mark.parametrize("name", ["id", "title"])
    def test_missing_required(self, name: str) -> None:
        payload = command_payload()
        del payload[name]
        report = validate_command_payload(payload)
        assert any(issue.code == "missing_field" for issue in report.issues)

    def test_unknown_field(self) -> None:
        report = validate_command_payload(command_payload(bogus=1))
        assert any(issue.code == "unknown_field" for issue in report.issues)

    def test_keywords_must_be_sequence(self) -> None:
        report = validate_command_payload(command_payload(keywords="new"))
        assert any(issue.path == "command.keywords" for issue in report.issues)

    def test_too_many_keywords(self) -> None:
        report = validate_command_payload(
            command_payload(keywords=[f"k{index}" for index in range(13)])
        )
        assert any(issue.code == "too_many" for issue in report.issues)

    def test_bindings_must_be_sequence(self) -> None:
        report = validate_command_payload(command_payload(bindings="Mod+N"))
        assert any(issue.path == "command.bindings" for issue in report.issues)

    def test_too_many_bindings(self) -> None:
        report = validate_command_payload(
            command_payload(bindings=[f"Ctrl+{chr(65 + index)}" for index in range(9)])
        )
        assert any(issue.code == "too_many" for issue in report.issues)

    def test_invalid_binding(self) -> None:
        report = validate_command_payload(command_payload(bindings=["Ctrl+"]))
        assert any(issue.code == "invalid_binding" for issue in report.issues)

    def test_binding_must_be_text(self) -> None:
        report = validate_command_payload(command_payload(bindings=[3]))
        assert any(issue.code == "invalid_type" for issue in report.issues)

    def test_wire_binding_mapping(self) -> None:
        assert validate_command_payload(command_payload(bindings=[{"strokes": ["Ctrl+K"]}])).ok
        bad = validate_command_payload(command_payload(bindings=[{"strokes": 3}]))
        assert any(issue.code == "invalid_type" for issue in bad.issues)

    def test_wire_binding_text(self) -> None:
        assert validate_command_payload(command_payload(bindings=[{"text": "Mod+K"}])).ok

    def test_invalid_when(self) -> None:
        report = validate_command_payload(command_payload(when="("))
        assert any(issue.path == "command.when" for issue in report.issues)

    def test_arguments_must_be_sequence(self) -> None:
        report = validate_command_payload(command_payload(arguments="title"))
        assert any(issue.path == "command.arguments" for issue in report.issues)

    def test_arguments_must_be_mappings(self) -> None:
        report = validate_command_payload(command_payload(arguments=["title"]))
        assert any(issue.code == "invalid_type" for issue in report.issues)

    def test_too_many_arguments(self) -> None:
        report = validate_command_payload(
            command_payload(arguments=[{"name": f"a{index}"} for index in range(17)])
        )
        assert any(issue.code == "too_many" for issue in report.issues)

    def test_definition_error_surfaces(self) -> None:
        report = validate_command_payload(command_payload(id="Bad Id"))
        assert any(issue.code == "invalid_value" for issue in report.issues)

    def test_custom_path(self) -> None:
        report = validate_command_payload({}, "payload.command")
        assert all(issue.path.startswith("payload.command") for issue in report.issues)


class TestBindingPayload:
    def test_valid(self) -> None:
        assert validate_binding_payload({"binding": "Mod+K", "platform": "mac"}).ok

    def test_default_platform(self) -> None:
        assert validate_binding_payload({"binding": "g g"}).ok

    def test_missing_binding(self) -> None:
        report = validate_binding_payload({})
        assert report.issues[0].code == "missing_field"

    def test_invalid_binding(self) -> None:
        report = validate_binding_payload({"binding": "Ctrl+"})
        assert any(issue.code == "invalid_binding" for issue in report.issues)

    def test_binding_must_be_text(self) -> None:
        report = validate_binding_payload({"binding": 3})
        assert any(issue.code == "invalid_type" for issue in report.issues)

    def test_invalid_platform(self) -> None:
        report = validate_binding_payload({"binding": "Mod+K", "platform": "amiga"})
        assert any(issue.code == "invalid_platform" for issue in report.issues)

    def test_non_mapping(self) -> None:
        assert not validate_binding_payload([]).ok


class TestPlatform:
    def test_valid(self) -> None:
        assert validate_platform("linux").ok
        assert validate_platform("mac").ok

    def test_invalid(self) -> None:
        assert validate_platform("beos").issues[0].code == "invalid_platform"

    def test_non_text(self) -> None:
        assert validate_platform(3).issues[0].code == "invalid_type"


class TestMacroPayload:
    def test_valid(self) -> None:
        assert validate_macro_payload(macro_payload()).ok

    def test_missing_fields(self) -> None:
        report = validate_macro_payload({})
        codes = {issue.code for issue in report.issues}
        assert "missing_field" in codes
        assert len([issue for issue in report.issues if issue.code == "missing_field"]) == 3

    def test_unknown_field(self) -> None:
        report = validate_macro_payload(macro_payload(owner="me"))
        assert any(issue.code == "unknown_field" for issue in report.issues)

    def test_steps_must_be_sequence(self) -> None:
        report = validate_macro_payload(macro_payload(steps="nope"))
        assert any(issue.code == "invalid_type" for issue in report.issues)

    def test_empty_steps(self) -> None:
        report = validate_macro_payload(macro_payload(steps=[]))
        assert any(issue.code == "empty" for issue in report.issues)

    def test_too_many_steps(self) -> None:
        steps = [{"command_id": "note.create"} for _ in range(33)]
        report = validate_macro_payload(macro_payload(steps=steps))
        assert any(issue.code == "too_many" for issue in report.issues)

    def test_step_must_be_mapping(self) -> None:
        report = validate_macro_payload(macro_payload(steps=["note.create"]))
        assert any(issue.code == "invalid_type" for issue in report.issues)

    def test_definition_error_surfaces(self) -> None:
        report = validate_macro_payload(macro_payload(name="Bad Name"))
        assert any(issue.code == "invalid_value" for issue in report.issues)


class TestInvocationPayload:
    def test_valid(self) -> None:
        assert validate_invocation_payload({"command_id": "note.create"}).ok

    def test_missing_command(self) -> None:
        report = validate_invocation_payload({})
        assert report.issues[0].code == "missing_field"

    def test_blank_command(self) -> None:
        report = validate_invocation_payload({"command_id": "  "})
        assert report.issues[0].code == "invalid_id"

    def test_unknown_field(self) -> None:
        report = validate_invocation_payload({"command_id": "a.b", "extra": 1})
        assert any(issue.code == "unknown_field" for issue in report.issues)

    def test_arguments_must_be_mapping(self) -> None:
        report = validate_invocation_payload({"command_id": "a.b", "arguments": []})
        assert any(issue.code == "invalid_arguments" for issue in report.issues)

    def test_invalid_status(self) -> None:
        report = validate_invocation_payload({"command_id": "a.b", "status": "boom"})
        assert any(issue.code == "invalid_status" for issue in report.issues)


class TestHistoryPayload:
    def test_valid(self) -> None:
        payload = {
            "limit": 10,
            "records": [
                {"sequence": 1, "command_id": "a.one"},
                {"sequence": 2, "command_id": "b.two", "status": "denied"},
            ],
        }
        assert validate_history_payload(payload).ok

    def test_non_mapping(self) -> None:
        assert validate_history_payload([]).issues[0].code == "invalid_type"

    def test_invalid_limit(self) -> None:
        assert validate_history_payload({"limit": 0}).issues[0].code == "invalid_value"

    def test_records_must_be_sequence(self) -> None:
        report = validate_history_payload({"records": "nope"})
        assert any(issue.code == "invalid_type" for issue in report.issues)

    def test_non_increasing_sequence(self) -> None:
        report = validate_history_payload(
            {
                "records": [
                    {"sequence": 2, "command_id": "a.one"},
                    {"sequence": 2, "command_id": "b.two"},
                ]
            }
        )
        assert any(issue.code == "invalid_value" for issue in report.issues)

    def test_record_must_be_mapping(self) -> None:
        report = validate_history_payload({"records": [3]})
        assert any(issue.code == "invalid_type" for issue in report.issues)

    def test_nested_invocation_validation(self) -> None:
        report = validate_history_payload({"records": [{"sequence": 1, "command_id": "Bad"}]})
        assert any(issue.code == "invalid_id" for issue in report.issues)


class TestCatalogs:
    def test_macro_catalog_valid(self) -> None:
        assert validate_macro_catalog([macro_payload()]).ok

    def test_macro_catalog_non_sequence(self) -> None:
        assert validate_macro_catalog("nope").issues[0].code == "invalid_type"

    def test_macro_catalog_too_many(self) -> None:
        report = validate_macro_catalog([macro_payload(name=f"m{index}") for index in range(65)])
        assert any(issue.code == "too_many" for issue in report.issues)

    def test_command_catalog_valid(self) -> None:
        assert validate_command_catalog([command_payload()]).ok

    def test_command_catalog_non_sequence(self) -> None:
        assert validate_command_catalog({}).issues[0].code == "invalid_type"

    def test_command_catalog_duplicates(self) -> None:
        report = validate_command_catalog([command_payload(), command_payload()])
        assert any(issue.code == "invalid_value" for issue in report.issues)


class TestArgumentValue:
    @pytest.mark.parametrize(
        ("kind", "value"),
        [
            (ArgumentKind.STRING, "x"),
            (ArgumentKind.NUMBER, 3),
            (ArgumentKind.NUMBER, 1.5),
            (ArgumentKind.BOOLEAN, True),
            (ArgumentKind.ENTITY, "note:x"),
            (ArgumentKind.STRING, None),
        ],
    )
    def test_valid(self, kind: ArgumentKind, value: object) -> None:
        assert validate_argument_value(kind, value).ok

    @pytest.mark.parametrize(
        ("kind", "value"),
        [
            (ArgumentKind.STRING, 3),
            (ArgumentKind.NUMBER, "3"),
            (ArgumentKind.BOOLEAN, 1),
            (ArgumentKind.ENTITY, "nocolon"),
        ],
    )
    def test_invalid(self, kind: ArgumentKind, value: object) -> None:
        assert not validate_argument_value(kind, value).ok

    def test_invalid_kind(self) -> None:
        assert validate_argument_value("mystery", 1).issues[0].code == "invalid_value"


class TestCenterSnapshot:
    def snapshot(self) -> dict[str, object]:
        return {
            "platform": "linux",
            "commands": [command_payload()],
            "macros": [macro_payload()],
            "history": {
                "limit": 10,
                "records": [{"sequence": 1, "command_id": "note.create"}],
            },
        }

    def test_valid(self) -> None:
        assert validate_center_snapshot(self.snapshot()).ok

    def test_non_mapping(self) -> None:
        assert validate_center_snapshot([]).issues[0].code == "invalid_type"

    def test_missing_sections(self) -> None:
        report = validate_center_snapshot({})
        missing = [issue.path for issue in report.issues if issue.code == "missing_field"]
        assert missing == ["snapshot.commands", "snapshot.macros", "snapshot.history"]

    def test_invalid_platform(self) -> None:
        payload = self.snapshot()
        payload["platform"] = "amiga"
        issues = validate_center_snapshot(payload).issues
        assert any(issue.code == "invalid_platform" for issue in issues)

    def test_nested_sections_validated(self) -> None:
        payload = self.snapshot()
        payload["commands"] = [{"id": "Bad", "title": ""}]
        assert not validate_center_snapshot(payload).ok
