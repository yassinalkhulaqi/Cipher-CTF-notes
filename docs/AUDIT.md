# RedScribe Audit — Phase 1

**Date:** 2026-12-26
**Baseline:** `main` @ 28536fd (local; origin/main is fc19bbd). Working tree also contains an in-progress token/fonts refactor from the autonomous redesign session.
**Status:** Gates green on this tree at audit time — ruff check/format pass, mypy pass (749 files), pytest 13,767 passed, frontend prettier/typecheck pass, frontend tests 2,006 passed (66 suites), frontend build pass (after fixing a broken `tokens.css` import; see B-01).

---

## Evidence collected

- Real before screenshots (Playwright, real server + real bundled frontend, demo vault, reduced-motion): `docs/design/before/{dark,light}/{1280x800,1920x1080}/` — 9 screens × 2 themes × 2 sizes (home, note, palette, search, snippets, flag-intel, graph, timeline, settings) + one accidental `flags.png` duplicate to clean up.
- Broken old baseline screenshots (replaced as source of truth): `docs/design/screenshots/{dark,light}/{1280x800,1920x1080}/` contained empty/dimmed captures (home/engagements blank, note/search dimmed mid-transition) and non-existent `engagements`/`reports` screens. Kept only as historical artifact until final screenshots replace them.
- Browser console errors observed during capture (both themes): repeated `Error: <svg> attribute viewBox: Expected number, "0 0 1.779..."` (float-precision viewBox values during graph render) and `Failed to load resource: the server responded with a status of 400 (Bad Request)` on a resource request. See B-02/B-03.
- Code reachability audit (from `frontend/src/main.tsx`): the shipped app imports only `App.tsx` + `components/` + `hooks/` + `lib/` + `motion/` + `store/` + `styles/` + `theme/`. `frontend/src/app/routes.ts`, `frontend/src/app/RouterProvider.tsx`, `frontend/src/features/` (60+ feature folders), most of `frontend/src/ui/`, `frontend/src/layout/`, and `frontend/src/v3/` are NOT mounted by the app. `features/` is still exercised by 60 frontend test files (do not delete tests).

---

## 1. UX / visual problem list (from real baseline)

### Layout & information architecture
- **Too many competing surfaces.** The left sidebar mixes "Workspace views" (Dashboard, Flag intelligence, Vault graph, Recent activity, Snippet library) with a vault tree, filter, tags, footer actions (New folder, Trash, collapse) — several of these are power features that compete with the core note-taking loop.
- **No single obvious primary action.** "New note" exists, but the dashboard/home does not present one calm, dominant next step; the eye has to parse nav rows, counts, and tree controls.
- **Modal overload.** Modals exist for palette, search, snippets, settings, graph, dashboard, flag-intel, quick-capture, trash, tags, timeline, help, motion, properties, new-note/folder, confirm (15 modal kinds in `ModalHost.tsx`). This makes the product feel like a feature demo rather than a focused tool.
- **Command palette is present but not the clear front door** for advanced features; advanced surfaces are also exposed as sidebar rows.

### Visual design
- **Inconsistent visual language.** Tokens exist but many components still use raw values / legacy aliases; the prior half-finished refactor left `tokens.css` importing `../base.css` (broken build, fixed this audit) which signals token migration drift.
- **Motion is noisy / not purposeful.** `App.tsx` mounts `Aurora`, `CursorGlow`, and uses ripple/tilt/magnetic hover motion (`motion/ripple`, `motion/tilt`, `motion/useMagneticHover`) globally. This conflicts with "calm, dense, keyboard-first" and risks reduced-motion/accessibility issues.
- **Dark theme is default but visual hierarchy is muddy.** The baseline relies on translucent surfaces/glows; contrast and focus affordances need a deliberate AA pass per component.
- **Typography not fully settled.** The brief requires bundled UI + monospace fonts with no remote loading; fonts are now being bundled (SIL OFL) but the UI still needs to consistently apply `--font-ui`/`--font-mono` across editor, chrome, and code.

