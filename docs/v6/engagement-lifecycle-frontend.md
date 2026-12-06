# v6 Engagement Lifecycle Frontend

The frontend half of v6 engagement-lifecycle lives at
`frontend/src/features/v6-engagement-lifecycle/`. It is self-contained: it
imports the shared v5 token vocabulary, does not import the Python backend,
and performs no network access. The local API transport is an in-memory
store that answers typed envelopes synchronously through a promise.

## Modules

| Module | Responsibility |
| --- | --- |
| `types.ts` | String enums, immutable domain models, coercion, normalization, serialization, digests, and query evaluation |
| `format.ts` | Tick, progress, count, scope, objective, milestone, activity, and board presentation helpers |
| `state.ts` | Immutable `BoardState`, filters, grouping, selection, detail pane, scope draft, notices, reducer, undo/redo, and selectors |
| `api.ts` | Typed `{data, meta}` / `{error, meta}` envelopes, etags, memory transport, and `LocalEngagementClient` |
| `components.tsx` | Accessible cards, board columns, chips, scope editor, objective list, milestone rail, timeline, tabs, filters, dialog, and status bar |
| `EngagementSurface.tsx` | Full shell: header, toolbar, filter bar, board, split detail view, dialogs, keyboard shortcuts, and status bar |
| `engagement.css` | Scoped `--v6-*` tokens built on `--v5-*`, light/dark themes, density, RTL, reduced motion, and every emitted class |

## Domain contract

Enums mirror the backend values: `EngagementKind`, `EngagementState`,
`ScopeKind`, `ObjectiveStatus`, `MilestoneState`, and `Priority`. Every model
is a readonly interface built through a factory that trims text, normalizes
tags and owners, clamps ticks, and resolves enums from stored values. Each
model has explicit `toJson`/`fromJson` functions using snake_case wire keys,
so an engagement can cross the API boundary and come back unchanged.

`EngagementDigest` summarizes scope, objectives, milestones, findings,
evidence, reports, activity, transitions, progress, risk, and readiness.
`EngagementQuery` carries search text, state/kind/priority/tag/owner filters,
sort key, direction, page, page size, and an archive flag.

## Board state

`BoardState` holds engagements, a selected id, the query, grouping, the
detail pane tab and visibility, a scope draft, dialog target, notices, a
current tick, and undo/redo stacks. All mutations go through `reduceBoard`,
which snapshots the previous board into `past` and clears `future`; `undo`
and `redo` swap between those stacks. Selectors derive visible and grouped
engagements, column contents, facets, counts, metrics, selection neighbors,
and activity feeds without mutating state.

## API

`LocalEngagementClient` sends `ApiRequest` objects to an `ApiTransport`. The
default `createMemoryTransport` keeps engagements in a `MemoryStore`, assigns
monotonic ticks and request ids, evaluates transition guards, and returns
typed envelopes with weak etags. Methods cover `list`, `get`, `create`,
`update`, `transition`, `scope`, `objectives`, `milestones`, `activity`,
`digest`, and `query`. Failures become `LocalEngagementClientError` with a
code, message, details, and request id.

## Accessibility

Cards expose `role="option"`, `aria-selected`, a descriptive label, and
Enter/Space/shift-arrow handling. Board columns are labelled listboxes. Tabs
use `role="tablist"` with roving focus and Home/End/arrow keys. The scope
editor uses fieldsets, legends, labels, and an `aria-live` error region. The
dialog is modal, traps Tab, closes on Escape, and restores focus to the
trigger. The status bar is a polite live region.

## Styling

Every visual state is expressed in CSS: chip tones, selected cards, focus
rings, column accents, progress meters, timeline markers, dialog motion,
compact density, narrow layouts, right-to-left mirrors, and a reduced-motion
override. Tokens are namespaced as `--v6-*` and fall back to `--v5-*`
variables with concrete defaults.

## Verification

```sh
cd frontend
npm run format
npm test
npm run format:check
npm run typecheck
npm run build
```

The node:test suite at `scripts/v6-engagement-lifecycle.test.ts` is registered
by `scripts/test-suites/v6-03.json`. It covers enums and models, formatting,
the reducer and selectors, scope validation, transitions, the typed API and
memory transport, component helpers, and surface helpers.
