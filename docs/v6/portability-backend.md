# RedScribe v6 — Portability backend

This document describes the Python half of `dev/v6-14-portability`. It owns
`src/redscribe/v6/portability/` and `tests/v6_portability/`. The JavaScript
client mirrors the wire shapes in `docs/v6/portability-frontend.md`.

Portability moves a vault between machines: export a deterministic archive,
validate and import it, plan a restore against the working vault, merge two
archives, keep retention-bounded backups and upgrade legacy payloads.

## Design rules

- **Deterministic bundles.** An archive is canonical JSON: sorted keys, compact
  separators, entries sorted by path. Nothing embeds a wall-clock timestamp or
  a random identifier; ordering uses monotonic integer sequences
  (`ArchiveManifest.sequence`, `SnapshotRecord.sequence`, the service audit
  log, `snap-000001` snapshot ids).
- **Immutable models.** Every public model is a frozen slotted dataclass.
  Lookups return tuples and fresh dictionaries; callers cannot mutate internal
  state.
- **Structured validation.** Validators return foundation `ValidationReport`
  values with stable issue codes and paths instead of raising from deep
  helpers. Integrity decisions use `report.errors`, so upgrade warnings never
  block an import.
- **Fail closed.** Archives are verified before anything is written. A corrupt
  or schema-incompatible archive never partially mutates the vault.
- **Standard library only.** No network, no external assets, no telemetry.

## Module map

### types.py

The shared vocabulary and value objects.

- `ArchiveEntry(path, sha256, size, kind, collection, revision)` is one
  manifest row. Paths are normalized (forward slashes, no `..`, alphanumeric
  segment starts), digests are lowercase SHA-256.
- `ArchiveManifest(entries, version, schema, label, sequence, checksum)` sorts
  and deduplicates entries and computes `checksum = sha256(canonical header)`.
  A supplied checksum that does not match raises `ArchiveIntegrityError`.
- `ArchiveDocument(path, body)` and `Archive(manifest, documents)` form the
  bundle. `Archive.from_documents` derives the manifest; construction is
  lenient about the cross-check so corrupt archives stay representable and
  `verify_archive` can explain them.
- `LocalDocument` is the working-vault projection with a per-path revision.
- `RestoreEntry` / `RestorePlan` / `RestoreOutcome` / `RestorePolicy` model the
  dry-run diff, conflict resolutions and the applied result.
- `MergeConflict` / `MergeResult` record deterministic merge outcomes.
- `SnapshotRecord` / `RetentionPolicy` model backups; `should_keep(record,
  position)` is the pure retention decision.
- `ImportOptions` / `ImportResult`, `ExportOptions` / `RedactionOptions`,
  `MigrationStep` / `MigrationOutcome` and `PortabilityEvent` complete the set.
- `PortabilityError` and `ArchiveIntegrityError` are the structured errors:
  each carries a stable `code` and JSON-safe `details`.

Helpers: `canonical_json` (re-exported from the foundation), `body_digest`,
`body_size`, `sha256_text`, `manifest_checksum`, `normalize_archive_path`,
`normalize_collection`, `parse_schema_generation` / `render_schema`.

### validation.py

- `validate_archive_payload(raw)` checks a decoded v3 payload structurally:
  format name, manifest entries, digests, document paths and bodies.
- `verify_archive(archive)` cross-checks coverage in both directions,
  per-document digest and size, the manifest checksum, the vault schema and
  body validity.
- `check_schema_compatibility(schema, target)` rejects newer archives and
  reports older ones as upgrades (`allow_upgrade=False` turns that into an
  error).
- `validate_restore_plan(plan)` rejects unresolved conflicts, inconsistent
  rows, duplicate targets and rename targets that collide with plan paths.
- `validate_merge_result(result)` checks conflict records match their
  strategy.
- `validate_export_selection(documents, options)` reports unknown collections
  and selections that match nothing.
- `redact_body(body, options)` masks sensitive field names at any depth.

### storage.py

- `encode_archive` / `decode_archive` / `decode_archive_payload` are the codec.
  Decoding runs the migration adapters, validates the payload, rebuilds the
  manifest and verifies the result.
- `upgrade_payload(raw)` implements the v1 → v2 → v3 adapter chain:
  v1 wraps bare `{id, content}` documents into a hashed entry table, v2 renames
  `hash`/`bytes` to `sha256`/`size`, fills missing entries and stamps the
  manifest checksum. `migrate_payload` returns a `MigrationOutcome` with the
  applied steps; `detect_version` infers the generation.
