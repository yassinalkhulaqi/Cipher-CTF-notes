"""Tests for the portable JSON manifest round-trip."""

from __future__ import annotations

import json

import pytest

from redscribe.v6.theme.manifest import (
    ManifestError,
    manifest_checksum,
    manifest_diff,
    manifest_document,
    manifest_from_json,
    manifest_from_theme,
    manifest_payload,
    manifest_roundtrip,
    manifest_summary,
    manifest_to_json,
    validate_manifest_text,
)
from redscribe.v6.theme.service import build_theme
from redscribe.v6.theme.types import Density, MotionPolicy, ThemeMode


@pytest.fixture
def theme():  # type: ignore[no-untyped-def]
    base = build_theme("theme-dark-3366ff", "Round Trip", "#3366ff", ThemeMode.DARK)
    tokens = base.tokens.merged({"spacing.4": "18px", "radius.md": "6px"})
    return base.with_tokens(tokens).with_density(Density.COMPACT).with_motion(MotionPolicy.SUBTLE)


class TestManifestRoundTrip:
    def test_from_theme(self, theme) -> None:  # type: ignore[no-untyped-def]
        manifest = manifest_from_theme(theme)
        assert manifest.theme_id == theme.theme_id
        assert manifest.name == theme.name
        assert manifest.mode is theme.mode
        assert manifest.density is Density.COMPACT
        assert manifest.motion is MotionPolicy.SUBTLE
        assert manifest.tokens == theme.tokens.as_map()

    def test_checksum_is_stable(self, theme) -> None:  # type: ignore[no-untyped-def]
        manifest = manifest_from_theme(theme)
        assert manifest_checksum(manifest) == manifest_checksum(manifest)
        assert len(manifest_checksum(manifest)) == 64
        document = manifest_document(manifest)
        assert document["checksum"] == manifest_checksum(manifest)
        assert "checksum" not in manifest_payload(manifest)

    def test_json_round_trip(self, theme) -> None:  # type: ignore[no-untyped-def]
        manifest = manifest_from_theme(theme)
        text = manifest_to_json(manifest)
        assert text == manifest_to_json(manifest)
        parsed = json.loads(text)
        assert list(parsed) == sorted(parsed)
        decoded = manifest_from_json(text)
        assert decoded.theme_id == manifest.theme_id
        assert decoded.tokens == manifest.tokens
        restored = manifest_roundtrip(theme)
        assert restored.theme_id == theme.theme_id
        assert restored.tokens.as_map() == theme.tokens.as_map()
        assert restored.density is theme.density
        assert restored.motion is theme.motion

    def test_theme_round_trip_is_lossless(self) -> None:
        theme = build_theme("theme-light-2563eb", "Light", "#2563eb", ThemeMode.LIGHT)
        assert manifest_roundtrip(theme).as_dict() == theme.as_dict()


class TestManifestValidation:
    def test_invalid_json(self) -> None:
        with pytest.raises(ManifestError, match="Invalid manifest JSON"):
            manifest_from_json("{not json")

    def test_non_string(self) -> None:
        with pytest.raises(ManifestError, match="must be a string"):
            manifest_from_json(42)  # type: ignore[arg-type]

    def test_missing_fields(self) -> None:
        with pytest.raises(ManifestError) as info:
            manifest_from_json("{}")
        codes = {issue.code for issue in info.value.issues}
        assert "missing_field" in codes

    def test_unsupported_schema(self) -> None:
        payload = {
            "schema": "redscribe.theme/9",
            "id": "theme-dark-3366ff",
            "name": "Bad",
            "mode": "dark",
            "seed": "#3366ff",
            "tokens": {"spacing.1": "4px"},
        }
        with pytest.raises(ManifestError):
            manifest_from_json(json.dumps(payload))

    def test_checksum_mismatch(self, theme) -> None:  # type: ignore[no-untyped-def]
        document = manifest_document(manifest_from_theme(theme))
        tokens = dict(document["tokens"])  # type: ignore[arg-type]
        first = sorted(tokens)[0]
        tokens[first] = "#ffffff" if tokens[first].startswith("#") else "999px"
        document["tokens"] = tokens
        with pytest.raises(ManifestError, match="checksum") as info:
            manifest_from_json(json.dumps(document))
        assert info.value.issues[0].code == "invalid_checksum"

    def test_validate_text(self, theme) -> None:  # type: ignore[no-untyped-def]
        text = manifest_to_json(manifest_from_theme(theme))
        report = validate_manifest_text(text)
        assert report.ok
        assert not validate_manifest_text("{").ok
        assert not validate_manifest_text("{}").ok


class TestManifestTools:
    def test_diff(self) -> None:
        left = manifest_from_theme(build_theme("theme-dark-3366ff", "A", "#3366ff", ThemeMode.DARK))
        right_theme = build_theme("theme-dark-3366ff", "A", "#3366ff", ThemeMode.DARK)
        right = manifest_from_theme(
            right_theme.with_tokens(right_theme.tokens.merged({"spacing.4": "20px"}))
        )
        changes = {change.name: change.kind.value for change in manifest_diff(left, right)}
        assert changes["spacing.4"] == "changed"

    def test_summary(self, theme) -> None:  # type: ignore[no-untyped-def]
        summary = manifest_summary(manifest_from_theme(theme))
        assert summary["id"] == theme.theme_id
        assert summary["mode"] == "dark"
        assert summary["tokens"] == len(theme.tokens)
        assert len(str(summary["checksum"])) == 64
