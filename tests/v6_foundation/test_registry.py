"""Tests for the generic, command and capability registries."""

from __future__ import annotations

from typing import Any

import pytest

from redscribe.v6.foundation.registry import (
    CapabilityRegistry,
    CommandConflict,
    CommandMatch,
    CommandRegistry,
    CommandResult,
    CommandSpec,
    Registration,
    Registry,
    command_payload,
    fuzzy_score,
    normalize_binding,
    rank_commands,
)
from redscribe.v6.foundation.types import Capability, ValidationIssue


def make_spec(
    identifier: str,
    title: str = "Untitled",
    category: str = "general",
    **overrides: object,
) -> CommandSpec:
    values: dict[str, Any] = {
        "id": identifier,
        "title": title,
        "category": category,
        "summary": f"Summary for {title}",
    }
    values.update(overrides)
    return CommandSpec.from_dict(values)


class TestGenericRegistry:
    def test_empty_registry(self) -> None:
        registry: Registry[str] = Registry()
        assert len(registry) == 0
        assert registry.get("a") is None
        assert registry.all() == ()
        assert registry.keys() == ()
        assert registry.groups() == ()
        assert registry.validate() == ()

    def test_register_and_get(self) -> None:
        registry: Registry[int] = Registry()
        assert registry.register("alpha", 1) == 1
        assert registry.register("beta", 2, group="x", priority=5) == 2
        assert registry.get("alpha") == 1
        assert registry.require("beta") == 2
        assert "alpha" in registry
        assert len(registry) == 2

    def test_register_duplicate_rejected(self) -> None:
        registry: Registry[int] = Registry()
        registry.register("alpha", 1)
        with pytest.raises(ValueError, match="Already registered"):
            registry.register("alpha", 2)
        assert registry.require("alpha") == 1

    @pytest.mark.parametrize("key", ["", "bad key", "x" * 129])
    def test_register_invalid_key(self, key: str) -> None:
        registry: Registry[int] = Registry()
        with pytest.raises(ValueError):
            registry.register(key, 1)

    def test_require_missing(self) -> None:
        registry: Registry[int] = Registry()
        with pytest.raises(KeyError, match="Not registered"):
            registry.require("missing")

    def test_ordering_by_group_and_priority(self) -> None:
        registry: Registry[str] = Registry()
        registry.register("b", "b", group="z", priority=1)
        registry.register("a", "a", group="z", priority=9)
        registry.register("c", "c", group="a", priority=0)
        assert registry.keys() == ("c", "a", "b")
        assert registry.groups() == ("a", "z")
        assert registry.by_group("z") == ("a", "b")
        assert registry.by_group("missing") == ()

    def test_replace_preserves_metadata(self) -> None:
        registry: Registry[str] = Registry()
        registry.register("a", "old", group="g", priority=3)
        assert registry.replace("a", "new") == "new"
        entry = registry.entries()[0]
        assert entry.group == "g"
        assert entry.priority == 3
        assert registry.require("a") == "new"

    def test_replace_missing(self) -> None:
        with pytest.raises(KeyError, match="Not registered"):
            Registry().replace("a", "x")

    def test_unregister(self) -> None:
        registry: Registry[int] = Registry()
        registry.register("a", 1)
        assert registry.unregister("a")
        assert not registry.unregister("a")
        assert len(registry) == 0

    def test_clear(self) -> None:
        registry: Registry[int] = Registry()
        registry.register("a", 1)
        registry.clear()
        assert registry.all() == ()

    def test_snapshot_and_restore(self) -> None:
        registry: Registry[str] = Registry()
        registry.register("a", "value", group="g", priority=2)
        snapshot = registry.snapshot()
        restored: Registry[str] = Registry()
        restored.restore(snapshot)
        assert restored.all() == ("value",)
        assert restored.entries() == snapshot

    def test_restore_rejects_duplicates(self) -> None:
        entry = Registration("a", "x")
        with pytest.raises(ValueError, match="Duplicate snapshot key"):
            Registry().restore((entry, entry))

    def test_validate_reports_bad_group_or_priority(self) -> None:
        registry: Registry[int] = Registry()
        registry._entries["a"] = Registration("a", 1, group="", priority="high")
        issues = registry.validate()
        assert any(issue.code == "invalid_value" for issue in issues)
        assert all(isinstance(issue, ValidationIssue) for issue in issues)


