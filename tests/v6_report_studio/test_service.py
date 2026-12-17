"""Tests for the report studio domain service."""

from __future__ import annotations

import pytest

from redscribe.v6.report_studio.service import (
    DEFAULT_TEMPLATE_ID,
    AuditEntry,
    OutlineEntry,
    ReportStudioError,
    ReportStudioService,
    create_service,
    default_theme,
    outline_tree,
)
from redscribe.v6.report_studio.types import (
    DEFAULT_THEME_ID,
    CodeBlock,
    ColorPalette,
    CoverPage,
    DividerBlock,
    ExportFormat,
    FindingsBlock,
    FindingSummary,
    HeadingBlock,
    ListBlock,
    PageKind,
    PageLayout,
    PageSize,
    ParagraphBlock,
    QuoteBlock,
    ReportTemplate,
    Section,
    TableBlock,
    TemplateSection,
    Theme,
    TypographyScale,
)


def rich_section(section_id: str = "details", title: str = "Details") -> Section:
    return Section(
        section_id,
        title,
        (
            HeadingBlock(f"{section_id}-h", "Authentication", level=2),
            ParagraphBlock(f"{section_id}-p", "Body text " * 120),
            CodeBlock(f"{section_id}-c", "curl https://example.test\n" * 12, language="bash"),
            TableBlock(
                f"{section_id}-t",
                ("Control", "Result"),
                (("MFA", "enforced"), ("Rate limit", "missing")),
            ),
            FindingsBlock(
                f"{section_id}-f",
                "Open findings",
                (
                    FindingSummary("F-001", "OTP brute force", "high", 8.1, "open", "No limit."),
                    FindingSummary("F-002", "Verbose errors", "low", 3.3, "triaged"),
                ),
            ),
            QuoteBlock(f"{section_id}-q", "Security is a process.", "Bruce Schneier"),
            ListBlock(f"{section_id}-l", ("Rotate sessions", "Rate-limit OTP"), ordered=True),
            DividerBlock(f"{section_id}-d"),
        ),
    )


class TestRegistries:
    def test_defaults(self) -> None:
        service = create_service()
        assert len(service.themes()) == 3
        assert service.theme_ids() == ("print-classic", "print-contrast", "print-mono")
        assert default_theme().id == DEFAULT_THEME_ID
        assert {template.id for template in service.templates()} == {
            "blank-report",
            "ctf-writeup",
            "pentest-standard",
        }
        assert service.template(DEFAULT_TEMPLATE_ID).name == "Blank report"

    def test_theme_register_and_replace(self) -> None:
        service = create_service()
        theme = Theme(id="custom", name="Custom", palette=ColorPalette(accent="#112233"))
        assert service.register_theme(theme) == theme
        assert service.theme("custom").palette.accent == "#112233"
        updated = service.register_theme({"id": "custom", "name": "Custom 2"})
        assert updated.name == "Custom 2"
        assert [entry.action for entry in service.audit_log()] == [
            "theme.register",
            "theme.replace",
        ]
        with pytest.raises(ReportStudioError, match="Unknown theme") as captured:
            service.theme("nope")
        assert captured.value.code == "unknown_theme"

    def test_theme_register_invalid(self) -> None:
        service = create_service()
        with pytest.raises(ReportStudioError) as captured:
            service.register_theme({"id": "", "name": ""})
        assert captured.value.code == "invalid_theme"
        assert captured.value.issues
        with pytest.raises(ReportStudioError, match="Theme must be"):
            service.register_theme(42)  # type: ignore[arg-type]

    def test_template_register_get_remove(self) -> None:
        service = create_service()
        template = ReportTemplate(
            id="custom",
            name="Custom",
            sections=(TemplateSection("one", "One"),),
        )
        service.register_template(template)
        assert service.template("custom") == template
        assert service.remove_template("custom")
        assert not service.remove_template("custom")
        with pytest.raises(ReportStudioError, match="Unknown template"):
            service.template("custom")

    def test_template_register_invalid(self) -> None:
        service = create_service()
        with pytest.raises(ReportStudioError) as captured:
            service.register_template({"id": "bad", "name": ""})
        assert captured.value.code == "invalid_template"
        with pytest.raises(ReportStudioError, match="Template must be"):
            service.register_template([])  # type: ignore[arg-type]


