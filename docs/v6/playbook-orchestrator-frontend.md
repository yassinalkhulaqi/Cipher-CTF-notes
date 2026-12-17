# RedScribe v6 — Playbook orchestrator (frontend)

This document covers the React/TypeScript half of
`dev/v6-11-playbook-orchestrator`, owning
`frontend/src/features/v6-playbook-orchestrator/` and
`frontend/scripts/v6-playbook-orchestrator.test.ts` (registered through
`frontend/scripts/test-suites/v6-11.json`).

## What it is

A workbench for inspecting and simulating playbooks:

- a **DAG canvas** that renders the dependency graph as a deterministic layered
  SVG with keyboard navigation;
- a **trace viewer** that lists per-step statuses, resolved inputs, simulated
  outputs and tick costs;
- a **run history** list of monotonic run records;
- a **step inspector** for the selected node's contract and last trace.

All state transitions live in a pure reducer (`applyOrchestratorAction`) that is
wrapped by a zustand vanilla store. Components subscribe through `useStore`, so
the same reducer is directly testable under `node:test` without React.

## Module map

| Module | Responsibility |
| --- | --- |
| `types.ts` | Mirrored domain types, enum parsing, model builders, wire codecs (camelCase ⇄ snake_case), canonical JSON and checksums. |
| `dag.ts` | Dependency index, stable topological order, parallel levels, normalized cycles, reachability, longest chain, graph validation. |
| `expression.ts` | `{{ name }}` template rendering plus a condition lexer/linter (balance, dangling operators, unknown names). Evaluation stays on the backend. |
| `layout.ts` | Deterministic layered coordinates, edge endpoints, level helpers, keyboard order (`nextNodeId`), layout checksum. |
| `trace.ts` | Counts, progress, filtering, summaries, run comparison, timeline and history aggregates. |
| `state.ts` | `OrchestratorCore`, `OrchestratorAction`, pure reducer, zustand store factory and selectors. |
| `api.ts` | Envelope/error types, metadata codecs, `PlaybookClient` over an injectable transport with per-route ETag caching. |
| `PlaybookCanvas.tsx` | Accessible SVG graph: focusable nodes, arrow/Home/End keys, `aria-pressed`, status via `data-status`. |
| `TraceViewer.tsx` | Filterable trace list with a progress bar and expandable input/output details. |
| `RunHistory.tsx` | Run list with status badges, tick counts and aggregate counters. |
| `StepInspector.tsx` | Selected step facts, inputs, step variables, trace and validation issues. |
| `PlaybookWorkbench.tsx` | Accessible tab shell composing canvas, inspector, trace and history. |
| `playbook-orchestrator.css` | Feature-scoped styles (prefix `po-`) using v6 design tokens with fallbacks. |

## Invariants

1. **Determinism.** The DAG order is lexicographic among ready steps; the layout
   is a pure function of the graph, direction and fixed spacing; checksums use
   canonical JSON. No `Date.now()` or `Math.random()` is used.
2. **Accessibility.** Every canvas node is a `role="button"` with `tabIndex`,
   `aria-pressed` and an `aria-label`; the tab list implements
   Arrow/Home/End; filtering uses `aria-pressed`; the progress bar exposes
   `aria-valuenow`; focus-visible styles are defined for every control.
3. **Single source of truth.** Components never mutate state directly; they
   dispatch actions and read through selectors.
4. **Strict wire decoding.** Envelope payloads are validated before use and
   client errors carry the backend's structured `code`, `status` and `details`.
5. **No extra dependencies.** Only `react`, `react-dom`, `zustand` and
   `lucide-react` (already in `package.json`) are available; tests use
   `node:test` and `node:assert`.

## Usage

```tsx
import { useMemo } from "react";
import { useStore } from "zustand";

import {
  PlaybookWorkbench,
  createOrchestratorStore,
  makePlaybook,
  makeStep,
} from "./features/v6-playbook-orchestrator";

const playbook = makePlaybook({
  id: "triage",
  title: "Triage",
  steps: [
    makeStep({ id: "scout", outputs: ["hosts"] }),
    makeStep({ id: "scan", dependsOn: ["scout"] }),
  ],
});

export function PlaybookScreen(): JSX.Element {
  const store = useMemo(() => createOrchestratorStore(playbook), [playbook]);
  return <PlaybookWorkbench store={store} />;
}
```

Driving a run through the client:

```ts
const client = new PlaybookClient({ transport: fetch });
const record = await client.run("triage", { threshold: 2 });
console.log(record.trace?.ticks);
```

## Testing

The suite is pure logic (types, DAG, expression linting, layout, trace, state
reducer/store, API codecs and client caching) and is bundled by the existing
`scripts/test.mjs` harness:

```bash
cd frontend
npm run typecheck
npm test
```
