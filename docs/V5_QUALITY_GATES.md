# RedScribe v5 Quality Gates

Mandatory for every `dev/v5-*` branch. Never disable or weaken a gate.

## Python

```bash
python3 -m ruff check .
python3 -m ruff format --check .
PYTHONPATH=src python3 -m mypy src
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib \
  --deselect tests/v4_vault_security/test_api.py::test_namespace_discovery_registers_vault_security
```

The `--import-mode=importlib` flag and the single deselect work around two
defects present at `V5_BASELINE` (documented in `docs/V5_MASTER_PLAN.md`). They
are not skip gates: all v5 tests run and must pass.

## Frontend

```bash
cd frontend
npm test
npm run format:check
npm run typecheck
npm run build
```

Test registration is additive: v5 branches add one JSON manifest under
`frontend/scripts/test-suites/` each. `scripts/test.mjs` is not edited.

## LOC

```bash
python3 scripts/loc_gate.py --baseline V5_BASELINE --min-net 2000 --min-test-loc 300
python3 scripts/loc_gate.py --aggregate --baseline V5_BASELINE \
  --branches dev/v5-01-interface-kernel,dev/v5-02-workbench-surface \
  --min-net 2000 --program-min-net 4000
```

Net LOC = additions minus deletions of countable code (`.py`, `.ts`, `.tsx`,
`.css`, `.mjs`) against the exact baseline commit. Markdown, lockfiles, generated
static assets, and `node_modules` are excluded.

## Push policy

Only `dev/*` branches are pushed. Never push `main`, never force-push a shared
branch, and never stage build output or tool caches.
