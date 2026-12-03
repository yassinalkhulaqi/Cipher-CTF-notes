# RedScribe v6 — Python platform foundation

This document describes the Python half of the `dev/v6-01-platform-foundation`
branch. It owns the package `src/redscribe/v6/foundation/` and the test package
`tests/v6_foundation/`. The v6 JavaScript client mirrors the enums, envelopes,
routes and command identifiers defined here.

## Design rules

- No wall-clock values. Ordering uses monotonic integer sequences (`EventBus`,
  `EventCursor`, `MigrationReceipt`, monotonic API request ids).
- All public models are frozen slotted dataclasses. Queries return immutable
  tuples or fresh dictionaries; callers cannot mutate internal state.
- Every validator is deterministic and reports structured `ValidationIssue`
  values with stable codes and paths instead of raising from deep helpers.
- JSON is always encoded with sorted keys and compact separators so checksums,
  ETags and snapshots are reproducible across processes.
- Sensitive event fields are masked with pure redaction rules; the stored record
  is never modified by a redacted read.

## Modules

### types.py

Defines the shared vocabulary:

- `EventKind`: `domain`, `command`, `preference`, `storage`, `security`,
  `system`, `audit`.
- `Severity`: `info`, `success`, `warning`, `error`, ordered by `rank`.
- `EntityKind`: `note`, `finding`, `evidence`, `engagement`, `report`,
  `playbook`, `user`, `tag`, `artifact`.
- `Capability`: `read`, `write`, `export`, `vault`, `automation`, `graph`,
  `admin`.
- `SchemaVersion`: `v7`, `v8`.

Immutable value objects: `EntityId(value, kind)` with canonical wire form
`kind:value`, `EntityRef(id, title, kind)`, `EntityLink(source, target,
relation, weight)`, `EventRecord(sequence, kind, topic, severity, entity,
fields, revision)`, `EventCursor(sequence, limit, severity)`, `EventDigest`,
`ApiMeta(request_id, page, per_page, total, etag, version)`, `ApiEnvelope`,
`ApiError`, `ValidationIssue`, `ValueChange` and `Preference`.

Helpers: `validate_entity_id`, `canonical_topic` (supports trailing `.*`
wildcards), `parse_version`, `canonical_json`, `severity_rank` and
`capability_set`.

### events.py

`EventBus` is append-only with integer sequences. It provides `append`, `query`,
`since`, `by_kind`, `by_severity`, `by_topic`, `by_entity`, `redact`, `replay`,
`digest`, `compact`, `subscribe`, `unsubscribe` and `handlers`. `EventHandler`
filters by topic pattern, event kinds and minimum severity; callback exceptions
are captured as `HandlerFailure` values so subscribers cannot break a mutation.
Digests include per-kind/per-severity counts and a SHA-256 checksum.

### registry.py

`Registry[T]` is a generic validated registry with `register`, `get`, `require`,
`all`, `by_group`, `replace`, `unregister`, `validate` and `__len__`.
`CommandSpec` carries id, title, category, summary, binding, keywords, required
capabilities, icon, priority, hidden and danger flags. `CommandRegistry` adds
fuzzy search with deterministic scoring, binding lookup, exact resolution,
binding-conflict detection and capability-aware dispatch. `CapabilityRegistry`
stores role grants and enforces requirements.

### entities.py

`EntityRecord` is the canonical entity payload; `EntityStore` supports `put`,
`get`, `delete`, `list`, `by_kind`, `link`, `related`, `neighbors` and
`validate`. `EntityGraph` provides `degree`, `degree_report`, `components`,
`shortest_path`, `distance`, cycle detection and density over a frozen edge set.

### storage.py

`Document` is a checksummed body; `Revision` records version, checksum, label
and field-level changes. `VaultStore` supports `put`, `get`, `delete`, `list`,
`snapshot`, `restore`, `integrity_check` and atomic `begin`/`commit`/`rollback`
transactions. Transactions stage successive writes per document so a commit
produces contiguous revision numbers. `encode_json`/`decode_json` and
`encode_document`/`decode_document` are the deterministic codecs;
`IntegrityError` signals checksum or transaction violations.

### migrations.py

`Migration` is one pure transformation; `MIGRATIONS` is the ordered v7→v8 chain:
normalize entities, normalize preferences, normalize events, normalize documents
and stamp the schema. `plan_for` builds a `MigrationPlan`, `refuse_downgrade`
rejects backwards moves, `migrate` applies a validated plan to a copy, and
`migrate_with_receipt` returns a deterministic receipt.

### service.py

`FoundationService` orchestrates the bus, registries, entity store, vault,
preferences and role grants. Built-in commands cover entity create/search,
event query, preference update, vault put and health. The service also exposes
transactions, `health_report`, `snapshot`/`restore`, v7 `import_payload` and
snapshot-based `undo`/`redo`.

### api.py

`FoundationApi` exposes 17 typed routes through `handle(route, payload)` and
returns `ApiReply(status, body)` with a success or error envelope. Request ids
are monotonic (`req-000001`, ...), ETags are SHA-256 based, paginated routes put
`items` in `data` and page metadata in `meta`. Errors are mapped to stable codes:
`not_found`, `invalid_request`, `conflict`, `integrity_error`, `migration_error`
and `unknown_route`.

### cli.py

`CliCommandSpec`, `CliOptionSpec` and `parse_argv` provide deterministic argument
parsing. `render_help` and `format_table` render text; `CliRunner.execute`
dispatches through `FoundationApi` and emits either tables or structured JSON.

### validation.py

Validators cover ids, kinds, topics, versions, capabilities, payload depth/size,
checksums, commands, entities, events, preferences, snapshots and redaction
rules. `ValidationReport` accumulates issues and can render an `ApiError`.
`redact_value`/`redact_fields` apply `RedactionRule` objects deeply.

### __init__.py

Exports the public surface in an explicitly sorted `__all__`.

## Verification

From the worktree root:

```bash
python3 -m ruff check src/redscribe/v6/foundation tests/v6_foundation
python3 -m ruff format src/redscribe/v6/foundation tests/v6_foundation
PYTHONPATH=src python3 -m mypy src/redscribe/v6/foundation
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib tests/v6_foundation
wc -l src/redscribe/v6/foundation/*.py tests/v6_foundation/*.py | tail -1
```

The final command must report at least 11,000 Python lines.