class TestCommandSpec:
    def test_defaults(self) -> None:
        spec = make_spec("health", "Health", "system")
        assert spec.binding == ""
        assert spec.keywords == ()
        assert spec.requires == ()
        assert spec.icon == ""
        assert spec.priority == 0
        assert spec.hidden is False
        assert spec.danger is False
        assert spec.as_dict()["id"] == "health"

    def test_keyword_normalization_and_sorting(self) -> None:
        spec = make_spec(
            "find",
            "Find",
            keywords=("Quick Search", "FIND", "alpha"),
            requires=("admin", "read"),
        )
        assert spec.keywords == ("quick-search", "find", "alpha")
        assert spec.requires == (Capability.ADMIN, Capability.READ)

    def test_duplicate_keywords_rejected(self) -> None:
        with pytest.raises(ValueError, match="unique"):
            make_spec("x", keywords=("one", "ONE"))

    def test_too_many_keywords(self) -> None:
        with pytest.raises(ValueError, match="at most"):
            make_spec("x", keywords=[f"k{i}" for i in range(25)])

    @pytest.mark.parametrize(
        "overrides",
        [
            {"id": ""},
            {"title": "  "},
            {"category": ""},
            {"summary": ""},
            {"requires": ("telepathy",)},
            {"priority": "high"},
            {"hidden": "yes"},
        ],
    )
    def test_invalid_specs(self, overrides: dict[str, Any]) -> None:
        with pytest.raises(ValueError):
            make_spec("valid", **overrides)

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("CTRL+K", "ctrl+k"),
            ("control+shift+p", "ctrl+shift+p"),
            ("cmd+option+n", "alt+meta+n"),
            ("Enter", "enter"),
            ("", ""),
        ],
    )
    def test_binding_normalization(self, raw: str, expected: str) -> None:
        assert normalize_binding(raw) == expected

    def test_binding_duplicate_modifier(self) -> None:
        with pytest.raises(ValueError, match="Duplicate modifier"):
            normalize_binding("ctrl+ctrl+a")

    def test_with_binding(self) -> None:
        spec = make_spec("a", binding="ctrl+a")
        changed = spec.with_binding("shift+b")
        assert changed.binding == "shift+b"
        assert spec.binding == "ctrl+a"

    def test_capability_check(self) -> None:
        spec = make_spec("a", requires=("read", "vault"))
        assert spec.matches_capabilities(["read", "vault", "admin"])
        assert not spec.matches_capabilities(["read"])
        assert not spec.matches_capabilities([])

    def test_search_text(self) -> None:
        spec = make_spec("a.b", "Alpha Beta", "tools", keywords=("find",))
        text = spec.search_text
        assert "alpha beta" in text
        assert "find" in text
        assert text == text.casefold()

    def test_command_payload_hides_hidden(self) -> None:
        spec = make_spec("a", hidden=True)
        assert "hidden" not in command_payload(spec, include_hidden=False)
        assert command_payload(spec)["hidden"] is True


class TestFuzzyScore:
    @pytest.mark.parametrize(
        ("query", "text", "expected"),
        [
            ("health", "health", 100),
            ("heal", "health report", 90),
            ("report", "health report", 70),
            ("hlth", "health", 98),
            ("", "health", 0),
            ("xyz", "health", 0),
        ],
    )
    def test_scores(self, query: str, text: str, expected: int) -> None:
        assert fuzzy_score(query, text) == expected

    def test_fuzzy_is_case_insensitive(self) -> None:
        assert fuzzy_score("HEALTH", "Health Report") == 90


