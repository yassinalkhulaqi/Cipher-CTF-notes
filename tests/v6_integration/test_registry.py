"""Tests for v6 integration feature discovery and the slug registry."""

from __future__ import annotations

import pytest

from redscribe.v6.integration import (
    FeatureRegistry,
    FeatureSpec,
    FeatureUnavailableError,
    GatewayContext,
    UnknownFeatureError,
    default_registry,
    discover_features,
    slug_for_module,
)


def test_slug_mapping_uses_kebab_case() -> None:
    assert slug_for_module("redscribe.v6.evidence_lab") == "evidence-lab"
    assert slug_for_module("redscribe.v6.automation_cli") == "automation-cli"
    assert slug_for_module("redscribe.v6.graph_intel") == "graph-intel"
    assert slug_for_module("theme") == "theme"


def test_discovery_finds_every_api_facade() -> None:
    specs = discover_features()
    by_slug = {spec.slug: spec for spec in specs}
    assert len(specs) >= 20
    assert {"evidence-lab", "theme", "findings", "engagement", "vault"} <= set(by_slug)
    assert by_slug["evidence-lab"].facade == "EvidenceApi"
    assert by_slug["findings"].adapter == "path"
    assert by_slug["findings"].route_hints
    assert by_slug["engagement"].adapter == "dispatch"
    assert by_slug["vault"].adapter == "unsupported"
    assert all(spec.facade for spec in specs)


def test_slugs_are_unique_and_sorted() -> None:
    slugs = [spec.slug for spec in discover_features()]
    assert slugs == sorted(slugs)
    assert len(slugs) == len(set(slugs))


def test_default_registry_attaches_factories() -> None:
    registry = default_registry()
    theme = registry.get("theme")
    vault = registry.get("vault")
    assert theme is not None
    assert theme.available
    assert vault is not None
    assert not vault.available
    assert len(registry.available()) >= 20


def test_unavailable_feature_raises_when_built() -> None:
    registry = default_registry()
    with pytest.raises(FeatureUnavailableError) as caught:
        registry.build("vault", GatewayContext())
    assert caught.value.status == 503
    assert caught.value.code == "feature_unavailable"


def test_register_factory_upgrades_a_feature() -> None:
    registry = FeatureRegistry(
        [FeatureSpec(slug="custom", module="redscribe.v6.custom", facade="CustomApi")]
    )
    custom = registry.get("custom")
    assert custom is not None
    assert not custom.available
    registry.register_factory("custom", lambda context: object())
    spec = registry.get("custom")
    assert spec is not None
    assert spec.available
    assert isinstance(registry.build("custom", GatewayContext()), object)


def test_register_factory_rejects_unknown_slug() -> None:
    with pytest.raises(UnknownFeatureError):
        FeatureRegistry().register_factory("missing", lambda context: object())


def test_duplicate_slug_is_rejected() -> None:
    spec = FeatureSpec(slug="dup", module="redscribe.v6.dup", facade="DupApi")
    registry = FeatureRegistry([spec])
    with pytest.raises(ValueError):
        registry.register(spec)
    registry.register(spec, replace=True)
    assert len(registry) == 1


def test_require_unknown_feature() -> None:
    with pytest.raises(UnknownFeatureError):
        default_registry().require("nope")
