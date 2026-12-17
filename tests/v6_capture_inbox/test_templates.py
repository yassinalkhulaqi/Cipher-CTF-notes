"""Tests for declarative note templates and expansion."""

from __future__ import annotations

import pytest

from redscribe.v6.capture_inbox.templates import (
    BUILTIN_TEMPLATES,
    DEFAULT_TEMPLATE_IDS,
    ISSUE_INVALID_TAG,
    ISSUE_KIND_MISMATCH,
    ISSUE_MISSING_FIELD,
    ISSUE_UNKNOWN_PLACEHOLDER,
    TemplateRegistry,
    expand,
    render_pattern,
    template_from_payload,
    template_values,
)
from redscribe.v6.capture_inbox.types import (
    CaptureItem,
    CaptureKind,
    NoteTemplate,
    TemplateSection,
)


def make_item(
    kind: CaptureKind,
    text: str,
    metadata: dict[str, str] | None = None,
    sequence: int = 1,
) -> CaptureItem:
    return CaptureItem(
        id=f"cap-{sequence:06d}",
        kind=kind,
        text=text,
        sequence=sequence,
        metadata=metadata or {},
    )


class TestRegistry:
    def test_builtin_catalog(self) -> None:
        registry = TemplateRegistry.builtin()
        assert len(registry) == len(BUILTIN_TEMPLATES) == 7
        assert registry.ids() == tuple(sorted(DEFAULT_TEMPLATE_IDS.values()))
        for kind, template_id in DEFAULT_TEMPLATE_IDS.items():
            template = registry.default_for(kind)
            assert template is not None
            assert template.id == template_id
        assert [template.kind for template in registry.for_kind("url")] == [CaptureKind.URL]

    def test_register_and_replace(self) -> None:
        registry = TemplateRegistry()
        template = NoteTemplate(
            id="custom.note",
            name="Custom",
            kind=None,
            title="{preview}",
            sections=(TemplateSection("Text", "text"),),
        )
        assert registry.register(template) is template
        with pytest.raises(ValueError, match="already registered"):
            registry.register(template)
        replacement = NoteTemplate(
            id="custom.note",
            name="Replacement",
            kind=None,
            title="{preview}",
            sections=(TemplateSection("Text", "text"),),
        )
        assert registry.register(replacement, replace=True) is replacement
        assert registry.require("custom.note").name == "Replacement"
        assert registry.get("missing") is None
        with pytest.raises(KeyError):
            registry.require("missing")
        fallback = registry.default_for("note")
        assert fallback is not None
        assert fallback.id == "custom.note"
        registry.register(
            NoteTemplate(
                id="note.default",
                name="Fallback",
                kind=CaptureKind.NOTE,
                title="{preview}",
                sections=(TemplateSection("Note", "text"),),
            )
        )
        asserted = registry.default_for("note")
        assert asserted is not None
        assert asserted.id == "note.default"

    def test_validate_reports_unknown_placeholders_and_bad_tags(self) -> None:
        registry = TemplateRegistry(
            (
                NoteTemplate(
                    id="bad.note",
                    name="Bad",
                    kind=None,
                    title="{mystery}",
                    tags=("bad tag",),
                    sections=(TemplateSection("Text", "text"),),
                ),
            )
        )
        issues = registry.validate()
        codes = [issue.code for issue in issues]
        assert ISSUE_UNKNOWN_PLACEHOLDER in codes
        assert ISSUE_INVALID_TAG in codes

    def test_snapshot_and_restore(self) -> None:
        registry = TemplateRegistry.builtin()
        snapshot = registry.snapshot()
        restored = TemplateRegistry()
        restored.restore(snapshot)
        assert restored.ids() == registry.ids()

    def test_template_from_payload(self) -> None:
        template = template_from_payload(
            {
                "id": "x.note",
                "name": "X",
                "kind": "url",
                "title": "{host}",
                "tags": ["capture"],
                "sections": [{"label": "Target", "field": "url", "required": True}],
            }
        )
        assert template.kind is CaptureKind.URL
        assert template.sections[0].required is True
        with pytest.raises(ValueError):
            template_from_payload({"sections": "nope"})
        with pytest.raises(ValueError):
            template_from_payload({"sections": ["nope"]})


class TestRenderPattern:
    def test_known_placeholders(self) -> None:
        rendered, issues = render_pattern("{a}-{b}", {"a": "1", "b": "2"})
        assert rendered == "1-2"
        assert issues == ()

    def test_unknown_placeholder_renders_empty(self) -> None:
        rendered, issues = render_pattern("x-{missing}", {})
        assert rendered == "x-"
        assert issues[0].code == ISSUE_UNKNOWN_PLACEHOLDER
        assert issues[0].path == "missing"


