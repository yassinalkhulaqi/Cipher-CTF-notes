"""Tests for the capture inbox service orchestration."""

from __future__ import annotations

import pytest

from redscribe.v6.capture_inbox.service import (
    CaptureInboxError,
    CaptureInboxService,
    create_service,
    template_section,
)
from redscribe.v6.capture_inbox.types import (
    MAX_BATCH,
    CaptureKind,
    NoteTemplate,
    TemplateSection,
    TriageAction,
    TriageState,
)

SHA256 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


@pytest.fixture
def service() -> CaptureInboxService:
    return create_service()


class TestCapture:
    def test_capture_mixed_text(self, service: CaptureInboxService) -> None:
        result = service.capture("https://example.com and 10.0.0.1\nhello note")
        assert [entry.kind for entry in result.entries] == [
            CaptureKind.URL,
            CaptureKind.NOTE,
            CaptureKind.IP,
        ]
        assert len(result.stored) == 3
        assert service.stats().total == 3
        item = service.items().items[0]
        assert item.source == "manual"
        assert item.fingerprint

    def test_capture_tags_and_source(self, service: CaptureInboxService) -> None:
        result = service.capture("hello", source="clipboard", tags=("Web", "web"))
        item = service.require(result.stored[0].item_id)
        assert item.source == "clipboard"
        assert item.tags == ("web",)

    def test_capture_duplicate(self, service: CaptureInboxService) -> None:
        service.capture("https://example.com")
        duplicate = service.capture("https://EXAMPLE.com:443/")
        assert duplicate.duplicate_count == 1
        assert service.stats().total == 1
        assert service.stats().duplicates == 1
        records = service.duplicates()
        assert len(records) == 1
        assert records[0].original_id == "cap-000001"

    def test_capture_validation(self, service: CaptureInboxService) -> None:
        with pytest.raises(CaptureInboxError):
            service.capture("   ")
        with pytest.raises(CaptureInboxError):
            service.capture("hello", tags=("bad tag",))
        with pytest.raises(CaptureInboxError):
            service.capture(5)  # type: ignore[arg-type]

    def test_capture_many(self, service: CaptureInboxService) -> None:
        results = service.capture_many(["one", "two"])
        assert [result.stored[0].kind for result in results] == [
            CaptureKind.NOTE,
            CaptureKind.NOTE,
        ]
        assert service.capture_many([]) == ()
        with pytest.raises(CaptureInboxError, match="batch"):
            service.capture_many(["x"] * (MAX_BATCH + 1))

    def test_preview_and_classify(self, service: CaptureInboxService) -> None:
        before = service.stats().total
        candidates = service.preview("flag{hi}\nhttps://x")
        assert [candidate.kind for candidate in candidates] == [
            CaptureKind.FLAG,
            CaptureKind.URL,
        ]
        assert service.stats().total == before
        assert service.classify("d41d8cd98f00b204e9800998ecf8427e").kind is CaptureKind.HASH
        with pytest.raises(CaptureInboxError):
            service.preview("")
        with pytest.raises(CaptureInboxError):
            service.classify(5)  # type: ignore[arg-type]


class TestItemListing:
    def _populate(self, service: CaptureInboxService) -> None:
        service.capture("https://example.com")
        service.capture("plain note")
        service.capture(SHA256)

    def test_sort_orders(self, service: CaptureInboxService) -> None:
        self._populate(service)
        recent = service.items(sort="recent").items
        assert [item.kind for item in recent] == [
            CaptureKind.HASH,
            CaptureKind.NOTE,
            CaptureKind.URL,
        ]
        oldest = service.items(sort="oldest").items
        assert [item.kind for item in oldest] == [
            CaptureKind.URL,
            CaptureKind.NOTE,
            CaptureKind.HASH,
        ]
        by_kind = service.items(sort="kind").items
        assert [item.kind for item in by_kind] == [
            CaptureKind.URL,
            CaptureKind.HASH,
            CaptureKind.NOTE,
        ]
        assert len(service.items(sort="state").items) == 3

    def test_filters_and_pagination(self, service: CaptureInboxService) -> None:
        self._populate(service)
        page = service.items(per_page=2)
        assert page.total == 3
        assert page.pages == 2
        assert len(page.items) == 2
        assert page.has_next is True
        second = service.items(per_page=2, page=2)
        assert len(second.items) == 1
        assert second.has_next is False
        assert len(service.items(kind="note").items) == 1
        assert len(service.items(state="new").items) == 3
        service.accept(service.items(kind="url").items[0].id)
        assert len(service.items(state=TriageState.ACCEPTED).items) == 1
        assert len(service.items(kind="url", state="new").items) == 0

    def test_invalid_listing_parameters(self, service: CaptureInboxService) -> None:
        with pytest.raises(CaptureInboxError):
            service.items(page=0)
        with pytest.raises(CaptureInboxError):
            service.items(per_page=0)
        with pytest.raises(CaptureInboxError):
            service.items(per_page=10_000)
        with pytest.raises(CaptureInboxError):
            service.items(sort="sideways")
        with pytest.raises(ValueError):
            service.items(kind="banner")
        with pytest.raises(ValueError):
            service.items(state="lost")

    def test_get_and_require(self, service: CaptureInboxService) -> None:
        service.capture("hello")
        assert service.get("cap-000001") is not None
        assert service.get("cap-999999") is None
        with pytest.raises(CaptureInboxError, match="Unknown item"):
            service.require("cap-999999")


