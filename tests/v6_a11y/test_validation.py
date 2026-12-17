"""Tests for the UI-tree audit engine and payload validators."""

from __future__ import annotations

import pytest

from redscribe.v6.a11y.types import (
    AuditReport,
    LocaleCatalog,
    RuleId,
    UiNode,
    demo_tree,
)
from redscribe.v6.a11y.validation import (
    KNOWN_STATES,
    audit_ui_tree,
    parse_node_payload,
    resolve_checked,
    rule_catalog,
    state_role_mismatch,
    translation_issues,
    validate_catalog_messages,
    validate_catalog_payload,
    validate_contrast_payload,
    validate_keyboard_payload,
    validate_node_payload,
    validate_palette_payload,
    validate_settings_payload,
    validate_shortcut_payload,
    validate_state_value,
)


def clean_tree() -> UiNode:
    return UiNode(
        id="app",
        role="main",
        children=(
            UiNode(
                id="nav",
                role="navigation",
                label="Primary",
                children=(UiNode(id="home", role="link", text="Home"),),
            ),
            UiNode(id="title", role="heading", text="Dashboard", state={"level": 1}),
            UiNode(
                id="body",
                role="paragraph",
                text="Hello",
                foreground="#111111",
                background="#ffffff",
            ),
            UiNode(
                id="refresh",
                role="button",
                label="Refresh",
                state={"expanded": False},
            ),
        ),
    )


def rules_of(report: AuditReport) -> set[RuleId]:
    return {issue.rule for issue in report.issues}


class TestAudit:
    def test_demo_tree(self) -> None:
        tree = demo_tree()
        report = audit_ui_tree(tree)
        assert report.node_count == tree.size
        assert report.max_depth == tree.depth
        assert not report.passed
        assert report.score < 100
        assert report.issues[0].severity.value == "error"
        found = rules_of(report)
        assert RuleId.NAME_MISSING in found
        assert RuleId.HEADING_ORDER in found
        assert RuleId.STATE_INVALID in found
        assert RuleId.LIST_STRUCTURE in found
        assert RuleId.CONTRAST_FAIL in found
        assert report.summary().endswith(str(report.score))

    def test_clean_tree(self) -> None:
        report = audit_ui_tree(clean_tree())
        assert report.issues == ()
        assert report.passed
        assert report.score == 100
        assert report.by_severity() == {"error": 0, "warning": 0, "info": 0}

    def test_rule_subset(self) -> None:
        report = audit_ui_tree(demo_tree(), rules=[RuleId.HEADING_ORDER])
        assert rules_of(report) == {RuleId.HEADING_ORDER}
        assert report.rules == (RuleId.HEADING_ORDER,)

    def test_duplicate_ids(self) -> None:
        tree = UiNode(
            id="root",
            role="main",
            children=(
                UiNode(id="dup", role="paragraph", text="a"),
                UiNode(id="dup", role="paragraph", text="b"),
            ),
        )
        report = audit_ui_tree(tree)
        duplicates = report.of_rule(RuleId.ID_DUPLICATE)
        assert len(duplicates) == 1
        assert duplicates[0].path == "root.children[1]"

    def test_hidden_focusable(self) -> None:
        tree = UiNode(
            id="root",
            role="main",
            children=(
                UiNode(id="hidden", role="button", label="Go", state={"hidden": True}),
                UiNode(
                    id="nested",
                    role="group",
                    state={"hidden": True},
                    children=(UiNode(id="inside", role="link", text="Inside"),),
                ),
            ),
        )
        issues = audit_ui_tree(tree).of_rule(RuleId.FOCUS_HIDDEN)
        assert [issue.node_id for issue in issues] == ["hidden", "inside"]

    def test_positive_tabindex(self) -> None:
        tree = UiNode(
            id="root",
            role="main",
            children=(UiNode(id="a", role="button", label="A", state={"tabindex": 2}),),
        )
        issues = audit_ui_tree(tree).of_rule(RuleId.FOCUS_POSITIVE_TABINDEX)
        assert len(issues) == 1
        assert issues[0].severity.value == "warning"

    def test_invalid_role(self) -> None:
        tree = UiNode(
            id="root",
            role="main",
            children=(UiNode(id="weird", role="widget"),),
        )
        issues = audit_ui_tree(tree).of_rule(RuleId.ROLE_INVALID)
        assert len(issues) == 1
        assert "widget" in issues[0].message

    def test_contrast_invalid_color(self) -> None:
        tree = UiNode(
            id="root",
            role="main",
            children=(UiNode(id="c", role="paragraph", foreground="#zzz", background="#fff"),),
        )
        assert len(audit_ui_tree(tree).of_rule(RuleId.CONTRAST_INVALID)) == 1

    def test_missing_landmarks(self) -> None:
        issues = audit_ui_tree(UiNode(id="solo", role="paragraph", text="x")).of_rule(
            RuleId.LANDMARK_MISSING
        )
        assert len(issues) == 1
        assert "no landmark" in issues[0].message
        no_main = UiNode(
            id="root",
            role="navigation",
            label="Nav",
            children=(UiNode(id="link", role="link", text="L"),),
        )
        main_issues = audit_ui_tree(no_main).of_rule(RuleId.LANDMARK_MISSING)
        assert len(main_issues) == 1
        assert "main" in main_issues[0].message

    def test_heading_rules(self) -> None:
        tree = UiNode(
            id="root",
            role="main",
            children=(
                UiNode(id="h", role="heading", text="Title"),
                UiNode(id="empty", role="heading", state={"level": 1}),
            ),
        )
        report = audit_ui_tree(tree)
        assert len(report.of_rule(RuleId.HEADING_LEVEL)) == 1
        assert len(report.of_rule(RuleId.HEADING_EMPTY)) == 1

    def test_state_mismatch_and_unknown(self) -> None:
        tree = UiNode(
            id="root",
            role="main",
            children=(
                UiNode(id="link", role="link", text="L", state={"checked": True}),
                UiNode(id="odd", role="paragraph", text="p", state={"mystery": 1}),
            ),
        )
        report = audit_ui_tree(tree)
        assert len(report.of_rule(RuleId.STATE_ROLE_MISMATCH)) == 1
        assert len(report.of_rule(RuleId.STATE_UNKNOWN)) == 1

    def test_requires_ui_node(self) -> None:
        with pytest.raises(ValueError):
            audit_ui_tree({"id": "x"})  # type: ignore[arg-type]

    def test_rule_catalog(self) -> None:
        catalog = rule_catalog()
        assert len(catalog) == len(RuleId)
        assert catalog[0]["rule"] == sorted(rule.value for rule in RuleId)[0]
        assert all(entry["severity"] in {"error", "warning", "info"} for entry in catalog)


