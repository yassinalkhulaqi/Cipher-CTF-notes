"""Tests for report studio validation."""

from __future__ import annotations

from redscribe.v6.report_studio.types import (
    CoverPage,
    PageLayout,
    ReportDocument,
    ReportTemplate,
    Section,
    Theme,
    ValidationIssue,
)
from redscribe.v6.report_studio.validation import (
    CODE_DUPLICATE_ID,
    CODE_INVALID_COLOR,
    CODE_INVALID_ENUM,
    CODE_INVALID_ID,
    CODE_INVALID_TYPE,
    CODE_INVALID_VALUE,
    CODE_MISSING_FIELD,
    CODE_MISSING_SECTION,
    CODE_OUT_OF_RANGE,
    CODE_UNKNOWN_FIELD,
    CODE_UNKNOWN_TEMPLATE,
    CODE_UNKNOWN_THEME,
    ValidationReport,
    fingerprint,
    issue,
    validate_block,
    validate_composition_inputs,
    validate_document,
    validate_export_format,
    validate_id_value,
    validate_margins,
    validate_page_layout,
    validate_palette,
    validate_section,
    validate_snapshot,
    validate_template,
    validate_template_reference,
    validate_text_value,
    validate_theme,
    validate_theme_reference,
    validate_type_style,
    validate_typography,
)


class TestValidationReport:
    def test_accumulates(self) -> None:
        report = ValidationReport()
        assert report.ok
        report.error("bad", "First")
        report.error("worse", "Second", "a.b")
        assert not report.ok
        assert len(report.errors) == 2
        assert report.first() == ValidationIssue("bad", "First")
        assert report.codes() == ("bad", "worse")
        payload = report.as_dict()
        assert payload["count"] == 2
        assert payload["ok"] is False

    def test_check_and_merge(self) -> None:
        report = ValidationReport()
        assert report.check(True, "bad", "Nope")
        assert report.ok
        assert not report.check(False, "bad", "Nope", "x")
        other = ValidationReport.of([issue("other", "Other")])
        report.merge(other)
        assert report.codes() == ("bad", "other")

    def test_empty_first(self) -> None:
        assert ValidationReport().first() is None
        assert ValidationReport().as_dict()["issues"] == []


class TestScalarValidators:
    def test_id(self) -> None:
        assert validate_id_value("doc-1") == ()
        assert validate_id_value("-bad")[0].code == "invalid_id"
        assert validate_id_value("has space")[0].code == "invalid_id"
        assert validate_id_value("")[0].code == "invalid_id"
        assert validate_id_value(5)[0].code == "invalid_type"
        assert validate_id_value("x" * 65)[0].code == "too_long"

    def test_text(self) -> None:
        assert validate_text_value("hello", "t") == ()
        assert validate_text_value("", "t")[0].code == "invalid_value"
        assert validate_text_value("", "t", allow_empty=True) == ()
        assert validate_text_value(3, "t")[0].code == "invalid_type"
        assert validate_text_value("x" * 11, "t", maximum=10)[0].code == "too_long"

    def test_export_format(self) -> None:
        assert validate_export_format("markdown") == ()
        assert validate_export_format("pdf")[0].code == CODE_INVALID_ENUM

    def test_fingerprint(self) -> None:
        assert fingerprint({"a": 1}) == fingerprint({"a": 1})
        assert fingerprint({"a": 1}) != fingerprint({"a": 2})
        assert len(fingerprint([])) == 64