class TestTriage:
    def test_full_lifecycle(self, service: CaptureInboxService) -> None:
        service.capture("hello")
        accepted = service.accept("cap-000001")
        assert accepted.ok is True
        assert accepted.to_state is TriageState.ACCEPTED
        assert accepted.audit is not None
        converted = service.convert("cap-000001")
        assert converted.draft.title == "hello"
        assert converted.item.state is TriageState.CONVERTED
        refused = service.accept("cap-000001")
        assert refused.ok is False
        assert refused.code == "terminal_state"

    def test_reject_requires_reason(self, service: CaptureInboxService) -> None:
        service.capture("hello")
        refused = service.triage("cap-000001", "reject")
        assert refused.ok is False
        assert refused.code == "reason_required"
        rejected = service.reject("cap-000001", "not relevant")
        assert rejected.ok is True
        assert rejected.to_state is TriageState.REJECTED
        reopened = service.reopen("cap-000001")
        assert reopened.to_state is TriageState.NEW

    def test_snooze_and_wake(self, service: CaptureInboxService) -> None:
        service.capture("hello")
        snoozed = service.snooze("cap-000001", "later")
        assert snoozed.to_state is TriageState.SNOOZED
        assert service.require("cap-000001").snooze_count == 1
        woken = service.wake("cap-000001")
        assert woken.to_state is TriageState.NEW

    def test_invalid_transition(self, service: CaptureInboxService) -> None:
        service.capture("hello")
        refused = service.triage("cap-000001", "convert")
        assert refused.ok is False
        assert refused.code == "invalid_transition"

    def test_unknown_item_outcome(self, service: CaptureInboxService) -> None:
        outcome = service.triage("cap-000042", "accept")
        assert outcome.ok is False
        assert outcome.code == "unknown_item"

    def test_triage_validation(self, service: CaptureInboxService) -> None:
        with pytest.raises(CaptureInboxError):
            service.triage("", "accept")
        with pytest.raises(CaptureInboxError):
            service.triage("cap-000001", "accept", reason="x" * 500)
        with pytest.raises(ValueError):
            service.triage("cap-000001", "archive")

    def test_convert_with_explicit_template(self, service: CaptureInboxService) -> None:
        service.capture(SHA256)
        service.accept("cap-000001")
        converted = service.convert("cap-000001", template_id="hash.note")
        assert converted.draft.template_id == "hash.note"
        assert converted.audit.to_state is TriageState.CONVERTED

    def test_convert_failures(self, service: CaptureInboxService) -> None:
        service.capture("hello")
        service.accept("cap-000001")
        with pytest.raises(CaptureInboxError, match="Unknown template"):
            service.convert("cap-000001", template_id="missing.template")
        with pytest.raises(CaptureInboxError):
            service.convert("cap-000042")
        service.convert("cap-000001")

    def test_expand_preview(self, service: CaptureInboxService) -> None:
        service.capture("https://example.com")
        result = service.expand("cap-000001")
        assert result.ok is True
        assert service.require("cap-000001").state is TriageState.NEW
        missing = service.expand("cap-000042")
        assert missing.ok is False
        assert missing.issues[0].code == "unknown_item"
        unknown_template = service.expand("cap-000001", template_id="nope.note")
        assert unknown_template.issues[0].code == "unknown_template"

    def test_batch_triage(self, service: CaptureInboxService) -> None:
        service.capture("one")
        service.capture("two")
        ids = service.store.ids()
        result = service.batch_triage(ids, TriageAction.ACCEPT)
        assert result.ok is True
        assert len(result.applied) == 2
        again = service.batch_triage(ids, "accept")
        assert len(again.skipped) == 2
        assert service.stats().audit_head >= 1
        assert service.store.audit.by_action("batch")

    def test_batch_triage_validation(self, service: CaptureInboxService) -> None:
        empty = service.batch_triage((), "accept")
        assert empty.issues[0].code == "batch_empty"
        assert empty.outcomes == ()
        duplicate = service.batch_triage(("cap-000001", "cap-000001"), "accept")
        assert duplicate.issues
        unknown = service.batch_triage(("cap-000042",), "accept")
        assert unknown.outcomes[0].code == "unknown_item"


