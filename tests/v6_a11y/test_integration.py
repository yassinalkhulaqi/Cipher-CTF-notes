"""End-to-end scenarios across the service, API, storage and CLI.

These tests exercise the layer the way a client would: fix a tree through the
API, switch locales, resolve plurals, register shortcuts, take a snapshot and
restore it, and check that the health report tracks all of it.
"""

from __future__ import annotations

import json

import pytest

from redscribe.v6.a11y.api import (
    ROUTE_AUDIT,
    ROUTE_CATALOG_PUT,
    ROUTE_HEALTH,
    ROUTE_LOCALE_SET,
    ROUTE_LOCALES,
    ROUTE_MOTION_SET,
    ROUTE_PALETTE,
    ROUTE_READING_SET,
    ROUTE_SETTINGS_SET,
    ROUTE_SHORTCUT_REGISTER,
    ROUTE_SNAPSHOT,
    ROUTE_VALIDATE,
    A11yApi,
)
from redscribe.v6.a11y.cli import A11yCli
from redscribe.v6.a11y.keyboard import parse_chord
from redscribe.v6.a11y.locale import pseudo_catalog
from redscribe.v6.a11y.service import A11yError, A11yService
from redscribe.v6.a11y.types import (
    LocaleCatalog,
    MotionLevel,
    ReadingMode,
    RuleId,
    ShortcutSpec,
    UiNode,
    demo_tree,
)
from redscribe.v6.a11y.validation import audit_ui_tree, rule_catalog

CLEAN_TREE: dict[str, object] = {
    "id": "app",
    "role": "main",
    "children": [
        {
            "id": "nav",
            "role": "navigation",
            "label": "Primary",
            "children": [{"id": "home", "role": "link", "text": "Home"}],
        },
        {
            "id": "title",
            "role": "heading",
            "text": "Accessibility",
            "state": {"level": 1},
        },
        {
            "id": "body",
            "role": "paragraph",
            "text": "Everything is readable.",
            "foreground": "#111111",
            "background": "#ffffff",
        },
        {
            "id": "refresh",
            "role": "button",
            "label": "Refresh",
            "state": {"expanded": False},
        },
    ],
}


class TestFixTheTree:
    def test_demo_is_degraded_then_clean(self) -> None:
        api = A11yApi(A11yService())
        before = api.handle(ROUTE_AUDIT).data()
        assert before["passed"] is False
        assert before["score"] < 100

        fixed = api.handle(ROUTE_AUDIT, {"tree": CLEAN_TREE})
        assert fixed.ok
        after = fixed.data()
        assert after["passed"] is True
        assert after["issues"] == []
        assert after["score"] == 100

        installed = api.service.set_tree_payload(CLEAN_TREE)
        assert installed.id == "app"
        assert api.service.audit().passed
        assert api.handle(ROUTE_HEALTH).data()["audit"]["passed"] is True

    def test_include_tree_echo(self) -> None:
        api = A11yApi(A11yService())
        reply = api.handle(ROUTE_AUDIT, {"tree": CLEAN_TREE, "include_tree": True})
        data = reply.data()
        assert data["tree"]["id"] == "app"
        assert data["tree"]["children"][0]["id"] == "nav"

    def test_rule_subset_through_api(self) -> None:
        api = A11yApi(A11yService())
        reply = api.handle(ROUTE_AUDIT, {"rules": ["a11y.heading.order"]})
        data = reply.data()
        assert data["rules"] == ["a11y.heading.order"]
        assert {issue["rule"] for issue in data["issues"]} == {"a11y.heading.order"}
        invalid = api.handle(ROUTE_AUDIT, {"rules": "nope"})
        assert invalid.status == 400

    def test_invalid_rule_name(self) -> None:
        api = A11yApi(A11yService())
        reply = api.handle(ROUTE_AUDIT, {"rules": ["a11y.nope"]})
        assert reply.status == 400
        assert reply.error()["code"] == "invalid_request"


