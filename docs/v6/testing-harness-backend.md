# RedScribe v6 — testing-harness backend

This document describes the Python half of the `dev/v6-23-testing-harness`
branch. It owns the package `src/redscribe/v6/harness/` and the test package
`tests/v6_harness/`. The TypeScript half mirrors the same vocabulary and lives
in `frontend/src/features/v6-testing-harness/`.

The harness is a self-testing toolkit for the RedScribe codebase itself:
deterministic fixtures, property-based testing with shrinking, golden files,
path-based snapshot approvals, a report model with three renderers, coverage
budgets and a suite runner that executes declarative cases against registered
targets.

## Design rules

- **Explicit randomness.** There is no dependency on the `random` module. A
  `PrngState` carries a splitmix64 seed and a monotonic counter; every draw
  returns a *new* state, so sequences can be snapshotted, forked and replayed.
- **Abstract time.** Durations are integer `ticks`. Nothing reads the clock.
- **Stable identities.** Fixture ids and API request ids derive from monotonic
  integer sequences (`entity-0001`, `req-000001`), never from randomness.
- **Immutable models.** Every contract is a frozen slotted dataclass; mutable
  inputs are copied and frozen in `__post_init__`.
- **Canonical JSON.** Serialization always sorts keys and uses compact
  separators, so checksums, ETags, golden contents and snapshots are
  reproducible across processes.
- **Structured issues.** Validators never raise from deep helpers. They return
  `ValidationIssue` values with stable codes and dotted paths, accumulated by
  the shared `ValidationReport`.
- **Additive integration.** The package imports the merged v6 foundation types
  (`ValidationIssue`, `ApiEnvelope`, `ApiMeta`, `ApiError`, `canonical_json`)
  but never edits another branch's files.

## Module map

### `types.py`

The contract layer, roughly five groups:

- **Vocabulary enums** with `parse`/`as_dict`: `GeneratorKind`
  (`int_range`, `text`, `list`, `choice`, `mapping`, `constant`), `FixtureKind`
  (`entity`, `event`, `document`, `command`, `finding`), `CaseStatus`
  (`passed`, `failed`, `skipped`, `error` with `rank`/`worst`), `CaseKind`
  (`assertion`, `fixture`, `property`), `GoldenStatus`, `ApprovalStatus` and
  `ReportFormat` (`text`, `json`, `markdown`).
- **PRNG and generators.** `PrngState(seed, counter)` with `next_u64`,
  `next_below`, `next_int`, `choice`, `shuffle` and `fork`. Generator specs are
  `IntRange`, `TextGen`, `ListGen`, `ChoiceGen`, `MappingGen` and `ConstantGen`,
  united as `Generator`; each has `generate`, `shrink`, `describe` and
  `as_dict`. Module helpers are `generate`, `shrink_candidates`,
  `generator_depth`, `describe_generator` and `generator_from_mapping`.
- **Fixture models.** `FixtureSpec(name, kind, count, start, template,
  overrides, pinned)` with `ids`, `end`, `overrides_for` and `with_override`;
  `FixtureRecord(id, sequence, kind, fields)`; `FixtureSet(spec, records)` with
  lookups and a stable checksum.
- **Golden and snapshot models.** `GoldenEntry(path, content, checksum)`,
  `DiffLine`, `GoldenDiff` with `added`/`removed`/`render`, the LCS-based
  `diff_lines`, `GoldenResult` and `SnapshotApproval`.
- **Report, coverage and property models.** `TestFailure`, `TestCaseResult`,
  `SuiteReport`, `ReportSummary`, `TestReport` (with `summary`, `failures`,
  `merged`, `as_dict`/`from_dict`), `ModuleLines`, `CoverageShare`,
  `CoverageBudget` (metrics, `shares`, `violations`, `ranked`, `with_module`),
  `PropertySpec`, `ShrinkStep`, `Counterexample`, `PropertyStats`,
  `PropertyOutcome`, `CaseSpec`, `SuiteSpec`, `RunRecord` and `HarnessRun`.
  Path helpers `normalize_relative_path`, checksums `stable_checksum` and
  `text_checksum`, and `sequence_id` live here too.

### `validation.py`

Declarative validators returning `ValidationReport`: `validate_name`,
`validate_seed`, `validate_path`, `validate_status`, `validate_format`,
`validate_generator` (recursive with a depth cap of six),
`validate_generator_set`, `validate_fixture_spec`, `validate_property_spec`,
`validate_case_spec`, `validate_suite_spec`, `validate_report_payload`,
`validate_run_payload`, `validate_coverage_budget`,
`validate_path_value_payload` and `validate_version_payload`.
`HarnessValidationError` carries every issue; `raise_for_report` converts a
report into it, defaulting the error code to the first issue's code.

### `storage.py`

In-memory persistence with deterministic snapshots.

- `ContentStore` keeps `approved` and `received` text keyed by relative path,
  assigns monotonic revisions, and supports `receive`, `approve`, `approve_all`,
  `reject`, `clear_received`, `pending`, `stale`, sorted mappings and
  `snapshot`/`restore`. `StoredContent` is the immutable entry with a
  content checksum.
- `RunStore` keeps a bounded history of `HarnessRun` values, assigning
  sequences through `record`, with `latest`, `all`, `get`, `by_status`,
  `failing`, `clear` and `snapshot`/`restore`.