class TestCommandRegistry:
    def registry(self) -> CommandRegistry:
        registry = CommandRegistry()
        registry.add_many(
            (
                make_spec("health", "Health Report", "system", keywords=("status",), priority=5),
                make_spec("entity.search", "Search Entities", "entities", keywords=("find",)),
                make_spec("vault.put", "Store Document", "vault", requires=("vault",)),
                make_spec("secret.run", "Hidden Runner", "system", hidden=True),
            )
        )
        return registry

    def test_add_many_and_queries(self) -> None:
        registry = self.registry()
        assert len(registry) == 4
        assert registry.by_category("system")[0].id == "health"
        assert registry.by_group("entities")[0].id == "entity.search"
        assert tuple(spec.id for spec in registry.visible()) == (
            "entity.search",
            "health",
            "vault.put",
        )
        assert registry.get("health") is not None

    def test_search_exact_id_wins(self) -> None:
        registry = self.registry()
        results = registry.search("health")
        assert results[0].spec.id == "health"
        assert "exact-id" in results[0].reasons

    def test_search_capability_filter(self) -> None:
        registry = self.registry()
        results = registry.search("store", capabilities=["read"])
        assert "vault.put" not in [match.spec.id for match in results]
        results = registry.search("store", capabilities=["vault"])
        assert "vault.put" in [match.spec.id for match in results]

    def test_search_hidden(self) -> None:
        registry = self.registry()
        assert registry.search("hidden") == ()
        results = registry.search("hidden", include_hidden=True)
        assert results[0].spec.id == "secret.run"

    def test_search_limit(self) -> None:
        registry = self.registry()
        assert len(registry.search("", limit=2)) == 2
        with pytest.raises(ValueError, match="limit"):
            registry.search("", limit=0)

    def test_search_query_length(self) -> None:
        registry = self.registry()
        with pytest.raises(ValueError, match="characters"):
            registry.search("x" * 201)

    def test_resolve_exact_and_binding(self) -> None:
        registry = self.registry()
        assert registry.resolve("health") is not None
        registry.add(make_spec("copy", "Copy", "edit", binding="ctrl+c"))
        assert registry.resolve("CTRL+C") is not None

    def test_resolve_rejects_ambiguous(self) -> None:
        registry = CommandRegistry()
        registry.add_many(
            (
                make_spec("one", "Same", "a", keywords=("duplicate",)),
                make_spec("two", "Same", "b", keywords=("duplicate",)),
            )
        )
        assert registry.resolve("duplicate") is None

    def test_resolve_rejects_weak_match(self) -> None:
        registry = self.registry()
        assert registry.resolve("xyz") is None

    def test_resolve_respects_capabilities(self) -> None:
        registry = self.registry()
        assert registry.resolve("vault.put", capabilities=[]) is None
        assert registry.resolve("vault.put", capabilities=["vault"]) is not None

    def test_bindings(self) -> None:
        registry = self.registry()
        registry.add(make_spec("copy", "Copy", "edit", binding="ctrl+c"))
        assert registry.by_binding("CTRL+C")[0].id == "copy"
        assert registry.by_binding("") == ()

    def test_conflicts(self) -> None:
        registry = self.registry()
        assert registry.conflicts() == ()
        registry.add(make_spec("one", "One", "a", binding="ctrl+k"))
        registry.add(make_spec("two", "Two", "b", binding="ctrl+k"))
        conflicts = registry.conflicts()
        assert len(conflicts) == 1
        assert isinstance(conflicts[0], CommandConflict)
        assert conflicts[0].as_dict() == {"binding": "ctrl+k", "first": "one", "second": "two"}

    def test_dispatch_success(self) -> None:
        registry = self.registry()
        result = registry.dispatch(
            "health",
            ["read"],
            lambda spec, params: {"id": spec.id, "params": dict(params)},
            {"x": 1},
        )
        assert result.ok
        assert result.data == {"id": "health", "params": {"x": 1}}
        assert result.as_dict()["status"] == "ok"

    def test_dispatch_missing_and_denied(self) -> None:
        registry = self.registry()
        missing = registry.dispatch("nope", ["read"], lambda spec, params: None)
        assert missing.status == "missing"
        denied = registry.dispatch("vault.put", ["read"], lambda spec, params: None)
        assert denied.status == "denied"
        assert "capability" in denied.reason.lower()

    def test_dispatch_failure_captured(self) -> None:
        registry = self.registry()

        def explode(spec: CommandSpec, params: dict[str, Any]) -> object:
            raise RuntimeError("boom")

        result = registry.dispatch("health", ["read"], explode)
        assert result.status == "failed"
        assert "RuntimeError" in result.reason

    def test_command_result_status_validation(self) -> None:
        with pytest.raises(ValueError, match="Unknown command result status"):
            CommandResult("x", "unknown")
        result = CommandResult("x", "ok")
        assert result.ok

    def test_validate_command_registry(self) -> None:
        registry = self.registry()
        assert registry.validate() == ()
        registry._entries["mismatch"] = Registration("mismatch", make_spec("other"))
        issues = registry.validate()
        assert any(issue.code == "invalid_value" for issue in issues)


