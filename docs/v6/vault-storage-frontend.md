# Vault Storage Frontend (v6)

## Scope

This document describes the React/TypeScript half of the `dev/v6-02-vault-storage` branch.
It lives entirely in `frontend/src/features/v6-vault-storage/` and is exercised by
`frontend/scripts/v6-vault-storage.test.ts`. The Python storage engine under
`src/redscribe/v6/vault/` is a separate implementation: the two halves share concept
names and JSON field meanings, never imports or generated code.

No file outside this feature directory is modified. The stylesheet is opt-in and can be
imported by a host that wants the surface; it does not touch the shared `styles/index.css`.

## Layering

```
VaultSurface.tsx  ── layout, dialogs, status bar, keyboard routing
        │
        ├── components.tsx ── accessible table, detail, timeline, diff, panels
        ├── state.ts ── VaultState reducer, undo/redo, selectors
        ├── api.ts ── LocalVaultClient, envelopes, ETags, typed errors
        ├── diff.ts / checksum.ts / format.ts ── pure helpers
        └── types.ts ── value models, predicates, enum metadata
```

Every arrow is a value-level dependency. Pure modules can be imported from tests without
a DOM, and React components only use hooks inside their function bodies.

## Data model

`types.ts` mirrors the backend vocabulary without importing it:

- Enums: `StorageTier`, `DocumentKind`, `ChecksumAlgorithm`, `CompressionCodec`,
  `SnapshotKind`, plus `DiffStatus` and `Severity`.
- Records: `Document`, `Revision`, `RevisionChain`, `VaultManifest`, `Snapshot`,
  `SnapshotEntry`, `SnapshotDiff`, `DiffEntry`, `IntegrityIssue`, `IntegrityReport`,
  `RetentionPolicy`, `QuotaUsage`, `StoreStats`, `WritePlan`, `JournalEntry`.
- Wire envelopes: `VaultEnvelope<T>`, `VaultMeta`, `VaultFailure`.
- Constants: `STORAGE_TIERS`, `DOCUMENT_KINDS`, `CHECKSUM_ALGORITHMS`,
  `COMPRESSION_CODECS`, `SNAPSHOT_KINDS`, `DIFF_STATUSES`, `SEVERITIES`,
  metadata maps (`TIER_META`, `KIND_META`, …), and `EMPTY_*` defaults.

Field names use camelCase so the frontend stays idiomatic; `documentKey` and
`documentIdText` provide the canonical string forms used by API paths. Predicates
(`isDocument`, `isSnapshot`, `isIntegrityReport`, …) validate unknown JSON at the
client boundary. There is no event-log record type in this half of the branch.

## Pure helpers

- `format.ts` — byte/count/percent/ratio formatting, checksum shortening, tick ages,
  quota summaries, truncation, pluralization, page ranges, and labels for every enum.
  Formatters use deterministic string operations, so output is stable in Node tests.
- `checksum.ts` — pure CRC-32 and FNV-1a implementations, hex conversion, text
  normalization, constant-time-ish digest comparison, deterministic pseudo-digest
  summaries with algorithm-shaped widths, collision grouping, and batch verification.
  No Web Crypto or browser-only API is used.
- `diff.ts` — converts checksum+size maps into `DiffEntry` rows, groups them into
  `SnapshotDiff` buckets, computes byte/count statistics, filters and sorts by path,
  status, size delta, checksum, or revision, renders human-readable lines, validates
  entry consistency, and merges or partitions diff sets.

## State

`VaultState` holds documents, snapshots, revision chains, selection and hover, query,
filters, sort, page, focus region, dialog, inspector panel, detail tab, retention draft,
diff, integrity report, stats, journal, busy/error/notice flags, and an undo history.

`reduceVault` is a pure reducer. Only undoable fields (documents, selection, query,
filters, sort, page, retention draft) are snapshotted into history frames; focus,
dialogs, busy flags, and notices are transitional and do not create undo points.
History is bounded (`history.limit`, default 30) and no-op edits are skipped by a
frame signature comparison.

Selectors are exported separately: `visibleDocuments`, `currentPage`, `facetCounts`,
`filteredDiff`, `selectedDocument`, `selectedSnapshot`, `quotaRatio`,
`integritySeverityCounts`, `retentionIssues`, `stateSummary`, and others.

## Client

`LocalVaultClient` builds `Request` objects against a `local://vault` base by default,
accepts an injected transport for tests, and returns typed envelopes with request ids
and ETags. It caches the last successful envelope per path so a 304 response can be
replayed locally. Failures are mapped to `VaultNotFoundError`, `VaultConflictError`,
`VaultValidationError`, `VaultLockedError`, or a generic `VaultClientError`.

Methods: `list`, `listPage`, `get`, `getWithEtag`, `put`, `delete`, `revisions`,
`snapshot`, `snapshots`, `restore`, `diff`, `diffEntries`, `verify`, `stats`,
`retention`, `setRetention`, `journal`, `health`, `exportBundle`, and `requestOnce`.

## Components

`components.tsx` exports accessible, keyboard-driven building blocks:

- `BrowserTable` — sortable headers with `aria-sort`, focusable rows with arrow/Home/End
  navigation, Enter to open, selection and hover state, pagination controls.
- `DocumentDetail` — tabbed overview/body/history/integrity panels with tag filters
  and edit/delete actions.
- `RevisionTimeline`, `SnapshotList`, `DiffView`, `IntegrityPanel`, `QuotaPanel`,
  `RetentionEditor`, `JournalList` — each with labelled controls, live regions, and
  progress or severity indicators.
- `Toolbar`, `EmptyVault`, `DialogFrame`, `TabStrip`, `VaultBadge`, `ProgressBar`,
  `KeyValue`, `ChecksumText`, `InlineNotice`, `ToolbarButton`, and other small parts.

`VaultSurface.tsx` composes them into a three-pane layout with header, toolbar,
browser/detail/inspector split, snapshot rail, status bar, dialogs, empty/loading/error
states, and keyboard shortcuts (`/`, `N`, `R`, `V`, `?`, Escape, Ctrl+Z/Y). All handlers
are data-level actions dispatched through the reducer or the client.

## Styles

`vault.css` consumes `--v5-*` tokens from the interface kernel and derives scoped
`--v6-*` tokens. It provides light/dark/graphite/ocean/ember palettes, compact/default/
comfortable density, high-contrast mode, RTL mirroring, reduced-motion handling,
forced-colors and print rules, and a rule for every emitted class.

## Verification

```bash
cd frontend
npm run format
npm test
npm run format:check
npm run typecheck
npm run build
wc -l src/features/v6-vault-storage/* scripts/v6-vault-storage.test.ts | tail -1
```

The test suite is registered via `scripts/test-suites/v6-02.json`. It covers formatters,
checksums, diffs, the reducer and selectors, the API client (including ETags and typed
errors), component helpers, and surface helpers. All other frontend suites must stay green.
