# v6 Engagement Lifecycle Backend

The engagement-lifecycle backend is a self-contained Python package at
`src/redscribe/v6/engagement/`. It models the full life of an authorized
assessment: agreed scope, planned objectives, dated milestones, findings,
evidence, reports, and an auditable lifecycle history.

## Design constraints

- Standard library only. There is no network access, no DNS resolution, and no
  wall-clock time. Ordering uses monotonic integer ticks assigned by the
  service.
- All domain values are frozen, slotted dataclasses with explicit
  `to_dict`/`from_dict` conversion, so they can cross the repository, API, and
  CLI boundaries without mutation.
- The package imports nothing from other v6 branches. It owns its types,
  algorithms, and public surface.
- Enums are string enums with display labels and codes that mirror the
  frontend contract.

## Modules

| Module | Responsibility |
| --- | --- |
| `types.py` | Enums, frozen domain values, helpers, JSON round trips, digests, queries, snapshots |
| `state.py` | Transition rules, guard evaluation, forced audit entries, BFS transition paths |
| `scope.py` | Offline scope normalization, suffix/range/prefix matching, overlaps, coverage |
| `objectives.py` | Objective DAG, ready sets, cycles, topological order, critical path |
| `milestones.py` | Derived due states, deferral, completion, digest and schedule health |
| `service.py` | Orchestration, monotonic ticks, request ids, validation before writes |
| `repository.py` | In-memory store, JSON encode/decode, directory persistence, manifests |
| `query.py` | Filter, sort, facet, and paginate engagements |
| `api.py` | Typed `{data, meta}` / `{error, meta}` envelopes and the routing table |
| `cli.py` | `parse_argv`, `format_table`, and side-effect-free command results |
| `validation.py` | Composable validation reports and typed failure exceptions |

## Lifecycle states

`DRAFT -> ACTIVE -> REPORTING -> CLOSED -> ARCHIVED`, with `PAUSED` as a
side state. Ordinary transitions are guarded: starting requires scope,
objectives, and an owner; reporting requires linked findings; closing requires
a final report and finished objectives. Forced transitions are permitted but
always create `guard_override` and `forced_review_required` activity lines.

## Scope matching

Exclusions win over inclusions. Domains match exact hosts and subdomains; hosts
match exactly; IPv4 values accept a single address, an inclusive range, or a
CIDR block; repositories match owner prefixes; applications match slugs. The
coverage report probes every entry plus optional extra values and lists
duplicate or overlapping entries.

## Objective graph

Objectives form a DAG over `depends_on`. `ready()` returns planned objectives
whose prerequisites are terminal and reports blockers for the rest. Cycle
detection uses depth-first search, topological order uses stable Kahn
ordering, and the critical path maximizes accumulated priority weight along a
dependency chain.

## Tick discipline

`EngagementService.next_tick()` is the only source of ticks. Each write gets a
fresh tick and request id, and the activity line added by `_commit` uses the
same tick as the value it records. Snapshots checksum the engagement document
with SHA-256 so persisted evidence can be verified later.

## Persistence

`EngagementRepository` keeps engagements in insertion order in memory.
`encode`/`decode` handle JSON text; `save_directory`/`load_directory` write one
file per engagement plus `manifest.json` containing ids, count, last tick, and
a checksum. `import_bundle` verifies the manifest count on load.

## API and CLI

`EngagementApi.dispatch` routes `Request` values to handlers for list, get,
create, update, transition, scope, objectives, milestones, activity, digest,
snapshot, and query. Failures carry `EngagementFailure` details with issue
codes. `CliRunner.run` parses argv and returns `CliResult` lines; it never
writes to stdout, so the same results can be rendered by a desktop shell.

## Verification

```sh
python3 -m ruff check src/redscribe/v6/engagement tests/v6_engagement
python3 -m ruff format src/redscribe/v6/engagement tests/v6_engagement
PYTHONPATH=src python3 -m mypy src/redscribe/v6/engagement
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib tests/v6_engagement
```