class TestDocumentLifecycle:
    def test_create_from_template(self) -> None:
        service = create_service()
        document = service.create_document(
            "Quarterly report",
            template_id="pentest-standard",
            author="Ada",
            organization="RedScribe",
            classification="Internal",
            date_label="2026-12-17",
        )
        assert document.id == "doc-0001"
        assert document.sequence == 1
        assert document.template_id == "pentest-standard"
        assert document.theme_id == DEFAULT_THEME_ID
        assert [section.id for section in document.sections] == [
            "summary",
            "scope",
            "methodology",
            "findings",
            "risk",
            "remediation",
        ]
        assert document.cover is not None
        assert document.cover.title == "Quarterly report"
        assert document.include_toc
        assert service.document("doc-0001") == document

    def test_ids_are_monotonic(self) -> None:
        service = create_service()
        first = service.create_document("One")
        second = service.create_document("Two")
        clone = service.clone_document(first.id, "Clone")
        assert (first.id, second.id, clone.id) == ("doc-0001", "doc-0002", "doc-0003")
        assert clone.revision == 1
        assert clone.sequence == 3

    def test_create_with_sections_and_overrides(self) -> None:
        service = create_service()
        document = service.create_document(
            "Custom",
            sections=(rich_section(),),
            appendix=(Section("extra", "Extra"),),
            theme_id="print-mono",
            layout=PageLayout(size=PageSize.LETTER),
            include_cover=False,
            include_toc=False,
            metadata={"client": "ACME"},
        )
        assert document.cover is None
        assert not document.include_cover
        assert not document.include_toc
        assert document.theme_id == "print-mono"
        assert document.layout.size is PageSize.LETTER
        assert document.section_ids == ("details", "extra")
        assert document.metadata == {"client": "ACME"}

    def test_create_with_cover(self) -> None:
        service = create_service()
        cover = CoverPage("Title", author="Grace")
        document = service.create_document("Title", cover=cover)
        assert document.cover == cover

    def test_create_unknown_theme(self) -> None:
        service = create_service()
        with pytest.raises(ReportStudioError) as captured:
            service.create_document("Doc", theme_id="missing")
        assert captured.value.code == "invalid_document"

    def test_create_unknown_template(self) -> None:
        service = create_service()
        with pytest.raises(ReportStudioError, match="Unknown template"):
            service.create_document("Doc", template_id="missing")

    def test_list_and_delete(self) -> None:
        service = create_service()
        first = service.create_document("One")
        service.create_document("Two")
        assert [document.id for document in service.documents()] == ["doc-0001", "doc-0002"]
        assert service.delete_document(first.id)
        assert not service.delete_document(first.id)
        assert [document.id for document in service.documents()] == ["doc-0002"]

    def test_update(self) -> None:
        service = create_service()
        document = service.create_document("One")
        updated = service.update_document(
            document.id,
            {"title": "Renamed", "subtitle": "Sub", "theme_id": "print-contrast"},
        )
        assert updated.id == document.id
        assert updated.title == "Renamed"
        assert updated.revision == 2
        assert updated.sequence == document.sequence
        assert service.document(document.id).revision == 2

    def test_update_rejects_identity_changes(self) -> None:
        service = create_service()
        document = service.create_document("One")
        with pytest.raises(ReportStudioError, match="id cannot be changed"):
            service.update_document(document.id, {"id": "doc-0009"})
        with pytest.raises(ReportStudioError, match="sequence cannot be changed"):
            service.update_document(document.id, {"sequence": 9})

    def test_update_invalid(self) -> None:
        service = create_service()
        document = service.create_document("One")
        with pytest.raises(ReportStudioError):
            service.update_document(document.id, {"theme_id": "missing"})

    def test_sections(self) -> None:
        service = create_service()
        document = service.create_document("One")
        updated = service.add_section(document.id, rich_section())
        assert updated.section_ids == ("details",)
        assert updated.revision == 2
        replaced = service.add_section(
            document.id, Section("details", "Replaced", (ParagraphBlock("p", "x"),))
        )
        assert replaced.section("details").title == "Replaced"  # type: ignore[union-attr]
        removed = service.remove_section(document.id, "details")
        assert removed.section_ids == ()
        assert removed.revision == 4

    def test_add_section_appendix(self) -> None:
        service = create_service()
        document = service.create_document("One")
        updated = service.add_section(document.id, Section("extra", "Extra"), appendix=True)
        assert updated.appendix[0].id == "extra"
        assert service.outline(updated.id)[-1].appendix

    def test_missing_document(self) -> None:
        service = create_service()
        for operation in (
            lambda: service.document("doc-9999"),
            lambda: service.update_document("doc-9999", {}),
            lambda: service.paginate("doc-9999"),
            lambda: service.render("doc-9999"),
            lambda: service.outline("doc-9999"),
            lambda: service.page("doc-9999", 1),
        ):
            with pytest.raises(ReportStudioError) as captured:
                operation()
            assert captured.value.code == "unknown_document"

    def test_error_body(self) -> None:
        service = create_service()
        with pytest.raises(ReportStudioError) as captured:
            service.document("nope")
        body = captured.value.as_dict()
        assert body["code"] == "unknown_document"
        assert body["issues"] == []