- Codec helpers: `encode_value`, `decode_value`, `encode_mapping`,
  `merge_mappings` and `checksum_mapping`. `StoreError` signals misuse or a
  malformed restore payload.

### `service.py`

The executable half of the harness.

- `FixtureFactory` registers specs and materializes `FixtureSet` values by
  merging kind defaults, template, shared overrides and pinned per-sequence
  overrides. `build_one` uses per-kind counters for sequence ids.
- `PropertyRunner` registers specs and predicate targets, then `run` draws
  examples until a failure, shrinks the failing mapping greedily through
  generator candidates, and returns a `PropertyOutcome` with stats, the
  minimal `Counterexample` and a capped trace. Targets may raise
  `DiscardExampleError` to skip an input.
- `GoldenFileManager` wraps a `ContentStore` in `compare` or `update` mode with
  `check`, `check_text`, `update`, `approve`, `reject`, `pending`, `stale`,
  `entries` and a baseline checksum.
- `SnapshotAsserter` wraps another store with `assert_value`,
  `assert_text`, `assert_many`, `approve`, `approve_all`, `reject`, `pending`
  and `stale`.
- Renderers `render_report_text`, `render_report_json`,
  `render_report_markdown` and `render_report` dispatch on `ReportFormat`.
- `HarnessRunner` discovers `SuiteSpec` values in declaration order and runs
  each `CaseSpec` against registered targets: zero-argument assertions with an
  optional expected canonical output, fixture cases over every generated
  record, and property cases delegated to the property runner. It returns a
  `SuiteReport` plus ordered `RunRecord` values.
- `HarnessService` composes the subsystems, records runs with monotonic
  sequences, merges reports, renders the combined report, computes coverage
  payloads, validates every registered spec and exposes a deterministic
  `health_report`.
- `build_demo_service` and `demo_targets` provide a runnable example with a
  passing smoke suite and a bounded-sum property that fails on purpose so the
  shrinker can be observed.

### `api.py`

`HarnessApi` routes mapping payloads to service operations and always returns
a `HarnessReply(status, body)` with a success envelope (`data` + `meta`) or a
structured error body. Request ids are monotonic (`req-000001`) and ETags hash
the canonical JSON of the data.

| Route | Purpose |
| --- | --- |
| `health` | subsystem counts and integrity |
| `validate` | validate registered specs and runs |
| `fixture.create` | register a declarative fixture spec |
| `fixture.list` | list registered fixture specs |
| `fixture.build` | materialize fixture records |
| `property.register` | register a property spec |
| `property.run` | run a property with shrinking |
| `golden.check` | compare output with a golden file |
| `golden.update` | update a golden file |
| `golden.list` | list baselines and pending changes |
| `snapshot.assert` | assert a path-based snapshot |
| `snapshot.approve` | approve a received snapshot |
| `snapshot.pending` | list pending approvals |
| `suite.register` | register a suite spec |
| `suite.list` | list registered suites |
| `suite.run` | run a suite and record the result |
| `report.summary` | summarize the combined report |
| `report.render` | render text, JSON or markdown |
| `coverage.budget` | compute a coverage budget |
| `history` | list recorded runs |

Errors map to stable codes: `unknown_route` (404), `invalid_request` (400),
validation issue codes (400 with `details.issues`), `not_found` (404) and
`conflict` (409).

### `__init__.py`

A curated public namespace: every symbol is re-exported explicitly and listed
in `__all__`.

## Invariants

1. The same seed and the same draw sequence always produce the same values.
2. Shrinking never increases a candidate's distance from the generator's
   lower bound and never loops: each accepted candidate is strictly simpler.
3. Fixture ids are `kind-NNNN` derived from the sequence, and a `FixtureSet`
   never contains duplicate ids.
4. Golden checks in `compare` mode never mutate the approved baseline.
5. Snapshot assertions always record received content; only `approve` writes
   the baseline.
6. A report's case counts partition its cases: passed + failed + skipped +
   errors equals the total.
7. API request ids only ever increase, and equal data yields equal ETags.

## Usage

```python
from redscribe.v6.harness import (
    FixtureSpec,
    IntRange,
    PropertySpec,
    PrngState,
    SuiteSpec,
    CaseSpec,
    HarnessService,
    build_demo_service,
    render_report,
)

service = HarnessService(seed=7)
service.register_target("math.sum", lambda left=0, right=0: left + right)
service.register_property(
    PropertySpec(
        name="sum.commutes",
        target="math.sum",
        generators=(("left", IntRange(0, 9)), ("right", IntRange(0, 9))),
        max_examples=20,
    )
)
service.register_suite(
    SuiteSpec(
        id="unit.math",
        name="Math",
        cases=(
            CaseSpec(
                name="commutative",
                target="math.sum",
                mode="property",
                property_name="sum.commutes",
            ),
        ),
    )
)
run = service.run_suite("unit.math")
print(run.report.summary if run.report else run.status)  # deterministic summary
print(render_report(service.combined_report(), "markdown"))

state, value = IntRange(0, 100).generate(PrngState(seed=1))
assert 0 <= value <= 100 and state.counter == 1

demo = build_demo_service()
failing = demo.properties.run("sum.bounded")
print(failing.counterexample.minimal_params)  # shrunk minimal failing input
```

## Testing

`tests/v6_harness/` covers types, validation, storage, service and API with
pytest in importlib mode. Run:

```bash
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib tests/v6_harness/
```
