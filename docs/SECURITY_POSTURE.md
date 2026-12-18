# Security posture

This page describes the defense layers around RedScribe and how to verify them
locally. It complements [SECURITY.md](../SECURITY.md), which covers reporting
and scope.

## Defense layers

### 1. Local-only attack surface

RedScribe is local-first by design:

- The vault is a single SQLite file on disk; there is no account system and no
  backend service.
- The web UI binds to loopback only (`127.0.0.1`), rejects requests whose
  `Host` header is not a loopback name, and requires a per-session bearer
  token that is injected into the served page.
- The application ships no telemetry, analytics, or background network calls.
  The only outbound interaction is a link the user explicitly clicks.
- Notes are stored unencrypted by design; full-disk encryption is the
  deployment recommendation, and the in-app secret scanners redact
  credentials before they are displayed or exported.

### 2. Least-privilege CI

Every workflow declares a top-level `permissions:` block. The default is
`contents: read`; only CodeQL receives `security-events: write` (to publish
results) and `packages: read` (to pull query packs). No workflow uses
`write-all`, and workflows never run with the default broad token. Workflows
also share a concurrency group so superseded runs are cancelled.

### 3. CodeQL

`.github/workflows/codeql.yml` analyzes Python and TypeScript/JavaScript on
every push and pull request to `main`, and on a weekly schedule. Findings are
published to GitHub code scanning.

### 4. Dependency review

`.github/workflows/dependency-review.yml` runs
`actions/dependency-review-action` on every pull request with read-only
permissions and fails the PR when a newly introduced dependency has a high
severity advisory.

### 5. Scheduled auditing

`.github/workflows/security-audit.yml` runs weekly and on demand, and uploads
plain-text reports as artifacts:

- `pip-audit` against the installed project,
- `npm audit --omit=dev --audit-level=high` in `frontend/`,
- `bandit -r src` for Python security anti-patterns (bandit is installed in the
  workflow only, never as a project dependency),
- the repository's own `scripts/security_audit.py`.

Findings fail the job, but the report is always uploaded so the failure is
actionable.

### 6. Secret hygiene

- No credentials are committed. The local audit scans every tracked text file
  for AWS access key IDs, GitHub tokens, and PEM private key blocks.
- CI uses the ephemeral `GITHUB_TOKEN` only; no long-lived cloud keys exist in
  the repository.
- Test fixtures with placeholder credentials are allowlisted by value in the
  audit tool, with a documented reason - never by disabling a rule.
- Reports print a redacted preview of any matched secret, not the value.

## Local audit

`scripts/security_audit.py` is a dependency-free auditor (standard library
only) with a typed report model. Run it from the repository root:

```bash
python scripts/security_audit.py            # human-readable table
python scripts/security_audit.py --json     # machine-readable report
python scripts/security_audit.py --root /path/to/tree
```

Exit code is `1` only when at least one HIGH finding exists, so warnings do not
break a run by themselves.

### Rules

| Rule | Severity | Check |
| --- | --- | --- |
| `workflow.permissions` | MEDIUM | every workflow has a top-level `permissions:` block |
| `workflow.write-all` | MEDIUM | `permissions: write-all` is flagged |
| `workflow.action-pin` | LOW / MEDIUM | actions pinned to a full commit SHA pass; version tags warn (LOW), branch refs warn harder (MEDIUM) |
| `python.dangerous-sink` | HIGH | `eval`, `exec`, `os.system`, `pickle.loads`, `subprocess` with `shell=True`, `yaml.load` without `SafeLoader` |
| `policy.security-md` | MEDIUM | `SECURITY.md` exists |
| `policy.supported-versions` | LOW | `SECURITY.md` documents supported versions |
| `secret.aws-access-key` | HIGH | AWS access key IDs in tracked text files |
| `secret.github-token` | HIGH | GitHub tokens in tracked text files |
| `secret.pem-private-key` | HIGH | complete PEM private key blocks |
| `python.parse-error` | LOW | a Python source could not be parsed |

### Allowlists

Sanctioned exceptions live in `ALLOWED_SINKS` and `ALLOWED_SECRETS` at the top
of `scripts/security_audit.py`. Every entry requires a path glob and a written
reason so an exception is narrow and reviewable. Add an entry only for a
genuinely required use or a known placeholder; never weaken a rule to make the
audit pass.

### Tests

`tests/test_security_audit.py` exercises each rule against temporary trees,
plus severity aggregation, JSON output, exit codes, and an integration check
that the repository itself has no HIGH findings.