class TestCapabilityRegistry:
    def registry(self) -> CapabilityRegistry:
        registry = CapabilityRegistry()
        registry.register_role("viewer", ["read"])
        registry.register_role("editor", ["read", "write", "graph"])
        registry.register_role("admin", list(Capability))
        return registry

    def test_empty(self) -> None:
        registry = CapabilityRegistry()
        assert len(registry) == 0
        assert registry.roles() == ()
        assert registry.capabilities("nobody") == frozenset()
        assert not registry.has("nobody", "read")

    def test_register_role(self) -> None:
        registry = self.registry()
        assert len(registry) == 3
        assert registry.roles() == ("admin", "editor", "viewer")
        assert registry.capabilities("viewer") == frozenset({Capability.READ})
        assert registry.has("editor", Capability.WRITE)

    def test_register_role_replaces(self) -> None:
        registry = CapabilityRegistry()
        registry.register_role("viewer", ["read"])
        registry.register_role("viewer", ["export"])
        assert registry.capabilities("viewer") == frozenset({Capability.EXPORT})

    @pytest.mark.parametrize("capability", ["vault", Capability.VAULT])
    def test_grant(self, capability: object) -> None:
        registry = CapabilityRegistry()
        assert registry.grant("viewer", capability) == frozenset({Capability.VAULT})
        assert registry.has("viewer", "vault")

    def test_revoke(self) -> None:
        registry = self.registry()
        assert registry.revoke("editor", "graph")
        assert not registry.has("editor", "graph")
        assert not registry.revoke("editor", "graph")
        assert not registry.revoke("unknown", "read")

    @pytest.mark.parametrize("capability", ["vault", "admin"])
    def test_require(self, capability: str) -> None:
        registry = self.registry()
        assert registry.require("viewer", [capability])
        assert registry.require("admin", [capability]) == ()

    def test_allows(self) -> None:
        registry = self.registry()
        assert registry.allows("editor", make_spec("a", requires=("write",)))
        assert not registry.allows("viewer", make_spec("a", requires=("write",)))

    def test_unregister_role_and_clear(self) -> None:
        registry = self.registry()
        assert registry.unregister_role("viewer")
        assert not registry.unregister_role("viewer")
        registry.clear()
        assert registry.roles() == ()

    def test_snapshot_restore(self) -> None:
        registry = self.registry()
        snapshot = registry.snapshot()
        assert snapshot["viewer"] == ("read",)
        restored = CapabilityRegistry()
        restored.restore(snapshot)
        assert restored.capabilities("editor") == registry.capabilities("editor")

    def test_validate(self) -> None:
        registry = self.registry()
        assert registry.validate() == ()
        registry._grants["bad role"] = frozenset({Capability.READ})
        issues = registry.validate()
        assert any(issue.code == "invalid_id" for issue in issues)

    def test_invalid_capability_raises(self) -> None:
        registry = CapabilityRegistry()
        with pytest.raises(ValueError, match="Unknown capability"):
            registry.grant("viewer", "telepathy")


class TestRegistryHelpers:
    def test_rank_commands(self) -> None:
        first = CommandMatch(make_spec("a", priority=1), 50)
        second = CommandMatch(make_spec("b", priority=9), 50)
        ranked = rank_commands((first, second))
        assert tuple(match.spec.id for match in ranked) == ("b", "a")

    def test_registration_as_dict(self) -> None:
        entry = Registration("a", make_spec("a"), group="g", priority=2)
        assert entry.as_dict()["key"] == "a"
        assert entry.as_dict()["value"] == "a"

    def test_spec_dict_round_trip(self) -> None:
        spec = make_spec("a", "Alpha", "tools", binding="ctrl+a", keywords=("one",))
        restored = CommandSpec.from_dict(spec.as_dict())
        assert restored == spec