class TestLayoutValidators:
    def test_margins(self) -> None:
        assert validate_margins({"top": 10, "right": 10, "bottom": 10, "left": 10}).ok
        assert validate_margins({"top": -1}).codes() == (CODE_OUT_OF_RANGE,)
        assert validate_margins({"top": "wide"}).codes() == (CODE_INVALID_TYPE,)
        assert validate_margins({"middle": 1}).codes() == (CODE_UNKNOWN_FIELD,)
        assert validate_margins("wide").codes() == (CODE_INVALID_TYPE,)
        assert validate_margins(PageLayout().margins).ok

    def test_page_layout(self) -> None:
        assert validate_page_layout(PageLayout()).ok
        report = validate_page_layout(
            {
                "size": "Legal",
                "orientation": "diagonal",
                "margins": {"top": -5},
                "header_height": 999,
                "show_header": "yes",
                "header_text": 4,
                "unknown": 1,
            }
        )
        codes = report.codes()
        assert CODE_INVALID_ENUM in codes
        assert CODE_OUT_OF_RANGE in codes
        assert CODE_INVALID_TYPE in codes
        assert CODE_UNKNOWN_FIELD in codes
        assert validate_page_layout([], "layout").codes() == (CODE_INVALID_TYPE,)

    def test_type_style(self) -> None:
        assert validate_type_style({"size": 10, "weight": 400}, "s").ok
        report = validate_type_style(
            {
                "size": 1,
                "line_height": 9,
                "weight": 450,
                "letter_spacing": 20,
                "extra": True,
            },
            "s",
        )
        assert report.codes().count(CODE_OUT_OF_RANGE) == 4
        assert CODE_UNKNOWN_FIELD in report.codes()

    def test_typography_and_palette(self) -> None:
        assert validate_typography({"body": {"size": 10}}).ok
        assert validate_typography({"body": {"size": 1}}).codes() == (CODE_OUT_OF_RANGE,)
        assert validate_typography("big").codes() == (CODE_INVALID_TYPE,)
        assert validate_palette({"ink": "#aabbcc"}).ok
        assert validate_palette({"ink": "black"}).codes() == (CODE_INVALID_COLOR,)
        assert validate_palette({"ink": "#gggggg"}).codes() == (CODE_INVALID_COLOR,)
        assert validate_palette({"sparkle": "#ffffff"}).codes() == (CODE_UNKNOWN_FIELD,)

    def test_theme(self) -> None:
        assert validate_theme(Theme(id="t", name="T")).ok
        assert validate_theme(Theme(id="t", name="T").as_dict()).ok
        report = validate_theme({"id": "", "name": "", "palette": {"ink": "nope"}})
        assert CODE_INVALID_ID in report.codes()
        assert CODE_INVALID_COLOR in report.codes()
        assert validate_theme("dark").codes() == (CODE_INVALID_TYPE,)
        report = validate_theme(
            {"id": "t", "name": "T", "spacing": {"unit": -1, "weird": 2}, "monochrome": "yes"}
        )
        assert CODE_OUT_OF_RANGE in report.codes()
        assert CODE_UNKNOWN_FIELD in report.codes()
        assert CODE_INVALID_TYPE in report.codes()


class TestBlockValidators:
    def test_heading(self) -> None:
        assert validate_block({"kind": "heading", "block_id": "h1", "text": "Title"}).ok
        codes = validate_block({"kind": "heading", "block_id": "", "text": "", "level": 9}).codes()
        assert CODE_INVALID_ID in codes
        assert CODE_INVALID_VALUE in codes
        assert CODE_OUT_OF_RANGE in codes

    def test_unknown_kind(self) -> None:
        assert validate_block({"kind": "sandwich"}).codes() == ("invalid_kind",)
        assert validate_block("block").codes() == (CODE_INVALID_TYPE,)
        bare = validate_block({"kind": "paragraph"}).codes()
        assert CODE_MISSING_FIELD in bare
        assert CODE_INVALID_TYPE in bare

    def test_paragraph_and_code(self) -> None:
        assert validate_block({"kind": "paragraph", "block_id": "p", "text": "Hi"}).ok
        assert validate_block(
            {"kind": "paragraph", "block_id": "p", "text": "Hi", "align": "middle"}
        ).codes() == (CODE_INVALID_ENUM,)
        assert validate_block({"kind": "code", "block_id": "c", "code": "x = 1"}).ok
        assert validate_block({"kind": "code", "block_id": "c", "code": ""}).codes() == (
            CODE_INVALID_VALUE,
        )

    def test_table(self) -> None:
        good = {
            "kind": "table",
            "block_id": "t",
            "columns": ["A", "B"],
            "rows": [["1", "2"]],
        }
        assert validate_block(good).ok
        mismatch = {**good, "rows": [["1"]]}
        assert validate_block(mismatch).codes() == (CODE_INVALID_VALUE,)
        assert validate_block({**good, "columns": "AB"}).codes() == (CODE_INVALID_TYPE,)
        assert CODE_INVALID_VALUE in validate_block({**good, "columns": []}).codes()

    def test_image(self) -> None:
        assert validate_block({"kind": "image", "block_id": "i", "alt": "Alt"}).ok
        report = validate_block(
            {"kind": "image", "block_id": "i", "alt": "Alt", "mime": "image/tiff", "width_px": -2}
        )
        assert report.codes() == (CODE_INVALID_ENUM, CODE_OUT_OF_RANGE)

    def test_findings(self) -> None:
        good = {
            "kind": "findings",
            "block_id": "f",
            "title": "Findings",
            "findings": [{"finding_id": "F-1", "title": "One", "severity": "high", "cvss": 8.0}],
        }
        assert validate_block(good).ok
        bad = {
            **good,
            "findings": [{"finding_id": "", "title": "", "severity": "nope", "cvss": 22}],
        }
        codes = validate_block(bad).codes()
        assert CODE_INVALID_ID in codes
        assert CODE_INVALID_ENUM in codes
        assert CODE_OUT_OF_RANGE in codes
        assert validate_block({**good, "findings": "none"}).codes() == (CODE_INVALID_TYPE,)

    def test_quote_list_break(self) -> None:
        assert validate_block({"kind": "quote", "block_id": "q", "text": "Hi"}).ok
        assert validate_block({"kind": "list", "block_id": "l", "items": ["a"]}).ok
        assert validate_block({"kind": "list", "block_id": "l", "items": []}).codes() == (
            CODE_INVALID_VALUE,
        )
        assert validate_block(
            {"kind": "list", "block_id": "l", "items": ["a"], "ordered": "yes"}
        ).codes() == (CODE_INVALID_TYPE,)
        assert validate_block({"kind": "page_break", "block_id": "b"}).ok
        assert validate_block({"kind": "divider", "block_id": "d"}).ok


