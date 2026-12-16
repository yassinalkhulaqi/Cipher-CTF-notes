# RedScribe v6 — structured query language (Python)

This document describes the Python half of the `dev/v6-07-query-language`
branch. It owns the package `src/redscribe/v6/query_lang/` and the test package
`tests/v6_query_lang/`. The v6 TypeScript client mirrors the token kinds, AST
shapes, truth values, wire names and envelope conventions defined here.

The query language is a pure, data-only engine: expressions are tokenized and
parsed into a typed AST, evaluated over in-memory mapping records with
three-valued logic, and summarized as facets and clusters. Nothing in the
package performs I/O on its own, imports modules by name, or reads the clock.

## Design rules

- No wall-clock values. Saved-search identifiers come from one monotonic
  counter and are never reused after a delete; API request ids are monotonic
  integers rendered as `req-000001`.
- Every public model is a frozen slotted dataclass. Results expose immutable
  tuples; aggregation returns fresh tuples and dictionaries.
- Validators never raise from deep helpers: they return `QueryIssue` values
  with stable codes, dotted paths and (for syntax) character positions.
- JSON is encoded with sorted keys and compact separators; snapshots carry a
  checksum so restore can reject tampered payloads deterministically.
- Evaluation uses Kleene three-valued logic. A missing or null field yields
  `unknown`, so `field = "x"`, `field != "x"` and `NOT field = "x"` all fail to
  match a record that has no `field`. Only a definite `true` matches.

## Grammar

```
expression := or_expr
or_expr    := and_expr ( OR and_expr )*
and_expr   := not_expr ( AND not_expr )*
not_expr   := NOT not_expr | primary
primary    := "(" expression ")" | predicate
predicate  := field ( comparison value | IN "(" value ( "," value )* ")" )
comparison := "=" | "!=" | "~" | ">" | "<" | ">=" | "<="
value      := string | number | boolean | identifier
```

Field names match `[A-Za-z_][A-Za-z0-9_.-]*`. Strings accept single or double
quotes with `\\ \" \' \n \r \t \0` escapes. `IN` lists hold at most
`MAX_IN_VALUES` scalars, a query at most `MAX_TERMS` terms, at most 32 nested
groups and at most `MAX_QUERY_LENGTH` characters.

## Modules

### `types.py`

The shared vocabulary and immutable value objects:

- `TokenKind` (`identifier`, `string`, `number`, `boolean`, `operator`, `and`,
  `or`, `not`, `in`, `lparen`, `rparen`, `comma`, `eof`), plus `Token` carrying
  text, decoded value, start position and end.
- `ComparisonOperator` (`=`, `!=`, `~`, `>`, `<`, `>=`, `<=`),
  `BooleanOperator` (`and`, `or`) and `Truth` (`true`, `false`, `unknown`).
- `ParseError`, `QueryParseError`, `QueryIssue`, `QueryValidationError`.
- AST nodes: `Node` base with `Comparison`, `Membership`, `BooleanOp` and `Not`;
  each knows its fields, depth and JSON-safe `as_dict`.
- Results: `Query`, `ParseOutcome`, `QueryStats`, `Match`, `EvaluationResult`,
  `FacetValue`, `Facet`, `Cluster`, `ClusterReport`, `QueryExecution`,
  `SavedSearch`, `Suggestion`, `SuggestionKind`, `FieldVocabulary`.
- Transport: `ApiMeta`, `ApiEnvelope`, `ApiErrorBody`, `ApiReply`.
- Helpers: `is_field_name`, `is_number`, `format_scalar`, `canonical_json`,
  `checksum`, `query_stats`, `render_query`, `paginate`.

`format_scalar` is the canonical text form used for facet keys, clustering and
`~` matching: strings unchanged, booleans `true`/`false`, integral floats
rendered without a decimal point.

### `parser.py`

