# RedScribe v6 — Sync & backup backend

This document describes the Python half of the `dev/v6-21-sync-backup` branch.
It owns `src/redscribe/v6/sync/` and `tests/v6_sync/`. The TypeScript console
mirrors the enums, wire shapes, strategies and report fields defined here.

## Design rules

- **No wall-clock time.** Ordering comes from per-replica sequences and Lamport
  clocks. Change ids are `replica@sequence`; checkpoints are `ckpt-000001`.
- **Deterministic convergence.** A replica's materialized state is a pure
  function of the *set* of changes it holds. Applying the same set in any order
  yields the same entities, so `state_digest` is a valid convergence witness.
- **Frozen slotted dataclasses.** Every model is immutable and validates its
  invariants in `__post_init__`; mappings are copied and counters normalized.
- **Canonical JSON.** Digests use `canonical_json` (sorted keys, compact
  separators, no NaN), so checksums are reproducible across processes.
- **Structured validation.** Validators never raise for user input: they return
  `ValidationIssue` values inside a `ValidationReport` with stable codes.

## Modules

### types.py

The shared vocabulary:

- `ReplicaId`: validated replica identifier (wire form is the plain string).
- `VersionVector`: per-replica counters. Zero counters are dropped so equal
  vectors always serialize identically. Operations: `get`, `incremented`,
  `merged`, `compare`, `dominates`, `strictly_dominates`, `concurrent_with`,
  `missing_from`, `distance`, `without`, `digest`.
- `VersionRelation`: `equal`, `before`, `after`, `concurrent` with `reversed`
  and `ordered`.
- `ChangeKind`: `put`, `delete`. `ChangeEntry`: `replica`, `sequence`,
  `entity_id`, `revision`, `lamport`, `kind`, `payload`, `digest`.
- `AppliedLog`: per-origin applied sequences with a contiguous `frontier`
  (changes may arrive out of order, so gaps are represented explicitly).
- `EntitySnapshot`: materialized entity or tombstone.
- `ConflictKind` (`update_update`, `update_delete`, `delete_delete`),
  `ConflictStatus` (`open`, `resolved`), `ResolutionStrategy`
  (`lamport_last_writer`, `keep_both`, `field_merge`, `manual`).
- `ConflictRecord`, `EntityResolution`, `Checkpoint`, `CompactionResult`,
  `CatchUpPlan`, `SyncReport`, `ReplicaSummary`, `ApplyResult`,
  `ResolutionOutcome`.
- Digest helpers: `content_digest`, `payload_digest`, `state_digest`,
  `log_digest`, `short_digest`, plus `sort_changes`, `change_ids`,
  `clamp_limit`, `clamp_offset`.

### merge.py

Pure merge algebra, no mutation:

- `heads_of(changes)` returns the maximal changes of a causal set. Equal
  revision vectors (a fork-and-replay) are broken by the total order
  `(lamport, replica, sequence)` so exactly one survives.
- `common_ancestor(changes, heads)` finds the latest change in the common
  causal past, which is the base for three-way merges.
- `changed_fields(base, heads)` and `overlapping_fields(base, heads)` compute
  field-level changes relative to an ancestor.
- `field_merge(base, heads)` merges non-overlapping changes, keeps fields every
  changing head agrees on, and records overlapping fields with a deterministic
  winner (greatest sort key).
- `three_way_merge(base, left, right)` is the two-sided variant returning
  `added`/`removed`/`updated`/`conflicting` fields.
- `resolve_entity(entity_id, changes, strategy, taken=(), confirmed=False)`
  produces `EntityResolution` for one entity. `confirmed` marks a strategy as
  an explicit operator decision; unconfirmed merges are previews and keep the
  conflict record open. `renamed_entity_id` generates unique keep-both ids.

### storage.py

- `ChangeLog`: append-only log enforcing unique change ids and increasing
  per-replica sequences. Supports `entries`, `since`, `for_entity`,
  `for_replica`, `vector`, `prefix_digest`, `compact` (drops a checkpointed
  prefix while keeping the base digest), JSON-lines and snapshot round-trips,
  and `validate`.
- `BackupStore`: checkpoints plus the exact entries and entity snapshots they
  protect. Every `StoredCheckpoint` re-verifies `entry_count`, `log_digest`
  and `state_digest` on construction; `restore` refuses a corrupted record.
  Ids are monotonic (`ckpt-000001`, ...).
- Codecs: `encode_change`/`decode_change`, `encode_entries`/`decode_entries`,
  `LogCursor` for resumable reads.

### service.py

- `Replica`: one notebook instance. Tracks the Lamport clock, version vector,
  applied sequences, known changes per entity and pinned strategies.
  `prepare_change` builds a local change without mutating; `apply` merges it;
  `materialize`/`resolutions` resolve the whole state; `resolve_conflict`
  pins a strategy and returns a `ResolutionOutcome`; `snapshot`/`from_snapshot`
  round-trip with consistency checks.
- `SyncEngine`: coordinates replicas, the shared log and backups. Methods
  include `add_replica`, `record`, `record_delete`, `append`/`ingest`,
  `push`, `plan_catch_up`, `pull`, `sync`, `compare`, `materialize`,
  `conflicts`, `resolve_conflict`, `checkpoint`, `restore_checkpoint`,
  `compact`, `summary`, `convergence_digest`, `converged`, `validate`,
  `health_report` and `snapshot`/`restore`.
