"""Feature discovery, slug mapping, and facade factories for the v6 gateway.

Discovery walks ``redscribe.v6`` subpackages, imports each ``api`` module, and
records the facade class it defines. Every feature gets a stable slug derived
from its package name (``evidence_lab`` becomes ``evidence-lab``). A feature
may also have a factory that builds its facade from a request context; when it
does not, the feature is still listed but reported as unavailable.
"""

from __future__ import annotations

import importlib
import importlib.util
import inspect
import logging
import pkgutil
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Any, cast

from redscribe.v6.integration.types import (
    FeatureUnavailableError,
    GatewayRequest,
    UnknownFeatureError,
)

LOGGER = logging.getLogger(__name__)

V6_PACKAGE = "redscribe.v6"
RESERVED_MODULES = frozenset({"integration"})
_SLUG_RE = re.compile(r"^[a-z][a-z0-9-]*$")


@dataclass(frozen=True, slots=True)
class GatewayContext:
    """Everything a facade factory may use to construct a feature API."""

    request: GatewayRequest = field(default_factory=GatewayRequest)
    data_dir: Path | None = None
    role: str = "viewer"
    values: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "values", dict(self.values))


Factory = Callable[[GatewayContext], object]


@dataclass(frozen=True, slots=True)
class FeatureSpec:
    """One discovered v6 feature and how the gateway can reach it."""

    slug: str
    module: str
    facade: str
    adapter: str = "dotted"
    factory: Factory | None = None
    summary: str = ""
    route_hints: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not _SLUG_RE.match(self.slug):
            raise ValueError(f"Invalid feature slug: {self.slug}")
        if not self.module:
            raise ValueError("Feature module must not be empty")

    @property
    def available(self) -> bool:
        """Return whether the feature can be constructed."""
        return self.factory is not None

    @property
    def api_path(self) -> str:
        """Return the import path of the facade module."""
        return f"{self.module}.api"

    def build(self, context: GatewayContext) -> object:
        """Construct the feature facade or raise a gateway error."""
        if self.factory is None:
            raise FeatureUnavailableError(f"Feature '{self.slug}' has no API factory registered")
        return self.factory(context)

    def with_factory(self, factory: Factory) -> FeatureSpec:
        """Return a copy carrying a factory."""
        return replace(self, factory=factory)

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-safe representation."""
        return {
            "slug": self.slug,
            "module": self.module,
            "facade": self.facade,
            "adapter": self.adapter,
            "available": self.available,
            "summary": self.summary,
            "routes": list(self.route_hints),
        }


class FeatureRegistry:
    """An ordered, slug-keyed collection of feature specs."""

    def __init__(self, specs: Iterable[FeatureSpec] = ()) -> None:
        self._specs: dict[str, FeatureSpec] = {}
        for spec in specs:
            self.register(spec)

    def register(self, spec: FeatureSpec, *, replace: bool = False) -> FeatureSpec:
        """Add a feature spec, rejecting duplicate slugs by default."""
        if spec.slug in self._specs and not replace:
            raise ValueError(f"Feature already registered: {spec.slug}")
        self._specs[spec.slug] = spec
        return spec

    def register_factory(self, slug: str, factory: Factory) -> FeatureSpec:
        """Attach a factory to an already discovered feature."""
        spec = self._specs.get(slug)
        if spec is None:
            raise UnknownFeatureError(f"Unknown feature: {slug}")
        updated = spec.with_factory(factory)
        self._specs[slug] = updated
        return updated

    def get(self, slug: str) -> FeatureSpec | None:
        """Return a feature spec by slug."""
        return self._specs.get(slug)

    def require(self, slug: str) -> FeatureSpec:
        """Return a feature spec or raise a 404-style error."""
        spec = self._specs.get(slug)
        if spec is None:
            raise UnknownFeatureError(f"Unknown feature: {slug}")
        return spec

    def specs(self) -> tuple[FeatureSpec, ...]:
        """Return every feature sorted by slug."""
        return tuple(self._specs[slug] for slug in sorted(self._specs))

    def slugs(self) -> tuple[str, ...]:
        """Return every registered slug in stable order."""
        return tuple(sorted(self._specs))

    def available(self) -> tuple[FeatureSpec, ...]:
        """Return only features that can be constructed."""
        return tuple(spec for spec in self.specs() if spec.available)

    def unavailable(self) -> tuple[FeatureSpec, ...]:
        """Return only features without a factory."""
        return tuple(spec for spec in self.specs() if not spec.available)

    def build(self, slug: str, context: GatewayContext) -> object:
        """Construct one feature facade."""
        return self.require(slug).build(context)

    def __len__(self) -> int:
        return len(self._specs)


def slug_for_module(module: str) -> str:
    """Map a module or package name to its stable gateway slug."""
    name = module.rsplit(".", 1)[-1]
    slug = name.replace("_", "-").strip("-").lower()
    if not slug or not _SLUG_RE.match(slug):
        raise ValueError(f"Cannot derive a slug from module: {module}")
    return slug


def discover_features(package: str = V6_PACKAGE) -> tuple[FeatureSpec, ...]:
    """Discover v6 subpackages that expose an API facade.

    Import failures never propagate: a broken feature is recorded with an
    empty facade name and marked unavailable, so the rest of the gateway keeps
    working.
    """
    base = importlib.import_module(package)
    package_path = cast(Iterable[str], getattr(base, "__path__", ()))
    specs: list[FeatureSpec] = []
    for info in pkgutil.iter_modules(package_path):
        name = info.name
        if not info.ispkg or name.startswith("_") or name in RESERVED_MODULES:
            continue
        module_name = f"{package}.{name}"
        try:
            api_module = importlib.import_module(f"{module_name}.api")
        except Exception as error:  # pragma: no cover - defensive discovery
            LOGGER.warning("v6 feature %s could not be imported: %s", name, type(error).__name__)
            specs.append(
                FeatureSpec(
                    slug=slug_for_module(name),
                    module=module_name,
                    facade="",
                    adapter="unsupported",
                    summary=f"import failed: {type(error).__name__}",
                )
            )
            continue
        found = _find_facade(api_module)
        if found is None:
            continue
        facade_name, facade = found
        adapter = _adapter_kind(facade)
        specs.append(
            FeatureSpec(
                slug=slug_for_module(name),
                module=module_name,
                facade=facade_name,
                adapter=adapter,
                summary=_summary_for(api_module, facade_name),
                route_hints=_route_hints(api_module) if adapter == "path" else (),
            )
        )
    return tuple(sorted(specs, key=lambda spec: spec.slug))


def _find_facade(module: Any) -> tuple[str, type[Any]] | None:
    """Return the facade class defined by an api module, if any."""
    candidates: list[tuple[int, str, type[Any]]] = []
    for name, value in vars(module).items():
        if not isinstance(value, type) or value.__module__ != module.__name__:
            continue
        if not name.endswith("Api"):
            continue
        rank = 3
        if callable(getattr(value, "handle", None)):
            rank = 0
        elif callable(getattr(value, "dispatch", None)):
            rank = 1
        candidates.append((rank, name, value))
    if not candidates:
        return None
    _, name, facade = min(candidates, key=lambda item: (item[0], item[1]))
    return name, facade


def _adapter_kind(facade: type[Any]) -> str:
    """Classify how a facade accepts requests."""
    handle = getattr(facade, "handle", None)
    if callable(handle):
        parameters = _parameter_names(handle)
        if parameters[:1] == ["method"] and "path" in parameters[:2]:
            return "path"
        return "dotted"
    if callable(getattr(facade, "dispatch", None)):
        return "dispatch"
    return "unsupported"


def _parameter_names(callable_value: Callable[..., Any]) -> list[str]:
    """Return parameter names in declaration order, excluding ``self``."""
    try:
        signature = inspect.signature(callable_value)
    except (TypeError, ValueError):  # pragma: no cover - builtins only
        return []
    return [name for name in signature.parameters if name != "self"]


def _summary_for(module: Any, facade_name: str) -> str:
    """Return a short human summary for a feature."""
    doc = inspect.getdoc(getattr(module, facade_name, module)) or ""
    return doc.splitlines()[0] if doc else ""


def _route_hints(module: Any) -> tuple[str, ...]:
    """Read a module-level ``routes()`` manifest when one is exported."""
    routes = getattr(module, "routes", None)
    if not callable(routes):
        return ()
    try:
        entries = routes()
    except Exception:  # pragma: no cover - defensive discovery
        return ()
    hints: list[str] = []
    if isinstance(entries, Iterable):
        for entry in entries:
            if isinstance(entry, Mapping):
                method = str(entry.get("method", "GET"))
                path = str(entry.get("path", "/"))
                hints.append(f"{method} {path}".strip())
            elif isinstance(entry, str):
                hints.append(entry)
    return tuple(hints)


@lru_cache(maxsize=1)
def _cached_discovery() -> tuple[FeatureSpec, ...]:
    """Discover once per process; specs are immutable."""
    return discover_features()


def _theme_factory(_context: GatewayContext) -> object:
    from redscribe.v6.theme.api import ThemeApi

    return ThemeApi()


def _evidence_factory(_context: GatewayContext) -> object:
    from redscribe.v6.evidence_lab.api import EvidenceApi

    return EvidenceApi()


def _engagement_factory(_context: GatewayContext) -> object:
    from redscribe.v6.engagement.api import EngagementApi

    return EngagementApi()


def _playbooks_factory(_context: GatewayContext) -> object:
    from redscribe.v6.playbooks.api import PlaybookApi

    return PlaybookApi()


def _portability_factory(_context: GatewayContext) -> object:
    from redscribe.v6.portability.api import PortabilityApi

    return PortabilityApi()


def _foundation_factory(context: GatewayContext) -> object:
    from redscribe.v6.foundation.api import FoundationApi
    from redscribe.v6.foundation.service import create_service

    return FoundationApi(create_service(context.role))


def _a11y_factory(_context: GatewayContext) -> object:
    from redscribe.v6.a11y.api import A11yApi
    from redscribe.v6.a11y.service import create_service

    return A11yApi(create_service())


def _activity_factory(_context: GatewayContext) -> object:
    from redscribe.v6.activity.api import ActivityApi
    from redscribe.v6.activity.service import create_service

    return ActivityApi(create_service())


def _analytics_factory(_context: GatewayContext) -> object:
    from redscribe.v6.analytics.api import AnalyticsApi
    from redscribe.v6.analytics.service import create_service

    return AnalyticsApi(create_service())


def _automation_factory(context: GatewayContext) -> object:
    from redscribe.v6.automation_cli.api import AutomationApi
    from redscribe.v6.automation_cli.service import create_service

    return AutomationApi(create_service(role=context.role))


def _capture_inbox_factory(_context: GatewayContext) -> object:
    from redscribe.v6.capture_inbox.api import CaptureInboxApi
    from redscribe.v6.capture_inbox.service import create_service

    return CaptureInboxApi(create_service())


def _commands_factory(_context: GatewayContext) -> object:
    from redscribe.v6.commands.api import CommandCenterApi
    from redscribe.v6.commands.service import CommandCenterService

    return CommandCenterApi(CommandCenterService())


def _editor_factory(_context: GatewayContext) -> object:
    from redscribe.v6.editor.api import EditorApi
    from redscribe.v6.editor.service import EditorService

    return EditorApi(EditorService())


def _findings_factory(_context: GatewayContext) -> object:
    from redscribe.v6.findings.api import FindingApi
    from redscribe.v6.findings.repository import InMemoryFindingRepository
    from redscribe.v6.findings.service import FindingService

    return FindingApi(FindingService(InMemoryFindingRepository()))


def _graph_factory(_context: GatewayContext) -> object:
    from redscribe.v6.graph_intel.api import GraphApi
    from redscribe.v6.graph_intel.service import GraphService

    return GraphApi(GraphService())


def _harness_factory(_context: GatewayContext) -> object:
    from redscribe.v6.harness.api import HarnessApi
    from redscribe.v6.harness.service import HarnessService

    return HarnessApi(HarnessService())


def _integrations_factory(_context: GatewayContext) -> object:
    from redscribe.v6.integrations.api import IntegrationsApi
    from redscribe.v6.integrations.service import IntegrationService

    return IntegrationsApi(IntegrationService())


def _query_factory(_context: GatewayContext) -> object:
    from redscribe.v6.query_lang.api import QueryApi
    from redscribe.v6.query_lang.service import create_service

    return QueryApi(create_service())


def _release_factory(_context: GatewayContext) -> object:
    from redscribe.v6.release.api import ReleaseApi
    from redscribe.v6.release.service import create_service

    return ReleaseApi(create_service())


def _report_factory(_context: GatewayContext) -> object:
    from redscribe.v6.report_studio.api import ReportApi
    from redscribe.v6.report_studio.service import create_service

    return ReportApi(create_service())


def _search_factory(_context: GatewayContext) -> object:
    from redscribe.v6.search.api import SearchApi
    from redscribe.v6.search.service import create_service

    return SearchApi(create_service())


def _security_factory(_context: GatewayContext) -> object:
    from redscribe.v6.security.api import SecurityApi
    from redscribe.v6.security.service import SecurityService

    return SecurityApi(SecurityService())


def _sync_factory(_context: GatewayContext) -> object:
    from redscribe.v6.sync.api import SyncApi
    from redscribe.v6.sync.service import create_engine

    return SyncApi(create_engine())


DEFAULT_FACTORIES: Mapping[str, Factory] = {
    "a11y": _a11y_factory,
    "activity": _activity_factory,
    "analytics": _analytics_factory,
    "automation-cli": _automation_factory,
    "capture-inbox": _capture_inbox_factory,
    "commands": _commands_factory,
    "editor": _editor_factory,
    "engagement": _engagement_factory,
    "evidence-lab": _evidence_factory,
    "findings": _findings_factory,
    "foundation": _foundation_factory,
    "graph-intel": _graph_factory,
    "harness": _harness_factory,
    "integrations": _integrations_factory,
    "playbooks": _playbooks_factory,
    "portability": _portability_factory,
    "query-lang": _query_factory,
    "release": _release_factory,
    "report-studio": _report_factory,
    "search": _search_factory,
    "security": _security_factory,
    "sync": _sync_factory,
    "theme": _theme_factory,
}


def default_registry() -> FeatureRegistry:
    """Build a registry with the default factories attached.

    The vault feature is deliberately left without a factory: its store needs
    a filesystem root, so it is listed as unavailable until an embedding
    application registers one.
    """
    registry = FeatureRegistry(_cached_discovery())
    for slug, factory in DEFAULT_FACTORIES.items():
        if registry.get(slug) is not None:
            registry.register_factory(slug, factory)
    return registry