class TestLocalesEndToEnd:
    def test_switch_and_translate(self) -> None:
        api = A11yApi(A11yService())
        switched = api.handle(ROUTE_LOCALE_SET, {"locale": "ar-EG"})
        assert switched.data()["settings"]["locale"] == "ar"
        assert switched.data()["direction"] == "rtl"
        assert api.translate("audit.issues", count=2).data()["text"] == "مشكلتان"
        listing = api.handle(ROUTE_LOCALES).data()
        assert listing["active"] == "ar"
        assert [entry["locale"] for entry in listing["locales"]] == ["ar", "en"]

    def test_catalog_fallback_through_api(self) -> None:
        api = A11yApi(A11yService())
        assert api.translate("only.en", locale="ar").data()["found"] is False
        added = api.handle(
            ROUTE_CATALOG_PUT,
            {
                "locale": "ar",
                "messages": {"only.en": "إنجليزي فقط"},
                "fallbacks": ["en"],
            },
        )
        assert added.status == 201
        result = api.translate("only.en", locale="ar").data()
        assert result["text"] == "إنجليزي فقط"
        assert result["locale"] == "ar"

    def test_pseudo_locale_through_api(self) -> None:
        api = A11yApi(A11yService())
        english = api.service.catalog("en")
        assert english is not None
        pseudo = pseudo_catalog(english)
        api.handle(
            ROUTE_CATALOG_PUT,
            {**pseudo.payload(), "label": pseudo.label},
        )
        api.handle(ROUTE_LOCALE_SET, {"locale": "en-XA"})
        result = api.translate("app.title").data()
        assert result["locale"] == "en-XA"
        assert result["text"].startswith("⟦")

    def test_plural_params(self) -> None:
        api = A11yApi(A11yService())
        plain = api.translate("audit.issues", count=1)
        assert plain.data()["text"] == "1 issue"
        # Explicit params win over the injected count placeholder.
        reply = api.translate("audit.issues", count=1, params={"count": "one"})
        assert reply.data()["text"] == "one issue"
        bad = api.handle("a11y.translate", {"key": "x", "params": []})
        assert bad.status == 400
        bad_count = api.handle("a11y.translate", {"key": "x", "count": "many"})
        assert bad_count.status == 400
        no_key = api.handle("a11y.translate", {})
        assert no_key.status == 400


class TestReadingMotionEndToEnd:
    def test_reading_switch(self) -> None:
        api = A11yApi(A11yService())
        high = api.handle(ROUTE_READING_SET, {"mode": "high-contrast"}).data()
        assert high["settings"]["reading_mode"] == "high-contrast"
        assert high["tokens"]["letter_spacing"] == 0.2
        modes = api.handle("a11y.reading.modes").data()
        assert modes["active"] == "high-contrast"
        assert [entry["mode"] for entry in modes["modes"]] == [
            "standard",
            "dyslexia",
            "high-contrast",
        ]

    def test_motion_set(self) -> None:
        api = A11yApi(A11yService())
        reply = api.handle(ROUTE_MOTION_SET, {"preference": "subtle"})
        assert reply.data()["level"] == "subtle"
        assert reply.data()["settings"]["motion_preference"] == "subtle"
        reduced = api.handle(
            ROUTE_MOTION_SET,
            {"preference": "full", "reduced_motion": True},
        )
        assert reduced.data()["level"] == "off"
        bad = api.handle(ROUTE_MOTION_SET, {"preference": "warp"})
        assert bad.status == 400
        bad_flag = api.handle(
            ROUTE_MOTION_SET,
            {"preference": "full", "reduced_motion": "yes"},
        )
        assert bad_flag.status == 400

    def test_palette_audit(self) -> None:
        api = A11yApi(A11yService())
        reply = api.handle(
            ROUTE_PALETTE,
            {
                "palette": {"bg": "#ffffff", "text": "#111111", "faint": "#cccccc"},
            },
        )
        data = reply.data()
        assert len(data["samples"]) == 3
        assert any(not sample["passes"] for sample in data["samples"])
        pairs = api.handle(
            ROUTE_PALETTE,
            {
                "palette": {"bg": "#ffffff", "text": "#111111"},
                "pairs": [["body", "#111111", "#ffffff"]],
            },
        )
        assert pairs.data()["samples"][0]["passes"] is True
        bad_pair = api.handle(
            ROUTE_PALETTE,
            {"palette": {"bg": "#ffffff", "text": "#111111"}, "pairs": [["only"]]},
        )
        assert bad_pair.status == 400


