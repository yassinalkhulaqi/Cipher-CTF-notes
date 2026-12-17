# RedScribe v6 — Sync & backup frontend

This document describes the TypeScript half of the `dev/v6-21-sync-backup`
branch. It owns `frontend/src/features/v6-sync-backup/`,
`frontend/scripts/v6-sync-backup.test.ts` and the suite manifest
`frontend/scripts/test-suites/v6-21.json`. It uses only the dependencies
already declared by `frontend/package.json` (react, react-dom, zustand,
lucide-react).

## Design rules

- **No wall-clock time.** Ordering uses Lamport clocks and per-replica
  sequences exactly like the backend; nothing renders "5 minutes ago".
- **Validated at the boundary.** Wire payloads are parsed once into camel-case
  structures; the rest of the feature never handles raw `unknown` fields.
- **Pure logic first.** Vectors, merge previews and the console reducer are
  framework-free functions covered by node:test; React only renders them.
- **Controlled components.** Every component receives state and callbacks, so
  it is renderable in isolation and in the shell. `SyncConsolePanel` is the
  single store-connected wrapper.
- **Accessible by construction.** Native buttons and radios, labelled fields,
  `aria-pressed` selection, `aria-live` previews, scoped table headers and
  visible focus rings.

## Modules

| Module | Responsibility |
| --- | --- |
| `types.ts` | Enums, constants, wire interfaces, parsers, canonical JSON, FNV checksum, envelope guards. |
| `vectors.ts` | Version-vector normalization, comparison, merge, increment, gaps, distance, labels. |
| `merge.ts` | `headsOf`, `commonAncestor`, `changedFields`, `overlappingFields`, `fieldMerge`, `renamedEntityId`, `previewResolution`, `mergedRevision`. |
| `state.ts` | `SyncConsoleCore`, `SyncConsoleAction`, pure `applySyncAction`, zustand store factory and selectors. |
| `api.ts` | `SyncClient` over an injected transport, `SyncClientError`, URL/query helpers, wire adapters. |
| `ReplicaList.tsx` | Replica switcher with vector, pending and conflict badges; ArrowUp/ArrowDown navigation. |
| `PendingChanges.tsx` | Change table with caption, scoped headers and optional inspect action. |
| `ConflictCard.tsx` | Conflict fieldset with strategy radios, head list and live merge preview. |
| `BackupHistory.tsx` | Checkpoint timeline with digests and restore buttons. |
| `SyncConsole.tsx` | Layout combining the panels, replica facts, plan and report. |
| `SyncConsolePanel.tsx` | Wires a `SyncConsoleStore` into `SyncConsole` and forwards side effects. |
| `sync-backup.css` | Scoped `.sb-*` styles built on the shared v6 custom properties. |

## State

`SyncConsoleCore` is a readonly record: replicas, changes, conflicts,
checkpoints, plan, report, selected replica/conflict, strategy, status, error
and a revision counter. `applySyncAction` handles:

- `replicas/loaded` — sorts by id and keeps a valid selection;
- `changes/loaded` — sorts by `(lamport, replica, sequence)`;
- `conflicts/loaded` — sorts by conflict id and selects the first open one;
- `checkpoints/loaded`, `plan/loaded`, `report/loaded`;
- `replica/select`, `conflict/select`, `strategy/set`;
- `status/loading`, `status/ready`, `status/error`;
- `console/reset` (keeps the loaded replica list).

Selectors derive everything the UI needs: `selectSelectedReplica`,
`selectOpenConflicts`, `selectSelectedConflict`, `selectPendingChanges`
(sequence beyond the replica frontier), `selectConflictPreview`,
`selectBackupTimeline`, `selectHasPending` and `selectDivergedReplicas`.

`createSyncConsoleStore()` wraps the reducer in a zustand vanilla store, and
`SyncConsolePanel` reads it with `useStore(store, selector)`.

## Merge previews

`previewResolution(entityId, changes, strategy, taken)` mirrors the backend:

- heads are the maximal changes, ties broken on the total order;
- `keep_both` keeps the greatest updater at the original id and renames other
  updates as `entity--replica` (then `-2`, `-3`, ... on collision);
- `field_merge` merges against the common ancestor and reports overlapping
  fields as unresolved;
- `manual` keeps every head attached and the conflict open;
- the result is `resolves: true` only when the strategy is not manual and no
  field stays unresolved.

## API client

```ts
import { SyncClient, SyncClientError } from "./features/v6-sync-backup/api";

const client = new SyncClient({ transport: (request) => fetch(request) });
const replicas = await client.replicas();
const plan = await client.plan(replicas[0].replica);
await client.pull(plan.replica);
const relation = await client.compare("laptop", "server");
```

`transport` is any `(request: Request) => Promise<Response>` function, which
keeps the client usable over loopback HTTP, IPC or a test stub. Failures throw
`SyncClientError` with the API `code`, HTTP `status` and `details`;
`describeClientError` renders them for a toast or alert.

## Accessibility notes

- The replica list uses toggle buttons (`aria-pressed`) inside a labelled
  section; arrow keys move the selection.
- Strategy choices are native radios in a fieldset with a legend, so arrow-key
  navigation and group semantics are browser-provided.
- The merge preview lives in `aria-live="polite"` with `aria-atomic`, so a
  strategy change is announced without moving focus.
- Tables have a caption and `scope` on every header; status colours are always
  paired with the words `open`/`resolved`.
- All interactive elements share a visible `:focus-visible` outline, and the
  layout collapses to one column below 640px. Reduced-motion users get no
  transitions.

## Testing

`frontend/scripts/v6-sync-backup.test.ts` is registered through
`frontend/scripts/test-suites/v6-21.json`. It covers vector algebra, wire
parsers, merge previews (including permutation independence), the reducer and
selectors, the zustand store, and the API client against a stub transport.

```bash
cd frontend
npm run typecheck
npm test
```
