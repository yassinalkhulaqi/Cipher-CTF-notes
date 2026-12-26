# Release Guide

RedScribe ships from `main` as a GitHub Release with a source distribution
(sdist) and a pure-Python wheel attached. Publishing to PyPI is a separate,
manual decision (see [Optional PyPI publishing](#optional-pypi-publishing)).

## Where release state lives

| Item | Location | Rule |
| --- | --- | --- |
| Package version | `src/redscribe/__init__.py` (`__version__`) | Single source of truth. `pyproject.toml` reads it dynamically. |
| Release notes | `CHANGELOG.md` | [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), newest section first. |
| Release tooling | `scripts/release_notes.py` | Parses and validates the two files above. |
| Release automation | `.github/workflows/release.yml` | Runs on `v*` tags and manual dispatch. |

Never duplicate the version in another file. `pyproject.toml` declares
`dynamic = ["version"]` and setuptools reads `redscribe.__version__`.

## Versioning policy

RedScribe follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html):

- **MAJOR** (`2.0.0`) — incompatible changes to the vault format, CLI flags or
  defaults, or the HTTP API.
- **MINOR** (`1.1.0`) — backward-compatible features, including additive API
  endpoints and new UI surfaces.
- **PATCH** (`1.0.1`) — backward-compatible fixes, documentation, and internal
  refactors that do not change behavior.

Pre-releases use `X.Y.Z-rc.N` (for example `1.1.0-rc.1`). Git tags always carry
a `v` prefix (`v1.0.0`); the package and changelog never do. The release
workflow strips the `v` and refuses to continue unless the tag, the changelog
section, and `redscribe.__version__` all agree.

Every release gets a `## [X.Y.Z] - YYYY-MM-DD` section. Work in progress lives
under `## [Unreleased]`. Add entries under `Added`, `Changed`, `Deprecated`,
`Removed`, `Fixed`, or `Security`.

## Release checklist

1. **Bump the version**

   ```bash
   # src/redscribe/__init__.py
   __version__ = "1.1.0"
   ```

2. **Write the changelog section.** Move the `Unreleased` entries into a new
   dated section and leave a fresh `Unreleased` heading behind:

   ```markdown
   ## [Unreleased]

   ## [1.1.0] - 2026-12-01

   ### Added

   - ...
   ```

   Empty sections are rejected by the release check.

3. **Run the local gates** from the repository root:

   ```bash
   python -m ruff check .
   python -m ruff format --check .
   PYTHONPATH=src python -m mypy src
   PYTHONPATH=src python -m pytest -q -p no:asyncio
   python scripts/release_notes.py check --version 1.1.0
   python scripts/release_notes.py notes --version 1.1.0
   python -m build
   ```

   `scripts/release_notes.py` exits `0` on success and `2` for a missing,
   empty, `Unreleased`, or mismatched section. Use `--json` for machine output
   and `latest` to print the most recent released heading.

4. **Commit and merge** the bump and changelog to `main` through the normal
   review process. Do not tag a branch that has not merged.

5. **Tag the merge commit** and push the tag:

   ```bash
   git checkout main
   git pull
   git tag -a v1.1.0 -m "RedScribe v1.1.0"
   git push origin v1.1.0
   ```

6. **Watch the release workflow** (`Release` in the Actions tab). It runs the
   quality gates, verifies the version, builds the distributions, and creates
   the GitHub Release.

7. **Verify the artifacts** (see below) before announcing anything.

## The release workflow

`.github/workflows/release.yml` is triggered by:

- a pushed tag matching `v*` (the normal path), or
- `workflow_dispatch` with a required `version` input (for repairing or
  re-running a release).

It requests `permissions: contents: write`, uses the concurrency group
`release-${{ github.ref }}` with `cancel-in-progress: false` so two releases
never overlap, and performs these steps:

1. Checkout with `fetch-depth: 0`.
2. Python 3.12 with pip caching.
3. Install the package with dev extras.
4. Resolve the version from the tag or the dispatch input.
5. `ruff check`, `ruff format --check`, `mypy src`, and `pytest`.
6. `scripts/release_notes.py check --version X` (tag == changelog == package).
7. `python -m build` for the sdist and wheel.
8. Generate release notes from the changelog section.
9. Create the GitHub Release with `softprops/action-gh-release`, attaching
   `dist/*.whl` and `dist/*.tar.gz`.

The workflow deliberately does **not** publish to PyPI.

### Verifying a release

```bash
gh release view v1.1.0
gh release download v1.1.0 --dir /tmp/redscribe-release
sha256sum /tmp/redscribe-release/*

python -m venv /tmp/redscribe-smoke
/tmp/redscribe-smoke/bin/pip install /tmp/redscribe-release/*.whl
/tmp/redscribe-smoke/bin/redscribe --version
/tmp/redscribe-smoke/bin/redscribe-cli doctor --vault /tmp/redscribe-smoke/vault.db --json
```

Confirm that the release notes match `CHANGELOG.md`, that the wheel version
matches the tag, and that both files are attached.

## Optional PyPI publishing

This is intentionally outside the automated workflow. Choose it per release,
after the GitHub Release is verified.

Preferred setup is PyPI [trusted publishing](https://docs.pypi.org/trusted-publishers/):

1. On pypi.org, open the project (or pending publisher), choose
   **GitHub Actions**, and register the repository owner/name, workflow
   `release.yml`, and environment `pypi`.
2. Add a `pypi` environment in the GitHub repository settings.
3. Either run a manual upload:

   ```bash
   python -m pip install --upgrade twine
   python -m twine upload dist/*
   ```

   or add a separate job to `release.yml` (never to this workflow's existing
   job) with `id-token: write`, `environment: pypi`, and
   `pypa/gh-action-pypi-publish`. Document the change in the changelog.

A version uploaded to PyPI can never be replaced. If an upload is wrong, yank
it and ship a patch.

## Rollback

### The tag was pushed but the workflow failed

Nothing was published yet. Fix the problem on `main`, then move the tag only
because it was never released:

```bash
git tag -d v1.1.0
git push origin :refs/tags/v1.1.0
# after the fix:
git tag -a v1.1.0 -m "RedScribe v1.1.0"
git push origin v1.1.0
```

### The GitHub Release is wrong

Do not move a tag that has been published; artifacts and downstream caches may
already reference it. Prefer a patch release. If the release must be removed:

```bash
gh release delete v1.1.0 --yes --cleanup-tag   # deletes the release and tag
```

Then revert the version bump commit (or bump to the next patch), add a
`Fixed` entry to `CHANGELOG.md`, and release again.

### The PyPI upload is wrong

PyPI does not allow deleting or replacing a file. Yank the release from the
PyPI project page (it stays installable by exact version but is hidden from
resolvers), then publish `X.Y.(Z+1)` with the fix. Never reuse the yanked
version number.

### Post-rollback cleanup

- Restore the `Unreleased` changelog entries if the release never shipped.
- Close or edit the GitHub Release so it does not advertise broken artifacts.
- Re-run `python scripts/release_notes.py check --version X` before retrying.