class TestTemplateValues:
    def test_metadata_and_defaults(self) -> None:
        item = make_item(
            CaptureKind.CREDENTIAL,
            "admin:hunter2",
            {"identity": "", "masked": "h*****2"},
        )
        values = template_values(item)
        assert values["identity"] == "unknown"
        assert values["masked"] == "h*****2"
        assert values["kind"] == "credential"
        assert values["confidence"] == "0.00"


class TestExpansion:
    def test_url_template(self) -> None:
        item = make_item(
            CaptureKind.URL,
            "https://example.com/a?x=1",
            {"url": "https://example.com/a?x=1", "host": "example.com", "scheme": "https"},
        )
        result = expand(TemplateRegistry.builtin().require("url.note"), item)
        assert result.ok is True
        draft = result.draft
        assert draft is not None
        assert draft.title == "URL: example.com"
        assert draft.tags == ("capture", "url", "host:example.com")
        assert "## Target" in draft.body
        assert "https://example.com/a?x=1" in draft.body
        assert draft.template_id == "url.note"

    def test_flag_template(self) -> None:
        item = make_item(
            CaptureKind.FLAG,
            "flag{hello}",
            {"prefix": "flag", "body": "hello", "valid": "true", "issue": ""},
        )
        result = expand(TemplateRegistry.builtin().require("flag.note"), item)
        assert result.ok is True
        assert result.draft is not None
        assert result.draft.title == "Flag: flag"

    def test_hash_template(self) -> None:
        digest = "a" * 64
        item = make_item(
            CaptureKind.HASH,
            digest,
            {"algorithm": "sha256", "value": digest, "short": digest[:12]},
        )
        result = expand(TemplateRegistry.builtin().require("hash.note"), item)
        assert result.ok is True
        assert result.draft is not None
        assert result.draft.title == f"Hash: sha256 {digest[:12]}"

    def test_ip_template(self) -> None:
        item = make_item(
            CaptureKind.IP,
            "10.0.0.1",
            {"address": "10.0.0.1", "version": "4", "scope": "private"},
        )
        result = expand(TemplateRegistry.builtin().require("ip.note"), item)
        assert result.ok is True
        assert result.draft is not None
        assert result.draft.tags == ("capture", "ip", "scope:private")

    def test_code_template(self) -> None:
        item = make_item(
            CaptureKind.CODE,
            "x = 1",
            {"language": "python", "lines": "1", "fenced": "true", "closed": "true"},
        )
        result = expand(TemplateRegistry.builtin().require("code.note"), item)
        assert result.ok is True
        assert result.draft is not None
        assert result.draft.title == "Snippet: python"

    def test_credential_template_masks_by_default(self) -> None:
        item = make_item(
            CaptureKind.CREDENTIAL,
            "admin:hunter2",
            {"identity": "admin", "masked": "h*****2", "source": "pair"},
        )
        template = TemplateRegistry.builtin().require("credential.note")
        masked = expand(template, item)
        assert masked.ok is True
        assert masked.draft is not None
        assert "hunter2" not in masked.draft.body
        assert "h*****2" in masked.draft.body
        revealed = expand(template, item, include_secret=True)
        assert revealed.draft is not None
        assert "hunter2" in revealed.draft.body

    def test_note_template(self) -> None:
        item = make_item(CaptureKind.NOTE, "a long free note")
        result = expand(TemplateRegistry.builtin().require("note.default"), item)
        assert result.ok is True
        assert result.draft is not None
        assert result.draft.title == "a long free note"

    def test_kind_mismatch(self) -> None:
        item = make_item(CaptureKind.NOTE, "hello")
        result = expand(TemplateRegistry.builtin().require("url.note"), item)
        assert result.ok is False
        assert result.issues[0].code == ISSUE_KIND_MISMATCH

    def test_required_field_missing(self) -> None:
        item = make_item(CaptureKind.NOTE, "hello")
        template = NoteTemplate(
            id="strict.note",
            name="Strict",
            kind=None,
            title="Strict",
            sections=(TemplateSection("Missing", "nope", required=True),),
        )
        result = expand(template, item)
        assert result.ok is False
        assert result.issues[0].code == ISSUE_MISSING_FIELD

    def test_invalid_tag_is_reported(self) -> None:
        item = make_item(CaptureKind.NOTE, "hello")
        template = NoteTemplate(
            id="tagged.note",
            name="Tagged",
            kind=None,
            title="Tagged",
            tags=("bad tag",),
            sections=(TemplateSection("Text", "text"),),
        )
        result = expand(template, item)
        assert result.ok is False
        assert result.issues[0].code == ISSUE_INVALID_TAG

    def test_empty_body_is_reported(self) -> None:
        item = make_item(CaptureKind.NOTE, "hello")
        template = NoteTemplate(
            id="empty.note",
            name="Empty",
            kind=None,
            title="Empty",
            sections=(TemplateSection("Nothing", "nope"),),
        )
        result = expand(template, item)
        assert result.ok is False
        assert result.issues[0].code == "empty_draft"
