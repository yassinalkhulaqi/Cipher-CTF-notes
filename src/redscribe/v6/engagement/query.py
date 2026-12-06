"""Filtering, sorting, faceting, and pagination for engagement lists.

The query layer works exclusively on immutable engagement values and the
:class:`~redscribe.v6.engagement.types.EngagementQuery` value object. Filters are
pure predicates, sorting keys are stable and deterministic, and pagination keeps
track of totals so an API or CLI can render page controls without guessing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

from .types import (
    DEFAULT_PER_PAGE,
    Engagement,
    EngagementKind,
    EngagementQuery,
    EngagementState,
    coerce_kind,
    coerce_state,
    format_tick,
    normalize_token,
    read_int,
    read_object_map,
    read_records,
    read_str,
    read_str_tuple,
)

__all__ = [
    "DEFAULT_SORT_FIELD",
    "EngagementQueryResult",
    "QueryEngine",
    "QueryFacet",
    "apply_query",
    "build_facets",
    "filter_engagements",
    "paginate_engagements",
    "sort_engagements",
    "sort_value",
]

DEFAULT_SORT_FIELD: Final[str] = "updated_tick"

SORT_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "id",
        "title",
        "state",
        "kind",
        "owner",
        "created_tick",
        "updated_tick",
        "revision",
        "progress",
        "risk",
        "scope_count",
        "objective_count",
        "findings_count",
    }
)


def sort_value(engagement: Engagement, field_name: str) -> str | int | float:
    """Return a comparable sort key for an engagement."""
    resolved = normalize_token(field_name) or DEFAULT_SORT_FIELD
    if resolved == "id":
        return engagement.id
    if resolved == "title":
        return engagement.title.lower()
    if resolved == "state":
        return engagement.state.rank
    if resolved == "kind":
        return engagement.kind.value
    if resolved == "owner":
        return engagement.owner
    if resolved == "created_tick":
        return engagement.created_tick
    if resolved == "revision":
        return engagement.revision
    if resolved == "progress":
        return engagement.progress_ratio
    if resolved == "risk":
        return engagement.risk_score
    if resolved == "scope_count":
        return engagement.scope_count
    if resolved == "objective_count":
        return engagement.objective_count
    if resolved == "findings_count":
        return len(engagement.findings)
    return engagement.updated_tick


def search_score(engagement: Engagement, term: str) -> int:
    """Return a relevance score for a normalized search term."""
    needle = normalize_token(term)
    if not needle:
        return 0
    score = 0
    if needle in normalize_token(engagement.id):
        score += 8
    if needle in normalize_token(engagement.title):
        score += 6
    if needle in normalize_token(engagement.owner):
        score += 4
    if needle in normalize_token(engagement.description):
        score += 2
    if any(needle in normalize_token(tag) for tag in engagement.tags):
        score += 3
    return score


@dataclass(frozen=True, slots=True)
class QueryFacet:
    """A count of engagement values along one dimension."""

    name: str
    values: Mapping[str, int] = field(default_factory=dict)
    total: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", normalize_token(self.name))
        object.__setattr__(self, "values", dict(sorted(self.values.items())))

    @property
    def count(self) -> int:
        """Return the number of distinct facet values."""
        return len(self.values)

    @property
    def is_empty(self) -> bool:
        """Return whether the facet has no values."""
        return not self.values

    def count_of(self, value: str) -> int:
        """Return the count for one facet value."""
        return self.values.get(value, 0)

    def top(self, limit: int = 5) -> tuple[tuple[str, int], ...]:
        """Return the most common values with their counts."""
        ordered = sorted(self.values.items(), key=lambda item: (-item[1], item[0]))
        return tuple(ordered[: max(0, limit)])

    @property
    def label(self) -> str:
        """Return a compact facet label."""
        return f"{self.name}: {self.count} values / {self.total} total"

    def to_dict(self) -> dict[str, object]:
        """Serialize this facet to a dictionary."""
        return {
            "name": self.name,
            "values": dict(self.values),
            "total": self.total,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> QueryFacet:
        """Rebuild a facet from a decoded dictionary."""
        return cls(
            name=read_str(raw.get("name")),
            values={
                key: read_int(value) for key, value in read_object_map(raw.get("values")).items()
            },
            total=read_int(raw.get("total")),
        )


@dataclass(frozen=True, slots=True)
class EngagementQueryResult:
    """A page of engagements with its query and facets."""

    items: tuple[Engagement, ...] = ()
    total: int = 0
    page: int = 1
    per_page: int = DEFAULT_PER_PAGE
    query: EngagementQuery = field(default_factory=lambda: EngagementQuery())
    facets: tuple[QueryFacet, ...] = ()
    request_id: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "per_page", max(1, self.per_page))
        object.__setattr__(self, "total", max(0, self.total))
        object.__setattr__(self, "page", max(1, self.page))

    @property
    def returned(self) -> int:
        """Return the number of items on this page."""
        return len(self.items)

    @property
    def page_count(self) -> int:
        """Return the number of available pages."""
        if not self.total:
            return 1
        return (self.total + self.per_page - 1) // self.per_page

    @property
    def has_next(self) -> bool:
        """Return whether another page follows this one."""
        return self.page < self.page_count

    @property
    def has_previous(self) -> bool:
        """Return whether a page precedes this one."""
        return self.page > 1

    @property
    def is_empty(self) -> bool:
        """Return whether the page has no items."""
        return not self.items

    @property
    def ids(self) -> tuple[str, ...]:
        """Return identifiers of the items on this page."""
        return tuple(item.id for item in self.items)

    @property
    def first_id(self) -> str:
        """Return the first item's identifier or an empty string."""
        return self.ids[0] if self.ids else ""

    @property
    def last_id(self) -> str:
        """Return the last item's identifier or an empty string."""
        return self.ids[-1] if self.ids else ""

    @property
    def range_label(self) -> str:
        """Return a human-readable result range."""
        start = (self.page - 1) * self.per_page + 1
        end = min(self.total, start + self.returned - 1)
        if not self.total:
            return "0 results"
        return f"{start}-{end} of {self.total}"

    def facet(self, name: str) -> QueryFacet | None:
        """Return a facet by name."""
        token = normalize_token(name)
        for item in self.facets:
            if item.name == token:
                return item
        return None

    def with_request_id(self, request_id: str) -> EngagementQueryResult:
        """Return a copy carrying a request id."""
        return EngagementQueryResult(
            self.items, self.total, self.page, self.per_page, self.query, self.facets, request_id
        )

    def to_dict(self) -> dict[str, object]:
        """Serialize this result to a dictionary."""
        return {
            "items": [item.to_dict() for item in self.items],
            "total": self.total,
            "page": self.page,
            "per_page": self.per_page,
            "query": self.query.to_dict(),
            "facets": [item.to_dict() for item in self.facets],
            "request_id": self.request_id,
            "returned": self.returned,
            "has_next": self.has_next,
            "has_previous": self.has_previous,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> EngagementQueryResult:
        """Rebuild a result from a decoded dictionary."""
        from .types import default_query

        return cls(
            items=tuple(Engagement.from_dict(item) for item in read_records(raw.get("items"))),
            total=read_int(raw.get("total")),
            page=read_int(raw.get("page"), 1),
            per_page=read_int(raw.get("per_page"), DEFAULT_PER_PAGE),
            query=(
                EngagementQuery.from_dict(read_object_map(raw.get("query")))
                if raw.get("query")
                else default_query()
            ),
            facets=tuple(QueryFacet.from_dict(item) for item in read_records(raw.get("facets"))),
            request_id=read_str(raw.get("request_id")),
        )


def filter_engagements(
    engagements: Sequence[Engagement], query: EngagementQuery
) -> tuple[Engagement, ...]:
    """Return engagements matching a query."""
    return tuple(item for item in engagements if query.matches(item))


def sort_engagements(
    engagements: Sequence[Engagement], query: EngagementQuery
) -> tuple[Engagement, ...]:
    """Return engagements sorted by a query's sort field."""
    items = list(engagements)
    field_name = query.sort_by or DEFAULT_SORT_FIELD
    items.sort(key=lambda item: (sort_value(item, field_name), item.id))
    if query.descending:
        items.reverse()
    return tuple(items)


def paginate_engagements(
    engagements: Sequence[Engagement], query: EngagementQuery
) -> tuple[Engagement, ...]:
    """Return the slice selected by a query's offset and limit."""
    start = query.offset
    end = start + query.limit
    return tuple(engagements[start:end])


def build_facets(engagements: Sequence[Engagement]) -> tuple[QueryFacet, ...]:
    """Build state, kind, owner, and tag facets from a result set."""
    states: dict[str, int] = {}
    kinds: dict[str, int] = {}
    owners: dict[str, int] = {}
    tags: dict[str, int] = {}
    for engagement in engagements:
        states[engagement.state.value] = states.get(engagement.state.value, 0) + 1
        kinds[engagement.kind.value] = kinds.get(engagement.kind.value, 0) + 1
        if engagement.owner:
            owners[engagement.owner] = owners.get(engagement.owner, 0) + 1
        for tag in engagement.tags:
            tags[tag] = tags.get(tag, 0) + 1
    total = len(engagements)
    return (
        QueryFacet("state", states, total),
        QueryFacet("kind", kinds, total),
        QueryFacet("owner", owners, total),
        QueryFacet("tag", tags, total),
    )


def apply_query(
    query: EngagementQuery,
    engagements: Sequence[Engagement],
    request_id: str = "",
    with_facets: bool = True,
) -> EngagementQueryResult:
    """Filter, sort, facet, and page a collection of engagements."""
    filtered = filter_engagements(engagements, query)
    ordered = sort_engagements(filtered, query)
    page = paginate_engagements(ordered, query)
    facets = build_facets(filtered) if with_facets else ()
    return EngagementQueryResult(
        page, len(filtered), query.page + 1, query.limit, query, facets, request_id
    )


@dataclass(frozen=True, slots=True)
class QueryEngine:
    """A reusable query evaluator with explicit sort-field validation."""

    default_sort: str = DEFAULT_SORT_FIELD
    facets_enabled: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "default_sort", normalize_token(self.default_sort) or DEFAULT_SORT_FIELD
        )

    @property
    def sort_fields(self) -> tuple[str, ...]:
        """Return all supported sort field names."""
        return tuple(sorted(SORT_FIELDS))

    def valid_sort(self, field_name: str) -> bool:
        """Return whether a sort field is supported."""
        return normalize_token(field_name) in SORT_FIELDS

    def resolve_sort(self, field_name: str) -> str:
        """Return a valid sort field, falling back to the default."""
        return field_name if self.valid_sort(field_name) else self.default_sort

    def filter(
        self, query: EngagementQuery, engagements: Sequence[Engagement]
    ) -> tuple[Engagement, ...]:
        """Return matching engagements."""
        return filter_engagements(engagements, query)

    def sort(
        self, query: EngagementQuery, engagements: Sequence[Engagement]
    ) -> tuple[Engagement, ...]:
        """Return sorted engagements using a validated sort field."""
        resolved = EngagementQuery(
            query.states,
            query.kinds,
            query.tags,
            query.owners,
            query.min_tick,
            query.max_tick,
            query.search,
            self.resolve_sort(query.sort_by),
            query.descending,
            query.limit,
            query.offset,
            query.include_archived,
            query.require_all_tags,
        )
        return sort_engagements(engagements, resolved)

    def paginate(
        self, query: EngagementQuery, engagements: Sequence[Engagement]
    ) -> tuple[Engagement, ...]:
        """Return a page of engagements."""
        return paginate_engagements(engagements, query)

    def facets(self, engagements: Sequence[Engagement]) -> tuple[QueryFacet, ...]:
        """Return facets for a collection."""
        return build_facets(engagements)

    def apply(
        self,
        query: EngagementQuery,
        engagements: Sequence[Engagement],
        request_id: str = "",
    ) -> EngagementQueryResult:
        """Run the full query pipeline."""
        filtered = self.filter(query, engagements)
        ordered = self.sort(query, filtered)
        page = self.paginate(query, ordered)
        facets = self.facets(filtered) if self.facets_enabled else ()
        return EngagementQueryResult(
            page, len(filtered), query.page + 1, query.limit, query, facets, request_id
        )

    def query_for(
        self,
        state: EngagementState | None = None,
        kind: EngagementKind | None = None,
        tag: str = "",
        owner: str = "",
        search: str = "",
        sort_by: str = DEFAULT_SORT_FIELD,
        descending: bool = True,
        page: int = 1,
        per_page: int = DEFAULT_PER_PAGE,
    ) -> EngagementQuery:
        """Build a query from simple scalar filter arguments."""
        base = EngagementQuery(
            states=(state,) if state is not None else (),
            kinds=(kind,) if kind is not None else (),
            tags=(tag,) if tag else (),
            owners=(owner,) if owner else (),
            search=search,
            sort_by=self.resolve_sort(sort_by),
            descending=descending,
            limit=per_page,
        )
        return base.with_page(page, per_page)

    def count_by_state(self, engagements: Sequence[Engagement]) -> Mapping[EngagementState, int]:
        """Count engagements per state."""
        counts = dict.fromkeys(EngagementState, 0)
        for engagement in engagements:
            counts[engagement.state] += 1
        return counts

    def count_by_kind(self, engagements: Sequence[Engagement]) -> Mapping[EngagementKind, int]:
        """Count engagements per kind."""
        counts = dict.fromkeys(EngagementKind, 0)
        for engagement in engagements:
            counts[engagement.kind] += 1
        return counts

    def search_ranked(
        self, engagements: Sequence[Engagement], term: str, limit: int = 10
    ) -> tuple[Engagement, ...]:
        """Return the most relevant engagements for a search term."""
        scored = [
            (search_score(engagement, term), engagement.id, engagement)
            for engagement in engagements
            if search_score(engagement, term) > 0
        ]
        scored.sort(key=lambda item: (-item[0], item[1]))
        return tuple(item[2] for item in scored[: max(0, limit)])

    def explain(self, query: EngagementQuery) -> tuple[str, ...]:
        """Return a human-readable explanation of a query."""
        lines = [
            f"sort: {self.resolve_sort(query.sort_by)} {'desc' if query.descending else 'asc'}",
            f"page: {query.page + 1} at {query.limit} per page",
        ]
        if query.states:
            lines.append("states: " + ", ".join(item.value for item in query.states))
        if query.kinds:
            lines.append("kinds: " + ", ".join(item.value for item in query.kinds))
        if query.tags:
            lines.append(
                f"tags: {', '.join(query.tags)} ({'all' if query.require_all_tags else 'any'})"
            )
        if query.owners:
            lines.append("owners: " + ", ".join(query.owners))
        if query.search:
            lines.append(f"search: {query.search}")
        if query.min_tick is not None or query.max_tick is not None:
            lines.append(
                f"ticks: {format_tick(query.min_tick or 0)}..{format_tick(query.max_tick or 0)}"
            )
        if not query.include_archived:
            lines.append("archived: excluded")
        return tuple(lines)

    def normalize_query(self, raw: Mapping[str, object]) -> EngagementQuery:
        """Build a query from a decoded mapping with coercion."""
        states = tuple(coerce_state(item) for item in read_str_tuple(raw.get("states")))
        kinds = tuple(coerce_kind(item) for item in read_str_tuple(raw.get("kinds")))
        return EngagementQuery(
            states=states,
            kinds=kinds,
            tags=read_str_tuple(raw.get("tags")),
            owners=read_str_tuple(raw.get("owners")),
            search=read_str(raw.get("search")),
            sort_by=self.resolve_sort(read_str(raw.get("sort_by"), self.default_sort)),
            descending=read_bool_value(raw.get("descending"), True),
            limit=read_int(raw.get("limit"), DEFAULT_PER_PAGE),
            offset=read_int(raw.get("offset")),
            include_archived=read_bool_value(raw.get("include_archived"), True),
            require_all_tags=read_bool_value(raw.get("require_all_tags")),
        )

    def summary(self, result: EngagementQueryResult) -> Mapping[str, str]:
        """Return a compact mapping describing a query result."""
        return {
            "total": str(result.total),
            "returned": str(result.returned),
            "range": result.range_label,
            "page": str(result.page),
            "pages": str(result.page_count),
            "sort": self.resolve_sort(result.query.sort_by),
        }


def read_bool_value(value: object, default: bool = False) -> bool:
    """Read a boolean from decoded JSON."""
    if isinstance(value, bool):
        return value
    return default
