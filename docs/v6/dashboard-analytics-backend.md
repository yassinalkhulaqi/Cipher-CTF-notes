# RedScribe v6 — Dashboard analytics (backend)

This document describes the Python half of the `dev/v6-19-dashboard-analytics`
branch. It owns `src/redscribe/v6/analytics/` and `tests/v6_analytics/`. The
TypeScript feature in `frontend/src/features/v6-dashboard-analytics/` mirrors
the models and formulas defined here.

## Design rules

- **No wall clock, no randomness.** Sample ordering uses strictly increasing
  integer sequences, API request ids are monotonic (`req-000001`, ...), audit
  entries use a monotonic counter and calendar buckets are derived only from
  the ISO date strings carried by samples.
- **Frozen slotted dataclasses.** Every model is immutable; collections are
  tuples or freshly copied mappings, so callers cannot mutate store state.
- **Canonical JSON.** Serialization goes through
  `redscribe.v6.foundation.types.canonical_json` (sorted keys, compact
  separators) so checksums and snapshot digests are reproducible.
- **Structured validation.** Validators accumulate
  `ValidationIssue(code, message, path)` values instead of raising from deep
  helpers; services convert a failed report into one `AnalyticsError`.
- **Deterministic ordering.** Grouped values sort lexicographically, widgets
  resolve with a first-fit grid scan and every export column order is fixed.

## Module map

### `types.py`

Frozen models and closed enumerations:

- Enumerations: `MetricUnit`, `AggregationKind`, `BucketGranularity`,
  `GoalDirection`, `GoalStatus`, `ChartType`, `ExportFormat`, each with
  `parse`/`as_dict`.
- Samples and series: `Sample(sequence, value, date, label, dimensions)` and
  `MetricSeries(name, unit, samples, description, revision)` with monotonic
  sequence enforcement, dimension indexing, windows, checksums and
  `record`/`with_sample` helpers.
- Computation payloads: `SeriesPoint`, `AggregateResult`, `SeriesStats`,
  `GroupSummary`, `GroupResult`, `TimeBucket`, `BucketResult`.
- Goals: `Goal` and `GoalProgress` (progress ratio, remaining distance and a
  `met`/`on-track`/`at-risk`/`off-track` status).
- Dashboard grid: `Widget`, `GridPlacement`, `Dashboard`,
  `place_widgets`, `layout_rows` and `layout_collisions`.
- Chart geometry: `BarRect`, `BarGeometry`, `ChartPoint`, `LineGeometry`,
  `SparklineGeometry`, `DonutArc`, `DonutGeometry` and the `ChartGeometry`
  union.
- Date and number helpers: `parse_date_text`, `as_finite_float`,
  `format_number`, `normalize_dimensions`.

### `aggregate.py`

Scalar reductions (`count`, `sum`, `mean`, `median`, `min`, `max`,
percentiles `p50/p90/p95/p99`, population `stddev`) plus point-producing
`moving_average`, `rate_of_change` and `cumulative_sum`. `aggregate` returns an
`AggregateResult`; `summary` returns a `SeriesStats`; `group_by` returns a
`GroupResult` ordered by dimension value with an `unassigned` count.

Percentiles use linear interpolation between order statistics. A moving window
is anchored to the sequence of the window's final sample.

### `buckets.py`

`bucket_start`, `bucket_end`, `bucket_key`, `advance` and `bucket_dates` map
dates onto day, ISO week and month keys. `bucket_series` aggregates dated
samples into an inclusive range (explicit `start`/`end`, else observed dates)
and fills missing calendar buckets with zero-valued `filled` entries. `densify`
turns the buckets back into a dense sample series.

### `charts.py`

Pure geometry for SVG rendering: `bar_geometry` (zero baseline, negative
values supported), `line_geometry`, `sparkline_geometry`, `donut_geometry`
(annular segments with large-arc flags) and `geometry_for` dispatch. Path
strings are built from `format_number`, so they are byte-stable.

### `exports.py`

CSV and JSON export for series, aggregate results, buckets and groups. Series
columns are `sequence,date,value,label` followed by sorted dimension keys;
`parse_csv` reads the same dialect back.

### `validation.py`