- `DocumentVault` is the working copy: monotonic per-path revisions (a path
  keeps its revision floor across deletion), collection filtering, integrity
  checks and canonical equivalence helpers (`vaults_equivalent`,
  `archive_matches_vault`).
- `SnapshotStore` assigns `snap-000001` identifiers, verifies archives before
  storing, applies `RetentionPolicy` (newest first, keeping labeled/tagged
  records when configured) and re-verifies on demand.
- `unique_path(path, taken, suffix)` derives free paths for rename-both and
  duplicate imports.

### service.py

Pure operations plus the facade.

- `import_into_vault(archive, vault, options)` verifies first, then honours the
  duplicate policy (`error`, `skip`, `overwrite`, `rename`). Identical
  documents are always skipped.
- `diff_vault(archive, local, policy)` classifies each path as `added`,
  `removed`, `unchanged`, `changed` (archive revision is newer, a safe
  fast-forward) or `conflict` (local revisions are at least as new).
- `apply_restore_plan(plan, archive, local)` validates the plan, stages the
  result in a copy and swaps it in at the end. `removed` rows are informational
  unless `RestorePolicy.delete_extra` is set.
- `merge_archives(left, right, strategy, label)` unions paths, collapses
  identical documents and records every divergence. `keep-both` renames the
  right copy deterministically.
- `PortabilityService` wires a `DocumentVault`, a `SnapshotStore` and a
  bounded monotonic audit log together (`export`, `import_archive`,
  `plan_restore`, `apply_restore`, `merge`, `create_snapshot`,
  `prune_snapshots`, `verify`, `migrate`, `load`, `serialize`, `round_trip`,
  `validate`, `summary`, `health_report`).

### api.py

`PortabilityApi.handle(route, payload)` dispatches 14 named routes and always
returns a `PortabilityReply(status, body)`:

| route | purpose |
| --- | --- |
| `health`, `validate` | service state |
| `archive.export` | export with collection/redaction options |
| `archive.verify` | manifest and digest verification |
| `archive.import` | import with duplicate handling |
| `archive.merge` | merge two archives |
| `archive.migrate` | upgrade a legacy payload |
| `restore.plan`, `restore.apply` | dry-run diff and apply |
| `snapshot.create`, `snapshot.list`, `snapshot.prune`, `snapshot.verify` | backups |
| `documents.list` | working vault contents |

Success bodies are `{data, meta}` with a monotonic `req-000001` request id and
a SHA-256 ETag; failures are `{error, meta}` with codes such as `not_found`,
`invalid_request`, `archive_integrity`, `export_selection` or
`unknown_route`.

### __init__.py

Re-exports the public surface in a sorted `__all__`. It does not touch
`redscribe.v6.__init__`, which stays byte-identical across delivery branches.

## Invariants

1. `decode_archive(encode_archive(archive)) == archive` for any verified
   archive.
2. An import either applies completely or raises before writing.
3. Restore plans are sorted by path and their checksum covers every row.
4. Applying a plan never deletes local documents unless explicitly requested.
5. Merges are deterministic: identical inputs produce identical canonical
   output and conflict records.
6. Snapshot ids and audit sequences strictly increase and never depend on the
   clock.
7. Export → import into an empty vault yields an equivalent vault
   (`round_trip`).

## Usage

```python
from redscribe.v6.portability import (
    DocumentVault,
    ExportOptions,
    LocalDocument,
    PortabilityApi,
    RedactionOptions,
    create_service,
)

vault = DocumentVault(
    [
        LocalDocument(path="notes/a.json", body={"text": "hello"}, collection="notes"),
        LocalDocument(path="findings/b.json", body={"title": "ssrf"}),
    ]
)
service = create_service(vault.list())

archive = service.export(ExportOptions(label="nightly", redaction=RedactionOptions()))
text = service.serialize(archive)

plan = service.plan_restore(text)
resolved = plan.with_defaults("keep-local")
service.apply_restore(resolved, text)

service.create_snapshot(label="nightly")
service.prune_snapshots()

api = PortabilityApi(service)
reply = api.handle("snapshot.list")
assert reply.ok
```

## Verification

From the worktree root:

```bash
python3 -m ruff check src/redscribe/v6/portability tests/v6_portability
python3 -m ruff format --check src/redscribe/v6/portability tests/v6_portability
PYTHONPATH=src python3 -m mypy src
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib tests/v6_portability
```

The suite covers types, validation, codecs and migration, the vault and
snapshot store, service operations and every API route.