### Core loop friction (note capture / edit / preview)
- **Editor/preview/split is present** (`NoteWorkspace` has viewMode split/write/preview) but needs to feel instant and stable; scroll sync / preview rendering should be measured (Phase 4 perf budget).
- **Note workspace is dense with controls** (breadcrumbs, pin, save indicator, view toggles, inspector toggle, copy link/export/more, tags, title) — needs hierarchy so writing is primary.
- **Inspector/backlinks/properties are useful** but should be collapsible and secondary.

### Broken / empty / low-quality states
- **Old baseline screenshots were broken** (empty workspace / faded dashboard) — evidence the app can render into confusing transitional states; capture harness must wait for real content (fixed in new `scripts/screenshots.py`).
- **Empty states / first-run** need to be deliberate and calm (no dead-end blank panels).
- **Search modal shows a raw loading/error path**; needs consistent empty/loading/error styling.

### Accessibility / responsiveness
- Focus ring is standardized in tokens/base, but component-level focus visibility must be verified after redesign.
- Touch targets are partly addressed (`--touch-target: 44px` rule) but need verification on sidebar/icon controls.
- RTL (Arabic) + English must both work; token/type choices must not break RTL.

---

## 2. Feature-crowding decision

**Default surface (visible, one-click):**
- Vault sidebar tree (notes/folders) + filter
- Note editor with split preview (write / split / preview)
- Search (Ctrl/Cmd+K palette + full-text search)
- Tags (inline on note + filter)
- Note properties/inspector (collapsible right panel)
- Pin/favorite, save state, status bar
- Settings (theme, density, a few real prefs)

**Behind command palette / secondary menu (still reachable, not crowding nav):**
- Flag intelligence / flag extraction
- Snippets / template library
- Graph view
- Timeline / recent activity
- Quick capture
- Trash
- Export / copy link
- Keyboard help / motion settings
- Dashboard (home) remains reachable but should be calm, not feature-advertising

**Keep code, but do not mount as primary product surface unless wired deliberately:**
- `frontend/src/features/engagements`, `reporting`, `evidence`, `graph` (v6), `workbench`, and the rest of `features/` — not imported by `App.tsx` today; 60 test files depend on them. Treat as parked/experimental. Do NOT delete; do NOT expose half-wired routes.
- `frontend/src/app/routes.ts` + `RouterProvider.tsx` — unused; safe cleanup candidate only after confirming no tests/imports.

**Remove / demote (visual noise):**
- Aurora background, cursor glow, magnetic hover, ripple/tilt "premium" effects — remove from default shell (or gate behind reduced-motion-off AND a user setting) in favor of subtle, purposeful motion.
- Duplicated nav entries that open modals already reachable from the palette.

---

## 3. Bug / defect list