class TestStateHelpers:
    @pytest.mark.parametrize(
        ("name", "value", "valid"),
        [
            ("checked", True, True),
            ("checked", "mixed", True),
            ("checked", "yes", False),
            ("expanded", False, True),
            ("expanded", "yes", False),
            ("level", 2, True),
            ("level", 0, False),
            ("level", True, False),
            ("live", "polite", True),
            ("live", "loud", False),
            ("current", "page", True),
            ("invalid", "spelling", True),
            ("tabindex", -1, True),
            ("tabindex", "1", False),
            ("value_now", 1.5, True),
            ("value_now", float("nan"), False),
        ],
    )
    def test_values(self, name: str, value: object, valid: bool) -> None:
        assert (validate_state_value(name, value) is None) is valid

    def test_known_states(self) -> None:
        assert "expanded" in KNOWN_STATES
        assert validate_state_value("mystery", 1) is None

    def test_role_mismatch(self) -> None:
        assert state_role_mismatch("checkbox", "checked") is None
        assert state_role_mismatch("link", "checked") is not None
        assert state_role_mismatch("button", "expanded") is None
        assert state_role_mismatch("paragraph", "expanded") is not None
        assert state_role_mismatch("button", "pressed") is None
        assert state_role_mismatch("heading", "level") is None
        assert state_role_mismatch("tab", "selected") is None


