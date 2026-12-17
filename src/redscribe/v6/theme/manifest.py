"""Portable JSON theme manifest round-trip.

A manifest is the interchange form of a theme: a small JSON object with a
schema tag, identity, preferences and a flat token map. Serialization is
canonical (sorted keys, compact separators) and carries a SHA-256 checksum
over everything except the checksum itself, so a manifest can be verified
after a round-trip through disk or an API payload.
"""

from __future__ import annotations

import json
from collections.abc import Mapping

from redscribe.v6.foundation.types import ValidationIssue, canonical_json
from redscribe.v6.foundation.validation import (
    ValidationReport,
    compute_checksum,
    verify_checksum,
)
from redscribe.v6.theme.types import (
    ThemeManifest,
    ThemeSpec,
    TokenChange,
)
from redscribe.v6.theme.validation import manifest_from_payload, validate_manifest_payload


class ManifestError(ValueError):
    """Raised when a manifest cannot be parsed or fails validation."""

    def __init__(self, message: str, issues: tuple[ValidationIssue, ...] = ()) -> None:
        super().__init__(message)
        self.issues = issues

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "message": str(self),
            "issues": [issue.as_dict() for issue in self.issues],
        }


def manifest_from_theme(theme: ThemeSpec) -> ThemeManifest:
    """Project a theme onto its portable manifest form."""
    return ThemeManifest(
        theme_id=theme.theme_id,
        name=theme.name,
        mode=theme.mode,
        seed=theme.seed,
        tokens=theme.tokens.as_map(),
        density=theme.density,
        motion=theme.motion,
        description=theme.description,
    )


def manifest_payload(manifest: ThemeManifest) -> dict[str, object]:
    """Return the manifest payload without a checksum."""
    return manifest.as_dict()


def manifest_checksum(manifest: ThemeManifest) -> str:
    """Return the SHA-256 checksum of a manifest payload."""
    return compute_checksum(manifest_payload(manifest))


def manifest_document(manifest: ThemeManifest) -> dict[str, object]:
    """Return the manifest payload including its checksum."""
    return manifest.as_dict(checksum=manifest_checksum(manifest))


def manifest_to_json(manifest: ThemeManifest) -> str:
    """Serialize a manifest to canonical JSON with a checksum."""
    return canonical_json(manifest_document(manifest))


def manifest_from_json(text: str) -> ThemeManifest:
    """Parse a manifest from JSON, validating structure and checksum."""
    if not isinstance(text, str):
        raise ManifestError("Manifest JSON must be a string")
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as error:
        raise ManifestError(f"Invalid manifest JSON: {error.msg} at line {error.lineno}") from error
    manifest, report = manifest_from_payload(raw)
    if manifest is None or not report.ok:
        raise ManifestError("Manifest failed validation", report.issues)
    if isinstance(raw, Mapping) and raw.get("checksum"):
        payload = dict(raw)
        checksum = payload.pop("checksum")
        if not verify_checksum(payload, checksum):
            raise ManifestError(
                "Manifest checksum does not match its payload",
                (
                    ValidationIssue(
                        code="invalid_checksum",
                        message="Checksum mismatch",
                        path="manifest.checksum",
                    ),
                ),
            )
    return manifest


def manifest_roundtrip(theme: ThemeSpec) -> ThemeSpec:
    """Serialize and re-parse a theme through the manifest form."""
    return manifest_from_json(manifest_to_json(manifest_from_theme(theme))).to_theme()


def manifest_diff(left: ThemeManifest, right: ThemeManifest) -> tuple[TokenChange, ...]:
    """Return token changes between two manifests."""
    return left.token_set().diff(right.token_set())


def manifest_summary(manifest: ThemeManifest) -> dict[str, object]:
    """Return a compact description of a manifest."""
    return {
        "id": manifest.theme_id,
        "name": manifest.name,
        "mode": manifest.mode.value,
        "density": manifest.density.value,
        "motion": manifest.motion.value,
        "tokens": len(manifest.tokens),
        "checksum": manifest_checksum(manifest),
    }


def validate_manifest_text(text: str) -> ValidationReport:
    """Validate manifest JSON text without raising."""
    report = ValidationReport()
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as error:
        return report.error("invalid_json", f"Invalid JSON: {error.msg}", f"line {error.lineno}")
    return validate_manifest_payload(raw)


__all__: tuple[str, ...] = (
    "ManifestError",
    "manifest_checksum",
    "manifest_diff",
    "manifest_document",
    "manifest_from_json",
    "manifest_from_theme",
    "manifest_payload",
    "manifest_roundtrip",
    "manifest_summary",
    "manifest_to_json",
    "validate_manifest_text",
)
