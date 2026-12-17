"""Domain service for report composition, pagination and export.

The service owns the theme and template registries plus the revisioned
document store. Every method is deterministic for the same inputs: document
identifiers come from a monotonic counter, the audit log is an append-only
sequence and rendering never touches the clock or the filesystem.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from redscribe.v6.report_studio.layout import paginate as paginate_composition
from redscribe.v6.report_studio.render import export_body, render_report, rendered_checksum
from redscribe.v6.report_studio.storage import ReportStore
from redscribe.v6.report_studio.types import (
    BUILTIN_THEMES,
    DEFAULT_THEME_ID,
    ComposedSection,
    Composition,
    CoverPage,
    ExportFormat,
    Page,
    PageKind,
    PageLayout,
    Pagination,
    RenderedReport,
    ReportDocument,
    ReportTemplate,
    Section,
    TemplateSection,
    Theme,
    ValidationIssue,
    builtin_theme,
)
from redscribe.v6.report_studio.validation import (
    CODE_INVALID_VALUE,
    ValidationReport,
    validate_composition_inputs,
    validate_document,
    validate_export_format,
    validate_template,
    validate_theme,
)

DEFAULT_TEMPLATE_ID = "blank-report"
DEFAULT_DOCUMENT_PREFIX = "doc"

BUILTIN_TEMPLATES: tuple[ReportTemplate, ...] = (
    ReportTemplate(
        id="blank-report",
        name="Blank report",
        description="Empty skeleton for ad-hoc notes.",
        sections=(),
        include_cover=True,
        include_toc=True,
    ),
    ReportTemplate(
        id="pentest-standard",
        name="Pentest standard",
        description="Engagement deliverable with summary, scope, findings and remediation.",
        sections=(
            TemplateSection(
                id="summary",
                title="Executive summary",
                hint="One page a non-technical reader can act on.",
                required=True,
            ),
            TemplateSection(id="scope", title="Scope and rules of engagement"),
            TemplateSection(id="methodology", title="Methodology"),
            TemplateSection(id="findings", title="Findings", hint="Attach findings blocks."),
            TemplateSection(id="risk", title="Risk rating"),
            TemplateSection(id="remediation", title="Remediation plan"),
        ),
        include_appendix=True,
        appendix_title="Appendix",
    ),
    ReportTemplate(
        id="ctf-writeup",
        name="CTF writeup",
        description="Challenge analysis with a reproducible solution path.",
        sections=(
            TemplateSection(id="challenge", title="Challenge overview", required=True),
            TemplateSection(id="analysis", title="Analysis"),
            TemplateSection(id="solution", title="Solution"),
            TemplateSection(id="flag", title="Flag"),
            TemplateSection(id="lessons", title="Lessons learned"),
        ),
    ),
)


class ReportStudioError(RuntimeError):
    """A structured report studio failure carrying validation issues."""

    def __init__(
        self,
        code: str,
        message: str,
        issues: Iterable[ValidationIssue] = (),
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.issues = tuple(issues)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe error body."""
        return {
            "code": self.code,
            "message": self.message,
            "issues": [issue.as_dict() for issue in self.issues],
        }


def _raise_for(report: ValidationReport, code: str = "invalid_request") -> None:
    """Raise a ``ReportStudioError`` when a report contains errors."""
    errors = report.errors
    if errors:
        raise ReportStudioError(code, errors[0].message, errors)


@dataclass(frozen=True, slots=True)
class AuditEntry:
    """One append-only record of a service mutation."""

    sequence: int
    action: str
    record_id: str
    detail: str = ""

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "sequence": self.sequence,
            "action": self.action,
            "record_id": self.record_id,
            "detail": self.detail,
        }


@dataclass(frozen=True, slots=True)
class OutlineEntry:
    """One row of a report outline."""

    section_id: str
    title: str
    level: int
    page: int | None = None
    block_count: int = 0
    appendix: bool = False

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "section_id": self.section_id,
            "title": self.title,
            "level": self.level,
            "page": self.page,
            "block_count": self.block_count,
            "appendix": self.appendix,
        }


