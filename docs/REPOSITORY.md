# Repository guide

How the RedScribe repository is organized, how work is delivered, and how a
change reaches `main` and a release.

## Layout

```
src/redscribe/
  app.py                  CLI and application entry point
  domain/                 core note, folder, tag and flag models
  storage/                SQLite vault, migrations, backups
  services/               note lifecycle, export, search helpers
  content/                Markdown, highlighting, snippets, templates
  ui/web/                 local web server and bundled static frontend
  v2/ ... v6/             delivery-train feature packages
frontend/
  src/                    React/Zustand/TypeScript interface (Aurora)
  scripts/                esbuild pipeline and node:test suites
  scripts/test-suites/    per-branch test manifests
tests/                    pytest suites (one package per feature area)
docs/                     architecture, API, design, programs, feature guides
scripts/                  loc_gate, branch_report, docs_site, security_audit, ...
.github/                  CI/CD workflows, templates, CODEOWNERS, dependabot
```

Each feature package is self-contained: it owns its models, validation,
services, storage adapter, API facade, tests, and documentation. Shared
registries are additive so independent branches merge without conflicts.

## Delivery model

Work is organized into numbered programs (`v2` through `v6`), each described by
a master plan in `docs/`. A program is a train of independent `dev/*` branches
cut from a fixed baseline:

1. A charter or master plan branch records the scope, LOC contract, branch
   table, gates, and merge order.
2. Each feature branch delivers one slice with backend, frontend, tests, and
   docs, and must pass every gate before it is pushed.
3. Branches merge into `main` through pull requests, in numeric order.
4. A final audit branch records measured results and closes the program.

`main` is protected. Only `dev/*` branches may be pushed from a development
machine (enforced by `.git/hooks/pre-push`), and never force-push a shared
branch.

## Continuous integration

`.github/workflows/ci.yml` runs on every push to `main` and `dev/**` and on
every pull request:

| Job | What it checks |
| --- | --- |
| Test matrix | Linux Python 3.10-3.13 and Windows 3.12: CLI smoke test, ruff, format, strict mypy, full pytest with an 85% coverage floor |
| v2 contract suites | The stable API, migration, event, idempotency and LOC-gate contracts |
| Frontend | Prettier, all node:test suites, production build, committed bundle check, npm audit |
| Wheel | sdist/wheel build, isolated install, web smoke test, artifact upload |

Additional workflows cover documentation deployment (Pages), releases on tags,
CodeQL, dependency review, scheduled security audits, and an on-demand
`Program gates` workflow that runs the size budget (`loc_gate.py`,
`branch_report.py`) against any branch and baseline.

## Releases

Version lives only in `src/redscribe/__init__.py`. `CHANGELOG.md` follows Keep a
Changelog. Tag `vX.Y.Z` and let `.github/workflows/release.yml` verify the tag
against the version, re-run the gates, build the artifacts, and publish a
GitHub Release. See [RELEASE.md](RELEASE.md).

## Documentation

- Program plans: `docs/V2_MASTER_PLAN.md` ... `docs/V6_MASTER_PLAN.md`
- Architecture: `docs/ARCHITECTURE.md`
- API: `docs/API_V2.md`, `docs/API_V3.md`, `docs/API_V4.md`
- Design system: `docs/DESIGN_SYSTEM*.md`
- Feature guides: `docs/v2/`, `docs/v3/`, `docs/v4/`, `docs/v5/`, `docs/v6/`
- Offline site: `python3 scripts/docs_site.py --output docs/site`
