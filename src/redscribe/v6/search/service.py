"""In-memory search engine and service facade for the v6 search index.

:class:`SearchIndex` owns the inverted structures: per-field postings with
positions, field lengths and the document table. It evaluates parsed queries,
scores matches with BM25 or TF-IDF plus field boosts, builds safe snippets and
suggests spelling corrections with a bounded Levenshtein distance.

:class:`SearchService` layers the document journal on top: every mutation is
stored with a monotonic revision before the index is updated, and snapshots
round-trip through the store so the index can always be rebuilt from the
journal. Nothing in this module reads the clock or generates random ids.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from redscribe.v6.search.analysis import Analyzer
from redscribe.v6.search.query import parse_query
from redscribe.v6.search.ranking import (
    RankedCandidate,
    ScoredTerm,
    bm25_idf,
    normalize_scored_terms,
    rank_candidates,
    score_components,
    term_score,
    tfidf_idf,
)
from redscribe.v6.search.storage import SearchStore
from redscribe.v6.search.types import (
    DEFAULT_LIMIT,
    DEFAULT_RANKING,
    DEFAULT_SNIPPET_LENGTH,
    FIELD_BODY,
    FIELD_TAGS,
    FIELD_TITLE,
    MAX_FACET_VALUES,
    MAX_PREFIX_EXPANSIONS,
    MAX_SUGGESTIONS,
    AnalyzedToken,
    AnalyzerConfig,
    AndQuery,
    DocumentInput,
    EmptyQuery,
    Facet,
    FacetKind,
    FacetValue,
    FieldQuery,
    HighlightSpan,
    IndexSnapshot,
    IndexStats,
    NotQuery,
    OrQuery,
    PhraseQuery,
    Posting,
    PrefixQuery,
    QueryNode,
    RankingConfig,
    RankingMode,
    ScoreBreakdown,
    SearchDocument,
    SearchHit,
    SearchResult,
    Snippet,
    Suggestion,
    TermQuery,
    clamp_limit,
    clamp_snippet_length,
    merge_spans,
    query_terms,
    snapshot_checksum,
)
from redscribe.v6.search.validation import (
    DOCUMENT_KEYS,
    parse_ranking_config,
)


class SearchServiceError(RuntimeError):
    """Raised for invalid service-level operations."""


class DocumentNotFoundError(SearchServiceError):
    """Raised when a document id is unknown to the journal."""

    def __init__(self, doc_id: str) -> None:
        self.doc_id = doc_id
        super().__init__(f"Document not found: {doc_id}")


def levenshtein(left: str, right: str, max_distance: int | None = None) -> int:
    """Return the edit distance, optionally bounded by ``max_distance``.

    When a bound is supplied the function returns ``max_distance + 1`` as soon
    as the distance is provably larger, which keeps suggestion generation
    linear in the vocabulary size.
    """
    if not isinstance(left, str) or not isinstance(right, str):
        raise ValueError("Levenshtein inputs must be strings")
    if max_distance is not None and max_distance < 0:
        raise ValueError("Max distance cannot be negative")
    if left == right:
        return 0
    if max_distance is not None and abs(len(left) - len(right)) > max_distance:
        return max_distance + 1
    if len(left) < len(right):
        left, right = right, left
    previous = list(range(len(right) + 1))
    for row, left_char in enumerate(left, 1):
        current = [row]
        row_minimum = row
        for column, right_char in enumerate(right, 1):
            cost = 0 if left_char == right_char else 1
            value = min(
                previous[column] + 1,
                current[column - 1] + 1,
                previous[column - 1] + cost,
            )
            current.append(value)
            row_minimum = min(row_minimum, value)
        if max_distance is not None and row_minimum > max_distance:
            return max_distance + 1
        previous = current
    distance = previous[-1]
    if max_distance is not None and distance > max_distance:
        return max_distance + 1
    return distance


def build_snippet(
    text: str,
    terms: Iterable[str],
    analyzer: Analyzer,
    width: int = DEFAULT_SNIPPET_LENGTH,
) -> Snippet:
    """Return a bounded excerpt whose highlight spans cover matching terms."""
    if not isinstance(text, str):
        raise ValueError("Snippet source must be text")
    wanted = frozenset(terms)
    width = clamp_snippet_length(width)
    if not text:
        return Snippet(text="")
    if len(text) <= width:
        spans = tuple(
            HighlightSpan(start=token.start, end=token.end, term=token.term)
            for token in analyzer.analyze(text)
            if token.term in wanted
        )
        return Snippet(text=text, spans=merge_spans(spans))
    occurrences = [token for token in analyzer.analyze(text) if token.term in wanted]
    start, end = _best_window(text, occurrences, width)
    window_spans = [
        HighlightSpan(
            start=token.start - start,
            end=token.end - start,
            term=token.term,
        )
        for token in occurrences
        if token.start >= start and token.end <= end
    ]
    return Snippet(
        text=text[start:end],
        spans=merge_spans(window_spans),
        truncated_start=start > 0,
        truncated_end=end < len(text),
    )


def _best_window(
    text: str,
    occurrences: Sequence[AnalyzedToken],
    width: int,
) -> tuple[int, int]:
    """Choose the window containing the most term occurrences."""
    spans = [(token.start, token.end) for token in occurrences]
    if not spans:
        return 0, width
    best_start = 0
    best_end = width
    best_count = -1
    for anchor_start, _anchor_end in spans:
        start = max(0, anchor_start - width // 3)
        end = min(len(text), start + width)
        if end - start < width:
            start = max(0, end - width)
        count = sum(1 for span_start, span_end in spans if start <= span_start and span_end <= end)
        if count > best_count:
            best_count = count
            best_start = start
            best_end = end
    inside = [
        (span_start, span_end)
        for span_start, span_end in spans
        if span_start >= best_start and span_end <= best_end
    ]
    lower = min((span_start for span_start, _ in inside), default=best_end)
    if best_start > 0:
        space = text.find(" ", best_start, lower)
        if space != -1:
            best_start = space + 1
    upper = max((span_end for _, span_end in inside), default=best_start)
    if best_end < len(text):
        space = text.rfind(" ", upper, best_end)
        if space != -1 and space > best_start:
            best_end = space
    if best_end <= best_start:
        best_start, best_end = 0, min(len(text), width)
    return best_start, best_end


class SearchIndex:
    """Inverted index over documents with deterministic scoring."""

    def __init__(self, analyzer: Analyzer | None = None) -> None:
        self._analyzer = Analyzer() if analyzer is None else analyzer
        self._documents: dict[str, SearchDocument] = {}
        self._field_postings: dict[str, dict[str, dict[str, Posting]]] = {}
        self._field_lengths: dict[str, dict[str, int]] = {}
        self._lengths: dict[str, int] = {}
        self._revision = 0

    @property
    def analyzer(self) -> Analyzer:
        """Return the analyzer shared by indexing and querying."""
        return self._analyzer

    @property
    def revision(self) -> int:
        """Return the number of index mutations applied."""
        return self._revision

    @property
    def document_count(self) -> int:
        """Return the number of indexed documents."""
        return len(self._documents)

    def document(self, doc_id: str) -> SearchDocument | None:
        """Return one indexed document."""
        return self._documents.get(doc_id)

    def documents(self) -> tuple[SearchDocument, ...]:
        """Return every indexed document sorted by id."""
        return tuple(self._documents[doc_id] for doc_id in sorted(self._documents))

    def add(self, document: SearchDocument) -> None:
        """Index a document, replacing any previous revision with the same id."""
        if not isinstance(document, SearchDocument):
            raise SearchServiceError("Index only accepts SearchDocument values")
        self.remove(document.id)
        self._documents[document.id] = document
        total_length = 0
        for field_name in document.field_names:
            text = document.field_text(field_name)
            tokens = self._analyzer.analyze(text)
            lengths = self._field_lengths.setdefault(field_name, {})
            lengths[document.id] = len(tokens)
            if not tokens:
                continue
            positions: dict[str, list[int]] = {}
            for token in tokens:
                positions.setdefault(token.term, []).append(token.position)
            term_map = self._field_postings.setdefault(field_name, {})
            for term, values in positions.items():
                term_map.setdefault(term, {})[document.id] = Posting(
                    doc_id=document.id,
                    frequency=len(values),
                    positions=tuple(values),
                )
            total_length += len(tokens)
        self._lengths[document.id] = total_length
        self._revision += 1

    def remove(self, doc_id: str) -> bool:
        """Remove a document from every posting list."""
        if doc_id not in self._documents:
            return False
        for term_map in self._field_postings.values():
            empty_terms: list[str] = []
            for term, documents in term_map.items():
                documents.pop(doc_id, None)
                if not documents:
                    empty_terms.append(term)
            for term in empty_terms:
                del term_map[term]
        for lengths in self._field_lengths.values():
            lengths.pop(doc_id, None)
        del self._documents[doc_id]
        del self._lengths[doc_id]
        self._revision += 1
        return True

    def clear(self) -> int:
        """Drop every document and posting."""
        removed = len(self._documents)
        self._documents.clear()
        self._field_postings.clear()
        self._field_lengths.clear()
        self._lengths.clear()
        if removed:
            self._revision += 1
        return removed

    def vocabulary(self, field_name: str | None = None) -> tuple[str, ...]:
        """Return every indexed term in sorted order."""
        if field_name is not None:
            return tuple(sorted(self._field_postings.get(field_name, {})))
        found: set[str] = set()
        for term_map in self._field_postings.values():
            found.update(term_map)
        return tuple(sorted(found))

    def document_frequency(self, term: str, field_name: str | None = None) -> int:
        """Return how many documents contain a term."""
        if field_name is not None:
            return len(self._field_postings.get(field_name, {}).get(term, {}))
        documents: set[str] = set()
        for term_map in self._field_postings.values():
            documents.update(term_map.get(term, {}))
        return len(documents)

    def postings(self, term: str, field_name: str | None = None) -> tuple[Posting, ...]:
        """Return postings for a term.

        With a field scope, each posting keeps its positions. Without one,
        frequencies are summed across fields and positions are omitted because
        they are only meaningful inside a single token stream.
        """
        if field_name is not None:
            term_map = self._field_postings.get(field_name, {}).get(term, {})
            return tuple(term_map[doc_id] for doc_id in sorted(term_map))
        merged: dict[str, int] = {}
        for field_map in self._field_postings.values():
            for doc_id, posting in field_map.get(term, {}).items():
                merged[doc_id] = merged.get(doc_id, 0) + posting.frequency
        return tuple(
            Posting(doc_id=doc_id, frequency=frequency)
            for doc_id, frequency in sorted(merged.items())
        )

    def document_length(self, doc_id: str) -> int:
        """Return the total token count of one document."""
        return self._lengths.get(doc_id, 0)

    def field_length(self, doc_id: str, field_name: str) -> int:
        """Return the token count of one field of one document."""
        return self._field_lengths.get(field_name, {}).get(doc_id, 0)

    def average_length(self) -> float:
        """Return the mean document length."""
        if not self._lengths:
            return 0.0
        return sum(self._lengths.values()) / len(self._lengths)

    def field_average_length(self, field_name: str) -> float:
        """Return the mean token count for one field."""
        lengths = self._field_lengths.get(field_name, {})
        if not lengths:
            return 0.0
        return sum(lengths.values()) / len(lengths)

    @property
    def total_tokens(self) -> int:
        """Return the number of indexed tokens across all fields."""
        return sum(self._lengths.values())

    @property
    def posting_count(self) -> int:
        """Return the number of term/document/field postings."""
        return sum(
            len(documents)
            for term_map in self._field_postings.values()
            for documents in term_map.values()
        )

    def stats(self, *, revision: int = 0) -> IndexStats:
        """Return deterministic index counters."""
        document_count = len(self._documents)
        return IndexStats(
            document_count=document_count,
            term_count=len(self.vocabulary()),
            posting_count=self.posting_count,
            total_tokens=self.total_tokens,
            average_length=self.average_length(),
            max_length=max(self._lengths.values(), default=0),
            revision=revision,
            checksum=snapshot_checksum(self._documents.values()),
        )

    def search(
        self,
        text: str,
        *,
        limit: int = DEFAULT_LIMIT,
        ranking: RankingConfig = DEFAULT_RANKING,
        facet_kinds: Sequence[FacetKind | str] = (FacetKind.TAG, FacetKind.FIELD),
        snippet_length: int = DEFAULT_SNIPPET_LENGTH,
        snippet_field: str = FIELD_BODY,
        revision: int = 0,
    ) -> SearchResult:
        """Evaluate a query and return ranked hits, facets and suggestions."""
        if not isinstance(text, str):
            raise SearchServiceError("Query must be text")
        if not isinstance(ranking, RankingConfig):
            raise SearchServiceError("Ranking must be a RankingConfig")
        bounded_limit = clamp_limit(limit)
        kinds = tuple(FacetKind.parse(kind) for kind in facet_kinds)
        node = parse_query(text, self._analyzer)
        matches = self._match(node)
        scored = normalize_scored_terms(self._scored_terms(node))
        candidates: list[RankedCandidate] = []
        for doc_id in sorted(matches):
            breakdown, matched = self._score_document(doc_id, scored, ranking)
            candidates.append(
                RankedCandidate(
                    doc_id=doc_id,
                    score=breakdown.total,
                    breakdown=breakdown,
                    matched_terms=matched,
                )
            )
        ranked = rank_candidates(candidates)
        hits = tuple(
            self._hit(candidate, snippet_length=snippet_length, snippet_field=snippet_field)
            for candidate in ranked[:bounded_limit]
        )
        suggestions: tuple[str, ...] = ()
        if not ranked:
            suggestions = self._query_suggestions(node)
        return SearchResult(
            query=text,
            hits=hits,
            total=len(ranked),
            facets=self._facets(matches, kinds),
            suggestions=suggestions,
            revision=revision,
        )

    def suggest(
        self,
        term: str,
        *,
        max_distance: int = 2,
        limit: int = MAX_SUGGESTIONS,
    ) -> tuple[Suggestion, ...]:
        """Return bounded-edit-distance vocabulary suggestions for a term."""
        if not isinstance(term, str):
            raise SearchServiceError("Suggestion term must be text")
        if not isinstance(max_distance, int) or isinstance(max_distance, bool):
            raise SearchServiceError("Max distance must be an integer")
        if max_distance < 0:
            raise SearchServiceError("Max distance cannot be negative")
        normalized = self._analyzer.normalize(term.strip())
        if not normalized:
            return ()
        bounded_limit = min(clamp_limit(limit, default=MAX_SUGGESTIONS), MAX_SUGGESTIONS)
        document_count = max(1, len(self._documents))
        results: list[Suggestion] = []
        for candidate in self.vocabulary():
            if candidate == normalized or candidate.startswith(normalized):
                distance = 0
            else:
                distance = levenshtein(normalized, candidate, max_distance)
            if distance > max_distance:
                continue
            frequency = self.document_frequency(candidate)
            score = (max_distance - distance + 1) * (1.0 + frequency / document_count)
            results.append(
                Suggestion(
                    term=candidate,
                    distance=distance,
                    document_frequency=frequency,
                    score=score,
                )
            )
        ordered = sorted(
            results,
            key=lambda item: (item.distance, -item.document_frequency, item.term),
        )
        return tuple(ordered[:bounded_limit])

    def _query_suggestions(self, node: QueryNode) -> tuple[str, ...]:
        """Collect distinct suggestions for the terms of a failed query."""
        collected: list[str] = []
        for term in query_terms(node):
            for suggestion in self.suggest(term, limit=3):
                if suggestion.term not in collected:
                    collected.append(suggestion.term)
        return tuple(collected[:5])

    def _docs_for(self, term: str, field_scope: str | None) -> Iterable[str]:
        """Return document ids containing a term, optionally in one field."""
        if field_scope is not None:
            return self._field_postings.get(field_scope, {}).get(term, {})
        merged: set[str] = set()
        for field_map in self._field_postings.values():
            merged.update(field_map.get(term, {}))
        return merged

    def _match(self, node: object, field_scope: str | None = None) -> frozenset[str]:
        """Return the set of documents matching a query node."""
        if isinstance(node, TermQuery):
            return frozenset(self._docs_for(node.term, field_scope))
        if isinstance(node, PhraseQuery):
            return self._match_phrase(node.terms, field_scope)
        if isinstance(node, PrefixQuery):
            matched: set[str] = set()
            for term in self._expand_prefix(node.prefix, field_scope):
                matched.update(self._docs_for(term, field_scope))
            return frozenset(matched)
        if isinstance(node, EmptyQuery):
            return frozenset()
        if isinstance(node, NotQuery):
            return frozenset(self._documents) - self._match(node.child, field_scope)
        if isinstance(node, FieldQuery):
            return self._match(node.child, node.field_name)
        if isinstance(node, AndQuery):
            sets = [self._match(child, field_scope) for child in node.children]
            matched = set(sets[0])
            for value in sets[1:]:
                matched &= value
            return frozenset(matched)
        if isinstance(node, OrQuery):
            matched = set()
            for child in node.children:
                matched |= self._match(child, field_scope)
            return frozenset(matched)
        raise SearchServiceError(f"Unsupported query node: {type(node).__name__}")

    def _match_phrase(self, terms: tuple[str, ...], field_scope: str | None) -> frozenset[str]:
        """Return documents where the terms appear consecutively in one field."""
        fields = (field_scope,) if field_scope is not None else tuple(self._field_postings)
        matched: set[str] = set()
        for field_name in fields:
            term_maps = [self._field_postings.get(field_name, {}).get(term, {}) for term in terms]
            if any(not term_map for term_map in term_maps):
                continue
            common = set(term_maps[0])
            for term_map in term_maps[1:]:
                common &= set(term_map)
            for doc_id in sorted(common):
                first_positions = term_maps[0][doc_id].positions
                following = [set(term_map[doc_id].positions) for term_map in term_maps[1:]]
                for start in first_positions:
                    if all(
                        start + offset in positions for offset, positions in enumerate(following, 1)
                    ):
                        matched.add(doc_id)
                        break
        return frozenset(matched)

    def _expand_prefix(self, prefix: str, field_scope: str | None) -> tuple[str, ...]:
        """Expand a prefix against the vocabulary with a deterministic cap."""
        fields = (field_scope,) if field_scope is not None else tuple(self._field_postings)
        found: set[str] = set()
        for field_name in fields:
            found.update(
                term for term in self._field_postings.get(field_name, {}) if term.startswith(prefix)
            )
        ordered = sorted(found, key=lambda term: (-self.document_frequency(term), term))
        return tuple(sorted(ordered[:MAX_PREFIX_EXPANSIONS]))

    def _scored_terms(self, node: object, field_scope: str | None = None) -> tuple[ScoredTerm, ...]:
        """Collect the positive terms a query contributes to scoring."""
        if isinstance(node, TermQuery):
            return (ScoredTerm(term=node.term, field_name=field_scope),)
        if isinstance(node, PhraseQuery):
            return tuple(ScoredTerm(term=term, field_name=field_scope) for term in node.terms)
        if isinstance(node, PrefixQuery):
            return tuple(
                ScoredTerm(term=term, field_name=field_scope, weight=0.75)
                for term in self._expand_prefix(node.prefix, field_scope)
            )
        if isinstance(node, (EmptyQuery, NotQuery)):
            return ()
        if isinstance(node, FieldQuery):
            return self._scored_terms(node.child, node.field_name)
        if isinstance(node, (AndQuery, OrQuery)):
            return tuple(
                term for child in node.children for term in self._scored_terms(child, field_scope)
            )
        return ()

    def _score_document(
        self,
        doc_id: str,
        terms: tuple[ScoredTerm, ...],
        ranking: RankingConfig,
    ) -> tuple[ScoreBreakdown, tuple[str, ...]]:
        """Score one document against the query terms."""
        document = self._documents[doc_id]
        document_count = len(self._documents)
        base = 0.0
        title = 0.0
        tag = 0.0
        custom = 0.0
        matched: list[str] = []
        for scored in terms:
            fields = (scored.field_name,) if scored.field_name is not None else document.field_names
            hit = False
            for field_name in fields:
                posting = self._field_postings.get(field_name, {}).get(scored.term, {}).get(doc_id)
                if posting is None:
                    continue
                hit = True
                frequency = len(self._field_postings[field_name][scored.term])
                idf = (
                    bm25_idf(document_count, frequency)
                    if ranking.mode is RankingMode.BM25
                    else tfidf_idf(document_count, frequency)
                )
                raw = (
                    term_score(
                        ranking.mode,
                        posting.frequency,
                        idf,
                        self.field_length(doc_id, field_name),
                        self.field_average_length(field_name),
                        k1=ranking.k1,
                        b=ranking.b,
                    )
                    * scored.weight
                )
                base += raw
                if field_name == FIELD_TITLE:
                    title += raw
                elif field_name == FIELD_TAGS:
                    tag += raw
                elif field_name != FIELD_BODY:
                    custom += raw
            if hit:
                matched.append(scored.term)
        breakdown = score_components(
            ranking,
            base=base,
            title=title,
            tag=tag,
            field=custom,
        )
        return breakdown, tuple(dict.fromkeys(matched))

    def _hit(
        self,
        candidate: RankedCandidate,
        *,
        snippet_length: int,
        snippet_field: str,
    ) -> SearchHit:
        """Build a hit with a highlighted snippet from the document text."""
        document = self._documents[candidate.doc_id]
        source = self._snippet_source(document, candidate.matched_terms, snippet_field)
        snippet = build_snippet(
            source,
            candidate.matched_terms,
            self._analyzer,
            snippet_length,
        )
        return SearchHit(
            doc_id=document.id,
            title=document.title,
            score=candidate.score,
            matched_terms=candidate.matched_terms,
            tags=document.tags,
            fields=tuple(document.fields),
            snippet=snippet,
            breakdown=candidate.breakdown,
            revision=document.revision,
        )

    def _snippet_source(
        self,
        document: SearchDocument,
        matched_terms: tuple[str, ...],
        preferred: str,
    ) -> str:
        """Pick the field whose text best demonstrates the matched terms."""
        wanted = frozenset(matched_terms)
        candidates = (
            preferred,
            FIELD_BODY,
            FIELD_TITLE,
            FIELD_TAGS,
            *sorted(document.fields),
        )
        fallback = ""
        for field_name in candidates:
            text = document.field_text(field_name)
            if not text:
                continue
            if not fallback:
                fallback = text
            if any(term in wanted for term in self._analyzer.terms(text)):
                return text
        return fallback or document.title

    def _facets(
        self,
        matches: frozenset[str],
        kinds: tuple[FacetKind, ...],
    ) -> tuple[Facet, ...]:
        """Count tags and field names across the matched document set."""
        facets: list[Facet] = []
        for kind in kinds:
            counts: dict[str, int] = {}
            for doc_id in sorted(matches):
                document = self._documents[doc_id]
                values = document.tags if kind is FacetKind.TAG else tuple(document.fields)
                for value in values:
                    counts[value] = counts.get(value, 0) + 1
            ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
            facets.append(
                Facet(
                    name="tags" if kind is FacetKind.TAG else "fields",
                    kind=kind,
                    values=tuple(
                        FacetValue(value=value, count=count)
                        for value, count in ordered[:MAX_FACET_VALUES]
                    ),
                )
            )
        return tuple(facets)


class SearchService:
    """Orchestrates the journal, the index and the analyzer."""

    def __init__(
        self,
        store: SearchStore | None = None,
        *,
        analyzer: Analyzer | None = None,
        ranking: RankingConfig | None = None,
    ) -> None:
        self.store = SearchStore() if store is None else store
        self.analyzer = Analyzer() if analyzer is None else analyzer
        self.ranking = RankingConfig() if ranking is None else ranking
        self.index = SearchIndex(self.analyzer)
        for document in self.store.documents():
            self.index.add(document)

    @property
    def revision(self) -> int:
        """Return the journal sequence."""
        return self.store.revision

    def add_document(self, payload: DocumentInput | Mapping[str, object]) -> SearchDocument:
        """Validate, store and index a document."""
        document = self.store.put(payload)
        self.index.add(document)
        return document

    def update_document(
        self,
        doc_id: str,
        payload: DocumentInput | Mapping[str, object],
    ) -> SearchDocument:
        """Merge a patch into an existing document and reindex it."""
        existing = self.store.get(doc_id)
        if existing is None:
            raise DocumentNotFoundError(doc_id)
        if isinstance(payload, DocumentInput):
            merged: dict[str, object] = payload.as_dict()
        elif isinstance(payload, Mapping):
            unknown = sorted(set(payload) - DOCUMENT_KEYS)
            if unknown:
                raise SearchServiceError(f"Unknown document fields: {', '.join(unknown)}")
            merged = {
                "id": doc_id,
                "title": existing.title,
                "body": existing.body,
                "tags": list(existing.tags),
                "fields": dict(existing.fields),
            }
            merged.update({str(key): value for key, value in payload.items()})
        else:
            raise SearchServiceError("Document payload must be a mapping or DocumentInput")
        if merged.get("id") != doc_id:
            raise SearchServiceError("Document id cannot change during an update")
        merged["id"] = doc_id
        return self.add_document(merged)

    def delete_document(self, doc_id: str) -> bool:
        """Delete a document from the journal and the index."""
        if not self.store.delete(doc_id):
            return False
        self.index.remove(doc_id)
        return True

    def get_document(self, doc_id: str) -> SearchDocument | None:
        """Return one document from the journal."""
        return self.store.get(doc_id)

    def documents(self) -> tuple[SearchDocument, ...]:
        """Return every document in id order."""
        return self.store.documents()

    def search(
        self,
        text: str,
        *,
        limit: int = DEFAULT_LIMIT,
        ranking: RankingConfig | Mapping[str, object] | None = None,
        facet_kinds: Sequence[FacetKind | str] = (FacetKind.TAG, FacetKind.FIELD),
        snippet_length: int = DEFAULT_SNIPPET_LENGTH,
        snippet_field: str = FIELD_BODY,
    ) -> SearchResult:
        """Search the index, validating options and stamping the revision."""
        config = self.ranking if ranking is None else ranking
        if not isinstance(config, RankingConfig):
            config = parse_ranking_config(config)
        if not isinstance(snippet_field, str) or not snippet_field:
            raise SearchServiceError("Snippet field must be a field name")
        return self.index.search(
            text,
            limit=limit,
            ranking=config,
            facet_kinds=facet_kinds,
            snippet_length=snippet_length,
            snippet_field=snippet_field,
            revision=self.store.revision,
        )

    def suggest(
        self,
        term: str,
        *,
        max_distance: int = 2,
        limit: int = MAX_SUGGESTIONS,
    ) -> tuple[Suggestion, ...]:
        """Return spelling suggestions from the index vocabulary."""
        return self.index.suggest(term, max_distance=max_distance, limit=limit)

    def facets(
        self,
        text: str,
        *,
        kinds: Sequence[FacetKind | str] = (FacetKind.TAG, FacetKind.FIELD),
    ) -> tuple[Facet, ...]:
        """Return only the facet groups of a query."""
        return self.search(text, limit=1, facet_kinds=kinds).facets

    def stats(self) -> IndexStats:
        """Return index statistics stamped with the journal revision."""
        return self.index.stats(revision=self.store.revision)

    def snapshot(self) -> IndexSnapshot:
        """Return the journal snapshot."""
        return self.store.snapshot()

    def restore(self, raw: IndexSnapshot | Mapping[str, object]) -> int:
        """Restore the journal from a snapshot and rebuild the index."""
        documents = self.store.restore(raw)
        self.index.clear()
        for document in documents:
            self.index.add(document)
        return len(documents)

    def rebuild(self) -> int:
        """Rebuild the index from the journal and return the document count."""
        self.index.clear()
        for document in self.store.documents():
            self.index.add(document)
        return self.index.document_count

    def health_report(self) -> dict[str, object]:
        """Return a compact health payload for the API."""
        stats = self.stats()
        return {
            "status": "ok" if self.index.document_count == self.store.document_count else "drift",
            "document_count": stats.document_count,
            "term_count": stats.term_count,
            "posting_count": stats.posting_count,
            "revision": stats.revision,
            "checksum": stats.checksum,
            "analyzer": self.analyzer.as_dict(),
        }


def create_service(
    store: SearchStore | None = None,
    *,
    analyzer: AnalyzerConfig | Analyzer | None = None,
    ranking: RankingConfig | None = None,
) -> SearchService:
    """Build a service with optional configuration overrides."""
    resolved: Analyzer | None
    if analyzer is None or isinstance(analyzer, Analyzer):
        resolved = analyzer
    else:
        resolved = Analyzer(analyzer)
    return SearchService(store, analyzer=resolved, ranking=ranking)
