# RedScribe v6 — Portability frontend

This document describes the JavaScript half of `dev/v6-14-portability`. It owns
`frontend/src/features/v6-portability/`, `frontend/scripts/v6-portability.test.ts`
and the suite manifest `frontend/scripts/test-suites/v6-14.json`. The Python
counterpart is documented in `docs/v6/portability-backend.md`.

The feature is a portability wizard: select an archive, preview the dry-run
diff, resolve conflicts, confirm and apply. It only depends on packages already
present in `frontend/package.json` (react, react-dom, zustand, lucide-react) and
ships its own `portability.css`.

## Module map

### types.ts

Wire types mirroring the Python models (`ArchiveManifest`, `ArchiveEntry`,
`ArchiveDocument`, `RestorePlan`, `MergeConflict`, `SnapshotRecord`, API
envelopes) plus the enum objects (`DiffKind`, `ResolutionStrategy`,
`DuplicatePolicy`, `MergeStrategy`, `WizardStep`, `TransferStatus`, `Tone`).

Pure helpers: `canonicalJson`, `previewChecksum` (a fast FNV-1a fingerprint for
previews only — integrity decisions always use manifest digests),
`shortDigest`, `formatBytes`, `normalizePath` (same rules as the backend),
`schemaGeneration` / `renderSchema`, enum parsers, `makeExportOptions`,
`makePrunePolicy`, `isArchive`, `isApiEnvelope`, `isApiFailure` and `issue`.

### archive.ts

Client-side archive reasoning, shared by the wizard, the components and the
tests:

- `manifestIssues(manifest)` validates paths, digests, sizes, revisions,
  collections, duplicates, ordering, format version and schema compatibility.
- `schemaCompatibility(archiveSchema, vaultSchema)` returns `ok`, `upgrade` or
  `incompatible`.
- `diffManifest(local, manifest)` classifies each path exactly like the
  backend: archive-newer revisions fast-forward (`changed`), local-newer or
  equal revisions become `conflict`.
- `buildPlan`, `resolveEntry`, `resolveAll`, `suggestResolution`,
  `planIssues` and `canApply` mirror the backend plan validation so the
  confirm button is disabled before a round trip.
- `mergePreview(left, right, strategy)` reproduces the merge path assignment,
  including rename-both collision avoidance via `uniquePath`.
- `redactBody` / `redactedFieldCount` preview redaction.
- `diffLabel`, `diffTone`, `resolutionLabel`, `resolutionDescription` power
  badges and explanations.

### wizard.ts

A pure state machine over `select → preview → resolve → confirm → done`:
`nextStep`, `previousStep`, `canAdvance`, `canRetreat`, `advance`, `retreat`,
`wizardProgress`, `conflictProgress`, `statusLabel`, `statusTone`,
`stepLabel`, `stepDescription`, `describePlan`, `planReadyForApply` and
`progressValue`. Progress is measured in resolved conflicts, never in
wall-clock time.

### state.ts

`reducePortability(state, action)` is the single source of truth for
transitions (archive loaded/failed, conflict resolved, resolve-all, wizard
advance/back, apply started/progress/succeeded/failed, reset) and bumps a
monotonic `revision`. `createPortabilityStore` wraps it in a zustand vanilla
store; `selectPlan`, `selectStep`, `selectStatus`, `selectArchive`,
`selectPendingCount`, `selectCanAdvance` and `selectCanRetreat` are the
selectors components use.

### api.ts

`requestFor(baseUrl, route, options)` builds a JSON `Request` against
`/api/v6/portability/<route>` with canonical bodies. Body builders
(`exportBody`, `importBody`, `mergeBody`, `restorePlanBody`,
`restoreApplyBody`, `snapshotCreateBody`, `snapshotVerifyBody`, `pruneBody`)
keep the wire contract in one place. `readEnvelope` / `readFailure` parse v6
envelopes and raise `PortabilityApiError` with the server's code and details.
`PortabilityClient` adds a pluggable `Transport` and typed methods for every
route; `createPortabilityClient` supplies loopback defaults.

### Components

- `PortabilityWizard.tsx` is the shell: a step list with `aria-current="step"`,
  a labelled `progressbar`, an `role="alert"` error line and one panel per step
  (archive textarea, duplicate policy, export controls, diff table, conflict
  panel, confirm list, receipt). All controls are native elements with labels;
  action buttons are disabled until the plan is applicable.
- `DiffTable.tsx` renders the plan as a `<table>` with a caption and scoped
  headers. The path cell contains a button with `aria-pressed`, so selection is
  a real action instead of an interactive `<tr>`.
- `ConflictPanel.tsx` renders one `<fieldset>` per conflict with a
  `<legend>`, a radio group per strategy, a suggested marker, an explanation
  and a rename-target input that resolves on Enter or blur.

### portability.css

All rules are scoped under `v6p-` and consume the v6 foundation color tokens
with neutral fallbacks. It covers the step rail, progress bar, panels, forms,
buttons, alerts, fact grids, diff table, tone badges, conflict cards, focus
rings and a reduced-motion media query.

## Wizard flow

1. **Select** — paste archive JSON, choose duplicate handling, optionally
   export the working vault (label + redaction).
2. **Preview** — manifest facts, client-side issues and the full diff table.
3. **Resolve** — one card per conflict; each strategy explains its effect and
   the suggested one reflects the revision comparison.
4. **Confirm** — plan counts and policy; apply is gated on `canApply`.
5. **Done** — receipt with imported/overwritten/renamed/skipped totals.

## Invariants

1. Every transition goes through `reducePortability`; components never mutate
   state directly.
2. `planIssues(plan).length === 0` is required before apply.
3. Progress, merge previews and plan checksums are deterministic.
4. Components are keyboard operable and announce status changes.
5. No wall-clock time and no random identifiers anywhere in the feature.

## Testing

`frontend/scripts/v6-portability.test.ts` is a node:test suite over the pure
modules: canonical JSON, path normalization, enum parsing, manifest issues,
diff classification, plan building and resolution, merge previews, redaction,
wizard transitions, the reducer and store selectors, request builders and
envelope/error parsing. It is registered through
`frontend/scripts/test-suites/v6-14.json` (`["v6-portability.test.ts"]`), so
`npm test` picks it up automatically.

```bash
cd frontend
npm run typecheck
npm test
node node_modules/prettier/bin/prettier.cjs --check src/features/v6-portability
```