| ID | Severity | Area | Evidence | Status |
|---|---|---|---|---|
| B-01 | high | build/styles | `frontend/src/styles/tokens.css` imported `../base.css` (wrong path) so esbuild build failed. | **Fixed in working tree** (changed to `./base.css`); needs commit. |
| B-02 | medium | graph/modal | Console error during capture: `<svg> attribute viewBox: Expected number, "0 0 1.779..."` repeated (float precision). Source: `frontend/src/components/modals/GraphModal.tsx` uses raw float bounds for viewBox. | Open. |
| B-03 | medium | network/API | Console error during capture: `Failed to load resource: the server responded with a status of 400 (Bad Request)` on initial load/navigation. | Open (needs repro/isolation). |
| B-04 | medium | docs/screenshots | Old baseline screenshots under `docs/design/screenshots/` were broken/empty and included non-existent screens (`engagements`, `reports`). | **Partially fixed** (real captures in `docs/design/before/`); old screenshots must be replaced by final post-redesign captures. |
| B-05 | low | repo hygiene | `scripts/screenshots.py` produces `flags.png` name only in old captures; new script uses `flag-intel.png` but an old `flags.png` exists in before/ from an earlier capture variant. | Open (cleanup). |
| B-06 | low | dead code | `frontend/src/app/routes.ts` and `RouterProvider.tsx` are unused by the app. | Open (cleanup candidate). |
| B-07 | low | dead/parked code | `frontend/src/features/` (large) and parts of `ui/`/`layout/`/`v3/` not mounted; risk of confusion/stale styling. | Open (documented; do not break tests). |
| B-08 | low | motion/a11y | Aurora/CursorGlow/ripple/tilt/magnetic effects are always-on in shell; reduced-motion compliance needs verification. | Open (Phase 3/4). |
| B-09 | low | verify script | `scripts/verify_done.sh` hardcodes `# Tests: 13765 passed` and uses weak frontend threshold (`PASS_COUNT -ge 30`) instead of summing TAP `# pass` lines across suites. | Open (Phase 5). |
| B-10 | low | process hygiene | A stale `npm run build` esbuild service was left running (deadlocked, 0 CPU) during this session; killed manually. | Observed; no code change. |
| B-11 | info | tests | Flaky test `tests/v3_graph_workbench/test_large_timeline_layout_stays_fast` intentionally left untouched (per D-06). | Known. |
| B-12 | info | tooling | `gh` token invalid (401 Bad credentials); cannot open PRs automatically. SSH push works. | Blocked (D-01). |

## 4. Performance / scale notes (to measure in Phase 4)

- No real numbers recorded yet for startup, editor typing latency, preview render, or search latency.
- Phase 4 must measure and record before/after numbers and pass budgets with a 10,000-note vault.
- Bundled frontend assets currently ~206 KB CSS + ~366 KB JS (minified, per build output this session) — acceptable baseline; watch regressions.

## 5. Security / local-first notes

- App is local-first (`127.0.0.1` web UI, per-session bearer token injected into SPA). No remote fonts/assets after font bundling lands.
- PyInstaller spec (`packaging/pyinstaller/redscribe.spec`) bundles `src/redscribe/ui/web/static` recursively — bundled fonts under `static/fonts/` will be included once committed.
- CSP in `frontend/index.html` already allows `font-src 'self'` and blocks remote connects; compatible with bundled fonts.

## 6. Phase 2 branch cleanup (attempted; deletion blocked)

- Remote default branch: `origin/main`.
- Merged-into-`origin/main` remote branches classified for deletion: **111** (full list in `docs/BRANCHES.md`). Actual deletion **blocked** by server-side hook (`BLOCKED: only dev/* branches may be pushed`, rejects delete ref updates). No remote branches deleted.
- Remote branches NOT merged into `origin/main` (kept, need maintainer decision): `origin/dev/cd-release`, `origin/dev/cd-security`, `origin/dev/feat/rich-editor`, `origin/dev/feat/rich-editor-export` (open PR #11), `origin/dev/feat/rich-text` (open PR #12), `origin/dev/feat/ui-ux-polish`, `origin/dev/fix-branch-gates`, `origin/dev/repo-hygiene`, `origin/dev/v3-17-main-fixes`, `origin/dev/v6-app-wiring`.
- Local stale branches: `dev/v6-app-wiring` exists locally (unmerged to origin/main); not deleted automatically.

## 7. Next actions

1. Finish Phase 3 on stacked `dev/*` branches (tokens already in progress; migrate shell/dashboard/modals/editor one by one) with before/after screenshots per screen.
2. Fix B-02/B-03/B-08/B-09 during Phase 3/4.
3. Phase 4: real perf numbers (10k-note vault), repo cleanup, README/CHANGELOG, pre-release.
4. Phase 5: harden `scripts/verify_done.sh`, write `docs/FINAL_REPORT.md`, run verify, create `REDSCRIBE_DONE` only on exit 0.