class TestPayloadValidators:
    def test_node(self) -> None:
        good = {
            "id": "root",
            "role": "main",
            "children": [{"id": "child", "role": "button", "label": "Go"}],
        }
        assert validate_node_payload(good).ok
        report = validate_node_payload({"role": "main", "extra": 1})
        codes = [issue.code for issue in report.issues]
        assert "missing_field" in codes
        assert "unknown_field" in codes
        assert not validate_node_payload({"id": "x", "role": "main", "children": "no"}).ok
        assert not validate_node_payload({"id": "x", "role": "main", "focusable": "yes"}).ok
        assert not validate_node_payload({"id": "x", "role": "main", "text_size": "huge"}).ok
        assert not validate_node_payload("nope").ok

    def test_parse_node(self) -> None:
        node, report = parse_node_payload(
            {"id": "root", "role": "main", "children": [{"id": "c", "role": "link"}]}
        )
        assert report.ok
        assert node is not None
        assert node.children[0].id == "c"
        node, report = parse_node_payload({"role": "main"})
        assert node is None
        assert not report.ok

    def test_settings(self) -> None:
        assert validate_settings_payload({"locale": "ar", "reading_mode": "dyslexia"}).ok
        assert not validate_settings_payload({"mystery": 1}).ok
        assert not validate_settings_payload({"reading_mode": "comic"}).ok
        assert not validate_settings_payload({"motion_preference": "warp"}).ok
        assert not validate_settings_payload({"reduced_motion": "yes"}).ok
        assert not validate_settings_payload({"locale": "!!"}).ok
        assert not validate_settings_payload([]).ok

    def test_catalog(self) -> None:
        good = {
            "locale": "en",
            "messages": {"hello": "Hello {name}"},
            "fallbacks": ["ar"],
            "label": "English",
        }
        assert validate_catalog_payload(good).ok
        assert not validate_catalog_payload({"messages": {}}).ok
        assert not validate_catalog_payload({"locale": "en", "messages": []}).ok
        assert not validate_catalog_payload({"locale": "en", "messages": {"k": 1}}).ok
        assert not validate_catalog_payload({"locale": "en", "messages": {"k": "{broken"}}).ok
        assert not validate_catalog_payload({"locale": "en", "fallbacks": "ar"}).ok
        assert not validate_catalog_payload({"locale": "en", "extra": True}).ok
        assert not validate_catalog_payload([]).ok

    def test_catalog_messages(self) -> None:
        good = LocaleCatalog("en", {"a.one": "{n} a", "a.other": "{n} b"})
        assert validate_catalog_messages(good).ok
        bad = LocaleCatalog("en", {"a.one": "{n} a", "a.other": "{m} b"})
        report = validate_catalog_messages(bad)
        assert not report.ok
        assert report.issues[0].code == "placeholder_mismatch"
        assert not validate_catalog_messages("nope").ok

    def test_contrast(self) -> None:
        assert validate_contrast_payload({"foreground": "#000", "background": "#fff"}).ok
        assert not validate_contrast_payload({"foreground": "#000"}).ok
        assert not validate_contrast_payload({"foreground": "nope", "background": "#fff"}).ok
        assert not validate_contrast_payload(
            {"foreground": "#000", "background": "#fff", "minimum": 0}
        ).ok
        assert not validate_contrast_payload(
            {"foreground": "#000", "background": "#fff", "large": "yes"}
        ).ok
        assert not validate_contrast_payload(
            {"foreground": "#000", "background": "#fff", "extra": 1}
        ).ok

    def test_palette(self) -> None:
        assert validate_palette_payload({"ink": "#000000", "paper": "#ffffff"}).ok
        assert not validate_palette_payload({"ink": "#000000"}).ok
        assert not validate_palette_payload({"ink": "black", "paper": "#ffffff"}).ok
        assert not validate_palette_payload({"ink": 1, "paper": "#ffffff"}).ok
        assert not validate_palette_payload([]).ok

    def test_shortcut(self) -> None:
        good = {"id": "test.save", "title": "Save", "chord": "ctrl+s"}
        assert validate_shortcut_payload(good).ok
        assert validate_shortcut_payload({**good, "chord": {"modifiers": ["ctrl"], "key": "s"}}).ok
        assert not validate_shortcut_payload({"id": "test.save"}).ok
        assert not validate_shortcut_payload({**good, "id": "Bad ID"}).ok
        assert not validate_shortcut_payload({**good, "chord": "ctrl+"}).ok
        assert not validate_shortcut_payload({**good, "extra": 1}).ok
        assert not validate_shortcut_payload("nope").ok

    def test_keyboard(self) -> None:
        entry = {"id": "test.save", "title": "Save", "chord": "ctrl+s"}
        assert validate_keyboard_payload({"shortcuts": [entry]}).ok
        assert not validate_keyboard_payload({}).ok
        assert not validate_keyboard_payload({"shortcuts": "nope"}).ok
        assert not validate_keyboard_payload({"shortcuts": [entry, entry]}).ok
        assert not validate_keyboard_payload({"shortcuts": [{"id": "x"}]}).ok
        assert not validate_keyboard_payload([]).ok

    def test_resolve_checked(self) -> None:
        catalogs = {"en": LocaleCatalog("en", {"hello": "Hello"})}
        found = resolve_checked(catalogs, "hello", locale="en")
        assert found.found
        missing = resolve_checked(catalogs, "absent", locale="en")
        assert not missing.found
        assert [issue.code for issue in missing.issues] == ["missing_message"]
        issues = translation_issues(missing)
        assert issues[0].path == "absent"
