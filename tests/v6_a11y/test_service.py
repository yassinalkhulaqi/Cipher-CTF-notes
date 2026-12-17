"""Tests for the accessibility service facade."""

from __future__ import annotations

import pytest

from redscribe.v6.a11y.keyboard import parse_chord
from redscribe.v6.a11y.locale import pseudo_catalog
from redscribe.v6.a11y.service import (
    A11yError,
    A11yService,
    contrast_rows,
    create_service,
    motion_duration_for,
    pseudo_locale_available,
    service_signature,
    severity_totals,
    shortcut_conflict_ids,
)
from redscribe.v6.a11y.types import (
    A11ySettings,
    LocaleCatalog,
    MotionLevel,
    ReadingMode,
    ServiceEvent,
    ShortcutSpec,
    UiNode,
    demo_tree,
)


class TestDefaults:
    def test_initial_state(self) -> None:
        service = A11yService()
        assert service.settings.locale == "en"
        assert service.available_locales() == ("ar", "en")
        assert service.catalog("en") is not None
        assert service.catalog("xx") is None
        assert service.root.id == "root"
        assert service.revision == 0
        assert service.sequence == 0
        assert service.events() == ()
        assert service.motion_level() is MotionLevel.FULL

    def test_create_service(self) -> None:
        service = create_service("ar")
        assert service.settings.locale == "ar"
        fallback = create_service("zz")
        assert fallback.settings.locale == "en"

    def test_signature_is_deterministic(self) -> None:
        left = A11yService()
        right = A11yService()
        assert service_signature(left) == service_signature(right)
        left.switch_locale("ar")
        assert service_signature(left) != service_signature(right)


class TestAudit:
    def test_audit(self) -> None:
        service = A11yService()
        report = service.audit()
        assert not report.passed
        assert report.node_count == demo_tree().size
        assert severity_totals(report)["error"] >= 1

    def test_set_tree(self) -> None:
        service = A11yService()
        clean = UiNode(id="clean", role="main")
        assert service.set_tree(clean) is clean
        assert service.revision == 1
        assert service.audit().passed
        with pytest.raises(A11yError):
            service.set_tree("nope")  # type: ignore[arg-type]

    def test_set_tree_payload(self) -> None:
        service = A11yService()
        node = service.set_tree_payload(
            {"id": "root", "role": "main", "children": [{"id": "a", "role": "link", "text": "A"}]}
        )
        assert node.children[0].id == "a"
        with pytest.raises(A11yError) as caught:
            service.set_tree_payload({"role": "main"})
        assert caught.value.code == "invalid_tree"
        assert caught.value.issues

    def test_validate(self) -> None:
        service = A11yService()
        report = service.validate()
        assert not report.ok
        assert any(issue.code == "a11y.name.missing" for issue in report.issues)


class TestLocales:
    def test_translate_english(self) -> None:
        service = A11yService()
        assert service.translate("audit.issues", count=1).text == "1 issue"
        assert service.translate("audit.issues", count=3).text == "3 issues"
        assert service.translate("app.title").text == "RedScribe"

    def test_translate_arabic(self) -> None:
        service = A11yService()
        service.switch_locale("ar")
        assert service.translate("audit.issues", count=0).text == "لا مشاكل"
        assert service.translate("audit.issues", count=2).text == "مشكلتان"
        assert service.translate("audit.issues", count=5).text == "5 مشاكل"
        assert service.translate("audit.issues", count=100).text == "100 مشكلة"
        assert service.translate("app.title").locale == "ar"

    def test_switch_locale(self) -> None:
        service = A11yService()
        settings = service.switch_locale("ar-EG")
        assert settings.locale == "ar"
        assert service.revision == 1
        assert service.store.get("settings") is not None
        with pytest.raises(A11yError) as caught:
            service.switch_locale("zz")
        assert caught.value.code == "unknown_locale"
        assert caught.value.as_api_error().code == "unknown_locale"
        assert caught.value.as_dict()["code"] == "unknown_locale"

    def test_translate_unknown_locale(self) -> None:
        service = A11yService()
        with pytest.raises(A11yError):
            service.translate("app.title", locale="zz")

    def test_missing_message(self) -> None:
        service = A11yService()
        result = service.translate("missing.key")
        assert not result.found
        assert result.text == "missing.key"

    def test_add_catalog(self) -> None:
        service = A11yService()
        merged = service.add_catalog(LocaleCatalog("de", {"hello": "Hallo"}))
        assert merged.locale == "de"
        assert service.catalog("de") is not None
        assert service.store.get("catalog.de") is not None
        assert service.translate("hello", locale="de").text == "Hallo"
        again = service.add_catalog(LocaleCatalog("de", {"bye": "Tschüss"}))
        assert again.message_count == 2
        with pytest.raises(A11yError):
            service.add_catalog("nope")  # type: ignore[arg-type]

    def test_pseudo_locale(self) -> None:
        service = A11yService()
        english = service.catalog("en")
        assert english is not None
        service.add_catalog(pseudo_catalog(english))
        assert pseudo_locale_available(service)
        service.switch_locale("en-XA")
        text = service.translate("app.title").text
        assert text.startswith("⟦")
        assert text.endswith("⟧")


