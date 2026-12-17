# RedScribe v6 — Search index (backend)

This document describes the Python half of `dev/v6-13-search-index`. It owns
the package `src/redscribe/v6/search/` and the test package
`tests/v6_search/`. The TypeScript console in
`frontend/src/features/v6-search-index/` mirrors the models, analyzer rules
and query vocabulary defined here.

## Design rules

- **Determinism first.** No wall-clock values, no random identifiers, no
  unordered iteration in any result. Documents carry a monotonic `sequence`
  and a per-id `revision`; scores are compared after rounding to nine
  decimals and ties break on document id. JSON is always canonical (sorted
  keys, compact separators).
- **Frozen slotted models.** Every value object is a
  `@dataclass(frozen=True, slots=True)` validating its invariants in
  `__post_init__`. Queries return tuples, not live views.
- **Structured validation.** Validators accumulate
  `ValidationIssue` values with stable codes and dotted paths instead of
  raising from deep helpers. Hard-failure helpers raise
  `SearchValidationError` carrying the full issue tuple.
- **Stdlib only.** `json`, `math`, `re`, `hashlib`, `itertools` and the
  dataclasses module are the entire dependency surface. No network, no
  external assets, no telemetry.

## Module map

### types.py

Vocabulary, limits and immutable models:

- `FacetKind`: `tag`, `field`. `RankingMode`: `bm25`, `tfidf`.
- `AnalyzerConfig(stop_words, min_length, max_length, stem, split_camel)`
  with `DEFAULT_STOP_WORDS` and `accepts(term)`.
- `AnalyzedToken(term, position, source, start, end)`.
- `DocumentInput(id, title, body, tags, fields)`: validated ingestion
  payload; tags are normalized, deduplicated and sorted, field names are
  lowercase `snake_case` and may not shadow `title`/`body`/`tags`.
- `SearchDocument(..., revision, sequence)` with `checksum`, `field_text`,
  `field_names`, `has_field`, `with_content` and `document_checksum`.
- `Posting(doc_id, frequency, positions)`: strictly increasing positions.
- `HighlightSpan(start, end, term)`, `merge_spans` and
  `Snippet(text, spans, truncated_start, truncated_end)`: ranges only, never
  HTML.
- `RankingConfig(mode, k1, b, title_boost, tag_boost, field_boost)` with
  `boost_for(field)`.
- Query AST: `TermQuery`, `PhraseQuery`, `PrefixQuery`, `EmptyQuery`,
  `AndQuery`, `OrQuery`, `NotQuery`, `FieldQuery`, the `QueryNode` union and
  the helpers `is_query_node`, `query_children`, `walk_query`,
  `query_terms` and `render_query`.
- Results: `FacetValue`, `Facet`, `ScoreBreakdown`, `SearchHit` (carrying
  matched terms, tags, field names, snippet and revision), `SearchResult`,
  `Suggestion`, `IndexStats` and `IndexSnapshot`.

### analysis.py

`Analyzer` applies one `AnalyzerConfig` to text: lowercase normalization,
identifier splitting on `_`/`-`, camelCase boundaries, stop-word removal,
length bounds and a conservative plural/`ing` stemmer (`queries -> query`,
`hashes -> hash`, `running -> run`). `tokenize` returns raw pieces with exact
character offsets; `analyze` returns filtered `AnalyzedToken` values with
ordinal positions. Indexing and querying share the same pipeline, so a
document term and a query term always compare equal.

### query.py

`lex_query` produces words, phrases, parentheses and operator tokens
(`AND`/`OR`/`NOT`, `&&`/`||`, `!`/`-`). `QueryParser` is a recursive-descent
parser with the precedence `NOT > AND (also implicit) > OR`:

```
expression := or
or         := and ( "OR" and )*
and        := not ( [ "AND" ] not )*
not        := ( "NOT" | "-" | "!" ) not | primary
primary    := "(" expression ")" | phrase | word
word       := [ field ":" ] fragment
fragment   := term | term "*"
```

`field:` scopes a term, a phrase or a parenthesized group. `tag:` and
`text:` are aliases for `tags:` and `body:`. Query terms go through the
analyzer, so stop words vanish and `running` matches `run`. `QueryError`
carries the offending character position. `parse_query_safe` returns
`(EmptyQuery, message)` on failure, and `query_field_names` lists scopes.

### ranking.py

`ScoredTerm(term, field_name, weight)` and `RankedCandidate(doc_id, score,
breakdown, matched_terms)`. Formulas:

