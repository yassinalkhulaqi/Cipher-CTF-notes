"""Tests for immutable v6 foundation primitives."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from typing import Any

import pytest

from redscribe.v6.foundation.types import (
    MAX_FIELD_KEYS,
    MAX_ID_LENGTH,
    MAX_TOPIC_LENGTH,
    ApiEnvelope,
    ApiError,
    ApiMeta,
    Capability,
    EntityId,
    EntityKind,
    EntityLink,
    EntityRef,
    EventCursor,
    EventDigest,
    EventKind,
    EventRecord,
    Preference,
    SchemaVersion,
    Severity,
    ValidationIssue,
    ValueChange,
    as_sequence,
    canonical_json,
    canonical_topic,
    capability_set,
    parse_path,
    parse_version,
    render_value,
    require_mapping,
    require_sequence,
    severity_rank,
    validate_entity_id,
)


class TestEnums:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("domain", EventKind.DOMAIN),
            ("COMMAND", EventKind.COMMAND),
            (" preference ", EventKind.PREFERENCE),
            ("Storage", EventKind.STORAGE),
            ("security", EventKind.SECURITY),
            ("SYSTEM", EventKind.SYSTEM),
            ("audit", EventKind.AUDIT),
        ],
    )
    def test_event_kind_parsing(self, raw: str, expected: EventKind) -> None:
        assert EventKind.parse(raw) is expected
        assert EventKind.parse(expected) is expected
        assert expected.as_dict() == expected.value

    @pytest.mark.parametrize("raw", ["", "network", "notes", " domains"])
    def test_event_kind_rejects_unknown(self, raw: str) -> None:
        with pytest.raises(ValueError, match="Unknown event kind"):
            EventKind.parse(raw)

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("info", Severity.INFO),
            ("SUCCESS", Severity.SUCCESS),
            ("warning", Severity.WARNING),
            ("ERROR", Severity.ERROR),
        ],
    )
    def test_severity_parsing(self, raw: str, expected: Severity) -> None:
        assert Severity.parse(raw) is expected

    @pytest.mark.parametrize(
        ("member", "rank"),
        [
            (Severity.INFO, 0),
            (Severity.SUCCESS, 1),
            (Severity.WARNING, 2),
            (Severity.ERROR, 3),
        ],
    )
    def test_severity_rank(self, member: Severity, rank: int) -> None:
        assert member.rank == rank
        assert severity_rank(member.value) == rank

    def test_severity_dominates(self) -> None:
        assert Severity.ERROR.dominates("info")
        assert Severity.WARNING.dominates(Severity.WARNING)
        assert not Severity.INFO.dominates("error")
        assert Severity.SUCCESS.dominates("success")

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("note", EntityKind.NOTE),
            ("FINDING", EntityKind.FINDING),
            ("evidence", EntityKind.EVIDENCE),
            ("engagement", EntityKind.ENGAGEMENT),
            ("report", EntityKind.REPORT),
            ("playbook", EntityKind.PLAYBOOK),
            ("user", EntityKind.USER),
            ("tag", EntityKind.TAG),
            ("artifact", EntityKind.ARTIFACT),
        ],
    )
    def test_entity_kind_parsing(self, raw: str, expected: EntityKind) -> None:
        assert EntityKind.parse(raw) is expected

    def test_entity_kind_unknown(self) -> None:
        with pytest.raises(ValueError, match="Unknown entity kind"):
            EntityKind.parse("folder")

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("read", Capability.READ),
            ("WRITE", Capability.WRITE),
            ("export", Capability.EXPORT),
            ("vault", Capability.VAULT),
            ("automation", Capability.AUTOMATION),
            ("graph", Capability.GRAPH),
            ("admin", Capability.ADMIN),
        ],
    )
    def test_capability_parsing(self, raw: str, expected: Capability) -> None:
        assert Capability.parse(raw) is expected
        assert expected.as_dict() == expected.value

    @pytest.mark.parametrize(
        ("raw", "expected", "generation"),
        [("v7", SchemaVersion.V7, 7), ("7", SchemaVersion.V7, 7), (8, SchemaVersion.V8, 8)],
    )
    def test_version_parsing(self, raw: object, expected: SchemaVersion, generation: int) -> None:
        assert parse_version(raw) is expected
        assert expected.generation == generation
        assert expected.as_dict() == expected.value

    @pytest.mark.parametrize("raw", ["v6", "nine", 0, True])
    def test_version_rejects_unknown(self, raw: object) -> None:
        with pytest.raises(ValueError, match="Unknown schema version"):
            parse_version(raw)


class TestEntityId:
    @pytest.mark.parametrize("value", ["a", "n1", "finding-01", "note_2", "A.b-C_9"])
    def test_valid_values(self, value: str) -> None:
        entity_id = EntityId(value=value, kind=EntityKind.FINDING)
        assert entity_id.value == value
        assert str(entity_id) == f"finding:{value}"
        assert entity_id.kind is EntityKind.FINDING

    @pytest.mark.parametrize("value", ["", "with space", ":lead", "-lead", "a:b", "x" * 129])
    def test_invalid_values(self, value: str) -> None:
        with pytest.raises(ValueError):
            EntityId(value=value)

    def test_default_kind_and_coercion(self) -> None:
        assert EntityId("n1").kind is EntityKind.NOTE
        assert EntityId("n1", "finding").kind is EntityKind.FINDING

    def test_length_limit(self) -> None:
        assert len(EntityId("x" * MAX_ID_LENGTH).value) == MAX_ID_LENGTH

    def test_parse_wire_form(self) -> None:
        entity_id = EntityId.parse("evidence:ev-42")
        assert entity_id.value == "ev-42"
        assert entity_id.kind is EntityKind.EVIDENCE
        assert validate_entity_id(entity_id) is entity_id
        assert validate_entity_id("artifact:a1").kind is EntityKind.ARTIFACT

    @pytest.mark.parametrize("raw", ["n1", "", "bad:kind:n1", "note:", "other:n1"])
    def test_parse_rejects_malformed(self, raw: str) -> None:
        with pytest.raises(ValueError):
            validate_entity_id(raw)

    def test_with_kind_and_is_kind(self) -> None:
        entity_id = EntityId("x1")
        changed = entity_id.with_kind("report")
        assert changed.kind is EntityKind.REPORT
        assert entity_id.kind is EntityKind.NOTE
        assert changed.is_kind(EntityKind.REPORT)
        assert not changed.is_kind("note")

    def test_as_dict(self) -> None:
        assert EntityId("a1", EntityKind.TAG).as_dict() == {
            "value": "a1",
            "kind": "tag",
            "ref": "tag:a1",
        }

    def test_frozen_and_slotted(self) -> None:
        entity_id = EntityId("n1")
        with pytest.raises(FrozenInstanceError):
            entity_id.value = "n2"
        assert not hasattr(entity_id, "__dict__")


class TestEntityRef:
    def test_of_and_properties(self) -> None:
        ref = EntityRef.of("finding", "f1", "SQL injection")
        assert ref.id == EntityId("f1", EntityKind.FINDING)
        assert ref.value == "f1"
        assert ref.entity_id.kind is EntityKind.FINDING
        assert ref.kind is EntityKind.FINDING
        assert str(ref) == "finding:f1"

    def test_kind_defaults_from_identifier(self) -> None:
        ref = EntityRef(id=EntityId("n1", EntityKind.NOTE), title="Note")
        assert ref.kind is EntityKind.NOTE

    def test_kind_mismatch_rejected(self) -> None:
        with pytest.raises(ValueError, match="kind must match"):
            EntityRef(id=EntityId("n1", EntityKind.NOTE), title="Note", kind=EntityKind.TAG)

    @pytest.mark.parametrize("title", ["", "   ", "x" * 257])
    def test_invalid_titles(self, title: str) -> None:
        with pytest.raises(ValueError):
            EntityRef(id=EntityId("n1"), title=title)

    def test_non_identifier_rejected(self) -> None:
        with pytest.raises(ValueError, match="must be an EntityId"):
            EntityRef(id="note:n1", title="Note")

    def test_renamed(self) -> None:
        ref = EntityRef.of("note", "n1", "Old")
        renamed = ref.renamed("New")
        assert renamed.title == "New"
        assert ref.title == "Old"

    def test_as_dict(self) -> None:
        assert EntityRef.of("note", "n1", "Note").as_dict() == {
            "id": "note:n1",
            "title": "Note",
            "kind": "note",
        }


class TestEntityLink:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("relates", "relates"),
            (" Related-To ", "related_to"),
            ("EVIDENCES", "evidences"),
            ("a--b", "a_b"),
        ],
    )
    def test_relation_normalization(self, raw: str, expected: str) -> None:
        link = EntityLink(EntityId("a1"), EntityId("b1"), raw)
        assert link.relation == expected

    @pytest.mark.parametrize("raw", ["", "bad relation!", "x" * 49])
    def test_invalid_relation(self, raw: str) -> None:
        with pytest.raises(ValueError, match="Invalid link relation"):
            EntityLink(EntityId("a1"), EntityId("b1"), raw)

    @pytest.mark.parametrize("weight", [-0.1, 1.1, float("nan"), True, "0.5"])
    def test_invalid_weight(self, weight: object) -> None:
        with pytest.raises(ValueError, match="Link weight"):
            EntityLink(EntityId("a1"), EntityId("b1"), "relates", weight)

    def test_endpoints_must_be_typed(self) -> None:
        with pytest.raises(ValueError, match="endpoints"):
            EntityLink("note:a1", EntityId("b1"))

    def test_key_and_reversed(self) -> None:
        link = EntityLink(EntityId("a1"), EntityId("b1"), "supersedes", 0.5)
        assert link.key == ("note:a1", "note:b1", "supersedes")
        assert link.reversed().key == ("note:b1", "note:a1", "supersedes")
        assert link.reversed().weight == 0.5

    def test_with_weight(self) -> None:
        link = EntityLink(EntityId("a1"), EntityId("b1"))
        changed = link.with_weight(0.25)
        assert changed.weight == 0.25
        assert link.weight == 1.0

    def test_self_link_detection(self) -> None:
        assert EntityLink(EntityId("a1"), EntityId("a1")).is_self_link
        assert not EntityLink(EntityId("a1"), EntityId("b1")).is_self_link

    def test_as_dict(self) -> None:
        link = EntityLink(EntityId("a1", EntityKind.FINDING), EntityId("b1"), "evidences", 1)
        assert link.as_dict() == {
            "source": "finding:a1",
            "target": "note:b1",
            "relation": "evidences",
            "weight": 1.0,
        }


class TestEventRecord:
    def make(self, **overrides: object) -> EventRecord:
        values: dict[str, object] = {
            "sequence": 3,
            "kind": "domain",
            "topic": "Entity/Created",
            "severity": "warning",
            "fields": {"title": "Note"},
        }
        values.update(overrides)
        return EventRecord(
            sequence=int(values["sequence"]),
            kind=values["kind"],
            topic=str(values["topic"]),
            severity=values["severity"],
            entity=values.get("entity"),
            fields=values.get("fields", {}),
            revision=int(values.get("revision", 1)),
        )

    def test_normalization(self) -> None:
        record = self.make()
        assert record.kind is EventKind.DOMAIN
        assert record.severity is Severity.WARNING
        assert record.topic == "entity.created"
        assert record.fields == {"title": "Note"}
        assert record.revision == 1

    @pytest.mark.parametrize("topic", ["entity.created", "Entity/Created", " entity   created "])
    def test_topic_canonicalization(self, topic: str) -> None:
        assert self.make(topic=topic).topic == "entity.created"

    @pytest.mark.parametrize(
        ("sequence", "revision", "fields"),
        [(-1, 1, {}), (1, 0, {}), (1, 1, None), (1, 1, {1: "x"})],
    )
    def test_invalid_construction(self, sequence: int, revision: int, fields: object) -> None:
        with pytest.raises(ValueError):
            self.make(sequence=sequence, revision=revision, fields=fields)

    def test_field_limit(self) -> None:
        with pytest.raises(ValueError, match="at most"):
            self.make(fields={f"k{i}": i for i in range(MAX_FIELD_KEYS + 1)})

    def test_with_fields_bumps_revision(self) -> None:
        original = self.make()
        changed = original.with_fields({"count": 2})
        assert changed.fields == {"title": "Note", "count": 2}
        assert changed.revision == original.revision + 1
        assert original.fields == {"title": "Note"}

    def test_with_severity(self) -> None:
        changed = self.make().with_severity("error")
        assert changed.severity is Severity.ERROR
        assert changed.revision == 2

    def test_at(self) -> None:
        record = self.make().at(99)
        assert record.sequence == 99
        assert record.revision == 1

    @pytest.mark.parametrize(
        ("pattern", "expected"),
        [
            ("entity.created", True),
            ("entity.*", True),
            ("entity", False),
            ("other.*", False),
            ("*", True),
        ],
    )
    def test_topic_matching(self, pattern: str, expected: bool) -> None:
        assert self.make().matches_topic(pattern) is expected

    def test_severity_matching(self) -> None:
        record = self.make()
        assert record.is_at_least("info")
        assert record.is_at_least("warning")
        assert not record.is_at_least("error")

    def test_checksum_is_stable_and_content_sensitive(self) -> None:
        record = self.make()
        assert record.checksum() == self.make().checksum()
        assert record.checksum() != self.make(sequence=4).checksum()
        assert len(record.checksum()) == 64

    def test_as_dict(self) -> None:
        payload = self.make(entity=EntityId("n1")).as_dict()
        assert payload["topic"] == "entity.created"
        assert payload["entity"] == "note:n1"
        assert payload["fields"] == {"title": "Note"}

    def test_default_entity_is_none(self) -> None:
        assert self.make().as_dict()["entity"] is None

    def test_fields_are_not_mutable_through_reference(self) -> None:
        source = {"title": "Note"}
        record = self.make(fields=source)
        source["title"] = "Changed"
        assert record.fields["title"] == "Note"


class TestEventCursor:
    def test_defaults(self) -> None:
        cursor = EventCursor()
        assert cursor.sequence == 0
        assert cursor.limit == 50
        assert cursor.severity is None

    @pytest.mark.parametrize("limit", [0, -1, 1001, True, "5"])
    def test_invalid_limit(self, limit: object) -> None:
        with pytest.raises(ValueError, match="limit"):
            EventCursor(limit=limit)

    @pytest.mark.parametrize("sequence", [-1, True, "0"])
    def test_invalid_sequence(self, sequence: object) -> None:
        with pytest.raises(ValueError, match="sequence"):
            EventCursor(sequence=sequence)

    def test_matches(self) -> None:
        record = EventRecord(5, EventKind.DOMAIN, "entity.created", Severity.WARNING)
        assert EventCursor().matches(record)
        assert not EventCursor(sequence=5).matches(record)
        assert EventCursor(severity="warning").matches(record)
        assert not EventCursor(severity="error").matches(record)

    def test_advanced_and_with_limit(self) -> None:
        cursor = EventCursor(sequence=2, limit=10)
        advanced = cursor.advanced(8)
        assert advanced.sequence == 8
        assert cursor.sequence == 2
        assert cursor.advanced(1).sequence == 2
        assert cursor.with_limit(5).limit == 5

    def test_severity_coercion(self) -> None:
        assert EventCursor(severity="error").severity is Severity.ERROR

    def test_as_dict(self) -> None:
        assert EventCursor(sequence=2, severity="info").as_dict() == {
            "sequence": 2,
            "limit": 50,
            "severity": "info",
        }


class TestEnvelopeTypes:
    def test_event_digest(self) -> None:
        digest = EventDigest(count=2, by_kind={"domain": 2}, checksum="abc")
        payload = digest.as_dict()
        assert payload["count"] == 2
        assert payload["by_kind"] == {"domain": 2}
        assert payload["checksum"] == "abc"

    def test_api_meta_bounds(self) -> None:
        with pytest.raises(ValueError, match="positive"):
            ApiMeta(page=0)
        with pytest.raises(ValueError, match="positive"):
            ApiMeta(per_page=0)
        with pytest.raises(ValueError, match="negative"):
            ApiMeta(total=-1)

    def test_api_meta_for_page(self) -> None:
        meta = ApiMeta.for_page("req-1", 2, 25, 80).with_etag("tag")
        assert meta.page == 2
        assert meta.per_page == 25
        assert meta.total == 80
        assert meta.etag == "tag"
        assert meta.as_dict()["request_id"] == "req-1"

    def test_api_envelope_renders_any_value(self) -> None:
        envelope = ApiEnvelope(
            data={"records": [EntityId("n1"), Severity.ERROR, 3]},
            meta=ApiMeta(request_id="req-9"),
        )
        payload = envelope.as_dict()
        assert payload["data"] == {
            "records": [
                {"value": "n1", "kind": "note", "ref": "note:n1"},
                "error",
                3,
            ]
        }
        assert payload["meta"]["request_id"] == "req-9"

    def test_api_error(self) -> None:
        error = ApiError("not_found", "Missing", {"id": "n1"})
        assert error.with_detail("field", "id").details == {"id": "n1", "field": "id"}
        assert error.as_dict() == {
            "code": "not_found",
            "message": "Missing",
            "details": {"id": "n1"},
        }

    @pytest.mark.parametrize(("code", "message"), [("", "x"), ("x", ""), ("", "")])
    def test_api_error_requires_code_and_message(self, code: str, message: str) -> None:
        with pytest.raises(ValueError, match="cannot be blank"):
            ApiError(code, message)

    def test_validation_issue(self) -> None:
        issue = ValidationIssue("bad_id", "Invalid id", "entity.id")
        assert issue.at("body.id").path == "body.id"
        assert issue.as_dict() == {
            "code": "bad_id",
            "message": "Invalid id",
            "path": "entity.id",
        }

    def test_value_change(self) -> None:
        same = ValueChange("theme", "dark", "dark")
        changed = ValueChange("theme", "dark", "light")
        assert not same.changed
        assert changed.changed
        assert changed.reversed().before == "light"
        assert changed.as_dict()["field"] == "theme"

    def test_value_change_nested(self) -> None:
        change = ValueChange("tags", ["a", "b"], ["b", "a"])
        assert change.changed
        assert not ValueChange("tags", ["a"], ["a"]).changed


class TestPreference:
    def test_defaults(self) -> None:
        preference = Preference()
        assert preference.as_dict() == {
            "theme": "dark",
            "density": "comfortable",
            "motion": "normal",
            "locale": "en",
            "reduced_motion": False,
        }

    @pytest.mark.parametrize(
        ("field_name", "value"),
        [
            ("theme", "neon"),
            ("density", "tight"),
            ("motion", "rapid"),
            ("locale", "zz"),
            ("reduced_motion", "yes"),
        ],
    )
    def test_invalid_values(self, field_name: str, value: object) -> None:
        with pytest.raises(ValueError, match=f"Invalid preference {field_name}|reduced_motion"):
            Preference.from_dict({field_name: value})

    def test_from_dict_normalizes_case(self) -> None:
        preference = Preference.from_dict({"theme": "LIGHT", "locale": "FR"})
        assert preference.theme == "light"
        assert preference.locale == "fr"

    def test_from_dict_rejects_unknown(self) -> None:
        with pytest.raises(ValueError, match="Unknown preference fields"):
            Preference.from_dict({"font": "serif"})

    def test_overrides_and_diff(self) -> None:
        preference = Preference()
        updated, changes = preference.overrides({"theme": "light", "density": "compact"})
        assert updated.theme == "light"
        assert preference.theme == "dark"
        assert tuple(change.field for change in changes) == ("theme", "density")
        assert all(change.changed for change in changes)

    def test_diff_against_self_is_empty(self) -> None:
        assert Preference().diff(Preference()) == ()

    def test_boolean_override(self) -> None:
        updated, changes = Preference().overrides({"reduced_motion": True})
        assert updated.reduced_motion
        assert changes[0].after is True


class TestHelpers:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("Note/Created", "note.created"),
            ("  Entity--Created  ", "entity--created"),
            ("a.b.c", "a.b.c"),
            ("A_B", "a_b"),
            ("entity.*", "entity.*"),
            ("*", "*"),
        ],
    )
    def test_canonical_topic(self, raw: str, expected: str) -> None:
        assert canonical_topic(raw) == expected

    @pytest.mark.parametrize(
        "raw",
        ["", "   ", "bad!", "a.!", "a" * (MAX_TOPIC_LENGTH + 1), "a.b.c.d.e.f.g.h.i"],
    )
    def test_invalid_topic(self, raw: str) -> None:
        with pytest.raises(ValueError):
            canonical_topic(raw)

    def test_canonical_json_is_order_independent(self) -> None:
        left = canonical_json({"b": 1, "a": [2, 3]})
        right = canonical_json({"a": [2, 3], "b": 1})
        assert left == right == '{"a":[2,3],"b":1}'

    def test_render_value(self) -> None:
        assert render_value((Severity.INFO, EntityId("n1"))) == [
            "info",
            {"value": "n1", "kind": "note", "ref": "note:n1"},
        ]

    def test_capability_set(self) -> None:
        result = capability_set(["read", Capability.WRITE, "read"])
        assert result == frozenset({Capability.READ, Capability.WRITE})

    def test_capability_set_invalid(self) -> None:
        with pytest.raises(ValueError, match="Unknown capability"):
            capability_set(["administrator"])

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [("a.b", "a.b"), (" a.b. ", "a.b"), (("a", "b"), "a.b"), (("", "b"), "b")],
    )
    def test_parse_path(self, raw: object, expected: str) -> None:
        assert parse_path(raw) == expected

    def test_as_sequence(self) -> None:
        assert as_sequence(None) == ()
        assert as_sequence([1, 2]) == (1, 2)

    def test_require_mapping(self) -> None:
        assert require_mapping({"a": 1}, "body") == {"a": 1}
        with pytest.raises(ValueError, match="must be a mapping"):
            require_mapping([1], "body")
        with pytest.raises(ValueError, match="keys must be strings"):
            require_mapping({1: "x"}, "body")

    def test_require_sequence(self) -> None:
        assert require_sequence([1, 2], "items") == [1, 2]
        for raw in ("abc", b"abc", 3):
            with pytest.raises(ValueError, match="must be a sequence"):
                require_sequence(raw, "items")

    def test_envelope_meta_default(self) -> None:
        envelope: ApiEnvelope[dict[str, Any]] = ApiEnvelope({"ok": True})
        assert envelope.meta.version == "6.0"
