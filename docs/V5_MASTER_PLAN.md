# RedScribe v5 — Master Plan

**Status:** Approved for execution
**Owner:** RedScribe contributors
**Date:** 2026-12-01
**Supersedes (as the active program):** `docs/V4_MASTER_PLAN.md` (kept as history)
**Baseline (`V5_BASELINE`):** `3b1591fde311e73392a25e68241a0278d3d9b945` (tip of `main` at program start)
**Delivery model:** two independent delivery branches, each cut directly from `V5_BASELINE`.
**LOC contract:** every delivery branch adds **≥ 2,000 net lines** of countable code (`.py`, `.ts`, `.tsx`, `.css`) against `V5_BASELINE`.
**Planning document:** committed on `dev/v5-01-interface-kernel` (the interface foundation branch).

---

## 1. Why v5

V2 built the structures, V3 unified them into a workbench, V4 made the product
feel complete. V5 is the **interface generation**: it turns RedScribe from a
collection of capable panels into one coherent, keyboard-first, power-user
surface. The brief is deliberately qualitative — *"the best possible interface
design; something powerful"* — so this plan translates it into two concrete,
measurable slices:

1. **The system beneath the interface** — a design kernel that owns tokens,
   themes, density, motion, focus, localization, and a unified command surface.
2. **The surface itself** — a resizable multi-panel workbench with a virtualized
   data grid, an inspector, and a live activity timeline.

The two branches are independent by construction: they share no source files,
no registries, and no test manifests. Either can merge first.

## 2. Repository state at planning time

| Area | State |
| --- | --- |
| Backend | `src/redscribe/v2/*`, `v3/*`, `v4/*` feature packages plus legacy `domain/`, `services/`, `storage/` |
| Frontend | `frontend/src/features/*` (20+ slices), `ui/`, `motion/`, `styles/` |
| Python tests | `tests/` with 4,350 passing tests under `--import-mode=importlib` |
| Frontend tests | `node --test` bundles selected by `frontend/scripts/test-suites/*.json` |
| Tooling | `scripts/loc_gate.py`, `scripts/branch_report.py`, `scripts/smoke_web.py` |
| Design | `docs/DESIGN_SYSTEM.md`, `DESIGN_SYSTEM_V3.md`, `DESIGN_SYSTEM_V4.md`, `frontend/src/styles/tokens-v4.css` |

### Known baseline defects (recorded, not introduced by v5)

- `pytest` default import mode raises three `import file mismatch` collection
  errors (`tests/v4_blocks_pro/{test_api,test_service,test_types}.py` vs
  `tests/v4_report_designer/`). Verified workaround: `--import-mode=importlib`.
- `tests/v4_vault_security/test_api.py::test_namespace_discovery_registers_vault_security`
  fails because dynamic v4 namespace discovery picks up a `register()` from a
  different package. Workaround for v5 verification: run the suite excluding
  that single baseline failure, and confirm zero new failures.
- Python commands are therefore recorded verbatim in §8; the failures are
  captured as pre-existing and are **not** masked by weakening any test.

## 3. Non-negotiables

1. **Local-first.** No accounts, telemetry, remote fetches, or external assets.
2. **No code execution.** Commands, macros, and layouts are data, never `eval`/`exec`.
3. **Zero required runtime dependencies.** Core stays stock Python 3.10+.
4. **Strict gates.** ruff, format, mypy strict, pytest, frontend test, format
   check, typecheck, build, LOC gate. No skips, no weakened tests.
5. **Only `dev/*` is pushed.** Never push `main`; never force-push a shared branch.
6. **Additive by design.** No branch edits a shared generated file or another
   branch's manifest, registry, stylesheet, or doc.
7. **Depth over padding.** Every line earns its place: typed models, validated
   services, real tests, real UI.

## 4. Branch table

| Branch | Slug | Scope | LOC target | Frontend / UX / design deliverable | Depends on |
| --- | --- | --- | ---: | --- | ---: |
| B01 | `dev/v5-01-interface-kernel` | Design kernel: themes, tokens, density, motion, focus, keybindings, command registry, undoable state, v5 API envelope | 2,000 | `CommandSurface` palette, `ThemeProvider`, token engine, interface CSS, a11y/focus system, RTL + reduced-motion support | — |
| B02 | `dev/v5-02-workbench-surface` | Workbench: dock layout engine, panel/tab model, virtualized grid, inspector, activity timeline, snapshot persistence | 2,000 | `Workbench` shell, `DataGrid`, `Inspector`, `ActivityTimeline`, resizers, workbench CSS, focus/nav UX | — |

**Merge order.** Independent — integrate in numeric order (B01 first) purely for
release notes. Both branch tips are direct children of `V5_BASELINE`.

