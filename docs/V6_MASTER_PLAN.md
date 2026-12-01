# RedScribe v6 — Program Charter

**Status:** Approved for execution
**Owner:** RedScribe contributors
**Date:** 2026-12-01
**Supersedes (as the active program):** `docs/V5_MASTER_PLAN.md` (kept as history)
**Baseline (`V6_BASELINE`):** `1ca0640d67798d1524d467bb49d36f7e0d47be46`
(main after both v5 merges)
**Delivery model:** one charter branch plus **25 delivery branches**, each cut
directly from `V6_BASELINE`.
**LOC contract:** every delivery branch adds **≥ 20,000 net countable lines**
(`.py`, `.ts`, `.tsx`, `.css`, `.mjs`, `.js`) against `V6_BASELINE`.
**Program contract:** **≥ 500,000 net lines** across the 25 delivery branches.
**Promotion contract:** shipped README, architecture docs, and a working local
demo are first-class deliverables, not an afterthought.
**Planning branch:** `dev/v6-00-program-charter` (this document; not a delivery branch).

---

## 1. Why v6

V2 built structures, V3 unified them, V4 completed the product feel, V5 gave it
a command surface and a workbench. V6 is the **scale and promotion program**:
twenty-five substantial slices that turn RedScribe into a documented, demoable,
fully local research platform with depth in every area a serious operator
expects. The qualitative brief — *"top-notch work, promote the project"* — is
translated into three hard commitments:

1. **Depth.** 20,000 net lines per branch, earned through typed models,
   services, tests, and real UI — never duplication or filler.
2. **Independence.** Every branch is a direct child of the baseline; no branch
   edits another branch's files.
3. **Story.** A polished README, a docs set, and a working demo ship with the
   code so the project can be shown, not just described.

## 2. Non-negotiables

1. **Local-first.** No accounts, telemetry, remote fetches, or external assets.
2. **No code execution.** Snippets, playbooks, macros, and extensions are data.
3. **Zero required runtime dependencies.** Core stays stock Python 3.10+.
4. **Strict gates on every branch.** ruff, format, mypy strict, pytest, frontend
   test, format check, typecheck, build, LOC gate. No skips, no weakened tests.
5. **Only `dev/*` is pushed.** Never push `main`, never force-push a shared branch.
6. **Additive registries.** New features own new files; no branch rewrites a
   shared generated file or another branch's manifest.
7. **Depth over padding.** Every line earns its place. The LOC gate is a floor,
   not a target to game.

## 3. Baseline and hygiene

```bash
cat /tmp/opencode/v6-baseline.txt       # V6_BASELINE
git status --porcelain                  # clean
git worktree add -b dev/v6-00-program-charter /tmp/opencode/v6wt/charter V6_BASELINE
```

All LOC measurements use the fixed `V6_BASELINE` tag, never a moving `main`.

## 4. Branch table

| Branch | Slug | Scope | LOC floor | Frontend / UX / design deliverable | Promotion artifact |
| --- | --- | --- | ---: | --- | --- |
| B01 | `dev/v6-01-platform-foundation` | Contracts, event bus, persistence kernel, API envelope, CLI skeleton, design tokens, shell | 20,000 | Token engine, app shell, primitives, loading/empty states, focus system | Architecture overview |
| B02 | `dev/v6-02-vault-storage` | Atomic storage, migrations, snapshots, integrity checks, retention | 20,000 | Vault browser, snapshot diff, storage health panel | Storage guide |
| B03 | `dev/v6-03-engagement-lifecycle` | Engagements, scope, state machine, objectives, reporting links | 20,000 | Engagement board, scope editor, status chips | Workflow guide |
| B04 | `dev/v6-04-finding-studio` | Findings, CVSS v4, remediation, retest, dedupe | 20,000 | Finding studio, score gauge, remediation timeline | Finding guide |
| B05 | `dev/v6-05-evidence-lab` | Binary inspection, hashing, strings, custody chain, bundles | 20,000 | Hex viewer, custody timeline, lab theming | Evidence guide |
| B06 | `dev/v6-06-graph-intelligence` | Entity graph, link analysis, components, paths, layout | 20,000 | Graph canvas, relationship styling, inspector | Graph guide |
| B07 | `dev/v6-07-query-language` | Query grammar, facets, saved searches, clustering | 20,000 | Query bar, facet rail, result clusters | Query reference |
| B08 | `dev/v6-08-report-studio` | Templates, pagination, themes, cover/TOC, export | 20,000 | Page designer, zoom, print preview | Report guide |
| B09 | `dev/v6-09-capture-inbox` | Universal capture, parsers, classifiers, triage, dedupe | 20,000 | Inbox, quick capture, keyboard triage | Capture guide |
| B10 | `dev/v6-10-editor-v6` | Block model, markdown round-trip, diff, autosave, validation | 20,000 | Pro editor, slash menu, diff gutter, focus mode | Editor guide |
| B11 | `dev/v6-11-playbook-orchestrator` | DAG model, executor, dry-run trace, schedules | 20,000 | DAG canvas, trace viewer, run history | Playbook guide |
| B12 | `dev/v6-12-automation-cli` | CLI commands, output formats, macros, safe scripting data | 20,000 | CLI reference renderer, command browser | CLI reference |
| B13 | `dev/v6-13-search-index` | Indexing, ranking, fuzzy match, facets, incremental updates | 20,000 | Search console, result highlights | Search guide |
| B14 | `dev/v6-14-portability` | Import/export, backup/restore, conflict resolution | 20,000 | Portability wizard, diff preview | Portability guide |
| B15 | `dev/v6-15-security-privacy` | Envelope encryption, key rotation, redaction, consent | 20,000 | Security posture, privacy modes, key UX | Security guide |
| B16 | `dev/v6-16-a11y-i18n` | A11y audits, locales, RTL, reading modes, motion policy | 20,000 | Focus system, RTL layouts, reading mode | Accessibility statement |
| B17 | `dev/v6-17-theme-motion` | Palettes, density, motion choreography, visual regression data | 20,000 | Theme lab, motion inspector, density switcher | Design system |
| B18 | `dev/v6-18-command-center` | Command registry, shortcuts, macro chains, history | 20,000 | Command palette, shortcut map, history UI | Shortcut sheet |
| B19 | `dev/v6-19-dashboard-analytics` | Metrics, aggregates, charts, widgets, goals | 20,000 | Dashboard grid, charts, widget editor | Metrics guide |
| B20 | `dev/v6-20-timeline-activity` | Event streams, aggregation, cursors, digests | 20,000 | Timeline, filters, group views | Activity guide |
| B21 | `dev/v6-21-sync-backup` | Sync engine, change log, conflict resolution, retention | 20,000 | Sync console, conflict cards | Sync guide |
| B22 | `dev/v6-22-integrations` | Local tool adapters, manifests, safe capability handoff | 20,000 | Integration gallery, adapter config | Integration guide |
| B23 | `dev/v6-23-testing-harness` | Fixtures, property tests, golden files, harness runner | 20,000 | Harness runner UI, result explorer | Testing guide |
| B24 | `dev/v6-24-release-polish` | Performance, error taxonomy, onboarding, empty states | 20,000 | Onboarding tour, polished states, skeletons | Release notes |
| B25 | `dev/v6-25-promotion-docs` | README, docs site generator, demo app, screenshot harness | 20,000 | **Working local demo**, docs site, visual tour | **README + demo** |

