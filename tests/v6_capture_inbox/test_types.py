"""Tests for the immutable capture inbox contracts."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from redscribe.v6.capture_inbox.types import (
    ApiEnvelope,
    ApiError,
    ApiMeta,
    AuditAction,
    BatchTriageResult,
    Candidate,
    CaptureItem,
    CaptureKind,
    CaptureResult,
    Classification,
    CodeSnippet,
    CredentialPair,
    DuplicateRecord,
    ExpansionResult,
    Fingerprint,
    FlagToken,
    HashAlgorithm,
    HashToken,
    InboxStats,
    IngestEntry,
    IpScope,
    IpToken,
    ItemPage,
    NoteDraft,
    NoteTemplate,
    ShapeScore,
    Span,
    TemplateSection,
    TransitionRule,
    TriageAction,
    TriageOutcome,
    TriageState,
    UrlParts,
    ValidationIssue,
    canonical_json,
    checksum_value,
    collapse_whitespace,
    count_by,
    dedupe_preserving_order,
    mask_secret,
    normalize_newlines,
    normalize_tag,
    normalize_tags,
    render_value,
    sha256_hex,
    short_digest,
    truncate_text,
)

SHA256_ABC = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


class TestEnums:
    def test_capture_kind_parse(self) -> None:
        assert CaptureKind.parse("URL") is CaptureKind.URL
        assert CaptureKind.parse(CaptureKind.FLAG) is CaptureKind.FLAG
        assert CaptureKind.parse(" ip ") is CaptureKind.IP
        with pytest.raises(ValueError, match="Unknown capture kind"):
            CaptureKind.parse("banner")

    def test_capture_kind_priority_is_stable(self) -> None:
        ordered = sorted(CaptureKind, key=lambda kind: kind.priority)
        assert ordered == [
            CaptureKind.FLAG,
            CaptureKind.URL,
            CaptureKind.HASH,
            CaptureKind.IP,
            CaptureKind.CODE,
            CaptureKind.CREDENTIAL,
            CaptureKind.NOTE,
        ]
        assert CaptureKind.NOTE.structured is False
        assert CaptureKind.URL.structured is True

    def test_hash_algorithm_lengths(self) -> None:
        assert HashAlgorithm.for_length(32) is HashAlgorithm.MD5
        assert HashAlgorithm.for_length(40) is HashAlgorithm.SHA1
        assert HashAlgorithm.for_length(64) is HashAlgorithm.SHA256
        assert HashAlgorithm.for_length(20) is None
        assert HashAlgorithm.parse("SHA-256") is HashAlgorithm.SHA256
        assert HashAlgorithm.MD5.length == 32

    def test_ip_scope(self) -> None:
        assert IpScope.parse("PUBLIC") is IpScope.PUBLIC
        assert IpScope.LINK_LOCAL.label == "Link local"
        with pytest.raises(ValueError):
            IpScope.parse("wan")

    def test_triage_state(self) -> None:
        assert TriageState.parse("Accepted") is TriageState.ACCEPTED
        assert TriageState.CONVERTED.terminal is True
        assert TriageState.SNOOZED.open is True
        assert TriageState.REJECTED.open is False

    def test_triage_action(self) -> None:
        assert TriageAction.parse("REJECT") is TriageAction.REJECT
        assert TriageAction.ACCEPT.shortcut == "a"
        assert TriageAction.CONVERT.label == "Convert"
        with pytest.raises(ValueError):
            TriageAction.parse("archive")

    def test_audit_action(self) -> None:
        assert AuditAction.parse("Captured") is AuditAction.CAPTURED
        assert AuditAction.TEMPLATE_REGISTERED.as_dict() == "template_registered"


class TestHelpers:
    def test_sha256_vector(self) -> None:
        assert sha256_hex("abc") == SHA256_ABC

    def test_canonical_json_sorts_and_compacts(self) -> None:
        assert canonical_json({"b": 1, "a": [2, 3]}) == '{"a":[2,3],"b":1}'
        assert canonical_json((CaptureKind.URL,)) == '["url"]'

    def test_render_value_handles_sets(self) -> None:
        assert render_value({"z", "a"}) == ["a", "z"]

    def test_checksum_value_is_stable(self) -> None:
        assert checksum_value({"a": 1}) == checksum_value({"a": 1})
        assert checksum_value({"a": 1}) != checksum_value({"a": 2})

    def test_short_digest(self) -> None:
        assert short_digest(SHA256_ABC) == SHA256_ABC[:12]
        with pytest.raises(ValueError):
            short_digest(SHA256_ABC, 0)

    def test_mask_secret(self) -> None:
        assert mask_secret("hunter2") == "h*****2"
        assert mask_secret("abc") == "***"
        assert mask_secret("") == ""
        assert "u" not in mask_secret("hunter2").replace("h", "").replace("2", "")

    def test_truncate_text(self) -> None:
        assert truncate_text("abcdef", 10) == "abcdef"
        assert truncate_text("abcdefghij", 6) == "abc..."
        assert truncate_text("abcdefghij", 2) == "ab"
        with pytest.raises(ValueError):
            truncate_text("x", 0)

    def test_text_normalizers(self) -> None:
        assert collapse_whitespace(" a \n b\t c ") == "a b c"
        assert normalize_newlines("a\r\nb\rc") == "a\nb\nc"

    def test_count_by_and_dedupe(self) -> None:
        assert count_by(["b", "a", "b"]) == {"a": 1, "b": 2}
        assert dedupe_preserving_order(["b", "a", "b", "c"]) == ("b", "a", "c")

    def test_tags(self) -> None:
        assert normalize_tag(" Web-Exploit ") == "web-exploit"
        assert normalize_tags(["b", "A", "b"]) == ("b", "a")
        with pytest.raises(ValueError, match="Invalid tag"):
            normalize_tag("bad tag")
        with pytest.raises(ValueError):
            normalize_tag("")


class TestSpansAndTokens:
    def test_span_operations(self) -> None:
        span = Span(2, 6)
        assert span.length == 4
        assert span.slice("abcdefgh") == "cdef"
        assert span.contains(Span(3, 5))
        assert span.overlaps(Span(5, 8))
        assert not span.overlaps(Span(6, 8))
        assert span.shift(2) == Span(4, 8)
        assert span.as_dict() == {"start": 2, "end": 6}
        with pytest.raises(ValueError):
            Span(3, 2)
        with pytest.raises(ValueError):
            Span(-1, 2)

    def test_url_parts(self) -> None:
        parts = UrlParts(raw="https://Example.com/x", scheme="HTTPS", host="Example.com", port=8443)
        assert parts.scheme == "https"
        assert parts.host == "example.com"
        assert parts.authority == "example.com:8443"
        assert parts.is_secure is True
        assert parts.as_dict()["port"] == "8443"
        with pytest.raises(ValueError):
            UrlParts(raw="", scheme="https", host="x")
        with pytest.raises(ValueError):
            UrlParts(raw="https://x", scheme="https", host="x", port=70000)

    def test_flag_token(self) -> None:
        token = FlagToken(raw="picoCTF{abc}", prefix="picoCTF", body="abc")
        assert token.canonical == "picoctf{abc}"
        assert token.known_prefix is True
        assert FlagToken(raw="acme{x}", prefix="acme", body="x").known_prefix is False
        assert token.as_dict()["valid"] is True
        with pytest.raises(ValueError, match="issue"):
            FlagToken(raw="flag{x}", prefix="flag", body="x", valid=False)

    def test_hash_token(self) -> None:
        token = HashToken(raw="A" * 32, algorithm=HashAlgorithm.MD5, value="A" * 32)
        assert token.value == "a" * 32
        assert token.short == "a" * 12
        with pytest.raises(ValueError):
            HashToken(raw="abc", algorithm=HashAlgorithm.SHA256, value="abc")

    def test_ip_token(self) -> None:
        token = IpToken(raw="127.0.0.1", address="127.0.0.1", version=4, scope=IpScope.LOOPBACK)
        assert token.is_private is True
        assert token.as_dict()["scope"] == "loopback"
        public = IpToken(raw="8.8.8.8", address="8.8.8.8", version=4, scope=IpScope.PUBLIC)
        assert public.is_private is False
        with pytest.raises(ValueError):
            IpToken(raw="x", address="x", version=4, scope=IpScope.PUBLIC)
        with pytest.raises(ValueError):
            IpToken(raw="1.1.1.1", address="1.1.1.1", version=6, scope=IpScope.PUBLIC)

    def test_code_snippet(self) -> None:
        snippet = CodeSnippet(raw="\n  x = 1\n", language="PY", line_count=1)
        assert snippet.language == "py"
        assert snippet.first_line == "  x = 1"
        with pytest.raises(ValueError):
            CodeSnippet(raw="x", language="c#", line_count=1)

    def test_credential_pair_never_exposes_secret(self) -> None:
        pair = CredentialPair(raw="admin:hunter2", identity="admin", secret="hunter2")
        assert pair.reveal() == "hunter2"
        assert "hunter2" not in str(pair.as_dict())
        assert pair.as_dict()["masked"] == pair.masked
        with pytest.raises(ValueError):
            CredentialPair(raw="x:y", identity="x", secret="", source="pair")
        with pytest.raises(ValueError):
            CredentialPair(raw="x:y", identity="x", secret="y", source="magic")


class TestClassification:
    def test_shape_score(self) -> None:
        shape = ShapeScore(kind="url", score=90, evidence=("scheme:https",))
        assert shape.confidence == 0.9
        assert shape.as_dict()["kind"] == "url"
        with pytest.raises(ValueError):
            ShapeScore(kind="url", score=101)

    def test_classification_ambiguity(self) -> None:
        classification = Classification(
            kind=CaptureKind.HASH,
            score=84,
            alternatives=(ShapeScore(CaptureKind.NOTE, 84),),
        )
        assert classification.ambiguous is True
        assert classification.as_dict()["confidence"] == 0.84
        unique = Classification(kind=CaptureKind.URL, score=95)
        assert unique.ambiguous is False

    def test_candidate(self) -> None:
        classification = Classification(kind=CaptureKind.URL, score=93, evidence=("host:x",))
        candidate = Candidate(
            span=Span(0, 10),
            text="https://x",
            classification=classification,
            metadata={"host": "x"},
        )
        assert candidate.kind is CaptureKind.URL
        assert candidate.score == 93
        assert candidate.evidence == ("host:x",)
        assert candidate.as_dict()["metadata"] == {"host": "x"}
        with pytest.raises(ValueError):
            Candidate(span=Span(0, 1), text=" ", classification=classification)


class TestFingerprintsAndItems:
    def test_fingerprint(self) -> None:
        fingerprint = Fingerprint(kind="url", normalized="https://x/", digest="a" * 64)
        assert fingerprint.short == "a" * 12
        assert fingerprint.matches(Fingerprint("url", "https://x/", "a" * 64))
        assert not fingerprint.matches(Fingerprint("note", "https://x/", "a" * 64))
        with pytest.raises(ValueError):
            Fingerprint(kind="url", normalized="x", digest="abc")

    def test_capture_item_roundtrip(self) -> None:
        item = CaptureItem(
            id="cap-000001",
            kind="url",
            text="https://example.com",
            sequence=1,
            score=95,
            fingerprint="b" * 64,
            tags=("Web", "web"),
            metadata={"host": "example.com"},
        )
        assert item.confidence == 0.95
        assert item.preview(10) == "https:/..."
        assert item.tags == ("web",)
        restored = CaptureItem.from_dict(item.as_dict())
        assert restored == item
        accepted = item.with_state("accepted")
        assert accepted.state is TriageState.ACCEPTED
        assert accepted.revision == 2
        snoozed = accepted.with_state("snoozed", snooze=True)
        assert snoozed.snooze_count == 1
        retagged = item.with_tags(("ctf",))
        assert retagged.tags == ("ctf",)
        with pytest.raises(FrozenInstanceError):
            item.text = "x"  # type: ignore[misc]

    def test_capture_item_credential_display_masks_secret(self) -> None:
        item = CaptureItem(
            id="cap-000002",
            kind="credential",
            text="admin:hunter2",
            sequence=2,
            metadata={"identity": "admin", "masked": "h*****2"},
        )
        assert item.display_text() == "admin:h*****2"
        anonymous = CaptureItem(
            id="cap-000003",
            kind="credential",
            text="token=abcdef",
            sequence=3,
            metadata={"masked": "a****f"},
        )
        assert anonymous.display_text() == "a****f"

    def test_capture_item_validation(self) -> None:
        with pytest.raises(ValueError, match="Invalid item id"):
            CaptureItem(id="nope", kind="note", text="x", sequence=1)
        with pytest.raises(ValueError):
            CaptureItem(id="cap-000001", kind="note", text=" ", sequence=1)
        with pytest.raises(ValueError):
            CaptureItem(id="cap-000001", kind="note", text="x", sequence=0)
        with pytest.raises(ValueError):
            CaptureItem(id="cap-000001", kind="note", text="x", sequence=1, score=120)

    def test_capture_item_terminal_and_open(self) -> None:
        item = CaptureItem(id="cap-000001", kind="note", text="x", sequence=1)
        assert item.open is True
        assert item.terminal is False
        converted = item.with_state("converted")
        assert converted.terminal is True
        assert converted.open is False


class TestIngestAndResults:
    def test_ingest_entry(self) -> None:
        stored = IngestEntry(
            kind="flag", text="flag{x}", fingerprint="c" * 64, item_id="cap-000001"
        )
        assert stored.stored is True
        assert stored.duplicate is False
        duplicate = IngestEntry(
            kind="flag",
            text="flag{x}",
            fingerprint="c" * 64,
            duplicate_of="cap-000001",
        )
        assert duplicate.stored is False
        assert duplicate.duplicate is True
        with pytest.raises(ValueError):
            IngestEntry(kind="note", text="x", fingerprint="c" * 64)

    def test_capture_result(self) -> None:
        entries = (
            IngestEntry(kind="url", text="https://x", fingerprint="d" * 64, item_id="cap-000001"),
            IngestEntry(kind="note", text="hello", fingerprint="e" * 64, item_id="cap-000002"),
            IngestEntry(
                kind="url", text="https://x", fingerprint="d" * 64, duplicate_of="cap-000001"
            ),
        )
        result = CaptureResult(entries)
        assert len(result.stored) == 2
        assert result.duplicate_count == 1
        assert result.kind_counts == {"note": 1, "url": 1}
        assert result.as_dict()["duplicates"] == 1

    def test_duplicate_record_roundtrip(self) -> None:
        record = DuplicateRecord(
            sequence=3,
            fingerprint="f" * 64,
            kind="url",
            text="https://x",
            original_id="cap-000001",
        )
        assert DuplicateRecord.from_dict(record.as_dict()) == record
        with pytest.raises(ValueError):
            DuplicateRecord(
                sequence=0,
                fingerprint="f" * 64,
                kind="url",
                text="x",
                original_id="cap-000001",
            )


class TestTriageModels:
    def test_transition_rule(self) -> None:
        rule = TransitionRule("new", "accept", "accepted")
        assert rule.key == (TriageState.NEW, TriageAction.ACCEPT)
        assert rule.as_dict()["target"] == "accepted"

    def test_triage_outcome(self) -> None:
        outcome = TriageOutcome(
            item_id="cap-000001", action="accept", from_state="new", to_state="accepted"
        )
        assert outcome.ok is True
        assert outcome.as_dict()["code"] == "applied"
        refused = outcome.with_code("invalid_transition", "nope")
        assert refused.ok is False
        assert refused.message == "nope"
        assert refused.as_dict()["draft"] is None

    def test_batch_result(self) -> None:
        applied = TriageOutcome("cap-000001", "accept", "new", "accepted")
        refused = TriageOutcome(
            "cap-000002", "accept", "converted", "converted", ok=False, code="terminal_state"
        )
        result = BatchTriageResult(action="accept", outcomes=(applied, refused))
        assert result.applied == (applied,)
        assert result.skipped == (refused,)
        assert result.ok is False
        assert result.counts == {"applied": 1, "terminal_state": 1}
        assert result.as_dict()["requested"] == 2

    def test_triage_outcome_rejects_blank_code(self) -> None:
        with pytest.raises(ValueError):
            TriageOutcome("cap-000001", "accept", "new", "accepted", code="")


class TestTemplateModels:
    def test_template_placeholders(self) -> None:
        template = NoteTemplate(
            id="url.note",
            name="URL note",
            kind="url",
            title="URL: {host}",
            tags=("host:{host}",),
            sections=(TemplateSection("Target", "url"),),
        )
        assert template.placeholders() == frozenset({"host"})
        assert template.applies_to("URL") is True
        assert template.applies_to("note") is False
        assert template.as_dict()["kind"] == "url"

    def test_template_validation(self) -> None:
        with pytest.raises(ValueError, match="template id"):
            NoteTemplate(
                id="Bad Id", name="x", kind=None, title="x", sections=(TemplateSection("a", "b"),)
            )
        with pytest.raises(ValueError, match="section"):
            NoteTemplate(id="x.note", name="x", kind=None, title="x", sections=())
        with pytest.raises(ValueError, match="unique"):
            NoteTemplate(
                id="x.note",
                name="x",
                kind=None,
                title="x",
                sections=(TemplateSection("a", "b"), TemplateSection("a", "c")),
            )

    def test_template_section_validation(self) -> None:
        with pytest.raises(ValueError):
            TemplateSection("", "field")
        with pytest.raises(ValueError):
            TemplateSection("label", "")

    def test_note_draft_checksum(self) -> None:
        draft = NoteDraft(
            title="URL note",
            body="## Target\n\nhttps://x",
            tags=("capture", "url"),
            kind="url",
            template_id="url.note",
        )
        assert len(draft.checksum) == 64
        assert NoteDraft.from_dict(draft.as_dict()) == draft
        assert draft.as_document()["source"] == "capture-inbox"
        with pytest.raises(ValueError, match="checksum"):
            NoteDraft(
                title="x",
                body="y",
                tags=(),
                kind="note",
                template_id="note.default",
                checksum="0" * 64,
            )

    def test_expansion_result(self) -> None:
        result = ExpansionResult()
        assert result.ok is False
        issue = ValidationIssue("unknown_placeholder", "Unknown placeholder: x", "x")
        failed = ExpansionResult(issues=(issue,))
        assert failed.as_dict()["issues"][0]["code"] == "unknown_placeholder"


class TestPagesAndEnvelopes:
    def test_item_page(self) -> None:
        page = ItemPage(items=(), page=2, per_page=2, total=5)
        assert page.pages == 3
        assert page.has_next is True
        last = ItemPage(items=(), page=3, per_page=2, total=5)
        assert last.has_next is False
        empty = ItemPage(items=(), page=1, per_page=10, total=0)
        assert empty.pages == 0

    def test_inbox_stats(self) -> None:
        stats = InboxStats(
            total=2,
            by_state={"new": 2},
            by_kind={"url": 1, "note": 1},
            pending=2,
        )
        rendered = stats.as_dict()
        assert rendered["by_kind"] == {"note": 1, "url": 1}
        with pytest.raises(ValueError):
            InboxStats(total=-1)

    def test_api_models(self) -> None:
        meta = ApiMeta.for_page("req-000001", 1, 25, 3).with_etag('W/"x"')
        assert meta.as_dict()["etag"] == 'W/"x"'
        envelope = ApiEnvelope(data={"ok": True}, meta=meta)
        assert envelope.as_dict()["data"] == {"ok": True}
        error = ApiError(code="not_found", message="missing").with_detail("id", "x")
        assert error.as_dict()["details"] == {"id": "x"}
        with pytest.raises(ValueError):
            ApiMeta(page=0)
        with pytest.raises(ValueError):
            ApiError(code="", message="x")

    def test_validation_issue(self) -> None:
        issue = ValidationIssue("invalid_tag", "bad", "tags[0]")
        assert issue.at("other").path == "other"
        assert issue.as_dict() == {
            "code": "invalid_tag",
            "message": "bad",
            "path": "tags[0]",
        }
        with pytest.raises(ValueError):
            ValidationIssue("", "bad")