class TestShortcutsEndToEnd:
    def test_register_conflict_and_resolve(self) -> None:
        api = A11yApi(A11yService())
        reply = api.handle(
            ROUTE_SHORTCUT_REGISTER,
            {"id": "custom.palette", "title": "Custom palette", "chord": "ctrl+k"},
        )
        conflicts = reply.data()["conflicts"]
        assert [entry["kind"] for entry in conflicts] == ["duplicate"]
        assert conflicts[0]["shortcut_ids"] == ["command.palette", "custom.palette"]
        # Rebind the custom shortcut to a free chord.
        api.handle(
            ROUTE_SHORTCUT_REGISTER,
            {"id": "custom.palette", "title": "Custom palette", "chord": "ctrl+j"},
        )
        assert api.service.conflicts() == ()

    def test_reserved_shortcut(self) -> None:
        api = A11yApi(A11yService())
        reply = api.handle(
            ROUTE_SHORTCUT_REGISTER,
            {"id": "close.tab", "title": "Close tab", "chord": "ctrl+w"},
        )
        assert [entry["kind"] for entry in reply.data()["conflicts"]] == ["reserved"]

    def test_keyboard_snapshot_restore(self) -> None:
        service = A11yService()
        snapshot = service.keyboard.snapshot()
        service.register_shortcut(
            ShortcutSpec(id="extra.key", title="Extra", chord=parse_chord("ctrl+alt+x"))
        )
        assert len(service.shortcuts()) == 11
        service.keyboard.restore(snapshot)
        assert len(service.shortcuts()) == 10
        assert service.conflicts() == ()


class TestSnapshotsEndToEnd:
    def test_roundtrip_through_api(self) -> None:
        api = A11yApi(A11yService())
        api.handle(ROUTE_LOCALE_SET, {"locale": "ar"})
        api.handle(ROUTE_READING_SET, {"mode": "dyslexia"})
        api.handle(ROUTE_SETTINGS_SET, {"high_contrast": True})
        snapshot = api.handle(ROUTE_SNAPSHOT).data()
        assert snapshot["settings"]["locale"] == "ar"

        fresh = A11yService()
        fresh.restore(snapshot)
        assert fresh.settings.locale == "ar"
        assert fresh.settings.reading_mode is ReadingMode.DYSLEXIA
        assert fresh.settings.high_contrast is True
        assert fresh.motion_level() is MotionLevel.FULL
        assert fresh.events()[-1].action == "service.restore"

    def test_corrupted_snapshot_is_rejected(self) -> None:
        service = A11yService()
        snapshot = service.snapshot()
        broken = dict(snapshot)
        broken["root"] = {"id": "x"}
        with pytest.raises(A11yError) as caught:
            service.restore(broken)
        assert caught.value.code == "invalid_snapshot"
        assert caught.value.issues

    def test_bad_catalog_snapshot_is_rejected(self) -> None:
        service = A11yService()
        snapshot = service.snapshot()
        broken = dict(snapshot)
        broken["catalogs"] = [{"locale": "en", "messages": {"k": 1}}]
        with pytest.raises(A11yError):
            service.restore(broken)

    def test_bad_keyboard_snapshot_is_rejected(self) -> None:
        service = A11yService()
        snapshot = service.snapshot()
        broken = dict(snapshot)
        broken["keyboard"] = {"shortcuts": [{"id": "x"}]}
        with pytest.raises(A11yError):
            service.restore(broken)

    def test_settings_document_history(self) -> None:
        service = A11yService()
        service.switch_locale("ar")
        service.switch_locale("en")
        service.set_reading_mode("dyslexia")
        document = service.store.require("settings")
        assert document.version == 3
        revisions = service.store.history("settings")
        assert [revision.version for revision in revisions] == [1, 2, 3]
        assert service.store.is_valid()
        assert service.health()["counts"]["documents"] == 1


class TestDeterminism:
    def test_two_services_follow_the_same_sequence(self) -> None:
        def drive() -> tuple[object, ...]:
            service = A11yService()
            service.switch_locale("ar")
            service.set_reading_mode("dyslexia")
            service.set_motion("subtle")
            service.register_shortcut(
                ShortcutSpec(
                    id="seq.key",
                    title="Sequenced",
                    chord=parse_chord("ctrl+alt+s"),
                )
            )
            return (
                service.revision,
                service.sequence,
                service.settings.as_dict(),
                [event.as_dict() for event in service.events()],
                service.snapshot()["checksum"],
            )

        assert drive() == drive()

    def test_revision_tracks_every_mutation(self) -> None:
        service = A11yService()
        assert service.revision == 0
        service.set_reading_mode("dyslexia")
        service.set_reading_mode("standard")
        service.switch_locale("ar")
        assert service.revision == 3
        assert service.sequence == 3
        assert [event.sequence for event in service.events()] == [1, 2, 3]
        assert [event.revision for event in service.events()] == [1, 2, 3]

    def test_audit_is_pure(self) -> None:
        tree = demo_tree()
        first = tree.as_dict()
        audit_ui_tree(tree)
        assert tree.as_dict() == first


