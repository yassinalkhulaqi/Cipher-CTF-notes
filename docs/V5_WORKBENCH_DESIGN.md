# RedScribe v5 Workbench Design

**Feature:** `dev/v5-02-workbench-surface`
**Stylesheet:** `frontend/src/features/workbench-surface/workbench-surface.css`
**Backend:** `src/redscribe/v5/workbench/`

## 1. Intent

One surface that makes a security researcher fast: a navigation rail, three
dock edges, a tabbed center, a virtualized data grid, a detail inspector, and a
live activity timeline. Every region is a pure value in the backend and a
controlled component in the frontend. Nothing is hidden in widget state except
ephemeral scroll offsets.

## 2. Grid geometry

```
┌────┬──────────────────────────────────────────────────────┐
│    │ WORKBENCH            r12 · editor · 3 tabs       Save│ header
│ R  ├──────┬──────────────────────────────┬────────────────┤
│ A  │      │ file ✎  graph ◆          ×  │                │ tabs
│ I  │ NAV  ├──────────────────────────────┤   INSPECTOR    │
│ L  │      │  center panels               │   fields       │
│    │      │                              │                │
│    ├──────┴──────────────────────────────┴────────────────┤
│    │ ACTIVITY  info 3  success 2  error 1                 │ bottom
├────┴──────────────────────────────────────────────────────┤
│ 0 unsaved · layout valid · left · center · right · bottom  │ status
└──────────────────────────────────────────────────────────┘
```

Edge widths are clamped to 80–640px and the center is guaranteed a minimum by
`computeColumns`. `fitLayout` clamps all edges to one third of the viewport so a
small window never collapses the work area.

## 3. Interaction contract

- The rail toggles panels; pinned panels cannot be lost silently.
- Drag separators resize edges. The pointer session is pure data
  (`ResizeSession`) and `beginResize` is a pure function.
- `focusMode` removes header, status, and all docks, leaving the active center
  panel. Toggling back restores the exact same layout value.
- Tabs are deduplicated by resource; an open resource is never duplicated.
- Grid rows are virtualized: only `[first, last)` render, computed from scroll
  offset, viewport height, row height, and an overscan of four rows.
- Sensitive inspector values are masked until explicitly revealed.

## 4. Layout determinism

`DockLayout` is immutable. `togglePanel`, `movePanel`, `resizeEdge`, and
`activatePanel` all return new values. `layoutSignature` is a stable hash used
by workspace snapshots; `WorkspaceService.load_workspace` refuses a snapshot
whose checksum does not match, and refuses layouts that fail validation.

## 5. Accessibility

- Resizers are `role="separator"` with labels.
- Tab buttons carry `aria-selected`; rail buttons carry `aria-pressed`.
- Status and timeline counts live in `aria-live` regions.
- Selection is marked with an inset bar and `is-selected`, not color alone.
- Logical properties and `[dir="rtl"]` rules mirror the rail and inset bars.
- `prefers-reduced-motion` and `data-v5-motion` both disable transitions.

## 6. Independence from branch 01

This branch does not import `interface-kernel`. It consumes `--v5-*` custom
properties with local fallbacks, so it renders correctly before, after, or
without the interface-kernel branch. Its test manifest is `v5-02.json`; its
Python package is `redscribe.v5.workbench`.