class TestSectionAndTemplateValidators:
    def test_section(self) -> None:
        good = {
            "id": "s1",
            "title": "One",
            "blocks": [{"kind": "paragraph", "block_id": "p1", "text": "Hi"}],
        }
        assert validate_section(good).ok
        assert validate_section(Section("s1", "One")).ok
        duplicate = {**good, "blocks": [*good["blocks"], *good["blocks"]]}
        assert validate_section(duplicate).codes() == (CODE_DUPLICATE_ID,)
        assert validate_section({"id": "s1"}).codes()[0] == CODE_MISSING_FIELD
        assert validate_section({**good, "blocks": "many"}).codes() == (CODE_INVALID_TYPE,)
        assert validate_section({**good, "level": 9}).codes() == (CODE_OUT_OF_RANGE,)
        assert validate_section({**good, "extra": 1}).codes() == (CODE_UNKNOWN_FIELD,)
        assert validate_section([], "s").codes() == (CODE_INVALID_TYPE,)

    def test_template(self) -> None:
        good = {
            "id": "tpl",
            "name": "Template",
            "sections": [{"id": "one", "title": "One"}, {"id": "two", "title": "Two"}],
        }
        assert validate_template(good).ok
        assert validate_template(ReportTemplate(id="tpl", name="Template")).ok
        duplicate = {
            **good,
            "sections": [{"id": "one", "title": "One"}, {"id": "one", "title": "Again"}],
        }
        assert CODE_DUPLICATE_ID in validate_template(duplicate).codes()
        assert validate_template({"sections": "none"}).codes()[0] == CODE_MISSING_FIELD
        report = validate_template({**good, "widow_lines": 0, "include_toc": "yes", "extra": 1})
        assert CODE_OUT_OF_RANGE in report.codes()
        assert CODE_INVALID_TYPE in report.codes()
        assert CODE_UNKNOWN_FIELD in report.codes()
        assert (
            validate_template({**good, "sections": [{"title": "No id"}]})
            .codes()
            .count(CODE_MISSING_FIELD)
            == 1
        )