- BM25 IDF: `log(1 + (N - df + 0.5) / (df + 0.5))` (always positive).
- BM25 TF: `tf*(k1+1) / (tf + k1*(1 - b + b*dl/avgdl))`.
- TF-IDF: `(1 + log(tf)) * log((1 + N)/(1 + df)) + 1`.
- `score_components` scales title/tag/field evidence by
  `boost - 1`, so the final score equals `base + extra_title + extra_tag +
  extra_field` and a UI can show each component.
- `rank_candidates` sorts by `(-round(score, 9), doc_id)`.

### validation.py

Payload validators returning `ValidationReport`:
`validate_document_payload` (with an `allow_metadata` switch for snapshots),
`validate_document`, `validate_query_text` (length, quotes, parentheses),
`validate_ranking_payload`, `validate_analyzer_payload`,
`validate_search_options` and `validate_snapshot_payload` (duplicate ids,
revision bounds, checksum shape). `parse_*` helpers convert validated payloads
into models or raise `SearchValidationError`.

### storage.py

`SearchStore` is the authority on identity and ordering. `put` assigns
`revision = previous + 1` per id and a globally increasing `sequence`;
`delete` and `clear` also advance the sequence. It exposes `ids`, `get`,
`require`, `documents` (id order), `by_sequence`, `checksum`, `snapshot` and
`restore`. Restore validates the snapshot structurally before replacing any
state and raises `SearchIntegrityError` on duplicate ids, non-monotonic
sequences or checksum tampering.

### service.py

- `SearchIndex`: per-field postings with positions, field and document
  lengths, `add`/`remove`/`clear`, vocabulary and document-frequency accessors,
  and `search`. Matching evaluates the AST with a field context; scoring sums
  per-term BM25/TF-IDF evidence over all fields and splits out title, tag and
  custom-field contributions. Facets count tags and field names over the full
  match set (before the limit). `suggest` uses bounded Levenshtein distance
  with prefix matches at distance zero. `stats` reports counters plus a
  document checksum.
- `build_snippet(text, terms, analyzer, width)`: picks the window containing
  the most term occurrences, snaps to word boundaries and returns clipped,
  merged spans with truncation flags.
- `SearchService`: orchestrates the journal and the index
  (`add_document`, `update_document` with partial merge, `delete_document`,
  `get_document`, `documents`, `search`, `suggest`, `facets`, `stats`,
  `snapshot`, `restore`, `rebuild`, `health_report`).
- `create_service(store=None, analyzer=..., ranking=...)` builds a configured
  service; `DocumentNotFoundError` signals an unknown id.

### api.py

`SearchApi` is a stateless router returning `ApiReply(status, body)` with a
success envelope (`data` + `meta`) or an error envelope (`error` + `meta`).
Request ids are monotonic (`req-000001`), ETags are content hashes. Dispatch
never raises: validation → `422`, unknown id → `404`, integrity conflict →
`409`, malformed payload/query → `400`.

Routes:

| Route | Purpose |
| --- | --- |
| `search.health` | Counters, checksum and analyzer |
| `search.document.add` | Ingest or replace a document |
| `search.document.update` | Patch title/body/tags/fields |
| `search.document.delete` | Delete by id |
| `search.document.get` | Read one document |
| `search.document.list` | Paginated listing |
| `search.query` | Parse, match, rank, facet |
| `search.suggest` | Spelling suggestions |
| `search.stats` | Index statistics |
| `search.facets` | Facets for a query |
| `search.snapshot` | Export the journal |
| `search.restore` | Restore from a snapshot |
| `search.validate` | Validate documents and configuration |

## Invariants

1. A document id maps to exactly one `SearchDocument`; its revision only
   grows and its sequence is unique and increasing.
2. Updating or deleting a document removes every posting of the previous
   revision before new ones are written.
3. `average_length` is zero for an empty index and `max_length` is never
   below it.
4. Hit ordering is total: equal scores are ordered by document id.
5. Highlight spans are sorted, merged, inside the snippet, and never overlap.
6. Facet counts sum over the full match set, not just the returned page.
7. Snapshots round-trip: `restore(snapshot())` yields the same documents,
   checksum and revision.

## Usage

```python
from redscribe.v6.search import create_service

service = create_service()
service.add_document(
    {
        "id": "finding-1",
        "title": "SQL injection in login",
        "body": "The login form concatenates user input into a query.",
        "tags": ["web", "sqli"],
        "fields": {"target": "app.example.com"},
    }
)
result = service.search('title:sql AND "user input"', limit=10)
for hit in result.hits:
    print(hit.doc_id, hit.score, hit.snippet.spans)
print(service.suggest("injecton")[0].term)
```

API:

```python
from redscribe.v6.search import SearchApi, create_service

api = SearchApi(create_service())
reply = api.query("web OR nmap", limit=5)
assert reply.ok
body = reply.data()  # {"query": ..., "hits": [...], "facets": [...], ...}
```
