# Security Policy

RedScribe is a local-first security notebook. It stores your work in a SQLite
vault on your machine and ships no telemetry. This policy explains which
versions are supported, how to report a problem, what is in scope, and the
good-faith research we consider authorized.

## Supported versions

Security fixes land on the latest release only. Older releases are not
supported - reproduce the issue on the newest version before reporting it.

| Version | Supported |
| --- | --- |
| Latest release on `main` | Yes |
| Any older release | No |

## Reporting a vulnerability

Please do not open a public issue for a security problem. Report it privately
through [GitHub Security Advisories](https://github.com/yassinalkhulaqi/Cipher-CTF-notes/security/advisories/new)
on the repository. Include:

- the affected version (`redscribe --version`) and platform,
- a minimal reproduction or proof of concept,
- the impact you observed, and
- any suggested fix or mitigation.

You can expect an acknowledgement within 72 hours, a triage decision with a
severity assessment after that, and credit in the advisory unless you prefer to
stay anonymous. Please give us a reasonable window to ship a fix before any
public disclosure.

## Scope

In scope:

- the `redscribe` Python package, CLI, and vault/migration code (`src/redscribe`),
- the loopback JSON API and web UI served by the app,
- the React frontend and the static assets bundled with it,
- anything that lets a note, an imported file, or a web page escape the local
  sandbox: code execution, unexpected file access, SSRF, or data leaving the
  machine without an explicit user action.

Out of scope:

- vulnerabilities in third-party dependencies - report those upstream, we track
  them with `pip-audit`, `npm audit`, and dependency review,
- attacks that require an attacker who already controls the machine, the user's
  OS account, or the vault file,
- denial of service against your own local process,
- social engineering and physical attacks.

## Safe harbor

We consider good-faith security research conducted under this policy to be
authorized. We will not pursue legal action or report you for accidental,
non-destructive testing that follows these rules: only test against your own
install or data, stop as soon as you have proof of a vulnerability, never
access other people's data or degrade their service, and report promptly as
described above.

## Intended use

RedScribe is a note-taking application for authorized security work: CTF
competitions, lab environments, and engagements where you have explicit,
written permission to test. The built-in command snippets are reference
material, not permission to attack a system.

## Data handling

- RedScribe is local-first. The vault is a single SQLite database on your
  machine, and the app contains no telemetry, analytics, or background network
  calls.
- The web server binds to loopback only, validates the `Host` header, and
  requires a per-session bearer token.
- The only other network interaction is a link you explicitly click in a
  preview. RedScribe opens `http`, `https`, and `mailto` links in your default
  browser.
- Notes are stored unencrypted. Use full-disk encryption and your operating
  system's account protection for sensitive engagement data.

## Security posture

How the project is defended and audited release over release is documented in
[docs/SECURITY_POSTURE.md](docs/SECURITY_POSTURE.md), including the local
dependency-free audit you can run yourself:

```bash
python scripts/security_audit.py
```
