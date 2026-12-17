# RedScribe v6 — Timeline & activity (frontend)

This document describes the TypeScript/React half of the
`dev/v6-20-timeline-activity` branch. It owns
`frontend/src/features/v6-timeline-activity/`,
`frontend/scripts/v6-timeline-activity.test.ts` and the suite manifest
`frontend/scripts/test-suites/v6-20.json`.

## Design rules

- **Mirror the backend.** The same enums, limits, checksum discipline and
  deterministic ordering as `src/redscribe/v6/activity/`.
- **Pure logic first.** Filtering, paging, grouping, heatmap, digest,
  compaction and the local API are plain functions with no React dependency;
  the components only render their results.
- **No clock, no randomness.** Date math is integer civil-calendar arithmetic
  over ISO strings (`dayNumber`/`dateFromDayNumber`); request ids are
  monotonic inside a transport instance.
- **Strict TypeScript.** `tsc --noEmit` runs in the repository's strict mode
  with `noUnusedLocals` and `noUnusedParameters`.
- **Accessible UI.** Every control has a label, the heatmap is a keyboard
  navigable ARIA grid with roving tabindex, event rows are buttons with
  `aria-pressed`, and focus-visible styles are defined in the feature CSS.
- **Dependencies.** Only `react`, `react-dom`, `zustand` and `lucide-react`
  (already in `frontend/package.json`) are used.

## Module map

| File | Responsibility |
| --- | --- |
| `types.ts` | Enums (`ActivityKind`, `Severity`, `GroupField`), wire models, limits, parsers, filter/cursor factories, civil-date math, payload summaries, checksums, API envelope helpers and retention models. |
| `timeline.ts` | `sortEvents`, `filterEvents`, `pageEvents`, `pageAfter`, `pageBefore`, `detectGaps`, `replayStream`, `mergeStreams`, `eventBySequence`, `nextSequence`, `sequenceSet`. |
| `grouping.ts` | `groupEvents`, `groupTop`, `groupCountFor`, `topActors`, `countsByKind`, `countsBySeverity`, `subjectPrefixes`, `activityStats`. |
| `heatmap.ts` | `buildHeatmap`, `calendarWeeks`, `heatmapCell`, `heatmapDates`, `weekdayLabel`, `intensityLabel`, `busiestWeekday`. |
| `digest.ts` | `makeDigest`, `digestHighlights`, `renderDigestText`, `periodLabel`, `digestSeverity`, `digestDatesInRange`. |
| `compaction.ts` | `summarizeSegment`, `summaryVerifies`, `summaryCovers`, `mergeSummaries`, `compactEvents`, `summariesTotal`, `applyRetention`. |
| `state.ts` | Zustand store plus the pure `applyTimelineAction` reducer, selectors (`currentPage`, `groupedView`, `heatmapView`, `digestView`) and undo/redo history. |
| `api.ts` | Route constants, wire helpers, the pure `activityRoute` dispatcher, `createLocalTransport` and the typed `ActivityClient`. |
| `TimelineActivity.tsx` | Root section: demo stream, compaction, layout and store wiring. |
| `TimelineFilters.tsx` | Kind checkboxes, actor, minimum severity, subject prefix, payload search and reset. |
| `TimelineList.tsx` | Grouped event list with a group-by selector and selectable event buttons. |
| `ActivityHeatmap.tsx` | ARIA grid heatmap with roving tabindex and arrow-key navigation. |
| `DigestCard.tsx` | Counts, severity chips, top actors, highlights and an expandable text digest. |
| `CursorNav.tsx` | Previous/next cursor buttons, live status and page-size selector. |
| `timeline-activity.css` | Feature-scoped styles, heat levels, focus-visible outlines and a reduced-motion override. |

## State machine

`TimelineState` holds `events`, `summaries`, `filter`, `cursor`, `field`,
`selected`, `retention`, a `revision` counter and bounded `past`/`future`
snapshots. `applyTimelineAction` handles:

- `event/append`, `stream/replace`, `stream/merge`, `stream/compact`
- `filter/set` (invalid mid-typing values are kept raw), `filter/reset`
- `field/set`, `cursor/set`, `page/next`, `page/previous`, `event/select`
- `retention/set`
- `history/undo`, `history/redo`, `state/reset`

History is capped at `MAX_HISTORY` (50) snapshots. `page/next` and
`page/previous` are no-ops at the ends of the stream.

## Local API

`activityRoute(events, route, payload)` returns
`{ status, data, error, perPage, total }` for the same 18 dotted routes as the
Python facade. `createLocalTransport(getEvents)` wraps it in a `Transport`
that produces full envelopes with snake_case metadata and monotonic request
ids. `ActivityClient` exposes typed methods (`health`, `append`, `page`,
`digest`, `group`, `heatmap`, `gaps`, `replay`, `merge`, `compact`,
`retention`, `stats`, `subjects`, `validate`, `snapshot`, `restore`) and
`responseData`/`responseError` unwrap replies.

## Component usage

```tsx
import { TimelineActivity } from "./features/v6-timeline-activity/TimelineActivity";

export function ActivityPanel() {
  return <TimelineActivity />;
}
```

The root renders the filters, cursor navigation, grouped list, digest card and
heatmap. "Load demo stream" seeds eight deterministic events; "Compact stream"
folds old events into summaries while keeping the total count.

## Testing

The node:test suite covers the pure modules only (no DOM):

```bash
cd frontend
npm run typecheck
npm test
```

`frontend/scripts/test-suites/v6-20.json` registers
`v6-timeline-activity.test.ts` with the repository test runner.