class TestTemplates:
    def test_catalog(self, service: CaptureInboxService) -> None:
        assert len(service.templates()) == 7
        assert service.template("url.note") is not None
        assert service.template("missing") is None

    def test_register(self, service: CaptureInboxService) -> None:
        custom = NoteTemplate(
            id="custom.note",
            name="Custom",
            kind=CaptureKind.NOTE,
            title="{preview}",
            tags=("capture",),
            sections=(TemplateSection("Text", "text"),),
        )
        assert service.register_template(custom) is custom
        assert service.template("custom.note") is not None
        with pytest.raises(CaptureInboxError, match="already registered"):
            service.register_template(custom)
        replaced = NoteTemplate(
            id="custom.note",
            name="Replaced",
            kind=None,
            title="{preview}",
            tags=("capture",),
            sections=(TemplateSection("Text", "text"),),
        )
        assert service.register_template(replaced, replace=True).name == "Replaced"

    def test_register_rejects_invalid(self, service: CaptureInboxService) -> None:
        with pytest.raises(CaptureInboxError, match="NoteTemplate"):
            service.register_template("nope")  # type: ignore[arg-type]
        with pytest.raises(CaptureInboxError, match="Unknown placeholder"):
            service.register_template(
                NoteTemplate(
                    id="bad.note",
                    name="Bad",
                    kind=None,
                    title="{mystery}",
                    sections=(TemplateSection("Text", "text"),),
                )
            )

    def test_template_section_helper(self) -> None:
        section = template_section("Label", "field", required=True)
        assert section.required is True
        with pytest.raises(ValueError):
            template_section("", "field")


class TestStatsAuditAndSnapshot:
    def test_stats(self, service: CaptureInboxService) -> None:
        service.capture("https://example.com\nhello")
        service.accept("cap-000001")
        stats = service.stats()
        assert stats.total == 2
        assert stats.by_state == {"accepted": 1, "new": 1}
        assert stats.by_kind == {"note": 1, "url": 1}
        assert stats.pending == 2
        assert stats.converted == 0
        rendered = stats.as_dict()
        assert rendered["audit_head"] == stats.audit_head

    def test_audit_entries(self, service: CaptureInboxService) -> None:
        service.capture("one")
        service.capture("two")
        service.accept("cap-000001")
        entries = service.audit_entries()
        assert len(entries) == 3
        assert service.audit_entries(since=1)[0].sequence == 2
        assert service.audit_entries(limit=1)[0].sequence == 1
        assert service.audit_entries(item_id="cap-000001")[-1].action.value == "triaged"
        with pytest.raises(CaptureInboxError):
            service.audit_entries(since=-1)
        with pytest.raises(CaptureInboxError):
            service.audit_entries(limit=0)

    def test_duplicates_filters(self, service: CaptureInboxService) -> None:
        service.capture("hello")
        service.capture("hello")
        assert len(service.duplicates("cap-000001")) == 1
        assert service.duplicate_counts() == {"cap-000001": 1}
        with pytest.raises(CaptureInboxError):
            service.duplicates("cap-000002")
        with pytest.raises(CaptureInboxError):
            service.duplicates("cap-000042")

    def test_validate_and_health(self, service: CaptureInboxService) -> None:
        service.capture("hello")
        assert service.validate().ok is True
        health = service.health_report()
        assert health["status"] == "ok"
        assert health["items"] == 1
        assert health["templates"] == 7
        assert health["issues"] == []

    def test_snapshot_restore(self, service: CaptureInboxService) -> None:
        service.capture("https://example.com\nhello")
        service.accept("cap-000001")
        snapshot = service.snapshot()
        restored = CaptureInboxService()
        restored.restore(snapshot)
        assert restored.store.ids() == service.store.ids()
        assert restored.stats().by_state == service.stats().by_state
        assert restored.templates() == service.templates()
        with pytest.raises(CaptureInboxError):
            restored.restore("nope")  # type: ignore[arg-type]
        with pytest.raises(CaptureInboxError, match="store"):
            restored.restore({"version": "6.0"})
        with pytest.raises(CaptureInboxError, match="templates"):
            restored.restore({**snapshot, "templates": "nope"})

    def test_reset(self, service: CaptureInboxService) -> None:
        service.capture("hello")
        service.register_template(
            NoteTemplate(
                id="custom.note",
                name="Custom",
                kind=None,
                title="{preview}",
                sections=(TemplateSection("Text", "text"),),
            )
        )
        service.reset()
        assert service.stats().total == 0
        assert len(service.templates()) == 7
