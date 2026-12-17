<div align="center">

# RedScribe

**A local-first security research notebook for CTFs, pentests, and offensive-security work.**

One SQLite vault. No accounts. No telemetry. No network calls.

</div>

![RedScribe editor with the tree, Markdown source, and live preview](docs/demo.png)

RedScribe is a desktop notes app with a CherryTree-style tree, a focused Markdown
editor, live preview, full-text search, CTF flag tracking, target metadata, and a
searchable library of offensive-security command snippets. The default frontend is
**Aurora**, a bundled React interface served locally by Python and opened in a
native webview or browser.

Everything stays on your machine: the Python core has zero required runtime
dependencies, the frontend is pre-bundled, and the app makes no outbound requests.
The v6 program added 25 feature slices on top of the earlier v2-v5 trains, covering
engagements, findings, evidence, reporting, graph analysis, automation, search,
portability, security, accessibility, design, sync, integrations, testing, and
release polish.

## Table of contents

- [Why RedScribe](#why-redscribe)
- [Highlights](#highlights)
- [Install](#install)
- [Quick start](#quick-start)
- [Shortcuts](#shortcuts)
- [The v6 program](#the-v6-program)
- [Architecture](#architecture)
- [Development](#development)
- [Quality](#quality)
- [Project layout](#project-layout)
- [FAQ](#faq)
- [Documentation](#documentation)
- [Authorized use only](#authorized-use-only)
- [License](#license)

## Why RedScribe

Most note-taking tools either trust your data to a cloud service or force you to
assemble a workflow out of unrelated apps. RedScribe is built for the way security
research actually happens:

- **Everything stays local.** Your entire vault is a single SQLite file you can
  back up, sync, or move. The app ships with no external assets and makes no
  outbound requests.
- **Notes understand the domain.** A note can carry a target, a status, a
  difficulty, tags, and a captured flag. Templates cover CTF challenges, host
  recon, web assessments, findings, and engagement logs.
- **Reference material is built in.** Over 70 commands for recon, web, Active
  Directory, credentials, shells, privesc, pivoting, and CTF tooling are
  searchable straight from the quick switch.
- **It grows with a program.** The v2-v6 delivery trains add first-class
  engagements, findings, evidence, automation, reporting, graph analysis, a
  security vault, accessibility, a design system, sync, integrations, and a
  self-testing harness without breaking the offline core.

## Highlights

### Capture & organize

- Hierarchical folders and notes, drag-and-drop organizing, and auto-save.
- Instant fuzzy jump to notes or folders with `Ctrl+P`, full-text search with
  `Ctrl+Shift+F`, and a quick-capture bar with `Ctrl+Shift+Q`.
- A universal **capture inbox** that parses raw text, links, snippets, hashes,
  flags, and credentials, finger-prints duplicates, and triages items with an
  audited state machine.
- First-class tags with autocomplete, one-click inspector chips, and a tag explorer
  with live usage counts.
- Undo trash from the tree, workspace menu, or `Delete` key, with restore from the
  toast or the trash view.

### Write & review

- Markdown editor with syntax highlighting, split preview with code highlighting,
  optional synchronized scrolling, and find/replace.
- A **pro block editor** with a lossless Markdown round-trip codec, slash
  commands, block-level diffs, autosave snapshots, and a focus mode.
- Export a note to Markdown or HTML, or export the whole vault as a browsable HTML
  report.
- A **report studio** with page layouts, reusable themes, deterministic
  pagination, cover/TOC/appendix sections, and client-ready Markdown and
  self-contained HTML exports.

### Analyze & prove

- **Flag intelligence**: a registry of known event formats with validation and
  one-tap prefix presets. The dashboard spots duplicate flags and notes that are
  done but missing a flag.
- **CVSS v4 findings**: base, threat, and environmental scoring, severity bands, a
  lifecycle state machine, remediation tracking, retest history, and dedupe.
- An **evidence lab** with hex dumps, strings extraction, entropy, type sniffing,
  hash verification, a hash-chained custody log, and bundle diffs.
- A **graph workbench** that maps entities and relationships, with degree
  analysis, components, shortest paths, cycle detection, deterministic layouts,
  and filters.
- A **structured query language** with fields, operators, boolean expressions,
  facets, saved searches, and result clustering.
- A **search index** with positional postings, BM25 ranking, phrases, prefixes,
  field scopes, facets, and highlighted snippets.

### Automate & protect

- **Playbook automation** as data only: DAG validation, topological execution,
  dry-run traces, schedules, and run history. RedScribe never executes
  user-defined commands.
- A **security vault** with sealed envelopes, PBKDF2-derived keys, key rotation,
  single-use recovery codes, redaction rules, and privacy modes.
- **Sync and backup** between local replicas with version vectors, conflict
  resolution strategies, checkpoints, and convergent merges.
- A **local API and CLI** for power users, with namespaced `/api/v6/*` surfaces
  and a stable JSON envelope.
- **Integrations** as inert manifests: capability consent, least-privilege grants,
  audited handoff, and secret-safe logs.

### Interface

A responsive React workspace with a real-data dashboard, command palette,
inspector, snippet library, and warm light or graphite dark themes. The v6 design
system adds derived palettes with WCAG contrast checks, three density modes,
motion choreography with a reduced-motion policy, RTL-aware layouts, an
accessibility audit engine, locale catalogs with plural rules, and onboarding,
skeletons, and empty states.

## Install

```bash
python -m pip install ".[web]"   # native window (pywebview)
redscribe
```

Without the `web` extra, RedScribe falls back to the default browser. From a
source checkout:

```bash
python -m venv .venv
source .venv/bin/activate           # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
python -m redscribe --demo
```

Linux users may need WebKitGTK for the native window:
`sudo apt-get install python3-webkit2gtk`.

## Quick start

1. Launch RedScribe. The first-run dashboard can load the demo vault.
2. Create a **CTF challenge** or **Host recon** note and fill in the target.
3. Write notes in Markdown. Press `Ctrl+E` to cycle editor, split, and preview.
4. Press `Ctrl+P` to jump anywhere or `Ctrl+Shift+S` for snippets.
5. Capture raw text with `Ctrl+Shift+Q`, then triage it from the inbox.
6. Export a single note or the whole vault from the **File** menu.

The default vault lives in your OS data directory (`%APPDATA%\RedScribe` on
Windows, `~/Library/Application Support/RedScribe` on macOS, and
`~/.local/share/redscribe` on Linux). Override it with `--vault PATH`.

## Shortcuts

| Shortcut | Action |
| --- | --- |
| `Ctrl+N` | New note (last template) |
| `Ctrl+Shift+N` | New folder |
| `Ctrl+P` | Quick switch / command palette |
| `Ctrl+Shift+F` | Full-text search |
| `Ctrl+Shift+S` | Snippets |
| `Ctrl+Shift+D` | Dashboard |
| `Ctrl+Shift+G` | Vault graph / graph workbench |
| `Ctrl+Shift+I` | Capture inbox |
| `Ctrl+Shift+Q` | Quick capture / query |
| `Ctrl+Shift+A` | Automation |
| `Ctrl+Shift+R` | Report designer |
| `Ctrl+Shift+V` | Security vault |
| `Ctrl+E` | Cycle editor / split / preview |
| `Ctrl+S` | Save now |
| `Ctrl+,` | Settings |
| `Ctrl+F` / `Ctrl+H` | Find / replace |
| `F2` | Note properties |
| `Delete` | Move the selected tree item to trash |
| `F1` | All shortcuts |

When the editor has focus: `Ctrl+B` bold, `Ctrl+I` italic, `Ctrl+K` inline code,
`Ctrl+Shift+X` strikethrough, `Tab` / `Shift+Tab` indent, and `Ctrl+Z` / `Ctrl+Y`
undo and redo. The full list is in [docs/SHORTCUTS.md](docs/SHORTCUTS.md).

## The v6 program

v6 is the scale and promotion program: 25 independently delivered slices, each cut
from the same baseline and merged additively. Every branch ships typed models,
validated services, tests, a frontend feature, and documentation.

| Branch | Delivered |
| --- | --- |
| `dev/v6-01-platform-foundation` | Contracts, event bus, registries, persistence kernel, API envelope, design tokens, app shell |
| `dev/v6-02-vault-storage` | Atomic storage, revisions, snapshots, integrity checks, retention, storage health UI |
| `dev/v6-03-engagement-lifecycle` | Engagements, scope, objectives, milestones, state machine, engagement board |
| `dev/v6-04-finding-studio` | Findings, CVSS v4, workflow, remediation, dedupe, finding studio UI |
| `dev/v6-05-evidence-lab` | Hex/strings/entropy inspection, hashing, custody chain, bundle diffs, lab UI |
| `dev/v6-06-graph-intelligence` | Entity graph, components, paths, cycles, ranking, layered layout, SVG canvas |
| `dev/v6-07-query-language` | Tokenizer, parser, typed AST, evaluator, facets, saved searches, clustering |
| `dev/v6-08-report-studio` | Templates, page layouts, deterministic pagination, themes, TOC, HTML/Markdown export |
| `dev/v6-09-capture-inbox` | Capture parsers, classification, fingerprints, triage machine, templates, inbox UI |
| `dev/v6-10-editor-v6` | Block model, Markdown round-trip, inline tokenizer, operations, diffs, autosave, slash registry |
| `dev/v6-11-playbook-orchestrator` | DAG validation, parallel levels, safe expressions, dry-run traces, rollback planning |
| `dev/v6-12-automation-cli` | Command specs, tokenizer/parser, output formats, macros, help renderer, completion |
| `dev/v6-13-search-index` | Positional inverted index, BM25, phrases/prefixes/fields, facets, highlights, fuzzy match |
| `dev/v6-14-portability` | Deterministic archives, verified import, restore planning, conflict strategies, migrations |
| `dev/v6-15-security-privacy` | Envelope sealing, key rotation, recovery codes, secret scanning, redaction, privacy modes |
| `dev/v6-16-a11y-i18n` | Audit rules, WCAG contrast math, locale catalogs, plural rules, RTL, reading modes, keymaps |
| `dev/v6-17-theme-motion` | Token engine, palette derivation, contrast validation, density, motion choreography, theme lab |
| `dev/v6-18-command-center` | Command registry, keybinding chords, fuzzy palette search, when-clauses, macros, history |
| `dev/v6-19-dashboard-analytics` | Metric series, aggregations, percentiles, bucketing, goals, widget grid, SVG chart geometry |
| `dev/v6-20-timeline-activity` | Append-only activity stream, cursors, aggregation, heatmaps, digests, compaction |
| `dev/v6-21-sync-backup` | Change log, version vectors, conflict resolution, three-way merge, checkpoints, convergence |
| `dev/v6-22-integrations` | Adapter manifests, capability broker, consent records, audited handoff, example adapters |
| `dev/v6-23-testing-harness` | Fixture factories, property testing with shrinking, golden files, snapshots, reports, coverage budgets |
| `dev/v6-24-release-polish` | Error taxonomy, performance budgets, onboarding tours, empty states, skeletons, release notes, flags |
| `dev/v6-25-promotion-docs` | This README, the docs site generator, the demo tour, and the promotion guide |

The earlier trains are documented in their own plans:
[v2](docs/V2_MASTER_PLAN.md) built the domain structures, [v3](docs/V3_MASTER_PLAN.md)
unified the workbench, [v4](docs/V4_MASTER_PLAN.md) completed the product, and
[v5](docs/V5_MASTER_PLAN.md) added the interface kernel and workbench surface.
[docs/V6_MASTER_PLAN.md](docs/V6_MASTER_PLAN.md) is the program charter.

## Architecture

RedScribe is a Python standard-library core, one SQLite vault, a loopback-only
JSON API, and a bundled React/Zustand frontend. A request flows through a stable
envelope, a capability gate, a typed service, a storage adapter, and an event
bus; events are redacted before they reach the durable outbox.

```
React / Zustand frontend  →  /api/v6/* envelope  →  v6 service  →  SQLite vault
                                     ↓
                          capability gate + event bus
```

Each v6 feature owns a self-contained package under
`src/redscribe/v6/<slug>/` (for example `evidence_lab/`, `graph_intel/`,
`query_lang/`) and a mirrored frontend feature under
`frontend/src/features/v6-<slug>/`. Shared seams are additive: a dynamic
namespace initializer, per-feature test manifests, and per-feature stylesheets,
so branches integrate without conflicts.

The core has zero required runtime dependencies on Linux and macOS; optional
extras only add a native webview. On Windows, the `tzdata` package supplies the
IANA timezone database that `zoneinfo` reads.

## Development

```bash
python3 -m ruff check .
python3 -m ruff format --check .
PYTHONPATH=src python3 -m mypy src
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib
```

The `importlib` import mode is configured in `pyproject.toml` so that
same-named test modules in different packages coexist. Dynamic v4 namespace
discovery isolates a failing feature registrar instead of aborting the rest of
the namespace, so no test needs to be deselected.

Frontend work lives in `frontend/` and uses Node 20+:

```bash
cd frontend
npm install
npm run dev           # watch and rebuild the Python static bundle
npm test              # typecheck + all test suites
npm run format:check
npm run typecheck
npm run build         # production bundle
```

The LOC gate measures net lines against a fixed baseline and enforces per-branch
and program totals:

```bash
python3 scripts/loc_gate.py --baseline V6_BASELINE --min-net 20000 --program-min-net 500000 --aggregate
```

The docs site generator renders this documentation set into a static, offline
site:

```bash
python3 scripts/docs_site.py --output docs/site
python3 scripts/docs_site.py --demo --open   # generate and open the demo tour
```

## Quality

| Measure | Result |
| --- | --- |
| Python tests | 13,606 passing (`pytest`, no deselections) |
| Python coverage | 90.6% (gate: 85%) |
| Frontend tests | 2,006 across 66 node:test suites |
| Type safety | `mypy --strict` over 741 source files, TypeScript `--noEmit` |
| Lint and format | ruff (check + format), Prettier |
| Platforms | Linux Python 3.10-3.13, Windows Python 3.12 |

Every v6 feature branch was independently gated before it merged: lint,
format, strict types, unit tests, frontend format/test/typecheck/build, and a
LOC gate.

## Project layout

```
src/redscribe/
  app.py                 CLI and application entry point
  domain/ storage/ services/ content/   core vault, notes, snippets
  v2/ v3/ v4/ v5/ v6/    feature trains, one package per branch
  ui/                    local web server and bundled Aurora frontend
frontend/src/            React/Zustand/TypeScript interface
frontend/scripts/        build and node:test suites
tests/                   pytest suites, one package per feature
docs/                    architecture, API, design, programs, and v6 guides
scripts/                 LOC gate, branch report, docs site generator
```

## FAQ

**Does RedScribe send anything over the network?** No. The local API binds to
loopback only and the app makes no outbound requests. There is no account,
telemetry, or sync server; "sync" means merging local replicas.

**Where is my data?** One SQLite vault in your OS data directory, or wherever
`--vault PATH` points. Back it up by copying the file, or use the portability
features for structured exports and verified restores.

**Is the automation dangerous?** No. Playbooks, macros, adapters, and query
expressions are data evaluated by pure interpreters. RedScribe never spawns a
shell or evaluates user code.

**Why are features split into `v2/` ... `v6/` packages?** Each delivery train is
additive and self-contained so branches merge without conflicts and older
surfaces keep working. Each package owns its models, services, storage, API
facade, tests, and docs.

**How do I verify a checkout?** Run the commands in Development above. CI runs
lint, format, strict types, the full test matrix with coverage, frontend checks,
and a wheel smoke test.

## Documentation

| Topic | Reference |
| --- | --- |
| Architecture | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/V6_MASTER_PLAN.md](docs/V6_MASTER_PLAN.md) |
| API | [docs/API_V2.md](docs/API_V2.md), [docs/API_V3.md](docs/API_V3.md), [docs/API_V4.md](docs/API_V4.md) |
| Design system | [docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md), [docs/DESIGN_SYSTEM_V3.md](docs/DESIGN_SYSTEM_V3.md), [docs/DESIGN_SYSTEM_V4.md](docs/DESIGN_SYSTEM_V4.md), [docs/DESIGN_SYSTEM_V5.md](docs/DESIGN_SYSTEM_V5.md) |
| Motion & a11y | [docs/MOTION.md](docs/MOTION.md), [docs/ACCESSIBILITY.md](docs/ACCESSIBILITY.md) |
| Programs | [V2](docs/V2_MASTER_PLAN.md), [V3](docs/V3_MASTER_PLAN.md), [V4](docs/V4_MASTER_PLAN.md), [V5](docs/V5_MASTER_PLAN.md), [V6](docs/V6_MASTER_PLAN.md) |
| Branching & gates | [docs/BRANCH_PLAYBOOK.md](docs/BRANCH_PLAYBOOK.md), [docs/QUALITY_GATES.md](docs/QUALITY_GATES.md), [docs/V6_MASTER_PLAN.md](docs/V6_MASTER_PLAN.md) |
| v6 features | `docs/v6/` (backend and frontend notes per branch) |
| Feature docs | `docs/v2/`, `docs/v3/`, `docs/v4/`, `docs/v5/`, `docs/v6/` |
| Shortcuts | [docs/SHORTCUTS.md](docs/SHORTCUTS.md) |
| Contributing | [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) |

## Authorized use only

RedScribe is for CTF competitions, labs, and engagements where you have explicit
written permission. The snippets are reference material. You are responsible for
how you use them.

## License

MIT — see [LICENSE](LICENSE).
