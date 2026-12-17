"""Tests for engagement filtering, sorting, faceting, and pagination."""

from __future__ import annotations

import pytest

from redscribe.v6.engagement.query import (
    DEFAULT_SORT_FIELD,
    EngagementQueryResult,
    QueryEngine,
    QueryFacet,
    apply_query,
    build_facets,
    filter_engagements,
    paginate_engagements,
    search_score,
    sort_engagements,
    sort_value,
)
from redscribe.v6.engagement.types import (
    DEFAULT_PER_PAGE,
    Engagement,
    EngagementKind,
    EngagementQuery,
    EngagementState,
    default_query,
)


@pytest.fixture
def engagements() -> tuple[Engagement, ...]:
    return (
        Engagement(
            "eng-a",
            "Alpha scan",
            EngagementKind.PENTEST,
            EngagementState.ACTIVE,
            owner="alice",
            tags=("web", "api"),
            created_tick=1,
            updated_tick=10,
        ),
        Engagement(
            "eng-b",
            "Beta report",
            EngagementKind.BUG_BOUNTY,
            EngagementState.REPORTING,
            owner="bob",
            tags=("api",),
            created_tick=2,
            updated_tick=20,
        ),
        Engagement(
            "eng-c",
            "Gamma archive",
            EngagementKind.CTF,
            EngagementState.ARCHIVED,
            owner="alice",
            tags=("ctf",),
            created_tick=3,
            updated_tick=30,
        ),
        Engagement(
            "eng-d",
            "Delta draft",
            EngagementKind.PENTEST,
            EngagementState.DRAFT,
            owner="carol",
            tags=("web",),
            created_tick=4,
            updated_tick=40,
        ),
        Engagement(
            "eng-e",
            "Epsilon",
            EngagementKind.RESEARCH,
            EngagementState.ACTIVE,
            owner="dave",
            tags=(),
            created_tick=5,
            updated_tick=50,
        ),
    )


def test_sort_values(engagements: tuple[Engagement, ...]) -> None:
    assert sort_value(engagements[0], "title") == "alpha scan"
    assert sort_value(engagements[0], "state") == 1
    assert sort_value(engagements[0], "id") == "eng-a"
    assert sort_value(engagements[0], "created_tick") == 1
    assert sort_value(engagements[0], "updated_tick") == 10
    assert sort_value(engagements[0], "unknown") == 10
    assert sort_value(engagements[0], "risk") == engagements[0].risk_score
    assert sort_value(engagements[0], "progress") == 0.0
    assert sort_value(engagements[0], "kind") == "pentest"


def test_search_score(engagements: tuple[Engagement, ...]) -> None:
    assert search_score(engagements[0], "alpha") > 0
    assert search_score(engagements[0], "alice") > 0
    assert search_score(engagements[0], "api") > 0
    assert search_score(engagements[0], "nothing") == 0
    assert search_score(engagements[0], "") == 0


def test_filter_by_state_kind_owner_and_tag(
    engagements: tuple[Engagement, ...],
) -> None:
    active = EngagementQuery(states=(EngagementState.ACTIVE,))
    assert {item.id for item in filter_engagements(engagements, active)} == {"eng-a", "eng-e"}
    bouncy = EngagementQuery(kinds=(EngagementKind.BUG_BOUNTY,))
    assert [item.id for item in filter_engagements(engagements, bouncy)] == ["eng-b"]
    owned = EngagementQuery(owners=("alice",))
    assert len(filter_engagements(engagements, owned)) == 2
    any_tag = EngagementQuery(tags=("web", "ctf"))
    assert len(filter_engagements(engagements, any_tag)) == 3
    all_tags = EngagementQuery(tags=("web", "api"), require_all_tags=True)
    assert [item.id for item in filter_engagements(engagements, all_tags)] == ["eng-a"]


def test_filter_by_tick_search_and_archive(
    engagements: tuple[Engagement, ...],
) -> None:
    bounded = EngagementQuery(min_tick=20, max_tick=40)
    bounded_ids = {item.id for item in filter_engagements(engagements, bounded)}
    assert bounded_ids == {"eng-b", "eng-c", "eng-d"}
    searched = EngagementQuery(search="beta")
    assert [item.id for item in filter_engagements(engagements, searched)] == ["eng-b"]
    no_archive = EngagementQuery(include_archived=False)
    assert "eng-c" not in {item.id for item in filter_engagements(engagements, no_archive)}


def test_sort_engagements(engagements: tuple[Engagement, ...]) -> None:
    ascending = sort_engagements(engagements, EngagementQuery(sort_by="title", descending=False))
    assert [item.id for item in ascending] == [
        "eng-a",
        "eng-b",
        "eng-d",
        "eng-e",
        "eng-c",
    ]
    descending = sort_engagements(engagements, EngagementQuery(sort_by="updated_tick"))
    assert [item.id for item in descending] == [
        "eng-e",
        "eng-d",
        "eng-c",
        "eng-b",
        "eng-a",
    ]
    by_state = sort_engagements(engagements, EngagementQuery(sort_by="state", descending=False))
    assert by_state[0].state is EngagementState.DRAFT


def test_pagination(engagements: tuple[Engagement, ...]) -> None:
    query = EngagementQuery(limit=2, offset=0, sort_by="updated_tick")
    first = paginate_engagements(engagements, query)
    assert [item.id for item in first] == ["eng-a", "eng-b"]
    second = paginate_engagements(engagements, query.with_page(2, 2))
    assert [item.id for item in second] == ["eng-c", "eng-d"]
    assert paginate_engagements(engagements, EngagementQuery(limit=1, offset=99)) == ()


