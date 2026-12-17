"""Tests for the immutable a11y/i18n domain contracts."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from redscribe.v6.a11y.types import (
    AA_LARGE,
    AA_NORMAL,
    RULE_META,
    A11ySettings,
    AuditIssue,
    AuditReport,
    ContrastSample,
    Direction,
    IssueSeverity,
    KeyChord,
    LocaleCatalog,
    MotionContext,
    MotionLevel,
    MotionPreference,
    NodeRole,
    PluralCategory,
    ReadingMode,
    ReadingTokens,
    RuleId,
    ServiceEvent,
    UiNode,
    demo_tree,
    direction_for_locale,
    locale_label,
    meets_aa,
    meets_aaa,
    normalize_locale,
    wcag_level,
)


class TestLocales:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("en", "en"),
            ("EN_us", "en-US"),
            ("ar-eg", "ar-EG"),
            ("zh-hant-tw", "zh-Hant-TW"),
            ("en_XA", "en-XA"),
        ],
    )
    def test_normalize(self, raw: str, expected: str) -> None:
        assert normalize_locale(raw) == expected

    @pytest.mark.parametrize("raw", ["", "e", "english language", "-en"])
    def test_normalize_rejects(self, raw: str) -> None:
        with pytest.raises(ValueError):
            normalize_locale(raw)

    def test_direction(self) -> None:
        assert direction_for_locale("ar") is Direction.RTL
        assert direction_for_locale("ar-EG") is Direction.RTL
        assert direction_for_locale("en") is Direction.LTR
        assert direction_for_locale("fr-CA") is Direction.LTR

    def test_labels(self) -> None:
        assert locale_label("ar") == "العربية"
        assert locale_label("en-GB") == "English"
        assert locale_label("xx") == "xx"


class TestEnums:
    def test_severity(self) -> None:
        assert IssueSeverity.parse("ERROR") is IssueSeverity.ERROR
        assert IssueSeverity.ERROR.rank > IssueSeverity.WARNING.rank
        assert IssueSeverity.ERROR.dominates("warning")
        assert not IssueSeverity.INFO.dominates("warning")
        with pytest.raises(ValueError, match="Unknown issue severity"):
            IssueSeverity.parse("fatal")

    def test_rule_ids(self) -> None:
        assert RuleId.parse("A11Y.NAME.MISSING") is RuleId.NAME_MISSING
        with pytest.raises(ValueError, match="Unknown accessibility rule"):
            RuleId.parse("a11y.nope")
        assert set(RULE_META) == set(RuleId)

    def test_roles(self) -> None:
        assert NodeRole.parse(" Button ") is NodeRole.BUTTON
        assert NodeRole.parse(NodeRole.MAIN) is NodeRole.MAIN
        with pytest.raises(ValueError, match="Unknown node role"):
            NodeRole.parse("widget")

    def test_plural_and_reading(self) -> None:
        assert PluralCategory.parse("FEW") is PluralCategory.FEW
        assert ReadingMode.parse("high_contrast") is ReadingMode.HIGH_CONTRAST
        assert MotionPreference.parse("Off") is MotionPreference.OFF
        assert MotionLevel.parse("subtle").scale == pytest.approx(0.6)
        assert not MotionLevel.OFF.animates


class TestContrastMath:
    @pytest.mark.parametrize(
        ("ratio", "large", "expected"),
        [
            (7.5, False, "AAA"),
            (4.6, False, "AA"),
            (3.2, False, "AA Large"),
            (1.5, False, "Fail"),
            (4.6, True, "AAA"),
            (3.2, True, "AA"),
            (2.0, True, "Fail"),
        ],
    )
    def test_levels(self, ratio: float, large: bool, expected: str) -> None:
        assert wcag_level(ratio, large) == expected

    def test_thresholds(self) -> None:
        assert meets_aa(AA_NORMAL)
        assert not meets_aa(AA_NORMAL - 0.1)
        assert meets_aa(AA_LARGE + 0.1, large=True)
        assert not meets_aa(AA_LARGE - 0.1, large=True)
        assert meets_aaa(7.0)
        assert not meets_aaa(4.5)

    def test_sample(self) -> None:
        sample = ContrastSample("body", "#000000", "#ffffff", 21.0)
        assert sample.level == "AAA"
        assert sample.passes
        assert sample.required == AA_NORMAL
        large = ContrastSample("display", "#777777", "#ffffff", 4.4, large=True)
        assert large.required == AA_LARGE
        assert large.passes
        assert sample.as_dict()["level"] == "AAA"

    def test_sample_rejects(self) -> None:
        with pytest.raises(ValueError):
            ContrastSample("bad", "#000000", "#ffffff", 0.2)
        with pytest.raises(ValueError):
            ContrastSample("", "#000000", "#ffffff", 4.0)


class TestUiNode:
    def test_tree_shape(self) -> None:
        tree = demo_tree()
        assert tree.role == "main"
        assert tree.size > 5
        assert tree.depth >= 2
        paths = [path for path, _, _ in tree.walk()]
        assert paths[0] == "root"
        assert "root.children[0]" in paths
        assert tree.find("logo") is not None
        assert tree.find("missing") is None

    def test_accessible_name(self) -> None:
        labeled = UiNode(id="a", role="button", label="Save")
        texted = UiNode(id="b", role="button", text="Cancel")
        empty = UiNode(id="c", role="button")
        assert labeled.accessible_name == "Save"
        assert texted.accessible_name == "Cancel"
        assert empty.accessible_name == ""

    def test_focus_defaults(self) -> None:
        button = UiNode(id="a", role="button")
        assert button.is_focusable
        assert button.is_tabbable
        disabled = UiNode(id="b", role="button", state={"disabled": True})
        assert not disabled.is_focusable
        explicit = UiNode(id="c", role="button", focusable=False)
        assert not explicit.is_focusable
        programmatic = UiNode(id="d", role="button", state={"tabindex": -1})
        assert programmatic.is_focusable
        assert not programmatic.is_tabbable
        assert programmatic.tabindex == -1

    def test_from_dict_roundtrip(self) -> None:
        raw = {
            "id": "root",
            "role": "main",
            "label": "Root",
            "state": {"tabindex": 0},
            "children": [
                {"id": "child", "role": "button", "text": "Go"},
            ],
            "text_size": "large",
        }
        node = UiNode.from_dict(raw)
        assert node.id == "root"
        assert node.children[0].id == "child"
        assert node.text_size == "large"
        assert node.as_dict()["children"][0]["role"] == "button"

    @pytest.mark.parametrize(
        "raw",
        [
            {"role": "main"},
            {"id": "x"},
            {"id": "x", "role": ""},
            {"id": "x", "role": "main", "children": "nope"},
            {"id": "x", "role": "main", "children": [42]},
            {"id": "x", "role": "main", "state": []},
            {"id": "x", "role": "main", "focusable": "yes"},
            {"id": "x", "role": "main", "text_size": "huge"},
        ],
    )
    def test_from_dict_rejects(self, raw: dict[str, object]) -> None:
        with pytest.raises(ValueError):
            UiNode.from_dict(raw)

    def test_immutable(self) -> None:
        node = UiNode(id="a", role="button")
        with pytest.raises(FrozenInstanceError):
            node.id = "b"  # type: ignore[misc]

    def test_state_is_copied(self) -> None:
        state: dict[str, object] = {"expanded": False}
        node = UiNode(id="a", role="button", state=state)
        state["expanded"] = True
        assert node.state["expanded"] is False

    def test_replace_child(self) -> None:
        tree = UiNode(
            id="root",
            role="main",
            children=(UiNode(id="a", role="button"),),
        )
        updated = tree.replace_child(0, UiNode(id="b", role="link", text="B"))
        assert updated.children[0].id == "b"
        assert tree.children[0].id == "a"
        with pytest.raises(IndexError):
            tree.replace_child(3, tree)

    def test_children_of(self) -> None:
        tree = UiNode(
            id="root",
            role="list",
            children=(
                UiNode(id="a", role="listitem"),
                UiNode(id="b", role="paragraph"),
                UiNode(id="c", role="listitem"),
            ),
        )
        assert [child.id for child in tree.children_of("listitem")] == ["a", "c"]


class TestReports:
    def test_issue_conversion(self) -> None:
        issue = AuditIssue(
            rule=RuleId.NAME_MISSING,
            severity=IssueSeverity.ERROR,
            path="root.children[0]",
            message="Button has no accessible name",
            hint="Add a label",
            node_id="save",
        )
        converted = issue.to_validation_issue()
        assert converted.code == "a11y.name.missing"
        assert converted.path == "root.children[0]"
        assert issue.as_dict()["severity"] == "error"

    def test_score_and_build(self) -> None:
        error = AuditIssue(
            rule=RuleId.NAME_MISSING,
            severity=IssueSeverity.ERROR,
            path="root",
            message="m",
            hint="h",
        )
        warning = AuditIssue(
            rule=RuleId.HEADING_ORDER,
            severity=IssueSeverity.WARNING,
            path="root",
            message="m",
            hint="h",
        )
        report = AuditReport.build((warning, error), node_count=3, max_depth=2, rules=RuleId)
        assert report.score == 100 - 12 - 4
        assert not report.passed
        assert len(report.errors) == 1
        assert len(report.warnings) == 1
        assert report.worst() is error
        assert report.by_rule() == {"a11y.heading.order": 1, "a11y.name.missing": 1}
        assert report.by_severity()["error"] == 1
        assert report.summary().startswith("2 issues")
        assert report.of_rule("a11y.name.missing") == (error,)

    def test_score_floor(self) -> None:
        issues = tuple(
            AuditIssue(
                rule=RuleId.ID_DUPLICATE,
                severity=IssueSeverity.ERROR,
                path=f"root.children[{index}]",
                message="dup",
                hint="rename",
            )
            for index in range(20)
        )
        report = AuditReport.build(issues, node_count=21, max_depth=1, rules=())
        assert report.score == 0


class TestValueObjects:
    def test_key_chord(self) -> None:
        chord = KeyChord(modifiers=frozenset({"SHIFT", "ctrl"}), key="K")
        assert chord.canonical == "ctrl+shift+k"
        assert KeyChord(key="?").canonical == "?"
        assert chord.matches(KeyChord(modifiers=frozenset({"ctrl", "shift"}), key="k"))
        with pytest.raises(ValueError):
            KeyChord(modifiers=frozenset({"hyper"}), key="k")
        with pytest.raises(ValueError):
            KeyChord(key="")

    def test_catalog(self) -> None:
        catalog = LocaleCatalog(
            locale="ar-eg",
            messages={"hello": "مرحبا", "bye": "وداعا"},
            fallbacks=("en",),
        )
        assert catalog.locale == "ar-EG"
        assert catalog.language == "ar"
        assert catalog.direction is Direction.RTL
        assert catalog.message_count == 2
        assert catalog.keys() == ("bye", "hello")
        assert catalog.get("hello") == "مرحبا"
        assert catalog.get("missing") is None
        updated = catalog.with_message("welcome", "أهلا")
        assert updated.message_count == 3
        assert catalog.message_count == 2

    def test_catalog_merges(self) -> None:
        base = LocaleCatalog(locale="en", messages={"a": "A", "b": "B"})
        override = LocaleCatalog(locale="en", messages={"b": "B2"})
        merged = base.merged(override)
        assert merged.messages == {"a": "A", "b": "B2"}
        assert merged.payload()["locale"] == "en"

    def test_catalog_rejects(self) -> None:
        with pytest.raises(ValueError):
            LocaleCatalog(locale="en", messages={"bad key": "x"})
        with pytest.raises(ValueError):
            LocaleCatalog(locale="en", messages={"k": 1})  # type: ignore[dict-item]

    def test_reading_tokens(self) -> None:
        tokens = ReadingTokens("Inter", 16.0, 1.5, 0.1, 0.2, 12.0, 720)
        variables = tokens.css_variables()
        assert variables["--v6-a11y-font-size"] == "16.0px"
        assert variables["--v6-a11y-measure"] == "720px"
        assert tokens.as_dict()["line_height"] == 1.5
        with pytest.raises(ValueError):
            ReadingTokens("Inter", 0.0, 1.5, 0.0, 0.0, 0.0, 720)

    def test_motion_context(self) -> None:
        context = MotionContext(reduced_motion=True, preference="subtle")
        assert context.preference is MotionPreference.SUBTLE
        assert context.as_dict()["reduced_motion"] is True
        with pytest.raises(ValueError):
            MotionContext(reduced_motion="yes")  # type: ignore[arg-type]

    def test_settings(self) -> None:
        settings = A11ySettings()
        assert settings.locale == "en"
        patched = settings.patched({"reading_mode": "dyslexia", "locale": "ar"})
        assert patched.reading_mode is ReadingMode.DYSLEXIA
        assert patched.locale == "ar"
        with pytest.raises(ValueError, match="Unknown settings fields"):
            A11ySettings.from_dict({"nope": 1})

    def test_service_event(self) -> None:
        event = ServiceEvent(sequence=1, action="tree.set", detail={"nodes": 3}, revision=1)
        assert event.as_dict()["detail"] == {"nodes": 3}
        with pytest.raises(ValueError):
            ServiceEvent(sequence=-1, action="x")
