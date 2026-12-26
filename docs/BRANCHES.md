# RedScribe — Branch Cleanup (Phase 2)

**Date:** 2026-12-26
**Default branch:** `main` (`origin/main` = fc19bbd)
**Local main:** 28536fd (ahead of origin/main; not pushed per rules)

## Summary

- Remote branches merged into `origin/main`: **111** (classified below; deletion BLOCKED by server hook — see Decisions).
- Remote branches NOT merged into `origin/main`: **10** (kept; need maintainer decision).
- Local branches: `dev/v6-app-wiring`, `main`
- No remote branches were deleted: the server-side hook rejects ref-delete pushes (`BLOCKED: only dev/* branches may be pushed`).

## Kept — NOT merged into origin/main (needs maintainer decision)

| Branch | Notes |
|---|---|
| `origin/dev/cd-release` | Release workflow work; not merged to origin/main. |
| `origin/dev/cd-security` | Security workflow work; not merged to origin/main. |
| `origin/dev/feat/rich-editor` | Rich editor feature; related to open PR #11 branch. |
| `origin/dev/feat/rich-editor-export` | Open PR #11 (`dev/feat/rich-editor-export -> main`). Keep. |
| `origin/dev/feat/rich-text` | Open PR #12 (`dev/feat/rich-text -> main`). Keep. |
| `origin/dev/feat/ui-ux-polish` | UI polish; not merged to origin/main. |
| `origin/dev/fix-branch-gates` | Branch/gate fixes; not merged to origin/main. |
| `origin/dev/repo-hygiene` | Repo hygiene; not merged to origin/main. |
| `origin/dev/v3-17-main-fixes` | v3 main fixes; not merged to origin/main. |
| `origin/dev/v6-app-wiring` | v6 app wiring; exists locally too; not merged to origin/main. |

## Merged into origin/main — safe to delete (blocked)

These 111 branches are fully merged into `origin/main` (their commits are in main). Deletion was attempted but blocked by server hook; maintainer can delete them with admin/hook access:

- `origin/agent/backend-01-api-dispatch`
- `origin/agent/backend-02-storage-vault`
- `origin/agent/backend-03-content-render-io`
- `origin/agent/backend-04-graph-search`
- `origin/agent/backend-05-flags-snippets`
- `origin/agent/backend-06-web-security`
- `origin/agent/backend-07-cli-observability`
- `origin/agent/backend-api-04`
- `origin/dev/aurora-reading-view`
- `origin/dev/auto-1107-1913-1`
- `origin/dev/auto-1107-1921-1`
- `origin/dev/bench-suite`
- `origin/dev/cd-docs-site`
- `origin/dev/feat/attachments`
- `origin/dev/feat/backlinks-timeline`
- `origin/dev/feat/flag-intelligence`
- `origin/dev/feat/onboarding-tour`
- `origin/dev/feat/quick-capture`
- `origin/dev/feat/snippet-forge`
- `origin/dev/feat/vault-graph`
- `origin/dev/fix-ci-green`
- `origin/dev/v2-00-platform-kernel`
- `origin/dev/v2-01-engagement-core`
- `origin/dev/v2-02-evidence-vault`
- `origin/dev/v2-03-block-editor`
- `origin/dev/v2-04-search-commands`
- `origin/dev/v2-05-playbooks-snippets`
- `origin/dev/v2-06-graph-intel`
- `origin/dev/v2-07-reporting-studio`
- `origin/dev/v2-08-sync-portability`
- `origin/dev/v2-09-security-privacy`
- `origin/dev/v2-10-a11y-i18n-themes`
- `origin/dev/v2-master-plan`
- `origin/dev/v3-00-platform-kernel`
- `origin/dev/v3-01-command-center`
- `origin/dev/v3-02-finding-studio`
- `origin/dev/v3-03-evidence-lab`
- `origin/dev/v3-04-graph-workbench`
- `origin/dev/v3-05-search-intelligence`
- `origin/dev/v3-06-playbook-automation`
- `origin/dev/v3-07-report-designer`
- `origin/dev/v3-08-timeline-activity`
- `origin/dev/v3-09-sync-portability-pro`
- `origin/dev/v3-10-security-vault`
- `origin/dev/v3-11-performance-scale`
- `origin/dev/v3-12-a11y-i18n-refinement`
- `origin/dev/v3-13-extensibility-cli`
- `origin/dev/v3-14-polish-release`
- `origin/dev/v3-15-format-fix`
- `origin/dev/v3-16-merge-fixes`
- `origin/dev/v3-master-plan`
- `origin/dev/v4-00-platform-kernel`
- `origin/dev/v4-01-capture-inbox`
- `origin/dev/v4-02-finding-cvss-v4`
- `origin/dev/v4-03-evidence-lab`
- `origin/dev/v4-04-block-editor-pro`
- `origin/dev/v4-05-query-language`
- `origin/dev/v4-06-playbook-automation`
- `origin/dev/v4-07-report-designer`
- `origin/dev/v4-08-graph-workbench`
- `origin/dev/v4-09-security-vault`
- `origin/dev/v4-10-a11y-i18n-polish`
- `origin/dev/v4-master-plan`
- `origin/dev/v5-01-interface-kernel`
- `origin/dev/v5-02-workbench-surface`
- `origin/dev/v6-00-program-charter`
- `origin/dev/v6-01-platform-foundation`
- `origin/dev/v6-02-vault-storage`
- `origin/dev/v6-03-engagement-lifecycle`
- `origin/dev/v6-04-finding-studio`
- `origin/dev/v6-05-evidence-lab`
- `origin/dev/v6-06-graph-intelligence`
- `origin/dev/v6-07-query-language`
- `origin/dev/v6-08-report-studio`
- `origin/dev/v6-09-capture-inbox`
- `origin/dev/v6-10-editor-v6`
- `origin/dev/v6-11-playbook-orchestrator`
- `origin/dev/v6-12-automation-cli`
- `origin/dev/v6-13-search-index`
- `origin/dev/v6-14-portability`
- `origin/dev/v6-15-security-privacy`
- `origin/dev/v6-16-a11y-i18n`
- `origin/dev/v6-17-theme-motion`
- `origin/dev/v6-18-command-center`
- `origin/dev/v6-19-dashboard-analytics`
- `origin/dev/v6-20-timeline-activity`
- `origin/dev/v6-21-sync-backup`
- `origin/dev/v6-22-integrations`
- `origin/dev/v6-23-testing-harness`
- `origin/dev/v6-24-release-polish`
- `origin/dev/v6-25-promotion-docs`
- `origin/dev/v6-audit`
- `origin/dev/v6-ci-green`
- `origin/dev/v6-format-fix`
- `origin/dev/v6-frontend-format`
- `origin/dev/v6-perf-test-robust`
- `origin/feat/aurora-ui`
- `origin/feat/best-ui-ux`
- `origin/feat/motion-experience`
- `origin/feat/ui-ux-a11y`
- `origin/feat/ui-ux-components`
- `origin/feat/ui-ux-improvements`
- `origin/feat/ui-ux-motion`
- `origin/feat/ui-ux-responsive`
- `origin/feat/ui-ux-tokens`
- `origin/feat/workbench-overhaul`
- `origin/feature/aurora-premium-redesign`
- `origin/feature/ui-ux-ultimate`
- `origin/fix/mojibake-separators`
- `origin/fix/test-package-collisions`
- `origin/fix/v2-additive-registration`

## Action needed (maintainer)

1. Delete the 111 merged remote branches above (server hook currently blocks delete pushes).
2. Review the 10 unmerged branches; merge or delete as appropriate (note PRs #11/#12 are open).
3. Decide whether `dev/v6-app-wiring` local branch should be kept.