`tokenize(text)` is a position-aware scanner; `parse_query(text)` runs the
recursive-descent parser and returns a `Query`; `parse_expression(text)` returns
only the AST root; `try_parse(text)` returns a `ParseOutcome` instead of raising;
`normalize_query(text)` returns the canonical rendering. `render_query` adds
parentheses only where precedence requires them. Syntax failures raise
`QueryParseError` carrying a `ParseError` with a stable code
(`empty_query`, `unexpected_character`, `unterminated_string`, `invalid_escape`,
`invalid_number`, `expected_field`, `expected_operator`, `expected_value`,
`empty_membership`, `unbalanced_parenthesis`, `trailing_input`,
`too_many_terms`, `too_deep`, `query_too_long`) and a character position.

### `evaluator.py`

`resolve_field` prefers an exact key and then folds case. `compare` applies one
operator to two present scalars (`~` is a case-insensitive substring over
canonical text; ordering falls back to `false` for incomparable types).
`evaluate_node` and `matches` evaluate one record, `evaluate` maps a parsed
document over a record sequence while preserving input indices.

`facet_matches` aggregates per-field value counts (ordered by count descending,
then value ascending) with `missing`, `distinct` and `total`; `cluster_matches`
groups matches by one field with up to five sample indices per cluster;
`profile_records` summarizes presence and scalar kinds; `matching_field_values`
collects sorted distinct values.

### `validation.py`

`QueryValidation` accumulates issues and renders an `ApiError`. Validators
cover query text, field names, records and record sequences, facet fields,
limits, saved-search payloads and patches, and the field vocabulary. Coercers
(`coerce_records`, `coerce_fields`) turn decoded JSON into typed tuples or
raise `QueryValidationError` with every issue attached.

### `storage.py`

`QueryStore` is the in-memory owner of saved searches, vocabulary and history:
`save`, `get`, `require`, `by_name`, `update`, `toggle_pin`, `delete`, `list`,
`ordered`, `pinned`, `names`, `set_vocabulary`, `vocabulary`,
`remove_vocabulary`, `record_history`, `history`, `recent`, `clear_history`,
`snapshot`, `restore`, `integrity_check`, `is_valid` and `clear`. Names are
unique case-insensitively; `next_id` only increases. `snapshot` is canonical
JSON with a checksum and `restore` validates it before applying.

### `service.py`

`QueryService` orchestrates the parser, evaluator and store: parse/validate,
execute (evaluation plus optional facets and clusters), facets, clusters,
suggestions, saved-search CRUD and replay, vocabulary management, bounded
history and a deterministic `health` report. `create_service()` builds the
default instance and `service_snapshot(service)` returns canonical JSON.

### `api.py`

`QueryApi` dispatches 16 named routes (`query.parse`, `query.execute`,
`query.facets`, `query.cluster`, `query.suggest`, `query.saved.list|save|
update|delete|pin|run`, `query.vocabulary.list|set`, `query.history`,
`query.health`, `query.validate`) through `handle(route, payload)`. Every call
returns an `ApiReply`: a success envelope (`data` + `meta`) or an error
envelope (`error` + `meta`) with stable codes `unknown_route`,
`invalid_request`, `not_found`, `conflict`, `validation_failed` and the parser's
own codes. Paginated routes put `items` in `data` and page metadata in `meta`.

### `cli.py`

`parse_argv` builds a `CliInvocation` from deterministic option parsing.
`QueryCli` dispatches commands (`parse`, `validate`, `run`, `facets`, `cluster`,
`suggest`, `save`, `update`, `delete`, `pin`, `list`, `vocab`, `history`,
`health`, `help`) and returns a `CliResult` with a process status and
rendered JSON or table text instead of printing. `render_help` and
`format_field_table` are pure renderers.

### `__init__.py`

Re-exports the public surface in an explicitly sorted `__all__` tuple.

## Verification

```bash
python3 -m ruff check .
python3 -m ruff format --check .
PYTHONPATH=src python3 -m mypy src
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib tests/v6_query_lang/
```
