# RedScribe v6 — Timeline & activity (backend)

This document describes the Python half of the `dev/v6-20-timeline-activity`
branch. It owns `src/redscribe/v6/activity/` and `tests/v6_activity/`. The
TypeScript feature in `frontend/src/features/v6-timeline-activity/` mirrors the
models and the pure algorithms defined here.

## Design rules

- **No wall clock, no randomness.** Ordering uses strictly increasing integer
  sequences. API request ids are monotonic (`req-000001`, ...) and the audit log
  uses its own counter. Calendar buckets and period digests are derived only
  from the ISO date strings carried by events.
- **Frozen slotted dataclasses.** Every model is immutable; collections are
  tuples or freshly copied mappings, so callers cannot mutate stored state.
- **Append-only.** `ActivityStore.append` requires a strictly larger sequence
  than everything stored so far, including compaction summaries.
- **Canonical JSON.** Serialization goes through
  `redscribe.v6.foundation.types.canonical_json` (sorted keys, compact
  separators), so event checksums and snapshots are reproducible.
- **Structured validation.** Validators accumulate
  `ValidationIssue(code, message, path)` values instead of raising from deep
  helpers; `require_valid` turns a failed report into one `ValueError`.

## Module map

### `types.py`

Frozen models and closed enumerations:

- `ActivityKind`: `created`, `updated`, `deleted`, `viewed`, `executed`,
  `flagged`, `resolved`, `auth`, `export`, `system`.
- `GroupField`: `actor`, `kind`, `subject`, `severity`.
- `ActivityEvent(sequence, kind, actor, subject, payload, severity, date,
  checksum)` with normalization in `__post_init__`, a deterministic SHA-256
  `checksum`, `verify()`, `summary` (bounded payload text), `content()`,
  `with_severity`, `with_date`, `from_dict` and `as_dict`.
- `ActivityCursor(after, before, limit)` with exclusive bounds, `matches`,
  `advanced`, `rewind_before` and `with_limit`.
- `ActivityPage(items, cursor, total, has_more)` exposing `next_cursor`,
  `previous_cursor`, `sequences` and `returned`.
- `SequenceGap(start, end)` with `count` and `merge`.
- `ActivityFilter(kinds, actor, min_severity, subject_prefix, search)` with
  `matches`, `is_empty`, `describe`, `from_mapping` and `as_dict`.
- `GroupCount` / `ActivityGrouping`, `HeatCell` / `ActivityHeatmap`,
  `DigestTopActor` / `ActivityDigest`, `SummaryRecord`, `CompactionResult`,
  `MergeConflict` / `MergeReport`, `ReplayReport`, `ActivityStats` and
  `RetentionPolicy`.
- Parsers and helpers: `normalize_actor`, `normalize_subject`,
  `normalize_subject_prefix`, `normalize_search`, `parse_date_text`,
  `format_date`, `weekday_index`, `add_days`, `summarize_payload`,
  `stable_checksum` and `heat_level`.

### `timeline.py`

The pure engine over immutable event tuples:

- Ordering and paging: `sort_events`, `page_events`, `page_after`,
  `page_before`.
- Selection: `filter_events`, `group_events`, `group_key`, `top_actors`,
  `counts_by_kind`, `counts_by_severity`.
- Streams: `detect_gaps` (optional leading/trailing expected range),
  `replay_stream` (order, deduplicate, skip applied, report gaps) and
  `merge_streams` (first stream wins, duplicates counted, checksum conflicts
  recorded).
- Calendar: `build_heatmap`, `date_range`, `in_date_range`, `dates_between`,
  `period_label`.
- Summaries: `make_digest`, `summarize_segment`, `compact_events`,
  `summaries_total`, `activity_stats`, `subject_prefixes`, `payload_terms` and
  `event_summary_line`.

### `validation.py`

Payload validators for events, cursors, filters, event collections (ordering,
duplicate sequences, checksums), summaries, compaction options, retention
policies and snapshots. Reports are `ValidationReport` values; helpers
`require_valid`, `first_error`, `describe_issues`, `issues_as_dicts` and
`validate_event_mapping_list` bridge reports and parsed models.

### `storage.py`

`ActivityStore` keeps live events and compaction summaries:

- Appends: `record` (assigns `last + 1`) and `append`/`extend`/`replace`.
- Reads: `get` (binary search), `latest`, `since`, `page`, `filtered`,
  `group`, `heatmap`, `digest`, `gaps`, `stats`, `summary_for`, `segment`.
- Compaction: `compact` folds old events into summaries and asserts the total
  count is unchanged; `apply_retention` compacts when live events exceed a
  policy threshold.
- Streams: `merge` is read-only; `merge_into` refuses to run when summaries
  exist because preserved counts could be lost.
- Durability: `snapshot` embeds a canonical checksum, `restore` re-validates,
  and `integrity_check` verifies ordering, checksums and summary ranges.
- Errors: `ActivityStoreError` and `ActivityIntegrityError`.

### `service.py`

`ActivityService` owns a store, a retention policy and a monotonic audit log.
It validates writes (`record`, atomic `record_many`), serves reads
(`page`, `filter_events`, `group`, `heatmap`, `digest` with an inclusive date
range, `gaps`, `stats`, `subjects`), manages streams (`replay`, `merge`,
`compact`, `apply_retention`, `set_retention`), and exposes `validate`,
`health`, `snapshot`/`restore`, `clear` and `audit_entries`. `create_service`
can load the deterministic demo stream.

The snapshot shape is:

```json
{
  "store": {"version": "6.0", "sequence": 8, "events": [], "summaries": [], "checksum": "..."},
  "retention": {"keep_last": 100, "max_events": null, "segment_size": 100, "max_summaries": null},
  "audit": [{"sequence": 1, "action": "event.append", "detail": "#1 created finding:web-01"}]
}
```

### `api.py`

`ActivityApi` routes 18 dotted routes through `handle(route, payload)` and
returns `ActivityReply(status, body)` with a success envelope (`data`, `meta`
with request id, pagination and ETag) or a structured error (`error`, `meta`).
Statuses: `200`, `201`, `400`, `404`, `409`, `422`, `500`. `RequestError`
carries validation issues into the error details.

Routes: `activity.health`, `activity.event.append`, `activity.event.get`,
`activity.event.page`, `activity.event.filter`, `activity.group`,
`activity.heatmap`, `activity.digest`, `activity.gaps`, `activity.replay`,
`activity.merge`, `activity.compact`, `activity.retention`, `activity.stats`,
`activity.subjects`, `activity.validate`, `activity.snapshot`,
`activity.restore`.

### `cli.py`

`parse_argv` turns tokens into a `CliInvocation` (`--name value`,
`--name=value`, `--flag`). `ActivityCli.execute` dispatches through the API and
returns text (tables, timeline lines or `--json` canonical JSON); it never
prints.

## Invariants

1. Live event sequences are unique and strictly increasing; summaries are
   disjoint, ordered and end before the first live event.
2. `total_count = live events + preserved summary counts`; compaction may not
   change it.
3. An event checksum is the SHA-256 of its canonical content, and every read
   path re-verifies it.
4. Filtering is a conjunction; search is bounded and only inspects payload
   summaries.
5. Replay and merge are deterministic for any input order.

## Usage

```python
from redscribe.v6.activity.api import create_api

api = create_api(seed=True)
page = api.page(limit=3)
assert page.ok
digest = api.digest(since="2026-01-05", until="2026-01-07")
print(digest.data()["text"])
```

## Verification

```bash
python3 -m ruff check .
python3 -m ruff format --check .
PYTHONPATH=src python3 -m mypy src
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib tests/v6_activity/
```