class TestDocumentValidator:
    def _document(self) -> dict[str, object]:
        return ReportDocument(
            id="doc-1",
            title="Report",
            template_id="blank-report",
            sections=(Section("one", "One"),),
            cover=CoverPage("Report"),
        ).as_dict()

    def test_valid(self) -> None:
        assert validate_document(self._document()).ok
        assert validate_document(
            ReportDocument(id="doc-1", title="R", template_id="blank-report")
        ).ok

    def test_references(self) -> None:
        raw = self._document()
        report = validate_document(
            {**raw, "theme_id": "missing", "template_id": "gone"},
            known_theme_ids=["print-classic"],
            known_template_ids=["blank-report"],
        )
        assert CODE_UNKNOWN_THEME in report.codes()
        assert CODE_UNKNOWN_TEMPLATE in report.codes()

    def test_structural_errors(self) -> None:
        raw = self._document()
        report = validate_document(
            {
                **raw,
                "title": "",
                "metadata": {"bad key": ""},
                "sections": [raw["sections"][0], raw["sections"][0]],  # type: ignore[index]
                "cover": {"subtitle": "x"},
                "revision": -1,
                "widow_lines": 0,
                "surprise": True,
            }
        )
        codes = report.codes()
        assert CODE_MISSING_FIELD in codes
        assert CODE_DUPLICATE_ID in codes
        assert CODE_OUT_OF_RANGE in codes
        assert CODE_UNKNOWN_FIELD in codes
        assert validate_document({**raw, "sections": "no"}).codes() == (CODE_INVALID_TYPE,)
        assert validate_document("doc").codes() == (CODE_INVALID_TYPE,)

    def test_composition_inputs(self) -> None:
        document = ReportDocument(
            id="doc-1",
            title="Report",
            template_id="tpl",
            theme_id="theme",
            sections=(Section("one", "One"),),
        )
        template = ReportTemplate(
            id="tpl",
            name="T",
            theme_id="theme",
            sections=(),
        )
        theme = Theme(id="theme", name="Theme")
        assert validate_composition_inputs(theme, template, document).ok
        wrong = ReportDocument(
            id="doc-1",
            title="Report",
            template_id="other",
            theme_id="other",
            sections=(),
            cover=CoverPage("Different"),
        )
        report = validate_composition_inputs(theme, template, wrong)
        codes = report.codes()
        assert codes.count("invalid_value") == 3
        required = ReportTemplate(
            id="tpl",
            name="T",
            theme_id="theme",
            sections=(),
        )
        from redscribe.v6.report_studio.types import TemplateSection

        required = required.with_section(TemplateSection("must", "Must", required=True))
        assert (
            CODE_MISSING_SECTION in validate_composition_inputs(theme, required, document).codes()
        )


class TestReferenceAndSnapshotValidators:
    def test_references(self) -> None:
        assert validate_theme_reference("print-classic", ["print-classic"]) == ()
        assert validate_theme_reference("gone", ["print-classic"])[0].code == CODE_UNKNOWN_THEME
        assert validate_template_reference("tpl", ["tpl"]) == ()
        assert validate_template_reference("gone", ["tpl"])[0].code == CODE_UNKNOWN_TEMPLATE
        assert validate_theme_reference(9, ["print-classic"])[0].code == "invalid_type"

    def test_snapshot(self) -> None:
        from redscribe.v6.report_studio.storage import ReportStore
        from redscribe.v6.report_studio.types import ReportTemplate

        store = ReportStore()
        template = ReportTemplate(id="tpl", name="T")
        store.put("template", template.id, template.as_dict())
        snapshot = store.snapshot()
        assert validate_snapshot(snapshot).ok
        broken = {**snapshot, "version": 2, "entries": [{"kind": "template"}]}
        codes = validate_snapshot(broken).codes()
        assert "invalid_value" in codes
        assert CODE_MISSING_FIELD in codes
        assert validate_snapshot("nope").codes() == (CODE_INVALID_TYPE,)
        bad_checksum = {
            "version": 1,
            "sequence": 0,
            "entries": [
                {"kind": "template", "id": "t", "revision": 1, "checksum": "x", "payload": {}}
            ],
            "history": [],
        }
        assert "invalid_checksum" in validate_snapshot(bad_checksum).codes()

    def test_snapshot_validates_payloads(self) -> None:
        snapshot = {
            "version": 1,
            "sequence": 1,
            "entries": [
                {
                    "kind": "document",
                    "id": "doc-1",
                    "revision": 1,
                    "checksum": "a" * 64,
                    "payload": {"id": "doc-1"},
                }
            ],
            "history": [],
        }
        assert CODE_MISSING_FIELD in validate_snapshot(snapshot).codes()
