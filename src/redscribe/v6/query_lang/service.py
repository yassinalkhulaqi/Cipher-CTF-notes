"""The query-language service that orchestrates parsing, evaluation and storage."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from redscribe.v6.query_lang.evaluator import (
    QueryEvaluationError,
    cluster_matches,
    evaluate,
    facet_matches,
)
from redscribe.v6.query_lang.parser import parse_query, try_parse
from redscribe.v6.query_lang.storage import QueryStore, QueryStoreError
from redscribe.v6.query_lang.types import (
    MAX_CLUSTERS,
    MAX_FACET_VALUES,
    MAX_QUERY_LENGTH,
    MAX_SUGGESTIONS,
    ClusterReport,
    EvaluationResult,
    Facet,
    FieldVocabulary,
    ParseOutcome,
    Query,
    QueryExecution,
    QueryParseError,
    QueryValidationError,
    Record,
    SavedSearch,
    Suggestion,
    SuggestionKind,
)
from redscribe.v6.query_lang.validation import (
    QueryValidation,
    validate_query_text,
    validate_records,
    validate_saved_search_patch,
    validate_saved_search_payload,
)


class QueryServiceError(RuntimeError):
    """Raised for invalid service-level operations."""


def _score(haystack: str, needle: str, *, segments: bool = False) -> int:
    """Score a completion candidate deterministically."""
    folded = haystack.casefold()
    target = needle.casefold()
    if not target:
        return 1
    if folded.startswith(target):
        return 3
    if segments and any(part.startswith(target) for part in folded.split(".")):
        return 2
    if target in folded:
        return 1
    return 0


class QueryService:
    """Facade coordinating parsing, evaluation, facets, clusters and saved searches."""

    def __init__(
        self,
        *,
        store: QueryStore | None = None,
        vocabulary: FieldVocabulary | None = None,
    ) -> None:
        self.store = QueryStore() if store is None else store
        if vocabulary is not None:
            for name in vocabulary.field_names():
                self.store.set_vocabulary(name, vocabulary.values_for(name))

    def parse(self, text: str) -> Query:
        """Parse an expression, raising QueryParseError on syntax errors."""
        return parse_query(text)

    def try_parse(self, text: str) -> ParseOutcome:
        """Parse an expression without raising."""
        return try_parse(text)

    def validate_query(self, text: object) -> QueryValidation:
        """Validate query text and return a structured report."""
        return QueryValidation.of(validate_query_text(text, "query"))

    def evaluate(
        self,
        query: Query | str,
        records: Iterable[Record],
    ) -> EvaluationResult:
        """Evaluate a parsed query or raw expression over records."""
        parsed = self.parse(query) if isinstance(query, str) else query
        prepared = self._prepare_records(records)
        return evaluate(parsed, prepared)

    def _prepare_records(self, records: Iterable[Record]) -> tuple[Record, ...]:
        """Materialize and validate records before evaluation."""
        entries = tuple(records)
        issues = validate_records(entries, "records")
        if issues:
            raise QueryValidationError(issues)
        return entries

    def execute(
        self,
        text: str,
        records: Iterable[Record],
        *,
        facet_fields: Sequence[str] | None = None,
        cluster_field: str | None = None,
        facet_limit: int = MAX_FACET_VALUES,
        cluster_limit: int = MAX_CLUSTERS,
    ) -> QueryExecution:
        """Parse, evaluate and optionally summarize one query.

        ``facet_fields=None`` disables facets, an empty sequence facets every
        observed field, and a non-empty sequence facets those fields in order.
        """
        query = self.parse(text)
        prepared = self._prepare_records(records)
        result = evaluate(query, prepared)
        facets: tuple[Facet, ...] = ()
        if facet_fields is not None:
            facets = facet_matches(result.matches, facet_fields, limit=facet_limit)
        clusters: ClusterReport | None = None
        if cluster_field is not None:
            clusters = cluster_matches(
                result.matches,
                cluster_field,
                max_clusters=cluster_limit,
            )
        return QueryExecution(result=result, facets=facets, clusters=clusters)

    def facets(
        self,
        text: str,
        records: Iterable[Record],
        fields: Sequence[str] = (),
        *,
        limit: int = MAX_FACET_VALUES,
    ) -> tuple[Facet, ...]:
        """Aggregate facets over the records matching an expression."""
        result = self.evaluate(text, records)
        return facet_matches(result.matches, fields, limit=limit)

    def clusters(
        self,
        text: str,
        records: Iterable[Record],
        field_name: str,
        *,
        max_clusters: int = MAX_CLUSTERS,
    ) -> ClusterReport:
        """Cluster the records matching an expression by one field."""
        result = self.evaluate(text, records)
        return cluster_matches(result.matches, field_name, max_clusters=max_clusters)

    def suggest(self, prefix: str, *, limit: int = 10) -> tuple[Suggestion, ...]:
        """Return field and value completions for a query prefix."""
        if not isinstance(prefix, str):
            raise QueryServiceError("Suggestion prefix must be a string")
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise QueryServiceError("Suggestion limit must be a positive integer")
        capped = min(limit, MAX_SUGGESTIONS)
        vocabulary = self.store.vocabulary()
        field_part, value_part, explicit = _split_prefix(prefix)
        suggestions: list[Suggestion] = []
        if not explicit:
            for name in vocabulary.field_names():
                score = _score(name, field_part, segments=True)
                if score:
                    suggestions.append(Suggestion(field=name, score=score))
        for name in vocabulary.field_names():
            if explicit and name.casefold() != field_part.casefold():
                continue
            if not explicit and not value_part:
                continue
            for value in vocabulary.values_for(name):
                score = _score(value, value_part)
                if explicit and value_part and score < 3:
                    continue
                if score:
                    suggestions.append(
                        Suggestion(
                            field=name,
                            kind=SuggestionKind.VALUE,
                            value=value,
                            score=score,
                        )
                    )
        ordered = sorted(
            suggestions,
            key=lambda entry: (
                -entry.score,
                entry.label.casefold(),
                entry.field,
                "" if entry.value is None else entry.value,
            ),
        )
        return tuple(ordered[:capped])

    def save_search(self, name: str, query: str, *, pinned: bool = False) -> SavedSearch:
        """Validate and persist a saved search."""
        report = validate_saved_search_payload(
            {"name": name, "query": query, "pinned": pinned},
            "saved_search",
        )
        if not report.ok:
            raise QueryValidationError(report.issues)
        return self.store.save(str(name).strip(), str(query).strip(), pinned=pinned)

    def get_search(self, saved_id: int) -> SavedSearch:
        """Return a saved search, raising KeyError when absent."""
        return self.store.require(saved_id)

    def update_search(
        self,
        saved_id: int,
        patch: Mapping[str, object],
    ) -> SavedSearch:
        """Apply a validated partial update to a saved search."""
        report = validate_saved_search_patch(patch, "patch")
        if not report.ok:
            raise QueryValidationError(report.issues)
        return self.store.update(
            saved_id,
            name=None if "name" not in patch else str(patch["name"]).strip(),
            query=None if "query" not in patch else str(patch["query"]).strip(),
            pinned=None if "pinned" not in patch else bool(patch["pinned"]),
        )

    def delete_search(self, saved_id: int) -> bool:
        """Delete a saved search."""
        return self.store.delete(saved_id)

    def pin_search(self, saved_id: int, pinned: bool | None = None) -> SavedSearch:
        """Pin, unpin or toggle a saved search."""
        if pinned is None:
            return self.store.toggle_pin(saved_id)
        if not isinstance(pinned, bool):
            raise QueryServiceError("Pinned flag must be a boolean")
        return self.store.update(saved_id, pinned=pinned)

    def saved_searches(self, *, pinned_first: bool = True) -> tuple[SavedSearch, ...]:
        """Return saved searches in display order."""
        return self.store.ordered(pinned_first=pinned_first)

    def run_saved(
        self,
        saved_id: int,
        records: Iterable[Record],
        *,
        facet_fields: Sequence[str] | None = None,
        cluster_field: str | None = None,
    ) -> QueryExecution:
        """Execute the expression stored in a saved search."""
        saved = self.store.require(saved_id)
        return self.execute(
            saved.query,
            records,
            facet_fields=facet_fields,
            cluster_field=cluster_field,
        )

    def set_vocabulary(self, field_name: str, values: Iterable[str]) -> tuple[str, ...]:
        """Replace the candidate values for one field."""
        return self.store.set_vocabulary(field_name, values)

    def vocabulary(self) -> FieldVocabulary:
        """Return the current field vocabulary."""
        return self.store.vocabulary()

    def record_query(self, text: str) -> tuple[str, ...]:
        """Record a query in the bounded history."""
        return self.store.record_history(text)

    def history(self) -> tuple[str, ...]:
        """Return query history oldest first."""
        return self.store.history()

    def recent(self, limit: int = 10) -> tuple[str, ...]:
        """Return the most recent queries, newest first."""
        return self.store.recent(limit)

    def health(self) -> dict[str, object]:
        """Return a deterministic health summary."""
        vocabulary = self.store.vocabulary()
        return {
            "status": "ok" if self.store.is_valid() else "degraded",
            "saved": len(self.store),
            "pinned": len(self.store.pinned()),
            "next_id": self.store.next_id,
            "vocabulary_fields": len(vocabulary.field_names()),
            "vocabulary_values": sum(
                len(vocabulary.values_for(name)) for name in vocabulary.field_names()
            ),
            "history": len(self.store.history()),
            "max_query_length": MAX_QUERY_LENGTH,
        }

    def snapshot(self) -> dict[str, object]:
        """Return a complete serializable snapshot."""
        return self.store.snapshot()

    def restore(self, payload: Mapping[str, object]) -> None:
        """Restore the store from a snapshot."""
        self.store.restore(payload)


def _split_prefix(prefix: str) -> tuple[str, str, bool]:
    """Split a suggestion prefix into field and value parts.

    The third element reports whether the user already committed to a field
    with ``:`` or ``=``.
    """
    text = prefix.strip()
    if ":" in text:
        head, tail = text.split(":", 1)
        return head.strip(), tail.strip(), True
    if "=" in text:
        head, tail = text.split("=", 1)
        return head.strip(), tail.strip().strip('"').strip("'"), True
    return text, text, False


def create_service() -> QueryService:
    """Build a query service with an empty store."""
    return QueryService()


def service_snapshot(service: QueryService) -> str:
    """Return a canonical JSON snapshot of a service."""
    from redscribe.v6.query_lang.types import canonical_json

    return canonical_json(service.snapshot())


__all__ = [
    "QueryEvaluationError",
    "QueryParseError",
    "QueryService",
    "QueryServiceError",
    "QueryStoreError",
    "create_service",
    "service_snapshot",
]