def outline_tree(entries: Iterable[OutlineEntry]) -> tuple[dict[str, object], ...]:
    """Nest flat outline entries by level into a tree of dictionaries."""
    roots: list[dict[str, object]] = []
    stack: list[tuple[int, dict[str, object]]] = []
    for entry in entries:
        node = entry.as_dict()
        node["children"] = []
        while stack and stack[-1][0] >= entry.level:
            stack.pop()
        if stack:
            children = stack[-1][1]["children"]
            if isinstance(children, list):
                children.append(node)
        else:
            roots.append(node)
        stack.append((entry.level, node))
    return tuple(roots)


def _sections_from(raw: Iterable[Section | Mapping[str, Any]]) -> tuple[Section, ...]:
    sections: list[Section] = []
    for entry in raw:
        if isinstance(entry, Section):
            sections.append(entry)
        elif isinstance(entry, Mapping):
            sections.append(Section.from_dict(entry))
        else:
            raise ReportStudioError("invalid_type", "Sections must be Section values or mappings")
    return tuple(sections)


class ReportStudioService:
    """Stateful orchestrator for templates, documents and exports."""

    def __init__(
        self,
        store: ReportStore | None = None,
        themes: Iterable[Theme] | None = None,
        templates: Iterable[ReportTemplate] | None = None,
    ) -> None:
        self.store = store if store is not None else ReportStore()
        self._themes: dict[str, Theme] = {}
        for theme in BUILTIN_THEMES:
            self._themes[theme.id] = theme
        for theme in themes or ():
            self._themes[theme.id] = theme
        self._audit: list[AuditEntry] = []
        self._audit_sequence = 0
        self._document_sequence = 0
        if not self.store.ids("template"):
            for template in (*BUILTIN_TEMPLATES, *(templates or ())):
                self.store.put("template", template.id, template.as_dict())
        else:
            for template in templates or ():
                self.store.put("template", template.id, template.as_dict())

    # -- audit ---------------------------------------------------------
    def _record(self, action: str, record_id: str, detail: str = "") -> AuditEntry:
        self._audit_sequence += 1
        entry = AuditEntry(
            sequence=self._audit_sequence,
            action=action,
            record_id=record_id,
            detail=detail,
        )
        self._audit.append(entry)
        return entry

    def audit_log(self, limit: int = 50) -> tuple[AuditEntry, ...]:
        """Return the most recent audit entries in chronological order."""
        if limit < 1:
            return ()
        return tuple(self._audit[-limit:])

    # -- themes --------------------------------------------------------
    def register_theme(self, theme: Theme | Mapping[str, Any]) -> Theme:
        """Register or replace a theme after validation."""
        if isinstance(theme, Theme):
            candidate = theme
            report = validate_theme(candidate.as_dict())
        elif isinstance(theme, Mapping):
            report = validate_theme(theme)
            _raise_for(report, "invalid_theme")
            candidate = Theme.from_dict(theme)
        else:
            raise ReportStudioError("invalid_type", "Theme must be a Theme or mapping")
        if not report.ok:
            _raise_for(report, "invalid_theme")
        replaced = candidate.id in self._themes
        self._themes[candidate.id] = candidate
        self._record(
            "theme.replace" if replaced else "theme.register",
            candidate.id,
            candidate.name,
        )
        return candidate

    def theme(self, theme_id: str) -> Theme:
        """Return a registered theme or raise a structured error."""
        theme = self._themes.get(theme_id)
        if theme is None:
            raise ReportStudioError("unknown_theme", f"Unknown theme: {theme_id}")
        return theme

    def themes(self) -> tuple[Theme, ...]:
        """Return registered themes sorted by identifier."""
        return tuple(self._themes[key] for key in sorted(self._themes))

    def theme_ids(self) -> tuple[str, ...]:
        """Return registered theme identifiers."""
        return tuple(theme.id for theme in self.themes())

    # -- templates -----------------------------------------------------
    def register_template(self, template: ReportTemplate | Mapping[str, Any]) -> ReportTemplate:
        """Register or replace a report template."""
        if isinstance(template, ReportTemplate):
            candidate = template
            report = validate_template(candidate.as_dict())
        elif isinstance(template, Mapping):
            report = validate_template(template)
            _raise_for(report, "invalid_template")
            candidate = ReportTemplate.from_dict(template)
        else:
            raise ReportStudioError("invalid_type", "Template must be a ReportTemplate or mapping")
        if not report.ok:
            _raise_for(report, "invalid_template")
        self.store.put("template", candidate.id, candidate.as_dict())
        self._record("template.register", candidate.id, candidate.name)
        return candidate

    def template(self, template_id: str) -> ReportTemplate:
        """Return a registered template or raise a structured error."""
        entry = self.store.get("template", template_id)
        if entry is None:
            raise ReportStudioError("unknown_template", f"Unknown template: {template_id}")
        return ReportTemplate.from_dict(entry.payload)

    def templates(self) -> tuple[ReportTemplate, ...]:
        """Return every registered template ordered by identifier."""
        return tuple(
            ReportTemplate.from_dict(entry.payload) for entry in self.store.entries("template")
        )

    def remove_template(self, template_id: str) -> bool:
        """Remove a template from the live set."""
        removed = self.store.remove("template", template_id)
        if removed:
            self._record("template.remove", template_id)
        return removed

    # -- documents -----------------------------------------------------
    def create_document(
        self,
        title: str,
        *,
        template_id: str = "",
        sections: Iterable[Section | Mapping[str, Any]] = (),
        subtitle: str = "",
        author: str = "",
        organization: str = "",
        classification: str = "",
        date_label: str = "",
        theme_id: str = "",
        layout: PageLayout | None = None,
        cover: CoverPage | None = None,
        appendix: Iterable[Section | Mapping[str, Any]] = (),
        metadata: Mapping[str, str] | None = None,
        include_cover: bool | None = None,
        include_toc: bool | None = None,
    ) -> ReportDocument:
        """Create and store a document, resolving template defaults."""
        resolved_template = self.template(template_id or DEFAULT_TEMPLATE_ID)
        resolved_theme = theme_id or resolved_template.theme_id
        resolved_layout = layout if layout is not None else resolved_template.layout
        provided_sections = _sections_from(sections)
        declared = {entry.id for entry in resolved_template.sections}
        by_id = {section.id: section for section in provided_sections}
        resolved_sections = tuple(
            by_id.get(entry.id, Section(id=entry.id, title=entry.title, level=entry.level))
            for entry in resolved_template.sections
        ) + tuple(section for section in provided_sections if section.id not in declared)
        resolved_appendix = _sections_from(appendix)
        wanted_cover = resolved_template.include_cover if include_cover is None else include_cover
        wanted_toc = resolved_template.include_toc if include_toc is None else include_toc
        cover_value = cover
        if wanted_cover and cover_value is None:
            cover_value = CoverPage(
                title=title,
                subtitle=subtitle,
                author=author,
                organization=organization,
                classification=classification,
                date_label=date_label,
            )
        if not wanted_cover:
            cover_value = None
        self._document_sequence += 1
        document = ReportDocument(
            id=f"{DEFAULT_DOCUMENT_PREFIX}-{self._document_sequence:04d}",
            title=title,
            template_id=resolved_template.id,
            sections=resolved_sections,
            subtitle=subtitle,
            author=author,
            organization=organization,
            classification=classification,
            date_label=date_label,
            theme_id=resolved_theme,
            layout=resolved_layout,
            cover=cover_value,
            appendix=resolved_appendix,
            metadata=dict(metadata or {}),
            sequence=self._document_sequence,
            revision=1,
            widow_lines=resolved_template.widow_lines,
            orphan_lines=resolved_template.orphan_lines,
            include_cover=wanted_cover,
            include_toc=wanted_toc,
            appendix_title=resolved_template.appendix_title,
        )
        self._validate_document(document)
        self.store.put("document", document.id, document.as_dict())
        self._record("document.create", document.id, document.title)
        return document

    def document(self, document_id: str) -> ReportDocument:
        """Return a stored document or raise a structured error."""
        entry = self.store.get("document", document_id)
        if entry is None:
            raise ReportStudioError("unknown_document", f"Unknown document: {document_id}")
        return ReportDocument.from_dict(entry.payload)

    def documents(self) -> tuple[ReportDocument, ...]:
        """Return every stored document ordered by identifier."""
        return tuple(
            ReportDocument.from_dict(entry.payload) for entry in self.store.entries("document")
        )

    def update_document(self, document_id: str, patch: Mapping[str, Any]) -> ReportDocument:
        """Patch a document and store the next revision."""
        current = self.document(document_id)
        if "id" in patch and patch["id"] != current.id:
            raise ReportStudioError(CODE_INVALID_VALUE, "Document id cannot be changed")
        if "sequence" in patch and patch["sequence"] != current.sequence:
            raise ReportStudioError(CODE_INVALID_VALUE, "Document sequence cannot be changed")
        merged = current.as_dict()
        merged.update(dict(patch))
        merged["id"] = current.id
        merged["sequence"] = current.sequence
        merged["revision"] = current.revision + 1
        cover = merged.get("cover")
        if "title" in patch and isinstance(cover, Mapping) and cover.get("title") == current.title:
            merged["cover"] = {**cover, "title": merged["title"]}
        candidate = ReportDocument.from_dict(merged)
        self._validate_document(candidate)
        self.store.put("document", candidate.id, candidate.as_dict())
        self._record("document.update", candidate.id, f"revision {candidate.revision}")
        return candidate

    def delete_document(self, document_id: str) -> bool:
        """Delete a document from the live set."""
        removed = self.store.remove("document", document_id)
        if removed:
            self._record("document.delete", document_id)
        return removed

    def add_section(
        self,
        document_id: str,
        section: Section | Mapping[str, Any],
        *,
        appendix: bool = False,
    ) -> ReportDocument:
        """Append a section to a document and store the next revision."""
        candidate = section if isinstance(section, Section) else Section.from_dict(section)
        current = self.document(document_id)
        values = current.as_dict()
        key = "appendix" if appendix else "sections"
        existing = values[key]
        entries = list(existing) if isinstance(existing, list) else []
        entries = [
            entry
            for entry in entries
            if not (isinstance(entry, Mapping) and entry.get("id") == candidate.id)
        ]
        entries.append(candidate.as_dict())
        values[key] = entries
        values["revision"] = current.revision + 1
        updated = ReportDocument.from_dict(values)
        self._validate_document(updated)
        self.store.put("document", updated.id, updated.as_dict())
        self._record(
            "document.section.add",
            updated.id,
            f"{candidate.id}{' (appendix)' if appendix else ''}",
        )
        return updated

    def remove_section(self, document_id: str, section_id: str) -> ReportDocument:
        """Remove a section from a document and store the next revision."""
        current = self.document(document_id)
        values = current.as_dict()
        for key in ("sections", "appendix"):
            entries = values[key]
            if isinstance(entries, list):
                values[key] = [
                    entry
                    for entry in entries
                    if not (isinstance(entry, Mapping) and entry.get("id") == section_id)
                ]
        values["revision"] = current.revision + 1
        updated = ReportDocument.from_dict(values)
        self._validate_document(updated)
        self.store.put("document", updated.id, updated.as_dict())
        self._record("document.section.remove", updated.id, section_id)
        return updated

    def clone_document(
        self,
        document_id: str,
        title: str = "",
        *,
        include_appendix: bool = True,
    ) -> ReportDocument:
        """Create an independent copy of a document under a new identifier."""
        source = self.document(document_id)
        self._document_sequence += 1
        values = source.as_dict()
        values["id"] = f"{DEFAULT_DOCUMENT_PREFIX}-{self._document_sequence:04d}"
        values["title"] = title or f"{source.title} (copy)"
        values["sequence"] = self._document_sequence
        values["revision"] = 1
        if not include_appendix:
            values["appendix"] = []
        cover = values.get("cover")
        if isinstance(cover, Mapping):
            cover_values = dict(cover)
            cover_values["title"] = values["title"]
            values["cover"] = cover_values
        clone = ReportDocument.from_dict(values)
        self._validate_document(clone)
        self.store.put("document", clone.id, clone.as_dict())
        self._record("document.clone", clone.id, source.id)
        return clone

    # -- composition ---------------------------------------------------
    def compose(self, document_id: str) -> Composition:
        """Resolve a document into the ordered block flow."""
        document = self.document(document_id)
        theme = self.theme(document.theme_id)
        template = self.template(document.template_id)
        report = validate_composition_inputs(theme, template, document)
        _raise_for(report, "invalid_document")
        sections: list[ComposedSection] = []
        for section in document.sections:
            sections.append(
                ComposedSection(
                    section_id=section.id,
                    title=section.title,
                    level=section.level,
                    page_kind=PageKind.CONTENT,
                    blocks=section.blocks,
                    page_break_before=section.page_break_before,
                )
            )
        for position, section in enumerate(document.appendix):
            sections.append(
                ComposedSection(
                    section_id=section.id,
                    title=section.title,
                    level=section.level,
                    page_kind=PageKind.APPENDIX,
                    blocks=section.blocks,
                    page_break_before=section.page_break_before or position == 0,
                )
            )
        return Composition(
            document=document,
            theme=theme,
            layout=document.layout,
            sections=tuple(sections),
        )

    def paginate(self, document_id: str) -> Pagination:
        """Paginate a document deterministically."""
        return paginate_composition(self.compose(document_id))

    def render(self, document_id: str) -> RenderedReport:
        """Render every export format for a document."""
        composition = self.compose(document_id)
        pagination = paginate_composition(composition)
        rendered = render_report(composition.document, composition, pagination)
        self._record("document.render", document_id, rendered_checksum(rendered))
        return rendered

    def export(self, document_id: str, format_name: ExportFormat | str) -> str:
        """Render one export format for a document."""
        validate_format = validate_export_format(format_name)
        if validate_format:
            raise ReportStudioError(validate_format[0].code, validate_format[0].message)
        return export_body(self.render(document_id), ExportFormat.parse(format_name))

    def page(self, document_id: str, number: int) -> Page:
        """Return one paginated page or raise a structured error."""
        pagination = self.paginate(document_id)
        page = pagination.page(number)
        if page is None:
            raise ReportStudioError("unknown_page", f"Unknown page: {number}")
        return page

    def outline(self, document_id: str) -> tuple[OutlineEntry, ...]:
        """Return the document outline with resolved page numbers."""
        document = self.document(document_id)
        pagination = self.paginate(document_id)
        entries: list[OutlineEntry] = []
        for section in document.sections:
            entries.append(
                OutlineEntry(
                    section_id=section.id,
                    title=section.title,
                    level=section.level,
                    page=pagination.page_for(section.id),
                    block_count=section.block_count,
                )
            )
        for section in document.appendix:
            entries.append(
                OutlineEntry(
                    section_id=section.id,
                    title=section.title,
                    level=section.level,
                    page=pagination.page_for(section.id),
                    block_count=section.block_count,
                    appendix=True,
                )
            )
        return tuple(entries)

    def outline_tree(self, document_id: str) -> tuple[dict[str, object], ...]:
        """Return the document outline nested by level."""
        return outline_tree(self.outline(document_id))

    # -- validation and health -----------------------------------------
    def _validate_document(self, document: ReportDocument) -> None:
        report = validate_document(
            document.as_dict(),
            known_theme_ids=self.theme_ids(),
            known_template_ids=self.store.ids("template"),
        )
        _raise_for(report, "invalid_document")
        template = self.template(document.template_id)
        theme = self.theme(document.theme_id)
        _raise_for(
            validate_composition_inputs(theme, template, document),
            "invalid_document",
        )

    def validate_document_payload(self, raw: Mapping[str, Any]) -> ValidationReport:
        """Validate a raw document mapping against the live registries."""
        return validate_document(
            raw,
            known_theme_ids=self.theme_ids(),
            known_template_ids=self.store.ids("template"),
        )

    def validate_all(self) -> dict[str, object]:
        """Validate every stored document and template."""
        document_issues = 0
        template_issues = 0
        for document in self.documents():
            report = self.validate_document_payload(document.as_dict())
            document_issues += len(report.errors)
        for template in self.templates():
            report = validate_template(template.as_dict())
            template_issues += len(report.errors)
        return {
            "ok": document_issues == 0 and template_issues == 0,
            "documents": len(self.documents()),
            "templates": len(self.templates()),
            "themes": len(self._themes),
            "document_issues": document_issues,
            "template_issues": template_issues,
            "store_integrity": list(self.store.integrity_check()),
        }

    def stats(self) -> dict[str, object]:
        """Return counters for health and dashboard endpoints."""
        return {
            "themes": len(self._themes),
            "templates": len(self.templates()),
            "documents": len(self.documents()),
            "audit_entries": len(self._audit),
            "document_sequence": self._document_sequence,
            "store": self.store.stats(),
            "default_theme": DEFAULT_THEME_ID,
            "default_template": DEFAULT_TEMPLATE_ID,
        }

    def health_report(self) -> dict[str, object]:
        """Return a compact health payload."""
        store_stats = self.store.stats()
        integrity = store_stats.get("integrity", [])
        healthy = not integrity
        return {
            "status": "ok" if healthy else "degraded",
            "themes": len(self._themes),
            "templates": len(self.templates()),
            "documents": len(self.documents()),
            "store_records": store_stats.get("records", 0),
            "store_revisions": store_stats.get("revisions", 0),
            "integrity": integrity,
        }

    # -- snapshots -----------------------------------------------------
    def snapshot(self) -> dict[str, object]:
        """Return a restorable snapshot of the store and counters."""
        payload = self.store.snapshot()
        payload["document_sequence"] = self._document_sequence
        payload["audit_sequence"] = self._audit_sequence
        return payload

    def restore(self, snapshot: Mapping[str, Any]) -> None:
        """Restore the store and counters from a snapshot."""
        self.store.restore(snapshot)
        sequence = snapshot.get("document_sequence", 0)
        self._document_sequence = int(sequence) if isinstance(sequence, int) else 0
        for document_id in self.store.ids("document"):
            tail = document_id.rsplit("-", 1)[-1]
            if tail.isdigit():
                self._document_sequence = max(self._document_sequence, int(tail))
        audit_sequence = snapshot.get("audit_sequence", 0)
        self._audit_sequence = int(audit_sequence) if isinstance(audit_sequence, int) else 0
        self._audit = []


def create_service(
    store: ReportStore | None = None,
    themes: Iterable[Theme] | None = None,
    templates: Iterable[ReportTemplate] | None = None,
) -> ReportStudioService:
    """Build a service with the built-in registries seeded."""
    return ReportStudioService(store=store, themes=themes, templates=templates)


def default_theme() -> Theme:
    """Return the default built-in theme."""
    return builtin_theme(DEFAULT_THEME_ID)
