# RedScribe v6 — release polish frontend

This document describes the TypeScript/React half of the
`dev/v6-24-release-polish` branch. It owns
`frontend/src/features/v6-release-polish/`, the node:test suite
`frontend/scripts/v6-release-polish.test.ts` and the manifest
`frontend/scripts/test-suites/v6-24.json`.

## Design rules

- Only existing dependencies are used: `react`, `react-dom`, `zustand` and
  `lucide-react` are already installed; the feature adds no packages.
- Pure logic lives in plain modules and is what the node:test suite exercises.
  React components stay thin and render state they receive.
- Every list, filter and evaluation is deterministic: no `Date.now()`, no
  `Math.random()`, ordering is explicit.
- Rollout buckets must match the Python backend exactly. The bucket function
  uses `TextEncoder` (UTF-8) and 32-bit FNV-1a so `release.tour` / `user-42`
  lands in bucket 72 on both sides.
- All interactive elements are real buttons or labeled inputs with visible
  focus styles; tab lists implement arrow/Home/End keyboard navigation.

## Module map

### types.ts

Mirrors the backend vocabulary: `ErrorDomain`, `ErrorSeverity`, `RetryPolicy`,
`FlagReason`, `TourStatus`, `Placement`, `CompletionRule`, `EmptySurface`,
`IllustrationKind`, `SkeletonKind`, `ReleaseSection`, `BudgetOutcome` and
`RegressionVerdict`, plus constants, `parseMember`, `isOneOf`, predicate
guards (`isErrorCode`, `isMachineKey`, `isRefKey`, `isSemanticVersion`),
`domainOfCode`, `severityRank`, `retryHint`, `flagReasonExplanation`,
`sectionHeading`, `requireText`, `requireKey`, `requireRefKey`, `requireInt`,
`ratio`, `clamp`, `titleCase`, `truncateText`, `uniqueStrings`,
`canonicalJson`, `fnv1a32`, `stableChecksum` and the `ValidationIssue`
helpers.

### errors.ts

`AppError` is the normalized error shape; `makeAppError` validates codes,
domains, severities and retry policies. `ErrorCatalog` registers entries
(refusing duplicates), looks them up, groups by domain/severity, searches,
validates and explains JS exceptions through `EXCEPTION_ERROR_CODES`
(`TypeError -> validation.invalid_type`, `TimeoutError -> network.timeout`,
...). `DEFAULT_ERRORS` mirrors the backend catalog, and `errorStatusHint`
suggests an HTTP status per domain.

### budgets.ts

`PerformanceBudget`, `Measurement`, `BudgetBaseline`, `BudgetComparison` and
`RegressionReport` mirror the backend. `evaluateBudget` classifies a sample as
`pass`/`warn`/`fail`, `compareToBaseline` classifies regressions against a
relative threshold, and `BudgetSuite` keeps a validated set with
`DEFAULT_BUDGETS`.

### onboarding.ts

`TourStep`, `Tour`, `TourProgress`, `TourSummary` and `DEFAULT_TOURS` mirror
the backend, including interaction-gated steps, skip/resume/reset semantics
and `validateTour` content checks. Progress functions are pure: they return
new objects and never mutate their inputs.

### surfaces.ts

`Illustration`, `EmptyAction`, `EmptyState`, `EmptyStateCatalog`,
`SkeletonBlock`, `SkeletonLayout` and `SkeletonLibrary` with the same shipped
defaults as the backend: ten empty states (one per surface) and five skeleton
layouts.

### notes.ts

`ReleaseLink` (https only), `ReleaseEntry`, `SectionNotes`, `ReleaseNotes`,
`DEFAULT_NOTES`, canonical markdown rendering (`renderMarkdown`), semantic
version parsing/comparison, sorting and `validateNotes`.

### flags.ts

`rolloutBucket` (FNV-1a over UTF-8, mod 100), `FlagDefinition`, `FlagSet`,
`evaluateFlag` with the same precedence and reasons as the backend,
`DEFAULT_FLAGS`, bucket distributions and rollout share helpers.

### state.ts

A zustand store (`useReleasePolishStore`) for the workspace: active tab,
selected tour and per-tour progress, error query/domain filters, flag subject
and manual overrides, empty-state catalog, status message and skeleton
library. Actions delegate to the pure modules; `resetStore` restores defaults
for tests. Selector helpers (`selectedTour`, `currentStatus`,
`effectiveEvaluation`, `evaluationsFor`, `filteredErrors`) keep components
declarative.

### api.ts

Transport-agnostic client for the loopback JSON API:
`RELEASE_ROUTES` (27 route names), `ReleaseRequest`/`ReleaseResponse`,
`Transport`, `ReleaseMeta`/`ReleaseEnvelope`, `ReleaseClientError`,
`ReleaseClient` with monotonic request ids (`rel-000001`) and one typed method
per route, plus `memoryTransport`, `okReply`, `failureReply`, `makeEnvelope`
and wire parsers. No network call is made unless a transport is supplied.

## Components

- `OnboardingTour` — accessible tour overlay (`role="dialog"`,
  `aria-modal`, labelled title/body, `progressbar` with `aria-valuenow`,
  Escape to skip, focus moved into the dialog). Renders completion and skipped
  states with resume/replay actions.
- `EmptyStateGallery` — `tablist` of surfaces with arrow/Home/End navigation,
  a `tabpanel` showing the contextual empty state, its illustration glyph and
  primary/secondary actions.
- `SkeletonPreview` — `role="status"` `aria-busy` placeholder stack with
  per-kind blocks and a caption; animation is disabled under
  `prefers-reduced-motion`.
- `ErrorCatalogBrowser` — labelled search and domain filter, severity badges,
  retryable chips, remediation text, an inline empty result with a clear
  action and a details summary of the first match.
- `FeatureFlagPanel` — labelled subject input, `role="switch"` toggles for
  manual overrides, bucket/rollout metadata and reason explanations.
- `ReleasePolishPanel` — tabbed workspace (`tablist` with arrow navigation)
  wiring the store to all of the above plus the markdown release-notes
  preview and a polite live status region.

## Styling

`release-polish.css` is the feature's own stylesheet. It consumes the v6
design tokens (`--v6-color-*`, `--v6-space-*`, `--v6-radius-*`) with safe
fallbacks, defines local `--rp-*` variables, provides `:focus-visible`
outlines, a reduced-motion block and a narrow-viewport layout.

## Usage

```tsx
import { ReleasePolishPanel } from "./features/v6-release-polish";

export function Workspace() {
  return <ReleasePolishPanel />;
}
```

Pure logic can be used without React:

```ts
import {
  defaultFlagSet,
  evaluateInSet,
  defaultEmptyCatalog,
} from "./features/v6-release-polish";

const flags = defaultFlagSet();
const evaluation = evaluateInSet(flags, "release.tour", "user-42");
const empty = defaultEmptyCatalog().require("notes");
```

## Testing

`frontend/scripts/v6-release-polish.test.ts` is a node:test suite covering
types, errors, budgets, onboarding, surfaces, notes, flags, the zustand store
and the API client (38 tests). It is registered through
`frontend/scripts/test-suites/v6-24.json`:

```json
["v6-release-polish.test.ts"]
```

Run it with the standard frontend gate:

```bash
cd frontend
npm run typecheck
npm test
```

To run only this suite while iterating:

```bash
./node_modules/esbuild/bin/esbuild scripts/v6-release-polish.test.ts \
  --bundle --platform=node --format=esm --target=node20 \
  --outfile=node_modules/.cache/v6-release-polish.mjs
node node_modules/.cache/v6-release-polish.mjs
```
