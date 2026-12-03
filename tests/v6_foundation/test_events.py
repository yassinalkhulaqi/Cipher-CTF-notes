"""Tests for the deterministic v6 event bus."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest

from redscribe.v6.foundation.events import (
    AppendRequest,
    EventBus,
    EventBusError,
    EventHandler,
    HandlerFailure,
    checksum_records,
    digest_records,
    merge_records,
    topic_matches,
)
from redscribe.v6.foundation.types import (
    EntityId,
    EntityKind,
    EventCursor,
    EventDigest,
    EventKind,
    EventRecord,
    Severity,
)
from redscribe.v6.foundation.validation import RedactionRule


def append_sample(bus: EventBus) -> tuple[EventRecord, EventRecord, EventRecord]:
    first = bus.append("domain", "entity.created", entity=EntityId("n1"), fields={"title": "A"})
    second = bus.append(
        "command",
        "command.executed",
        severity="success",
        fields={"command": "health"},
    )
    third = bus.append(
        "security",
        "security.denied",
        severity="error",
        entity=EntityId("u1", EntityKind.USER),
        fields={"password": "hunter2"},
    )
    return first, second, third


class TestTopicMatching:
    @pytest.mark.parametrize(
        ("pattern", "topic", "expected"),
        [
            ("entity.created", "entity.created", True),
            ("entity.*", "entity.created", True),
            ("entity.*", "entity", True),
            ("entity.*", "entity.created.deep", True),
            ("entity.*", "vault.put", False),
            ("entity", "entity.created", False),
            ("*", "anything.goes", True),
        ],
    )
    def test_topic_matches(self, pattern: str, topic: str, expected: bool) -> None:
        assert topic_matches(pattern, topic) is expected

    def test_invalid_pattern(self) -> None:
        with pytest.raises(ValueError, match="Invalid topic"):
            topic_matches("bad*pattern", "entity.created")


class TestEventHandler:
    def test_defaults(self) -> None:
        handler = EventHandler("observer")
        assert handler.topic_pattern == "*"
        assert handler.kinds == ()
        assert handler.minimum_severity is Severity.INFO
        assert handler.callback is None

    @pytest.mark.parametrize("name", ["", "   ", "x" * 129])
    def test_invalid_name(self, name: str) -> None:
        with pytest.raises(ValueError, match="Handler name"):
            EventHandler(name)

    def test_pattern_normalization(self) -> None:
        assert EventHandler("a", "Entity/*").topic_pattern == "entity.*"
        assert EventHandler("b", " ENTITY.CREATED ").topic_pattern == "entity.created"

    def test_for_kind(self) -> None:
        seen: list[int] = []
        handler = EventHandler.for_kind(
            "kinds",
            "storage",
            lambda record: seen.append(record.sequence),
        )
        assert handler.kinds == (EventKind.STORAGE,)
        handler.receive(EventRecord(1, EventKind.STORAGE, "vault.put", Severity.INFO))
        assert seen == [1]

    def test_duplicate_kinds_rejected(self) -> None:
        with pytest.raises(ValueError, match="unique"):
            EventHandler("dup", kinds=(EventKind.DOMAIN, "domain"))

    def test_matches_filters(self) -> None:
        record = EventRecord(4, EventKind.DOMAIN, "entity.created", Severity.WARNING)
        assert EventHandler("all").matches(record)
        assert EventHandler("topic", "entity.*").matches(record)
        assert not EventHandler("topic", "vault.*").matches(record)
        assert EventHandler("kind", kinds=("domain",)).matches(record)
        assert not EventHandler("kind", kinds=("audit",)).matches(record)
        assert EventHandler("sev", minimum_severity="warning").matches(record)
        assert not EventHandler("sev", minimum_severity="error").matches(record)

    def test_receive_without_callback(self) -> None:
        handler = EventHandler("noop")
        assert handler.receive(EventRecord(1, "system", "boot", "info")) is None

    def test_as_dict(self) -> None:
        handler = EventHandler("h", "entity.*", ("domain",), "warning")
        payload = handler.as_dict()
        assert payload["topic_pattern"] == "entity.*"
        assert payload["kinds"] == ["domain"]
        assert payload["minimum_severity"] == "warning"
        assert payload["has_callback"] is False


class TestAppendRequest:
    def test_from_mapping(self) -> None:
        request = AppendRequest.from_mapping(
            {
                "kind": "audit",
                "topic": "User/Login",
                "severity": "warning",
                "entity": "user:u1",
                "fields": {"ip": "127.0.0.1"},
            }
        )
        assert request.kind is EventKind.AUDIT
        assert request.topic == "user.login"
        assert request.severity is Severity.WARNING
        assert request.entity == "user:u1"
        assert request.fields == {"ip": "127.0.0.1"}

    @pytest.mark.parametrize(
        "payload",
        [
            {},
            {"kind": "domain"},
            {"kind": "domain", "topic": "a.b"},
            {"kind": "domain", "topic": "a.b", "severity": "loud"},
            {"kind": "domain", "topic": "bad!", "severity": "info"},
        ],
    )
    def test_invalid_mapping(self, payload: dict[str, Any]) -> None:
        with pytest.raises(EventBusError):
            AppendRequest.from_mapping(payload)


class TestEventBusAppendAndQuery:
    def test_empty_bus(self) -> None:
        bus = EventBus()
        assert len(bus) == 0
        assert bus.sequence == 0
        assert bus.records() == ()
        assert bus.last() is None
        assert bus.get(1) is None

    def test_append_increments_sequence(self) -> None:
        bus = EventBus()
        first, second, third = append_sample(bus)
        assert (first.sequence, second.sequence, third.sequence) == (1, 2, 3)
        assert bus.sequence == 3
        assert bus.last() is third
        assert bus.get(2) is second

    @pytest.mark.parametrize(
        ("kind", "topic", "severity", "fields"),
        [
            ("nope", "a.b", "info", {}),
            ("domain", "a.b", "loud", {}),
            ("domain", "bad!", "info", {}),
            ("domain", "a.b", "info", {1: "x"}),
        ],
    )
    def test_append_validates(
        self,
        kind: str,
        topic: str,
        severity: str,
        fields: Mapping[Any, Any],
    ) -> None:
        bus = EventBus()
        with pytest.raises(EventBusError):
            bus.append(kind, topic, severity=severity, fields=fields)
        assert len(bus) == 0

    def test_query_default_page(self) -> None:
        bus = EventBus()
        append_sample(bus)
        assert tuple(record.sequence for record in bus.query()) == (1, 2, 3)

    def test_query_cursor_and_severity(self) -> None:
        bus = EventBus()
        append_sample(bus)
        cursor = EventCursor(sequence=1, limit=1, severity="warning")
        assert tuple(record.sequence for record in bus.query(cursor)) == (3,)
        assert tuple(record.sequence for record in bus.query(cursor.advanced(3))) == ()

    def test_since(self) -> None:
        bus = EventBus()
        append_sample(bus)
        assert tuple(record.sequence for record in bus.since(1)) == (2, 3)
        assert tuple(record.sequence for record in bus.since(0, limit=2)) == (1, 2)
        assert bus.since(99) == ()

    def test_by_kind(self) -> None:
        bus = EventBus()
        append_sample(bus)
        assert tuple(record.sequence for record in bus.by_kind("domain")) == (1,)
        assert bus.by_kind("system") == ()
        with pytest.raises(ValueError, match="Unknown event kind"):
            bus.by_kind("network")

    def test_by_severity(self) -> None:
        bus = EventBus()
        append_sample(bus)
        assert tuple(record.sequence for record in bus.by_severity("warning")) == (3,)
        assert tuple(record.sequence for record in bus.by_severity("error")) == (3,)
        assert len(bus.by_severity("info")) == 3

    def test_by_topic(self) -> None:
        bus = EventBus()
        append_sample(bus)
        assert tuple(record.sequence for record in bus.by_topic("entity.*")) == (1,)
        assert tuple(record.sequence for record in bus.by_topic("command.executed")) == (2,)
        assert bus.by_topic("entity.created")[0].sequence == 1
        assert bus.by_topic("vault.*") == ()

    def test_by_entity(self) -> None:
        bus = EventBus()
        append_sample(bus)
        assert tuple(record.sequence for record in bus.by_entity(EntityId("n1"))) == (1,)
        assert tuple(record.sequence for record in bus.by_entity("user:u1")) == (3,)

    def test_get_binary_search(self) -> None:
        bus = EventBus()
        append_sample(bus)
        assert bus.get(1) is not None
        assert bus.get(3) is not None
        assert bus.get(4) is None

    def test_append_request(self) -> None:
        bus = EventBus()
        request = AppendRequest.from_mapping(
            {"kind": "system", "topic": "boot", "severity": "info"}
        )
        record = bus.append_request(request)
        assert record.topic == "boot"
        assert record.sequence == 1


class TestEventBusRedaction:
    def test_redact_masks_sensitive_fields(self) -> None:
        bus = EventBus()
        _, _, third = append_sample(bus)
        redacted = bus.redact(third)
        assert redacted.fields["password"] == "[REDACTED]"
        assert third.fields["password"] == "hunter2"
        assert redacted.sequence == third.sequence
        assert redacted.revision == third.revision

    def test_redact_masks_token_values(self) -> None:
        bus = EventBus()
        record = bus.append(
            "security",
            "token.issued",
            fields={"note": "Bearer abcdef", "count": 3},
        )
        redacted = bus.redact(record)
        assert redacted.fields["note"] == "[REDACTED]"
        assert redacted.fields["count"] == 3

    def test_custom_rule(self) -> None:
        bus = EventBus()
        record = bus.append("domain", "entity.created", fields={"codename": "orchid"})
        rule = RedactionRule(field_pattern="codename", replacement="***")
        assert bus.redact(record, (rule,)).fields["codename"] == "***"

    def test_redacted_records_are_a_view(self) -> None:
        bus = EventBus()
        append_sample(bus)
        view = bus.redacted_records()
        assert view[2].fields["password"] == "[REDACTED]"
        assert bus.records()[2].fields["password"] == "hunter2"


class TestEventBusReplayAndCompaction:
    def test_replay(self) -> None:
        bus = EventBus()
        original = append_sample(bus)
        new_bus = EventBus()
        assert new_bus.replay(original) == 3
        assert new_bus.sequence == 3
        assert new_bus.records() == original

    def test_replay_rejects_non_monotonic(self) -> None:
        bus = EventBus()
        records = (
            EventRecord(2, "domain", "a.b", "info"),
            EventRecord(1, "domain", "a.b", "info"),
        )
        with pytest.raises(EventBusError, match="strictly increasing"):
            bus.replay(records)

    def test_replay_empty_resets(self) -> None:
        bus = EventBus()
        append_sample(bus)
        assert bus.replay(()) == 0
        assert bus.sequence == 0

    def test_compact_keeps_newest_per_topic(self) -> None:
        bus = EventBus()
        for index in range(4):
            bus.append("domain", "entity.updated", fields={"i": index})
        for index in range(2):
            bus.append("storage", "vault.put", fields={"i": index})
        assert bus.compact(per_topic=2) == 2
        assert len(bus) == 4
        assert tuple(record.sequence for record in bus.by_topic("entity.updated")) == (3, 4)
        assert tuple(record.sequence for record in bus.by_topic("vault.put")) == (5, 6)

    def test_compact_invalid(self) -> None:
        bus = EventBus()
        with pytest.raises(EventBusError, match="positive"):
            bus.compact(0)


class TestEventBusDigest:
    def test_empty_digest(self) -> None:
        digest = EventBus().digest()
        assert digest.count == 0
        assert digest.by_kind == {}
        assert digest.checksum == compute_empty_checksum()

    def test_digest_counts(self) -> None:
        bus = EventBus()
        append_sample(bus)
        digest = bus.digest()
        assert digest.count == 3
        assert digest.by_kind == {"command": 1, "domain": 1, "security": 1}
        assert digest.by_severity == {"error": 1, "info": 1, "success": 1}
        assert digest.first_sequence == 1
        assert digest.last_sequence == 3

    def test_digest_is_deterministic(self) -> None:
        left = EventBus()
        right = EventBus()
        append_sample(left)
        append_sample(right)
        assert left.digest().checksum == right.digest().checksum

    def test_digest_subset(self) -> None:
        bus = EventBus()
        records = append_sample(bus)
        assert bus.digest([records[0]]).count == 1


class TestEventBusHandlers:
    def test_subscribe_and_handlers(self) -> None:
        bus = EventBus()
        seen: list[int] = []
        bus.subscribe(EventHandler("z", "entity.*", callback=lambda r: seen.append(r.sequence)))
        bus.subscribe(EventHandler("a", callback=lambda r: seen.append(-r.sequence)))
        assert tuple(handler.name for handler in bus.handlers()) == ("a", "z")
        assert tuple(handler.name for handler in bus.handlers("entity.*")) == ("a", "z")
        bus.append("domain", "entity.created")
        assert sorted(seen) == [-1, 1]

    def test_unsubscribe(self) -> None:
        bus = EventBus()
        bus.subscribe(EventHandler("temp"))
        assert bus.unsubscribe("temp")
        assert not bus.unsubscribe("temp")
        assert bus.handlers() == ()

    def test_subscribe_replaces_same_name(self) -> None:
        bus = EventBus()
        bus.subscribe(EventHandler("same", topic_pattern="entity.*"))
        bus.subscribe(EventHandler("same", topic_pattern="vault.*"))
        assert len(bus.handlers()) == 1
        assert bus.handlers()[0].topic_pattern == "vault.*"

    def test_subscribe_requires_handler(self) -> None:
        bus = EventBus()
        with pytest.raises(EventBusError, match="EventHandler"):
            bus.subscribe(lambda record: None)

    def test_handler_failure_is_captured(self) -> None:
        bus = EventBus()

        def explode(record: EventRecord) -> None:
            raise RuntimeError("boom")

        bus.subscribe(EventHandler("bad", callback=explode))
        bus.append("domain", "entity.created")
        failures = bus.failures()
        assert len(failures) == 1
        assert failures[0].error_type == "RuntimeError"
        assert failures[0].message == "boom"
        assert isinstance(failures[0], HandlerFailure)
        assert bus.records()

    def test_clear_failures(self) -> None:
        bus = EventBus()
        bus.subscribe(EventHandler("bad", callback=lambda r: 1 / 0))
        bus.append("domain", "entity.created")
        assert len(bus.failures()) == 1
        bus.clear_failures()
        assert bus.failures() == ()

    def test_clear_preserves_sequence(self) -> None:
        bus = EventBus()
        append_sample(bus)
        bus.clear()
        assert len(bus) == 0
        assert bus.sequence == 3
        assert bus.append("system", "boot").sequence == 4


class TestEventBusSnapshot:
    def test_snapshot_round_trip(self) -> None:
        bus = EventBus()
        append_sample(bus)
        snapshot = bus.snapshot()
        restored = EventBus()
        restored.restore(snapshot)
        assert restored.records() == bus.records()
        assert restored.sequence == bus.sequence

    @pytest.mark.parametrize(
        "payload",
        [
            {"records": "bad"},
            {"records": [1]},
            {"records": [{"sequence": 0, "kind": "domain", "topic": "a.b", "severity": "info"}]},
        ],
    )
    def test_restore_rejects_bad_payload(self, payload: dict[str, Any]) -> None:
        with pytest.raises(EventBusError):
            EventBus().restore(payload)

    def test_snapshot_includes_metadata(self) -> None:
        bus = EventBus()
        bus.subscribe(EventHandler("w", "entity.*"))
        append_sample(bus)
        payload = bus.snapshot()
        assert payload["sequence"] == 3
        assert len(payload["records"]) == 3
        assert payload["handlers"][0]["name"] == "w"


class TestEventHelpers:
    def test_digest_records(self) -> None:
        bus = EventBus()
        records = append_sample(bus)
        assert digest_records(records).count == 3

    def test_merge_records_sorts(self) -> None:
        bus = EventBus()
        first, second, _ = append_sample(bus)
        assert tuple(record.sequence for record in merge_records((second,), (first,))) == (1, 2)

    def test_checksum_records(self) -> None:
        bus = EventBus()
        records = append_sample(bus)
        assert checksum_records(records) == bus.digest().checksum
        assert checksum_records(()) == compute_empty_checksum()

    def test_empty_digest_type(self) -> None:
        assert isinstance(EventBus().digest(), EventDigest)


def compute_empty_checksum() -> str:
    """Return the deterministic checksum of an empty record list."""
    from redscribe.v6.foundation.validation import compute_checksum

    return compute_checksum([])