## 5. Design principles (shared philosophy, separate implementations)

1. **Keyboard first.** Every visible action has a command id, a keybinding, and
   a discoverable palette entry. The mouse is an option, never a requirement.
2. **Calm density.** Three densities with predictable row heights; focus mode
   removes chrome without removing context.
3. **One source of truth for tokens.** Colors, spacing, radii, elevation, and
   motion are generated values, not scattered literals.
4. **Visible focus, always.** `data-focus` states and a single focus-ring token;
   keyboard focus is never suppressed for aesthetics.
5. **Reduced motion is first-class.** `prefers-reduced-motion` zeroes durations
   in CSS and the motion policy exposes `full | subtle | off`.
6. **RTL by construction.** Logical properties and a document-level `dir`, never
   mirrored stylesheet forks.
7. **Deterministic layout.** Every layout computation is a pure function of
   (workspace model, viewport), so snapshots are reproducible and testable.

## 6. Branch briefs

### B01 — `dev/v5-01-interface-kernel`

- **Backend** `src/redscribe/v5/kernel/`: `types.py` (theme/density/motion/command
  models), `theme.py` (WCAG contrast, palette derivation, token resolution),
  `registry.py` (command/surface/theme registries with validation), `state.py`
  (undoable preference state with transactions), `service.py` (context-aware
  dispatch and capability gating), `api.py` (typed v5 envelope).
- **Frontend** `frontend/src/features/interface-kernel/`: `types.ts`, `tokens.ts`,
  `commands.ts`, `CommandSurface.tsx`, `ThemeProvider.tsx`, `api.ts`,
  `interface-kernel.css`.
- **Tests** `tests/v5_kernel/` (Python), `frontend/scripts/v5-interface-kernel.test.ts`.
- **Docs** `docs/V5_MASTER_PLAN.md`, `docs/V5_ARCHITECTURE.md`,
  `docs/DESIGN_SYSTEM_V5.md`, `docs/v5/interface-kernel.md`,
  `docs/V5_QUALITY_GATES.md`.

### B02 — `dev/v5-02-workbench-surface`

- **Backend** `src/redscribe/v5/workbench/`: `types.py` (panel/tab/grid/timeline
  models), `layout.py` (dock tree, constraints, deterministic sizing),
  `grid.py` (sorting, filtering, grouping, virtualization window),
  `activity.py` (event aggregation and cursors), `service.py` (workspace CRUD,
  snapshots), `api.py` (typed envelope facade).
- **Frontend** `frontend/src/features/workbench-surface/`: `types.ts`, `layout.ts`,
  `grid.ts`, `Workbench.tsx`, `DataGrid.tsx`, `Inspector.tsx`,
  `ActivityTimeline.tsx`, `api.ts`, `workbench-surface.css`.
- **Tests** `tests/v5_workbench/` (Python), `frontend/scripts/v5-workbench-surface.test.ts`.
- **Docs** `docs/V5_WORKBENCH_DESIGN.md`, `docs/v5/workbench-surface.md`.

## 7. Conflict-resistant seams

- **Python:** each branch owns `src/redscribe/v5/<slug>/`; neither edits a shared
  `__init__`. A v5 namespace initializer is **not** installed by either branch.
- **Frontend tests:** `frontend/scripts/test-suites/v5-01.json` and `v5-02.json`;
  `test.mjs` is never edited.
- **CSS:** each branch owns one feature stylesheet under its own feature folder;
  `styles/index.css` is never edited.
- **Docs:** each branch owns its docs; no branch edits another branch's file.

## 8. Quality gates

```bash
python3 -m ruff check .
python3 -m ruff format --check .
PYTHONPATH=src python3 -m mypy src
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib \
  --deselect tests/v4_vault_security/test_api.py::test_namespace_discovery_registers_vault_security
cd frontend && npm test
cd frontend && npm run format:check
cd frontend && npm run typecheck
cd frontend && npm run build
python3 scripts/loc_gate.py --baseline V5_BASELINE --min-net 2000 --min-test-loc 300
```

The frontend gates are fully green at baseline; the two Python adjustments above
are the exact, recorded workarounds for the documented baseline defects.

## 9. Delivery workflow

1. Worktrees `/tmp/opencode/v5wt/wt01` and `wt02`, branches cut from `V5_BASELINE`.
2. Build implementation + tests + docs; run every gate.
3. Commit only intended files; never stage `node_modules` or build output.
4. Push only `dev/v5-01-interface-kernel` and `dev/v5-02-workbench-surface`.

## 10. Acceptance

- Two branches, each ≥ 2,000 net countable lines against `V5_BASELINE`.
- All gates green (modulo the two recorded baseline exceptions).
- Final report: branch, commit, net LOC, tests, gate status.