class TestCompositionAndExport:
    def _document(self) -> tuple[ReportStudioService, str]:
        service = create_service()
        document = service.create_document(
            "Engagement",
            template_id="pentest-standard",
            sections=(rich_section(),),
            appendix=(Section("extra", "Extra data", (ParagraphBlock("x-p", "More"),)),),
        )
        return service, document.id

    def test_compose(self) -> None:
        service, document_id = self._document()
        composition = service.compose(document_id)
        assert composition.theme.id == DEFAULT_THEME_ID
        assert composition.layout == service.document(document_id).layout
        assert composition.section_ids == (
            "summary",
            "scope",
            "methodology",
            "findings",
            "risk",
            "remediation",
            "details",
            "extra",
        )
        assert composition.sections[-1].page_kind is PageKind.APPENDIX
        assert composition.block_count > 8

    def test_paginate(self) -> None:
        service, document_id = self._document()
        pagination = service.paginate(document_id)
        assert pagination.page_count >= 3
        assert pagination.pages[0].kind is PageKind.COVER
        assert pagination.pages[1].kind is PageKind.TOC
        assert pagination.toc
        assert pagination.capacity_lines > 0
        assert pagination.checksum() == service.paginate(document_id).checksum()

    def test_page(self) -> None:
        service, document_id = self._document()
        page = service.page(document_id, 1)
        assert page.kind is PageKind.COVER
        with pytest.raises(ReportStudioError) as captured:
            service.page(document_id, 999)
        assert captured.value.code == "unknown_page"

    def test_render_and_export(self) -> None:
        service, document_id = self._document()
        rendered = service.render(document_id)
        assert rendered.document_id == document_id
        assert rendered.markdown.startswith("# Engagement")
        assert "<!DOCTYPE html>" in rendered.html
        assert "page" in rendered.text
        assert service.export(document_id, "md") == rendered.markdown
        assert service.export(document_id, ExportFormat.HTML) == rendered.html
        with pytest.raises(ReportStudioError):
            service.export(document_id, "pdf")

    def test_outline(self) -> None:
        service, document_id = self._document()
        entries = service.outline(document_id)
        assert [entry.section_id for entry in entries][-2:] == ["details", "extra"]
        assert entries[0].section_id == "summary"
        assert all(entry.page is not None for entry in entries)
        assert entries[-1].appendix
        tree = service.outline_tree(document_id)
        assert tree[0]["section_id"] == "summary"

    def test_validate_all(self) -> None:
        service, _ = self._document()
        report = service.validate_all()
        assert report["ok"] is True
        assert report["documents"] == 1
        assert report["store_integrity"] == []

    def test_stats_and_health(self) -> None:
        service, _ = self._document()
        stats = service.stats()
        assert stats["documents"] == 1
        assert stats["templates"] == 3
        assert stats["default_theme"] == DEFAULT_THEME_ID
        health = service.health_report()
        assert health["status"] == "ok"
        assert health["integrity"] == []

    def test_audit_log(self) -> None:
        service, document_id = self._document()
        service.add_section(document_id, Section("later", "Later"))
        service.paginate(document_id)
        service.render(document_id)
        actions = [entry.action for entry in service.audit_log()]
        assert actions[0] == "document.create"
        assert "document.section.add" in actions
        assert "document.render" in actions
        assert service.audit_log(limit=1)[0].action == "document.render"
        assert service.audit_log(limit=0) == ()
        assert AuditEntry(1, "x", "y").as_dict()["sequence"] == 1

    def test_snapshot_restore(self) -> None:
        service, document_id = self._document()
        snapshot = service.snapshot()
        clone = create_service()
        clone.restore(snapshot)
        assert clone.document(document_id).title == "Engagement"
        assert clone.paginate(document_id).checksum() == service.paginate(document_id).checksum()
        assert clone.create_document("Next").id == "doc-0002"

    def test_outline_tree_nesting(self) -> None:
        entries = (
            OutlineEntry("a", "A", 1, 1),
            OutlineEntry("b", "B", 2, 1),
            OutlineEntry("c", "C", 2, 2),
            OutlineEntry("d", "D", 1, 3),
        )
        tree = outline_tree(entries)
        assert len(tree) == 2
        first_children = tree[0]["children"]
        assert isinstance(first_children, list)
        assert len(first_children) == 2
        assert tree[1]["section_id"] == "d"


class TestServiceConstruction:
    def test_seeded_store_is_reused(self) -> None:
        service = ReportStudioService()
        other = ReportStudioService(store=service.store)
        assert other.template("blank-report").name == "Blank report"

    def test_custom_theme_and_template(self) -> None:
        theme = Theme(id="house", name="House", typography=TypographyScale())
        template = ReportTemplate(id="house-report", name="House report", theme_id="house")
        service = create_service(themes=[theme], templates=[template])
        assert service.theme("house") == theme
        document = service.create_document("Doc", template_id="house-report")
        assert document.theme_id == "house"


class TestSnapshotIntegrity:
    def test_restore_rejects_tampered_payload(self) -> None:
        service = create_service()
        service.create_document("One")
        snapshot = service.snapshot()
        entries = snapshot["entries"]
        assert isinstance(entries, list)
        entries[0]["payload"] = {"id": "tampered", "name": "Tampered"}
        with pytest.raises(Exception, match="Checksum mismatch"):
            create_service().restore(snapshot)

    def test_audit_is_bounded(self) -> None:
        service = create_service()
        for index in range(5):
            service.create_document(f"Doc {index}")
        assert len(service.audit_log(limit=2)) == 2
        assert [entry.sequence for entry in service.audit_log()] == [1, 2, 3, 4, 5]