Payload validators for samples, dimensions, series (including duplicate and
non-monotonic sequences), goals, widgets, dashboards (duplicate ids and
out-of-bounds spans), aggregation/bucket/export requests and goal collections.
`validate_dashboard_layout` reports collisions that the grid had to move as
warnings. `require_valid` raises a single `ValueError`.

### `storage.py`

`SeriesStore` and `DashboardStore` keep revisioned records with append-only
history, search, snapshots with embedded checksums and restore-time
validation. `AnalyticsStore` combines both and exposes `integrity_check`.
`StoreIntegrityError` signals malformed snapshots.

### `service.py`

`AnalyticsService` owns the store, the goal registry and the audit log. It
validates payloads, records samples with `next_sequence`, computes aggregates,
groups and buckets, exports series, tracks and evaluates goals, mutates
dashboards (`add_widget`, `move_widget`, `resize_widget`, `remove_widget`) and
resolves `dashboard_view` into placements, aggregates and geometry. Snapshots
are checksummed and restorable; `create_service(seed=True)` loads deterministic
demo data.

### `api.py`

`AnalyticsApi` routes 26 dotted routes through `handle(route, payload)` and
returns `ApiReply(status, body)` with a success envelope (`data`, `meta` with
request id, pagination and ETag) or a structured error (`error`, `meta`).
Statuses: `200`, `201`, `400`, `404`, `409`, `422`, `500`.

### `cli.py`

`parse_argv` turns a token list into a `CliInvocation`, `render_rows` renders
key blocks and `AnalyticsCli.execute` dispatches through the API and returns
text (it never prints).

## Routes

| Route | Purpose |
| --- | --- |
| `analytics.health` | Counts and store integrity |
| `analytics.series.list` | Paginated series listing |
| `analytics.series.get` | Read one series |
| `analytics.series.put` | Create or replace a series |
| `analytics.series.delete` | Delete a series and its goals |
| `analytics.series.record` | Append a sample |
| `analytics.series.stats` | Descriptive summary |
| `analytics.series.aggregate` | One aggregation |
| `analytics.series.group` | Group by dimension |
| `analytics.series.bucket` | Day/week/month buckets |
| `analytics.series.export` | CSV or JSON export |
| `analytics.goal.list` | List goals |
| `analytics.goal.set` | Create or replace a goal |
| `analytics.goal.delete` | Delete a goal |
| `analytics.goal.evaluate` | Evaluate a goal |
| `analytics.dashboard.list` | List dashboards |
| `analytics.dashboard.create` | Create a dashboard |
| `analytics.dashboard.get` | Read a dashboard |
| `analytics.dashboard.delete` | Delete a dashboard |
| `analytics.dashboard.widget.add` | Add or replace a widget |
| `analytics.dashboard.widget.move` | Move a widget |
| `analytics.dashboard.widget.remove` | Remove a widget |
| `analytics.dashboard.view` | Resolve placements and geometry |
| `analytics.validate` | Validate every subsystem |
| `analytics.snapshot` | Export a checksummed snapshot |
| `analytics.restore` | Restore a snapshot |

## Usage

```python
from redscribe.v6.analytics.api import ROUTE_SERIES_BUCKET, create_api
from redscribe.v6.analytics.service import create_service

api = create_api(create_service(seed=True))
reply = api.handle(
    ROUTE_SERIES_BUCKET,
    {"name": "findings", "granularity": "day", "start": "2026-01-05"},
)
assert reply.ok
payload = reply.data()
print(payload["buckets"][0]["key"], payload["count"])
```

## Invariants

- Sample sequences are unique and strictly increasing within a series.
- Series names are lowercase `[a-z0-9][a-z0-9._-]*`, at most 64 characters.
- A dashboard has unique widget ids, 1–12 columns and at most 64 widgets.
- Widget placements never overlap; colliding tiles move to the next free slot.
- Percentiles are in `[0, 100]`, windows are in `[1, 100]`.
- Goal targets are positive; warning ratios are in `(0, 1]`.
- Donut values are non-negative and thickness is smaller than the radius.

## Testing

`tests/v6_analytics/` covers types, validation, storage, service, API and the
compute modules with `importlib` import mode. Run:

```sh
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib tests/v6_analytics/
```
