# RedScribe v6 — release polish backend

This document describes the Python half of the `dev/v6-24-release-polish`
branch. It owns the package `src/redscribe/v6/release/` and the test package
`tests/v6_release/`. The v6 JavaScript client mirrors the enums, error codes,
rollout hashing and markdown rendering defined here.

## Design rules

- No wall-clock values and no random identifiers. Measurements and service
  events carry monotonic integer sequences; rollout is a pure hash of
  `flag_key:subject`.
- All public models are frozen slotted dataclasses; collections are tuples and
  mappings are copied on construction.
- Constructors enforce hard invariants by raising `ValueError`. Validators in
  `validation.py` never raise for bad input: they return a foundation
  `ValidationReport` with structured `ValidationIssue` codes and dotted paths.
- JSON is always canonical (sorted keys, compact separators), so checksums,
  ETags and snapshots are byte-reproducible.
- The service is the only mutable object. Every mutation bumps one revision
  counter, appends a sequenced `ServiceEvent`, and is bounded to 200 events.

## Modules

### types.py

Shared vocabulary: `ErrorDomain`, `ErrorSeverity` (ordered by `rank`),
`RetryPolicy` (with `retryable` and `hint`), `FlagReason`, `TourStatus`,
`Placement`, `CompletionRule`, `EmptySurface`, `IllustrationKind`,
`SkeletonKind`, `ReleaseSection` (canonical order `added`, `changed`, `fixed`,
`security`), `BudgetOutcome` and `RegressionVerdict`.

Helpers: `parse_member` (generic enum parsing), `require_text`, `require_key`,
`require_ref_key` (dotted command ids), `require_int`, `require_bool`,
`as_int`, `as_float`, `ratio`, `slugify`, `title_case`, `truncate_text`,
`to_jsonable`, `canonical_json`, `checksum` and the frozen `ServiceEvent`.

### taxonomy.py

`AppError(code, domain, severity, message, remediation, retry, cause)` is the
one error shape the product surfaces. Codes are lowercase and namespaced under
their domain (`flags.invalid_definition`). `ErrorCatalog` registers entries
(refusing duplicates), looks them up, groups them by domain/severity, searches
them, validates them and explains exceptions through
`EXCEPTION_ERROR_CODES`, a class-hierarchy mapping
(`TimeoutError -> network.timeout`, `PermissionError -> auth.denied`, ...).
`DEFAULT_ERRORS` ships 22 catalogued errors across all domains.

### budgets.py

`PerformanceBudget(name, operation, max_ticks, max_allocations, warn_ratio)`
defines the allowed cost of an operation. `Measurement` records one sample with
a monotonic sequence. `evaluate` classifies a sample as `pass`, `warn`
(at or above `warn_ratio` of any limit) or `fail` (any limit exceeded).
`BudgetBaseline` stores reference costs; `compare_to_baseline` produces a
`RegressionReport` of `BudgetComparison` entries classified as `improved`,
`stable` or `regressed` against a relative threshold. `BudgetSuite` owns a
validated set of budgets and `DEFAULT_BUDGETS` covers vault reads, graph layout,
search and notes rendering.

### onboarding.py

`TourStep(id, anchor, title, body, placement, completion, optional)` and
`Tour(id, title, steps, description, version)` model a walkthrough with unique
step ids and anchors. `TourProgress` is immutable: `complete` enforces the
step's completion rule (`interact` steps need interaction evidence), `skip`,
`resume` and `reset` return new progress, and `status` derives `not_started`,
`in_progress`, `completed` or `skipped`. `summarize` builds compact
`TourSummary` rows and `validate_tour` reports content-level issues.
`DEFAULT_TOURS` ships the first-run and power-user tours.

### surfaces.py

`Illustration(name, kind, glyph, tone)`, `EmptyAction(label, command | href)`
and `EmptyState(surface, title, message, illustration, primary, secondary)`
describe contextual empty states. `EmptyStateCatalog` keys them by surface,
reports missing surfaces and duplicate actions, and `DEFAULT_EMPTY_STATES`
covers all ten surfaces. `SkeletonBlock(kind, width, height, lines, label)` and
`SkeletonLayout(name, surface, blocks, label)` describe loading placeholders;
`SkeletonLibrary` validates width variety across text blocks.

