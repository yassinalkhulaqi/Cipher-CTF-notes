# Contributing

Thanks for helping improve RedScribe. The project values a small dependency
surface, predictable behavior, and a UI that stays out of the way.

By participating you agree to the [code of conduct](CODE_OF_CONDUCT.md). For
vulnerabilities, follow [SECURITY.md](SECURITY.md) instead of opening a public
issue.

## Development setup

```bash
git clone https://github.com/yassinalkhulaqi/Cipher-CTF-notes.git
cd Cipher-CTF-notes
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
```

## Running the app

```bash
python -m redscribe --demo
```

`--demo` seeds a sample vault when the vault is empty. Use `--vault PATH` to
point at a specific database.

## Quality gates

Run the same gates CI runs before you push:

```bash
python3 -m ruff check .
python3 -m ruff format --check .
PYTHONPATH=src python3 -m mypy src
PYTHONPATH=src python3 -m pytest -q -p no:asyncio
```

Frontend changes (Node 20+) also need:

```bash
cd frontend
npm test
npm run format:check
npm run build
```

`pyproject.toml` sets `--import-mode=importlib`, so test modules with the same
name can live in different test packages without `__init__.py` conflicts.

## Branch and review workflow

`main` is protected: direct commits are rejected by a local hook and by CI
policy. Work happens on `dev/*` branches:

```bash
git switch -c dev/my-feature main
# ... commits ...
git push -u origin dev/my-feature
```

Only `dev/*` branches may be pushed. Open a pull request against `main` and wait
for the CI matrix (Linux Python 3.10-3.13, Windows 3.12, contracts, frontend,
wheel) to pass before merging.

## Guidelines

- No runtime dependencies. The core must run on a stock Python 3.10+
  installation; the optional `web` extra provides the native window, and
  Windows-only timezone data comes from `tzdata`.
- Keep database work on the UI thread and vault writes transactional.
- New behavior in `src/redscribe` needs tests in `tests`.
- Run `ruff format` before committing.
- Commit messages follow Conventional Commits (`feat:`, `fix:`, `docs:`,
  `test:`, `chore:`, `ci:`, `style:`), scoped by area when useful, e.g.
  `feat(v6-search): add phrase queries`.
- UI changes must preserve dark and light themes, keyboard access, and existing
  shortcuts.
- Do not add code that phones home, collects telemetry, or executes snippets or
  user-defined commands.
- Keep the documentation true: update `docs/` when behavior changes. The offline
  docs site is generated with `python3 scripts/docs_site.py --output docs/site`.

## Repository layout

See [docs/REPOSITORY.md](docs/REPOSITORY.md) for the directory map, the delivery
train model, and release flow.

## Security work

Only use RedScribe and its snippets against systems you own or are explicitly
authorized to test.
