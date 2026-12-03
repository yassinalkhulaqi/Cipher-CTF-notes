"""Tests for entity records, links and graph queries."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from redscribe.v6.foundation.entities import (
    DegreeEntry,
    EntityGraph,
    EntityRecord,
    EntityStore,
    build_graph,
    degree_histogram,
    validate_links,
)
from redscribe.v6.foundation.types import (
    EntityId,
    EntityKind,
    EntityLink,
    EntityRef,
)


def record(
    value: str,
    title: str,
    kind: EntityKind = EntityKind.NOTE,
    **overrides: object,
) -> EntityRecord:
    return EntityRecord(id=EntityId(value, kind), title=title, **overrides)


def populated_store() -> EntityStore:
    store = EntityStore()
    store.put(record("n1", "Kickoff notes"))
    store.put(record("f1", "SQL injection", EntityKind.FINDING))
    store.put(record("e1", "Screenshot", EntityKind.EVIDENCE))
    store.put(record("r1", "Report draft", EntityKind.REPORT))
    store.link_ids("note:n1", "finding:f1", "contains")
    store.link_ids("finding:f1", "evidence:e1", "evidences", 0.8)
    store.link_ids("finding:f1", "report:r1", "references")
    return store


class TestEntityRecord:
    def test_defaults(self) -> None:
        item = record("n1", "Note")
        assert item.summary == ""
        assert item.tags == ()
        assert item.revision == 1
        assert item.kind is EntityKind.NOTE
        assert item.metadata == {}

    def test_tag_normalization(self) -> None:
        item = EntityRecord(
            id=EntityId("n1"),
            title="Note",
            tags=(" Alpha ", "alpha", "beta", " "),
        )
        assert item.tags == ("alpha", "beta")

    def test_from_ref(self) -> None:
        ref = EntityRef.of("finding", "f1", "Finding")
        item = EntityRecord.from_ref(ref, "Details")
        assert item.id == ref.id
        assert item.title == "Finding"
        assert item.summary == "Details"

    def test_from_dict(self) -> None:
        item = EntityRecord.from_dict(
            {
                "id": "finding:f1",
                "title": "Finding",
                "tags": ["web"],
                "revision": 4,
                "metadata": {"severity": "high"},
            }
        )
        assert item.kind is EntityKind.FINDING
        assert item.revision == 4
        assert item.tags == ("web",)

    @pytest.mark.parametrize(
        "payload",
        [
            {"id": "n1", "title": ""},
            {"id": "n1", "title": "   "},
            {"id": "bad id", "title": "Note"},
            {"id": "n1", "title": "x" * 257},
            {"id": "n1", "title": "Note", "revision": 0},
            {"id": "n1", "title": "Note", "summary": 7},
            {"id": "n1", "title": "Note", "tags": ["x" * 65]},
            {"id": "n1", "title": "Note", "metadata": []},
            {"title": "Note"},
        ],
    )
    def test_invalid_records(self, payload: dict[str, object]) -> None:
        with pytest.raises(ValueError):
            EntityRecord.from_dict(payload)

    def test_non_mapping_input(self) -> None:
        with pytest.raises(ValueError, match="mapping"):
            EntityRecord.from_dict("note:n1")

    def test_with_updates(self) -> None:
        original = record("n1", "Old", summary="A", tags=("a",))
        updated = original.with_updates(title="New", summary="B", tags=("b", "c"))
        assert updated.title == "New"
        assert updated.summary == "B"
        assert updated.tags == ("b", "c")
        assert updated.revision == 2
        assert original.title == "Old"

    def test_ref_property(self) -> None:
        item = record("n1", "Note")
        assert item.ref.title == "Note"
        assert item.ref.id == item.id

    def test_matches(self) -> None:
        item = record("n1", "Kickoff notes", summary="Planning", tags=("ctf",))
        assert item.matches("kickoff") > 0
        assert item.matches("planning") == 40
        assert item.matches("ctf") == 50
        assert item.matches("note:n1") >= 70
        assert item.matches("") == 0
        assert item.matches("zzzz") == 0

    def test_as_dict(self) -> None:
        payload = record("n1", "Note").as_dict()
        assert payload["id"] == "note:n1"
        assert payload["kind"] == "note"
        assert payload["revision"] == 1

    def test_immutable(self) -> None:
        item = record("n1", "Note")
        with pytest.raises(FrozenInstanceError):
            item.title = "Other"
        assert not hasattr(item, "__dict__")


class TestEntityStoreBasics:
    def test_empty_store(self) -> None:
        store = EntityStore()
        assert len(store) == 0
        assert store.list() == ()
        assert store.edges() == ()
        assert store.get("note:n1") is None
        assert store.integrity_check()

    def test_put_and_get(self) -> None:
        store = EntityStore()
        stored = store.put(record("n1", "Note"))
        assert stored.revision == 1
        assert store.get("note:n1") is stored
        assert store.get(EntityId("n1")) is stored
        assert store.require("note:n1") is stored

    def test_put_increments_revision_on_change(self) -> None:
        store = EntityStore()
        store.put(record("n1", "Old"))
        updated = store.put(record("n1", "New"))
        assert updated.revision == 2
        assert store.require("note:n1").title == "New"

    def test_put_same_content_is_idempotent(self) -> None:
        store = EntityStore()
        first = store.put(record("n1", "Note", summary="A"))
        second = store.put(record("n1", "Note", summary="A"))
        assert first is second
        assert second.revision == 1

    def test_put_accepts_mapping_and_ref(self) -> None:
        store = EntityStore()
        store.put({"id": "note:n1", "title": "Mapping"})
        store.put(EntityRef.of("finding", "f1", "Reference"))
        assert store.require("note:n1").title == "Mapping"
        assert store.require("finding:f1").title == "Reference"

    def test_put_rejects_unsupported(self) -> None:
        with pytest.raises(ValueError, match="Unsupported entity input"):
            EntityStore().put(42)

    def test_require_missing(self) -> None:
        with pytest.raises(KeyError, match="Unknown entity"):
            EntityStore().require("note:n1")

    def test_delete(self) -> None:
        store = populated_store()
        assert store.delete("finding:f1")
        assert store.get("finding:f1") is None
        assert store.edges() == ()
        assert not store.delete("finding:f1")

    def test_by_kind(self) -> None:
        store = populated_store()
        assert tuple(item.id.value for item in store.by_kind(EntityKind.FINDING)) == ("f1",)
        assert tuple(item.id.value for item in store.by_kind("evidence")) == ("e1",)
        assert store.by_kind("tag") == ()

    def test_by_title(self) -> None:
        store = populated_store()
        assert store.by_title("  SQL INJECTION ")[0].id.value == "f1"
        assert store.by_title("missing") == ()

    def test_search_ranking(self) -> None:
        store = populated_store()
        assert store.search("report")[0].id.value == "r1"
        assert store.search("SQL")[0].id.value == "f1"
        assert store.search("note:n1")[0].id.value == "n1"

    def test_search_filters_kinds(self) -> None:
        store = populated_store()
        assert store.search("report", kinds=("finding",)) == ()
        assert store.search("SQL", kinds=(EntityKind.FINDING,))[0].id.value == "f1"

    def test_search_limit(self) -> None:
        store = populated_store()
        assert len(store.search("e", limit=2)) == 2
        with pytest.raises(ValueError, match="limit"):
            store.search("a", limit=0)

    def test_clear(self) -> None:
        store = populated_store()
        store.clear()
        assert len(store) == 0
        assert store.edges() == ()


class TestEntityStoreLinks:
    def test_link_ids(self) -> None:
        store = populated_store()
        links = {link.relation: link for link in store.edges()}
        assert links["contains"].source == EntityId("n1")
        assert links["contains"].target == EntityId("f1", EntityKind.FINDING)
        assert links["evidences"].weight == 0.8

    def test_link_requires_endpoints(self) -> None:
        store = EntityStore()
        store.put(record("n1", "Note"))
        with pytest.raises(KeyError, match="endpoints"):
            store.link_ids("note:n1", "finding:missing")
        assert store.edges() == ()

    def test_link_rejects_non_link(self) -> None:
        with pytest.raises(ValueError, match="EntityLink"):
            EntityStore().link("n1 -> f1")

    def test_link_replaces_same_key(self) -> None:
        store = populated_store()
        store.link_ids("note:n1", "finding:f1", "CONTAINS", 0.2)
        assert len(store.edges()) == 3
        links = {link.relation: link for link in store.edges()}
        assert links["contains"].weight == 0.2

    def test_unlink(self) -> None:
        store = populated_store()
        assert store.unlink("note:n1", "finding:f1", "contains")
        assert not store.unlink("note:n1", "finding:f1", "contains")
        assert len(store.edges()) == 2

    def test_related(self) -> None:
        store = populated_store()
        related = store.related("finding:f1")
        assert tuple(link.relation for link in related) == ("evidences", "references", "contains")
        assert tuple(link.relation for link in store.related("finding:f1", "evidences")) == (
            "evidences",
        )
        assert store.related("note:n1", "references") == ()

    def test_neighbors_one_hop(self) -> None:
        store = populated_store()
        assert tuple(str(item) for item in store.neighbors("finding:f1")) == (
            "evidence:e1",
            "note:n1",
            "report:r1",
        )

    def test_neighbors_filtered_by_relation(self) -> None:
        store = populated_store()
        assert tuple(str(item) for item in store.neighbors("finding:f1", "evidences")) == (
            "evidence:e1",
        )

    def test_neighbors_multiple_hops(self) -> None:
        store = populated_store()
        result = store.neighbors("note:n1", max_depth=2)
        assert tuple(str(item) for item in result) == (
            "evidence:e1",
            "finding:f1",
            "report:r1",
        )

    def test_neighbors_depth_zero_rejected(self) -> None:
        with pytest.raises(ValueError, match="max_depth"):
            EntityStore().neighbors("note:n1", max_depth=0)

    def test_self_link_validation(self) -> None:
        store = EntityStore()
        store.put(record("n1", "Note"))
        store.link(EntityLink(EntityId("n1"), EntityId("n1")))
        issues = store.validate()
        assert any(issue.code == "invalid_value" for issue in issues)


class TestEntityStoreValidationAndSnapshot:
    def test_valid_store(self) -> None:
        store = populated_store()
        assert store.validate() == ()
        assert store.integrity_check()

    def test_dangling_link_detected(self) -> None:
        store = populated_store()
        store._links[("note:n1", "finding:missing", "relates")] = EntityLink(
            EntityId("n1"), EntityId("missing", EntityKind.FINDING)
        )
        issues = store.validate()
        assert any(issue.code == "missing_field" for issue in issues)
        assert not store.integrity_check()

    def test_snapshot_round_trip(self) -> None:
        store = populated_store()
        snapshot = store.snapshot()
        restored = EntityStore()
        restored.restore(snapshot)
        assert restored.list() == store.list()
        assert restored.edges() == store.edges()
        assert restored.validate() == ()
        assert isinstance(snapshot["checksum"], str)

    def test_restore_rejects_bad_sections(self) -> None:
        with pytest.raises(ValueError, match="sequences"):
            EntityStore().restore({"entities": 1, "links": 2})

    def test_graph_view(self) -> None:
        graph = populated_store().graph()
        assert isinstance(graph, EntityGraph)
        assert len(graph.nodes()) == 4


class TestEntityGraph:
    def graph(self) -> EntityGraph:
        return populated_store().graph()

    def test_nodes_and_edges(self) -> None:
        graph = self.graph()
        assert tuple(str(node) for node in graph.nodes()) == (
            "evidence:e1",
            "finding:f1",
            "note:n1",
            "report:r1",
        )
        assert len(graph.edges()) == 3
        assert graph.node_keys() == tuple(str(node) for node in graph.nodes())

    def test_has(self) -> None:
        graph = self.graph()
        assert graph.has("note:n1")
        assert graph.has(EntityId("f1", EntityKind.FINDING))
        assert not graph.has("note:missing")

    def test_degree(self) -> None:
        graph = self.graph()
        assert graph.degree("finding:f1") == 3
        assert graph.degree("note:n1") == 1
        assert graph.degree("note:missing") == 0

    def test_degree_report(self) -> None:
        graph = self.graph()
        report = graph.degree_report()
        assert all(isinstance(entry, DegreeEntry) for entry in report)
        assert {entry.degree for entry in report} == {1, 3}
        assert tuple(entry.as_dict()["entity"] for entry in report) == graph.node_keys()

    def test_components(self) -> None:
        graph = self.graph()
        components = graph.components()
        assert len(components) == 1
        assert len(components[0]) == 4

    def test_largest_component(self) -> None:
        graph = self.graph()
        assert len(graph.largest_component()) == 4
        assert EntityGraph().largest_component() == frozenset()

    def test_isolated_node_component(self) -> None:
        store = populated_store()
        store.put(record("t1", "Tag", EntityKind.TAG))
        components = store.graph().components()
        assert len(components) == 2
        assert any(frozenset({EntityId("t1", EntityKind.TAG)}) == part for part in components)

    def test_shortest_path(self) -> None:
        graph = self.graph()
        path = graph.shortest_path("note:n1", "evidence:e1")
        assert tuple(str(node) for node in path) == ("note:n1", "finding:f1", "evidence:e1")
        assert graph.distance("note:n1", "evidence:e1") == 2

    def test_shortest_path_to_self(self) -> None:
        graph = self.graph()
        assert graph.shortest_path("note:n1", "note:n1") == (EntityId("n1"),)

    def test_shortest_path_unreachable(self) -> None:
        graph = self.graph()
        assert graph.shortest_path("note:n1", "note:missing") == ()
        assert graph.distance("note:n1", "note:missing") == -1

    def test_neighbors(self) -> None:
        graph = self.graph()
        assert graph.neighbors("finding:f1") == ("evidence:e1", "note:n1", "report:r1")
        assert graph.neighbors("note:missing") == ()

    def test_cycle_detection(self) -> None:
        assert not self.graph().has_cycle()
        store = populated_store()
        store.link_ids("evidence:e1", "note:n1", "backlink")
        assert store.graph().has_cycle()

    def test_density(self) -> None:
        assert self.graph().density() == 0.5
        assert EntityGraph().density() == 0.0
        graph = build_graph(records=[record("n1", "Only")])
        assert graph.density() == 0.0

    def test_is_connected(self) -> None:
        assert self.graph().is_connected()
        store = populated_store()
        store.put(record("t1", "Isolated", EntityKind.TAG))
        assert not store.graph().is_connected()

    def test_as_dict(self) -> None:
        payload = self.graph().as_dict()
        assert len(payload["nodes"]) == 4
        assert len(payload["edges"]) == 3
        assert len(payload["degrees"]) == 4
        assert payload["components"][0] == [
            "evidence:e1",
            "finding:f1",
            "note:n1",
            "report:r1",
        ]


class TestGraphHelpers:
    def test_build_graph_explicit(self) -> None:
        items = [record("a1", "A"), record("b1", "B")]
        link = EntityLink(EntityId("a1"), EntityId("b1"))
        graph = build_graph(items, [link])
        assert len(graph.nodes()) == 2
        assert graph.degree("note:a1") == 1

    def test_degree_histogram(self) -> None:
        histogram = degree_histogram(populated_store().graph())
        assert histogram == {1: 3, 3: 1}

    def test_validate_links(self) -> None:
        link = EntityLink(EntityId("a1"), EntityId("b1"))
        assert validate_links([link], [EntityId("a1"), EntityId("b1")]) == ()
        issues = validate_links([link], [EntityId("a1")])
        assert any(issue.code == "missing_field" for issue in issues)

    def test_validate_self_link(self) -> None:
        link = EntityLink(EntityId("a1"), EntityId("a1"))
        issues = validate_links([link], [EntityId("a1")])
        assert any(issue.code == "invalid_type" for issue in issues)