### notes.py

`ReleaseLink` only accepts absolute `https://` URLs, `ReleaseEntry` carries a
summary, unique links, an optional `PROJECT-123` ticket and a breaking marker,
and `SectionNotes` groups entries under one canonical section. `ReleaseNotes`
orders sections canonically, counts entries, collects links and tickets, and
renders deterministic markdown (`render_markdown`). `parse_version` and
`compare_versions` implement semantic-version ordering; `validate_release_notes`
flags duplicate summaries, a missing `added` section and insecure links.

### flags.py

`rollout_bucket(flag_key, subject)` hashes `flag_key:subject` with 32-bit
FNV-1a over UTF-8 and reduces it modulo 100. `FlagDefinition` carries the
default state, rollout percentage, allow/deny lists, owner and archive state.
`evaluate_definition` resolves in precedence order: archived → denied →
allowed → default (rollout 0) → full rollout → bucket included/excluded, and
returns a `FlagEvaluation` with the reason and bucket. `FlagSet` is an
immutable, key-sorted collection with per-subject evaluation helpers.

### validation.py

Payload validators with stable codes (`invalid_type`, `invalid_value`,
`missing_field`, `unknown_field`, `duplicate`, `empty_sequence`,
`invalid_url`, ...): errors and catalogs, budgets, measurements, baselines,
suites, tours and steps, progress, empty states and catalogs, skeletons and
libraries, release notes (including cross-entry link checks), flag definitions
and sets, plus domain coverage. `summarize_issues` and `first_message` help
render reports.

### storage.py

`ReleaseStore` keeps one checksummed document per `(collection, key)` pair with
an append-only `StoreRevision` history. Writes bump the key's revision,
deletions append a `deleted` revision, snapshots are canonical JSON, and
`integrity_check` verifies payload checksums and revision continuity.

### service.py

`ReleaseService` owns the catalog, budget suite, tours, progress, empty states,
skeletons, notes, flags and store. Highlights: `register_error`,
`explain_exception`, `record_measurement`, `evaluate_budget`, `compare_against`,
`start_tour`, `complete_step`, `skip_tour`, `resume_tour`, `publish_notes`,
`render_notes`, `define_flag`, `evaluate_flag`, `validate`, `health_report`,
`snapshot` and `restore` (signature-preserving round trip). `ReleaseError`
carries a catalogued `AppError` and optional details.

### api.py

`ReleaseApi` exposes 27 routes through `handle(route, payload)` returning
`ReleaseReply(status, body)`. Request ids are monotonic (`rel-000001`), ETags
are SHA-256 based, and failures are mapped through the taxonomy with domain,
severity, remediation and retry guidance in `details`. `status_for_error`
maps `storage.missing` to 404 and other domains to 400/403/409/422/500/502.

### __init__.py

Re-exports the public surface in a sorted `__all__`.

## Usage

```python
from redscribe.v6.release import ReleaseService, rollout_bucket

service = ReleaseService()
service.record_measurement("vault_read", ticks=18, allocations=3)
assert service.evaluate_budget("vault_read").passed

service.complete_step("first-run", "welcome")
assert service.tour_status("first-run").value == "in_progress"

evaluation = service.evaluate_flag("release.tour", "user-42")
assert evaluation.bucket == rollout_bucket("release.tour", "user-42")

markdown = service.render_notes("6.0.0")
assert markdown.startswith("# RedScribe 6.0")
```

## Invariants

1. Identical inputs produce identical canonical JSON, checksums and snapshots.
2. Error codes are unique, lowercase, dotted and namespaced under their domain.
3. A measurement only evaluates against the budget it names.
4. Rollout buckets are stable across platforms and processes.
5. Tour step ids and anchors are unique; interaction-gated steps cannot
   complete without interaction evidence.
6. Release links are absolute `https://` URLs with visible labels.
7. `snapshot()` followed by `restore()` preserves `service_signature`.

## Verification

From the worktree root:

```bash
python3 -m ruff check .
python3 -m ruff format --check .
PYTHONPATH=src python3 -m mypy src
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib tests/v6_release
```