class TestReadingAndMotion:
    def test_reading_mode(self) -> None:
        service = A11yService()
        tokens = service.reading_tokens()
        assert tokens.font_size == 15.0
        settings = service.set_reading_mode("dyslexia")
        assert settings.reading_mode is ReadingMode.DYSLEXIA
        assert service.reading_tokens().font_size == 17.0
        modes = service.reading_modes()
        assert len(modes) == 3
        assert modes[0]["mode"] == "standard"
        with pytest.raises(ValueError):
            service.set_reading_mode("comic")

    def test_motion(self) -> None:
        service = A11yService()
        assert service.set_motion("subtle") is MotionLevel.SUBTLE
        assert service.set_motion("off") is MotionLevel.OFF
        assert service.set_motion("full", reduced_motion=True) is MotionLevel.OFF
        assert service.set_motion("subtle") is MotionLevel.OFF
        assert service.set_motion("full", reduced_motion=False) is MotionLevel.FULL
        assert motion_duration_for(service, 200) == 200
        tokens = service.motion_tokens(200)
        assert tokens["--v6-a11y-motion-level"] == "full"

    def test_patch_settings(self) -> None:
        service = A11yService()
        settings = service.patch_settings({"high_contrast": True})
        assert settings.high_contrast
        with pytest.raises(A11yError) as caught:
            service.patch_settings({"mystery": 1})
        assert caught.value.code == "invalid_settings"
        with pytest.raises(A11yError):
            service.patch_settings({"locale": "zz"})
        with pytest.raises(A11yError):
            service.patch_settings("nope")  # type: ignore[arg-type]


class TestKeyboard:
    def test_register_and_conflicts(self) -> None:
        service = A11yService()
        assert service.conflicts() == ()
        spec = ShortcutSpec(
            id="duplicate.palette",
            title="Duplicate palette",
            chord=parse_chord("ctrl+k"),
        )
        service.register_shortcut(spec)
        conflicts = service.conflicts()
        assert len(conflicts) == 1
        assert conflicts[0].shortcut_ids == ("command.palette", "duplicate.palette")
        assert shortcut_conflict_ids(conflicts) == ("command.palette", "duplicate.palette")
        assert len(service.shortcuts()) == 11

    def test_shadowed_conflict(self) -> None:
        service = A11yService()
        service.register_shortcut(
            ShortcutSpec(
                id="dialog.palette",
                title="Dialog palette",
                chord=parse_chord("ctrl+k"),
                scope="dialog",
            )
        )
        kinds = [conflict.kind.value for conflict in service.conflicts()]
        assert kinds == ["shadowed"]

    def test_reserved_conflict(self) -> None:
        service = A11yService()
        service.register_shortcut(
            ShortcutSpec(id="reserved.close", title="Close", chord=parse_chord("ctrl+w"))
        )
        kinds = [conflict.kind.value for conflict in service.conflicts()]
        assert kinds == ["reserved"]


class TestEventsAndSnapshots:
    def test_events(self) -> None:
        service = A11yService()
        service.set_reading_mode("high-contrast")
        service.switch_locale("ar")
        events = service.events()
        assert [event.sequence for event in events] == [1, 2]
        assert [event.action for event in events] == ["settings.patch", "settings.patch"]
        assert events[0].revision == 1
        assert service.revision == 2
        assert service.sequence == 2

    def test_snapshot_restore(self) -> None:
        service = A11yService()
        service.switch_locale("ar")
        base = service.snapshot()
        service.set_reading_mode("dyslexia")
        service.set_motion("off")
        service.set_tree(UiNode(id="other", role="main"))
        service.restore(base)
        assert service.settings.locale == "ar"
        assert service.settings.reading_mode is ReadingMode.STANDARD
        assert service.root.id == "root"
        assert service.revision == int(str(base["revision"])) + 1
        assert service.events()[-1].action == "service.restore"

    def test_snapshot_roundtrip_is_stable(self) -> None:
        service = A11yService()
        snapshot = service.snapshot()
        restored = A11yService()
        restored.restore(snapshot)
        second = restored.snapshot()
        assert second["settings"] == snapshot["settings"]
        assert second["root"] == snapshot["root"]
        assert second["catalogs"] == snapshot["catalogs"]

    def test_restore_rejects(self) -> None:
        service = A11yService()
        with pytest.raises(A11yError) as caught:
            service.restore({"settings": {"mystery": 1}})
        assert caught.value.code == "invalid_snapshot"
        with pytest.raises(A11yError):
            service.restore("nope")  # type: ignore[arg-type]

    def test_health(self) -> None:
        service = A11yService()
        health = service.health()
        assert health["status"] == "degraded"
        counts = health["counts"]
        assert isinstance(counts, dict)
        assert counts["locales"] == 2
        assert counts["shortcuts"] == 10
        assert counts["documents"] == 0
        assert health["active_locale"] == "en"
        assert health["audit"]["passed"] is False

    def test_health_ok_for_clean_service(self) -> None:
        service = A11yService(root=UiNode(id="main", role="main"))
        service.set_tree(UiNode(id="main", role="main"))
        assert service.audit().passed
        assert service.health()["status"] == "ok"

    def test_contrast_rows(self) -> None:
        service = A11yService()
        samples = service.palette_report([("body", "#000000", "#ffffff")])
        rows = contrast_rows(samples)
        assert rows[0][0] == "body"
        assert rows[0][3].startswith("21.00:1")

    def test_event_model(self) -> None:
        event = ServiceEvent(sequence=0, action="init")
        assert event.as_dict()["detail"] == {}
        with pytest.raises(ValueError):
            ServiceEvent(sequence=0, action="")

    def test_settings_model(self) -> None:
        settings = A11ySettings(locale="AR", reading_mode="dyslexia")
        assert settings.locale == "ar"
        assert settings.as_dict()["reading_mode"] == "dyslexia"
