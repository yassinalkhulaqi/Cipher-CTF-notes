"""Shared fixtures and builders for graph intelligence tests."""

from __future__ import annotations

import pytest

from redscribe.v6.graph_intel.types import (
    GraphDocument,
    GraphEdge,
    GraphNode,
    NodeKind,
    Relation,
)


def make_node(
    node_id: str,
    kind: NodeKind | str = NodeKind.HOST,
    label: str = "",
    tags: tuple[str, ...] = (),
) -> GraphNode:
    """Build a node from loose values."""
    return GraphNode(id=node_id, kind=NodeKind.parse(kind), label=label, tags=tags)


def make_edge(
    source: str,
    target: str,
    relation: Relation | str = Relation.CONNECTS,
    weight: float = 1.0,
) -> GraphEdge:
    """Build an edge from loose values."""
    return GraphEdge(
        source=source,
        target=target,
        relation=Relation.parse(relation),
        weight=weight,
    )


@pytest.fixture
def sample_graph() -> GraphDocument:
    """A mixed graph with one cycle and one isolated node."""
    return GraphDocument(
        id="sample",
        title="Sample engagement graph",
        nodes=(
            make_node("host-a", "host", "Jump host", ("prod", "edge")),
            make_node("svc-b", "service", "Directory", ("prod",)),
            make_node("cred-c", "credential", "Service account", ("secret",)),
            make_node("user-d", "user", "Analyst", ("blue",)),
            make_node("lonely", "other", "Unlinked note"),
        ),
        edges=(
            make_edge("host-a", "svc-b", "exposes", 2.0),
            make_edge("svc-b", "cred-c", "owns", 1.0),
            make_edge("cred-c", "host-a", "authenticates", 0.5),
            make_edge("host-a", "user-d", "connects", 1.0),
        ),
    )


@pytest.fixture
def dag_graph() -> GraphDocument:
    """A diamond-shaped DAG: root -> a,b -> c -> d."""
    return GraphDocument(
        id="dag",
        title="Diamond",
        nodes=(
            make_node("root"),
            make_node("a"),
            make_node("b"),
            make_node("c"),
            make_node("d"),
        ),
        edges=(
            make_edge("root", "a", "contains"),
            make_edge("root", "b", "contains"),
            make_edge("a", "c", "depends_on"),
            make_edge("b", "c", "depends_on"),
            make_edge("c", "d", "mentions"),
        ),
    )


@pytest.fixture
def empty_graph() -> GraphDocument:
    """An empty graph document."""
    return GraphDocument(id="empty", title="Empty")