def test_build_facets(engagements: tuple[Engagement, ...]) -> None:
    facets = build_facets(engagements)
    assert [item.name for item in facets] == ["state", "kind", "owner", "tag"]
    state_facet = facets[0]
    assert state_facet.count_of("active") == 2
    assert state_facet.total == 5
    assert state_facet.count == 4
    assert not state_facet.is_empty
    assert state_facet.top(1)[0][1] == 2
    assert "state" in state_facet.label
    assert QueryFacet.from_dict(state_facet.to_dict()) == state_facet
    assert QueryFacet("empty").is_empty


def test_apply_query(engagements: tuple[Engagement, ...]) -> None:
    result = apply_query(
        EngagementQuery(
            states=(EngagementState.ACTIVE,),
            sort_by="title",
            descending=False,
            limit=1,
            offset=0,
        ),
        engagements,
        "req-1",
    )
    assert result.total == 2
    assert result.returned == 1
    assert result.items[0].id == "eng-a"
    assert result.page == 1
    assert result.request_id == "req-1"
    assert len(result.facets) == 4
    no_facets = apply_query(default_query(), engagements, with_facets=False)
    assert no_facets.facets == ()


def test_result_properties(engagements: tuple[Engagement, ...]) -> None:
    result = apply_query(EngagementQuery(limit=2), engagements)
    assert result.page_count == 3
    assert result.has_next
    assert not result.has_previous
    assert result.range_label == "1-2 of 5"
    assert result.first_id == "eng-e"
    assert result.last_id == "eng-d"
    assert not result.is_empty
    assert result.ids == ("eng-e", "eng-d")
    assert result.facet("state") is not None
    assert result.facet("missing") is None
    assert result.with_request_id("req-2").request_id == "req-2"
    assert EngagementQueryResult().page_count == 1
    assert EngagementQueryResult().range_label == "0 results"
    assert EngagementQueryResult().is_empty


def test_result_serialization(engagements: tuple[Engagement, ...]) -> None:
    result = apply_query(EngagementQuery(limit=2), engagements, "req-1")
    decoded = EngagementQueryResult.from_dict(result.to_dict())
    assert decoded.total == result.total
    assert decoded.ids == result.ids
    assert decoded.query == result.query
    assert len(decoded.facets) == 4


def test_query_engine_properties(engagements: tuple[Engagement, ...]) -> None:
    engine = QueryEngine()
    assert engine.default_sort == DEFAULT_SORT_FIELD
    assert engine.valid_sort("title")
    assert not engine.valid_sort("bogus")
    assert engine.resolve_sort("bogus") == DEFAULT_SORT_FIELD
    assert "updated_tick" in engine.sort_fields
    assert engine.filter(default_query(), engagements) == engagements
    assert len(engine.sort(default_query(), engagements)) == 5
    assert len(engine.paginate(EngagementQuery(limit=2), engagements)) == 2
    assert len(engine.facets(engagements)) == 4


def test_query_engine_apply_and_summary(engagements: tuple[Engagement, ...]) -> None:
    engine = QueryEngine()
    query = engine.query_for(
        state=EngagementState.ACTIVE, tag="api", sort_by="title", page=1, per_page=1
    )
    result = engine.apply(query, engagements, "req-3")
    assert result.total == 1
    assert result.items[0].id == "eng-a"
    summary = engine.summary(result)
    assert summary["total"] == "1"
    assert summary["sort"] == "title"
    assert summary["range"] == "1-1 of 1"


def test_query_engine_counts_and_ranking(engagements: tuple[Engagement, ...]) -> None:
    engine = QueryEngine()
    assert engine.count_by_state(engagements)[EngagementState.ACTIVE] == 2
    assert engine.count_by_kind(engagements)[EngagementKind.PENTEST] == 2
    ranked = engine.search_ranked(engagements, "alpha")
    assert ranked[0].id == "eng-a"
    assert engine.search_ranked(engagements, "nope") == ()


def test_query_engine_explain() -> None:
    engine = QueryEngine()
    lines = engine.explain(
        EngagementQuery(
            states=(EngagementState.ACTIVE,),
            kinds=(EngagementKind.CTF,),
            tags=("web", "api"),
            owners=("alice",),
            search="scan",
            min_tick=1,
            max_tick=9,
            include_archived=False,
            require_all_tags=True,
        )
    )
    joined = " ".join(lines)
    tokens = ("sort", "page", "states", "kinds", "tags", "owners", "search", "ticks", "archived")
    for token in tokens:
        assert token in joined
    assert "all" in joined


def test_query_engine_normalize_query() -> None:
    engine = QueryEngine()
    query = engine.normalize_query(
        {
            "states": ["active", "bogus"],
            "kinds": ["pentest"],
            "tags": ["web"],
            "sort_by": "nonsense",
            "descending": False,
            "limit": 7,
            "offset": 2,
        }
    )
    assert query.states == (EngagementState.ACTIVE, EngagementState.DRAFT)
    assert query.kinds == (EngagementKind.PENTEST,)
    assert query.sort_by == DEFAULT_SORT_FIELD
    assert not query.descending
    assert query.limit == 7
    assert query.offset == 2


def test_query_engine_facets_disabled(engagements: tuple[Engagement, ...]) -> None:
    engine = QueryEngine(facets_enabled=False)
    result = engine.apply(default_query(), engagements)
    assert result.facets == ()
    assert result.total == 5
    assert DEFAULT_PER_PAGE == 50