class TestCliEndToEnd:
    def test_json_outputs_are_canonical(self) -> None:
        cli = A11yCli()
        for command in (
            ["audit", "--json"],
            ["locales", "--json"],
            ["modes", "--json"],
            ["keys", "--json"],
            ["conflicts", "--json"],
            ["rules", "--json"],
        ):
            result = cli.run(command)
            assert result.ok, command
            payload = json.loads(result.output)
            assert payload == json.loads(json.dumps(payload, sort_keys=True))

    def test_translate_json(self) -> None:
        result = A11yCli().run(["translate", "audit.issues", "--count", "5", "--json"])
        payload = json.loads(result.output)
        assert payload["text"] == "5 issues"
        assert payload["key_used"] == "audit.issues.other"

    def test_missing_key_renders_key(self) -> None:
        result = A11yCli().run(["translate", "no.such.key"])
        assert result.ok
        assert result.output.startswith("no.such.key")

    def test_contrast_large(self) -> None:
        result = A11yCli().run(["contrast", "#777777", "#ffffff", "--large"])
        assert result.ok
        assert "pass" in result.output


class TestValidateEndToEnd:
    def test_validation_reports_every_catalog(self) -> None:
        api = A11yApi(A11yService())
        api.handle(
            ROUTE_CATALOG_PUT,
            {"locale": "de", "messages": {"rows.one": "{n} Zeile"}},
        )
        reply = api.handle(ROUTE_VALIDATE)
        validation = reply.data()["validation"]
        assert validation["ok"] is False
        paths = {issue["path"] for issue in validation["issues"]}
        assert any(path.startswith("messages.") for path in paths)
        assert any(issue["code"] == "missing_plural_other" for issue in validation["issues"])

    def test_health_counts_after_changes(self) -> None:
        service = A11yService()
        service.switch_locale("ar")
        service.register_shortcut(
            ShortcutSpec(id="z.extra", title="Extra", chord=parse_chord("ctrl+k"))
        )
        health = service.health()
        counts = health["counts"]
        assert counts["conflicts"] == 1
        assert counts["documents"] == 1
        assert counts["events"] == 2
        assert health["status"] == "degraded"
        assert health["active_locale"] == "ar"

    def test_health_after_clean_setup(self) -> None:
        service = A11yService()
        service.set_tree(UiNode(id="main", role="main"))
        health = service.health()
        assert health["status"] == "ok"
        assert health["audit"]["score"] == 100
        assert health["issues"] == []
        assert health["locales"] == {"ar": 8, "en": 6}

    def test_rule_metadata_is_stable(self) -> None:
        catalog = {entry["rule"]: entry for entry in rule_catalog()}
        assert catalog[RuleId.NAME_MISSING.value]["severity"] == "error"
        assert catalog[RuleId.HEADING_ORDER.value]["severity"] == "warning"
        assert "heading" in catalog[RuleId.HEADING_ORDER.value]["description"].lower()


class TestCatalogMerging:
    def test_merge_keeps_both_sides(self) -> None:
        service = A11yService()
        service.add_catalog(LocaleCatalog("de", {"hello": "Hallo"}))
        merged = service.add_catalog(LocaleCatalog("de", {"bye": "Tschüss"}))
        assert merged.messages == {"bye": "Tschüss", "hello": "Hallo"}
        assert service.translate("hello", locale="de").text == "Hallo"
        assert service.translate("bye", locale="de").text == "Tschüss"

    def test_new_locale_falls_back(self) -> None:
        service = A11yService()
        service.add_catalog(LocaleCatalog("de", {"only": "Nur"}, fallbacks=("en",)))
        assert service.translate("app.title", locale="de").locale == "en"
        assert service.translate("only", locale="de").locale == "de"
