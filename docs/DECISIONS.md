# RedScribe — Decision Log

Autonomous work log for the "make it excellent" program. Every ambiguity below was
decided here instead of blocking, per the operating rules.

**Date:** 2026-12-26

---

## D-01 — GitHub PRs cannot be opened automatically (blocked, recorded)

`gh` is installed but its stored token (`~/.config/gh/hosts.yml`) returns
`401 Bad credentials` from the GitHub API. Git pushes over SSH work
(`git@github.com:yassinalkhulaqi/Cipher-CTF-notes.git`).

**Decision:** Push every task branch to origin as required. Attempt
`gh pr create` after each push; when it fails, record the intended PR title and
stack order in this file and in `docs/FINAL_REPORT.md` so the PRs can be opened
with one click later (or after `gh auth login`). Never force-push, never touch
`main`.

## D-02 — Local `main` already contains 18 unpushed commits

Local `main` is ahead of `origin/main` by 18 commits (merge commits from earlier
sessions: `dev/v6-app-wiring`, `dev/cd-*`, `dev/bench-suite`, `dev/fix-branch-gates`,
security/release tooling). The rules forbid pushing/merging to main, so those
commits stay local and are used only as the stacking base for task branches.

**Decision:** Task branches stack on local `main`. They are pushed; `main` is not.

## D-03 — Built frontend bundle stays committed

`.github/workflows/ci.yml` has an explicit gate
("Committed bundle is up to date": `git diff --exit-code -- src/redscribe/ui/web/static`)
and the wheel packages `ui/web/static/*`. Deleting the generated bundle (as the
working tree did) breaks CI, the two `tests/test_web_server.py` packaging tests,
and source installs.

**Decision:** `src/redscribe/ui/web/static/**` remains committed and is rebuilt
(`npm run build`) after every frontend change. "Generated files" cleanup in
Phase 4 targets caches and scratch output, not this bundle.

## D-04 — Screenshot screens (main screens of the real product)

The app's actual main screens are: **home** (dashboard), **note** (editor with
split preview), **search**, **settings**, **palette** (command palette),
**snippets**, **graph**, **flags** (flag intelligence). The earlier audit
screenshots for "engagements"/"reports" were captured from routes that do not
exist in the shipped app (the v6 engagement/report surfaces are not mounted in
`App.tsx`) and were blank/dimmed — they are replaced with real captures.

**Decision:** `scripts/screenshots.py` captures these 8 screens × 2 themes ×
2 sizes. `scripts/verify_done.sh` checks them. The unmounted v6 surfaces are
documented in the audit as code-not-wired (see D-05); mounting them is a product
decision left to the maintainer (listed in `docs/FINAL_REPORT.md`).

## D-05 — Unmounted `frontend/src/features/` tree is kept, not deleted

Reachability analysis from `main.tsx`: 92 of 821 frontend TS files are shipped;
the other 729 (all of `features/`, most of `ui/`, `layout/`, `theme/`, `v3/`)
are not imported by the app but are exercised by 60+ frontend test suites.

**Decision:** Do not bulk-delete them in this program (high risk of destroying
tested behavior for zero user-visible gain). Remove only genuinely dead CSS and
dead components that no test imports, and record the big cleanup as a
maintainer decision. The redesign focuses on the 92 shipped files.

## D-06 — Bundled fonts: Inter + JetBrains Mono (SIL OFL)

The brief requires a bundled UI font and a bundled monospace font. Inter and
JetBrains Mono were downloaded from their official GitHub releases (SIL OFL 1.1)
and committed under `frontend/public/fonts/` together with their license texts.

**Decision:** `@font-face` rules load them from `/fonts/…` (same-origin, CSP
`font-src 'self'` already allows it). Arabic falls back to system fonts via the
font stack (Inter has no Arabic coverage); RTL layout keeps working.

## D-07 — Baseline ("before") screenshots come from a pristine HEAD worktree

The working tree contained a half-finished token refactor that breaks the build
(`tokens.css` missing `:root`/`[data-theme]` wrappers and importing
`../base.css`). The honest "before" state is committed `main`.

**Decision:** A throwaway git worktree at `HEAD` in `/tmp/opencode/` builds and
serves the untouched app for baseline captures into `docs/design/before/`.
The main tree then gets the fixed refactor; final captures go to
`docs/design/screenshots/` (checked by `verify_done.sh`).

## D-08 — Branch-per-task stack

Tasks → branches (each stacked on the previous, pushed after each):

1. `fix/baseline` — fix the broken token refactor, green gates, screenshot
   harness, real baseline captures, `docs/AUDIT.md`, this file.
2. `chore/branch-cleanup` — delete fully-merged remote branches, finalize
   `docs/BRANCHES.md`.
3. `feat/design-tokens` — complete the token system (valid CSS, bundled fonts,
   contrast-verified palettes).
4. `feat/shell-redesign` — top bar, sidebar tree, status bar, layout chrome.
5. `feat/dashboard` — dashboard/home, empty states, skeletons.
6. `feat/modals` — command palette, search, settings, dialogs, toasts, menus.
7. `feat/editor` — note workspace, editor, preview, inspector.
8. `feat/motion` — strip flashy motion (aurora, cursor glow, tilt, ripple,
   confetti), reduced-motion parity.
9. `feat/polish` — audit bug fixes, core-loop performance, repo cleanup,
   README/CHANGELOG.
10. `chore/finish` — `scripts/verify_done.sh`, `docs/FINAL_REPORT.md`,
    final screenshots, `REDSCRIBE_DONE`.

## D-09 — Concurrent agent session detected (coordination)

Another `opencode --auto` session (PID 150313) was active in the same worktree
while this session ran, editing shared files (fonts/build/pyproject/tokens).
**Decision:** do not revert its in-scope changes; avoid touching files it is
actively modifying; verify gates before any commit; record this in the final
report. If commits conflict, stage only the files owned by the current task.

## D-10 — B-01 fixed: broken token import

`frontend/src/styles/tokens.css` imported `../base.css` (missing file at that
path) which broke `npm run build`. **Decision:** changed to `./base.css` (the
actual location under `frontend/src/styles/`). Rebuilt the committed bundle.

## D-11 — Baseline screenshots replaced with real captures

The old `docs/design/screenshots/*` baseline contained broken/empty frames and
non-existent screens (`engagements`, `reports`). **Decision:** real before
captures were taken from a pristine HEAD worktree into `docs/design/before/`
using `scripts/screenshots.py` (real server + Playwright, deterministic demo
vault, reduced-motion, content waits). Final post-redesign captures will go to
`docs/design/screenshots/` per `verify_done.sh`.

## D-12 — Phase 2 remote branch deletion (BLOCKED by server hook)

Attempted to delete 111 remote branches merged into `origin/main` via
`git push origin --delete`. Every delete was rejected by the server-side hook:
`BLOCKED: only dev/* branches may be pushed` (applies to delete ref updates too,
including `dev/*` names). No remote branches were deleted.

**Decision:** record the full merged/unmerged classification in
`docs/BRANCHES.md` for maintainer cleanup (requires server-side/admin action or
a hook change). Kept the 10 unmerged branches untouched.