- Helpers: `create_engine`, `engine_digest`, `pending_count`.

### api.py

`SyncApi` is a stateless router over the engine. `handle(route, payload)` always
returns an `ApiReply` (`status`, `body`) with either a `{data, meta}` success
envelope or an `{error, meta}` failure. Request ids are monotonic
(`sync-000001`); success envelopes carry an ETag derived from canonical JSON.

| Route | Payload | Result |
| --- | --- | --- |
| `health` | — | engine health report |
| `replica.list` / `replica.get` | `replica` | summaries |
| `replica.create` | `replica`, `strategy?` | summary (201) |
| `change.record` | `replica`, `entity_id`, `payload?`, `kind?` | change (201) |
| `change.append` | full change, `apply_to?` | change (201) |
| `change.list` | `replica?`, `entity_id?`, `limit?`, `offset?` | page |
| `change.get` | `change_id` | change |
| `sync.plan` | `replica` | catch-up plan |
| `sync.pull` | `replica` | apply results |
| `sync.push` | `replica`, `entries` | apply results |
| `sync.compare` | `source`, `target` | relation + vectors |
| `conflict.list` | `replica`, `open_only?` | conflict records |
| `conflict.resolve` | `replica`, `conflict_id`, `strategy` | outcome |
| `checkpoint.create` | `replica`, `label?` | checkpoint (201) |
| `checkpoint.list` | — | checkpoint records |
| `checkpoint.restore` | `replica`, `checkpoint_id` | checkpoint |
| `log.compact` | — | compaction result |
| `state.get` | `replica`, `entity_id?` | state or entity |
| `validate` | — | validation report |

Error mapping: `KeyError` → 404, `SyncError`/`ChangeLogError`/`BackupIntegrityError`
→ 409, otherwise `ValueError`/`TypeError` → 400.

### cli.py

`SyncCli.run(argv)` returns a `CliResult` with a JSON-safe payload instead of
printing, so commands are testable. Commands: `status`, `replica list|add`,
`append`, `delete`, `log`, `plan`, `pull`, `sync`, `conflicts`, `resolve`,
`checkpoint`, `backups`, `restore`, `compact`, `validate`.

## Causality and merge strategies

Two changes are **concurrent** when neither revision vector dominates the
other. For concurrent heads the entity resolves with the configured strategy:

| Strategy | Result |
| --- | --- |
| `lamport_last_writer` | Greatest `(lamport, replica, sequence)` change wins; losers are recorded as `discarded`. |
| `keep_both` | Greatest updater keeps the original id; other updates are renamed `entity--replica` with collision suffixes; deletes are recorded but yield no copy. |
| `field_merge` | Three-way merge against the common ancestor. Non-overlapping fields combine; overlapping fields take the greatest head's value and stay `unresolved`. |
| `manual` | Deterministic winner is materialized for display, the conflict stays open with every head attached. |

Because strategies only consult the change set and the total order, they are
associative over permutations: `resolve_entity` results are identical for every
ordering of the same inputs.

## Checkpoints, restore and compaction

1. `checkpoint(replica, label)` captures the replica's entities plus the full
   logical log prefix, and stores `state_digest` and `log_digest`.
2. `restore_checkpoint(replica, id)` replays the stored entries into the
   replica and rejects the restore when the recomputed state digest differs.
3. `compact()` drops the log prefix covered by the latest checkpoint. The
   checkpoint remains the source for restoring old replicas, and
   `plan_catch_up` reports `needs_checkpoint=True` for a replica that is behind
   the compacted prefix.

## Validation codes

`invalid_replica`, `invalid_entity`, `invalid_kind`, `invalid_vector`,
`invalid_counter`, `invalid_sequence`, `invalid_lamport`, `invalid_digest`,
`invalid_payload`, `invalid_strategy`, `invalid_checkpoint`, `invalid_status`,
`duplicate`, `unknown_replica`, `unknown_checkpoint`, `compacted`,
`not_found`, plus the foundation codes `invalid_type`, `invalid_value`,
`missing_field`, `unknown_field`, `too_long`, `too_many`.

## Usage

```python
from redscribe.v6.sync import create_engine, SyncApi

engine = create_engine("laptop", "server")
engine.record("laptop", "note-42", {"title": "Handshake", "body": "..."})
engine.record("server", "note-42", {"title": "Handshake"})

plan = engine.plan_catch_up("server")  # 1 change from laptop
engine.pull("server")  # conflict appears

conflicts = engine.conflicts("server", open_only=True)
outcome = engine.resolve_conflict("server", conflicts[0].conflict_id, "field_merge")

backup = engine.checkpoint("server", "before cleanup")
engine.compact()

api = SyncApi(engine)
reply = api.state_get("server")
assert reply.ok
```

## Tests

`tests/v6_sync/` covers types, validation, merge algebra, storage, the engine
and the API facade, including permutation-based convergence checks and
checkpoint/compaction round-trips. Run:

```bash
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib tests/v6_sync/
```