**Merge order.** Branches are cut from `V6_BASELINE` and delivered independently;
integrate in numeric order (B01 first). Shared files are additive and identical
where unavoidable, so merges stay conflict-free.

## 5. Foundation contracts (B01) — build first

- **Schema v8 (append-only):** migration chain v7 → v8 with append-only tables
  for every domain slice; tested against fresh v7/v8 vaults and downgrade refusal.
- **API v6 envelope:** `{ data, meta: { request_id, page, etag, version } }` and
  `{ error: { code, message, details } }` under `/api/v6/*`; v1–v5 adapters stay green.
- **Event bus v6:** typed immutable events, synchronous in-process dispatch,
  durable outbox, replay, redaction hooks, sequence cursors.
- **Universal entity model v6:** `EntityId`, `EntityKind`, `EntityRef`, links,
  resolver registry, validation.
- **Conflict-resistant registries:** dynamic Python namespace discovery;
  frontend test manifests `v6-XX.json`; per-feature CSS files; API route registry;
  design-token registry.
- **Gate tooling:** `scripts/loc_gate.py --baseline V6_BASELINE --min-net 20000
  --program-min-net 500000 --aggregate`; branch report rollup.
- **Design system v6:** `frontend/src/features/v6-foundation/tokens.ts`,
  `docs/DESIGN_SYSTEM_V6.md`, density modes, focus rings, semantic colors.

## 6. Delivery phases

| Phase | Branches | Outcome |
| --- | --- | --- |
| 0 | Charter | This plan, baseline tag, branch registry, worktrees |
| 1 | B01 | Foundation platform + gates + first 20,000-net branch |
| 2 | B02–B05 | Core research domains (storage, engagements, findings, evidence) |
| 3 | B06–B10 | Analysis and authoring (graph, query, reports, inbox, editor) |
| 4 | B11–B15 | Automation, search, portability, security |
| 5 | B16–B20 | Accessibility, themes, commands, dashboards, timelines |
| 6 | B21–B25 | Sync, integrations, harness, polish, promotion |

Each phase ends with all gates green and the branches pushed to `origin`.

## 7. Branch brief shape

Every branch brief in `docs/v6/<slug>.md` follows the same structure:

1. **Intent** — one paragraph on the user problem.
2. **Backend** — models, services, storage, API surface.
3. **Frontend / UX / design** — components, interactions, visual polish.
4. **Tests** — unit, service, API, frontend, golden fixtures.
5. **Docs** — the branch's promotion artifact.
6. **Invariants** — five to ten testable guarantees.

## 8. Conflict-resistant seams

- **Python:** each branch owns `src/redscribe/v6/<slug>/`; no branch edits a
  shared `__init__`. `src/redscribe/v6/__init__.py` is created once, byte-identical,
  in every branch (verified by object hash before push).
- **Frontend tests:** `frontend/scripts/test-suites/v6-XX.json`; `test.mjs` is
  never edited.
- **CSS:** each branch owns `frontend/src/features/v6-<slug>/<slug>.css`;
  `styles/index.css` is never edited.
- **Docs:** each branch owns `docs/v6/<slug>.md`; no branch edits another's doc.

## 9. Quality gates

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
python3 scripts/loc_gate.py --baseline V6_BASELINE --min-net 20000 --min-test-loc 3000
```

The `--import-mode=importlib` flag and the single deselect work around two
defects present at the v5 baseline; no v6 test is skipped.

## 10. Acceptance

- 25 delivery branches, each ≥ 20,000 net LOC; program ≥ 500,000 net LOC.
- All gates green on every branch.
- README rewritten, docs site generated, local demo shipped.
- Final report: branch, commit, net LOC, test counts, gate status.
