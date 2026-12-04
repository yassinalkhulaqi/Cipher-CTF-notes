# Vault Storage Backend (v6)

## Overview

`redscribe.v6.vault` is a self-contained local filesystem storage backend for RedScribe v6.
It provides document persistence, revision tracking, snapshots, retention planning, integrity
verification, a typed API envelope layer, and a small CLI.

The package does not import `redscribe.v6.foundation` and is intended to be merge-safe with other
v6 delivery branches that own their own package directories.

## Layout

The vault root contains:

- `objects/` - encoded document payloads by kind/value/revision
- `revisions/` - revision chain metadata per document
- `snapshots/` - snapshot manifests
- `journal/` - append-only journal entries for write/delete/snapshot/restore actions
- `manifest.json` - vault summary manifest
- `.vault.lock` - exclusive lock file used for mutating operations

## Core Types

Defined in `types.py`:

- Enums: `StorageTier`, `DocumentKind`, `ChecksumAlgorithm`, `CompressionCodec`, `SnapshotKind`
- Dataclasses: `DocumentId`, `Document`, `Revision`, `RevisionChain`, `VaultManifest`,
  `Snapshot`, `SnapshotEntry`, `SnapshotDiff`, `DiffEntry`, `IntegrityIssue`,
  `IntegrityReport`, `RetentionPolicy`, `QuotaUsage`, `StoreStats`, `WritePlan`,
  `JournalEntry`
- Helpers: `validate_kind`, `normalize_path`, `is_safe_relative_path`, `id_text`

All dataclasses are frozen and slotted where appropriate. Validation rejects path traversal,
invalid ids/tags, and malformed values.

## Checksums and Codec

`checksum.py` provides streaming digests and verification:

- `digest_bytes`, `digest_text`, `digest_file`, `digest_stream`
- `verify_bytes`, `verify_file`
- `constant_time_compare`, `chunk_ranges`, `hex_digest`

`codec.py` provides canonical JSON and versioned envelopes:

- `canonical_json` uses sorted keys and compact separators
- `encode_document` / `decode_document` use a versioned document envelope
- `compress` / `decompress` support `NONE` and `ZLIB`
- `encode_blob` / `decode_blob` use base64 payload envelopes

## Atomicity and Journal

`atomic.py` implements crash-conscious file updates:

- `AtomicWriter` writes to a temp file, flushes, fsyncs, and replaces atomically
- `write_text_atomic`, `write_json_atomic`, `read_json`
- `exclusive_lock` uses `O_CREAT|O_EXCL`
- `append_journal`, `read_journal`, `recover_journal`

The journal is append-only JSON lines. Recovery sorts by sequence and drops duplicates.

## Revisions and Snapshots

`revisions.py` tracks per-document revision chains in memory and supports append/get/head/history/
latest/diff/prune/conflicts/count.

`snapshots.py` manages snapshot manifests and supports create/list/get/delete/restore/diff/verify/prune.
Snapshots store normalized `SnapshotEntry` records and compute deterministic checksums.

## Retention and Integrity

`retention.py` evaluates policy decisions without destructive side effects:

- `evaluate_policy` returns `RetentionDecision`
- `plan_prune` / `enforce` return `PrunePlan` only
- `quota_report` reports `QuotaUsage`

`integrity.py` scans vault objects against expected checksum/size targets:

- missing files
- size/checksum mismatches
- orphan discovery
- repair planning and quarantine-based repair

## Store

`VaultStore` is the filesystem-backed implementation. Key methods:

- `put`, `get`, `delete`, `list`
- `revisions`
- `snapshot`, `snapshots`, `restore`, `diff`
- `verify`, `stats`
- `export_bundle`, `import_bundle`, `compact`

Writes use exclusive locks and atomic file replacement. Document bodies are stored as versioned
encoded envelopes; revision metadata and snapshots are stored as JSON manifests.

## API

`VaultApi` is self-contained and returns typed envelopes:

- success: `{data, meta:{request_id,page,per_page,total,etag,version}}`
- error: `{error:{code,message,details}}`

Routes/methods:

- list/get/put/delete
- revisions
- snapshot create/list/restore/diff
- verify, stats, retention

## CLI

`cli.py` provides argument parsing and command execution for list/get/put/delete/verify/stats/snapshot.
It renders table output for list-style commands and JSON for detail commands.

## Validation

`validation.py` enforces path traversal rejection, id/title/body/tag checks, note and snapshot label
checks, retention policy checks, and document payload validation. It returns a `ValidationReport`
with structured issues.

## Verification

Run from worktree root:

```bash
python3 -m ruff check src/redscribe/v6/vault tests/v6_vault
python3 -m ruff format src/redscribe/v6/vault tests/v6_vault
PYTHONPATH=src python3 -m mypy src/redscribe/v6/vault
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib tests/v6_vault
wc -l src/redscribe/v6/vault/*.py tests/v6_vault/*.py | tail -1
```
