# V6 Finding Studio Frontend

The finding studio frontend is a self-contained feature module for triaging,
scoring, deduplicating, and exporting security findings. It lives under
`frontend/src/features/v6-finding-studio` and has no runtime dependency on the
Python service. A local client mirrors the HTTP contract so the surface can be
developed and tested offline.

## Module layout

| File | Responsibility |
| --- | --- |
| `types.ts` | Domain enums, CVSS metric shapes, finding models, query/facet types, workflow table, API envelopes, constants, guards, and ordering helpers. |
| `cvss.ts` | CVSS 3.1/3.0 vector parsing, validation, base/temporal/environmental scoring, metric metadata, presets, explanations, diffs, and risk helpers. |
| `format.ts` | Human labels, descriptions, glyphs, tones, colors, ranks, date/number/byte formatting, tag and CSV helpers, query and distribution summaries. |
| `state.ts` | Studio reducer, undo/redo history, CRUD and evidence/reproduction/remediation actions, workflow evaluation, dedupe grouping and merging, filtering, sorting, pagination, facets, stats, and selectors. |
| `api.ts` | `FindingStudioClient` with local and request-backed modes, envelope/failure handling, list/get/create/update/transition/dedupe/merge/preview/export/stats/meta endpoints, and JSON/Markdown/CSV serializers. |
| `components.tsx` | `SeverityBadge`, `FindingCard`, `CvssEditor`, `RemediationList`, `DedupePanel`, `WorkflowBar`, `DetailPane`, `FilterBar`, `EmptyList`, and their pure model helpers. |
| `FindingSurface.tsx` | Full workspace layout, reducer wiring, keyboard bindings, list/detail/CVSS/dedupe panes, pagination, notices, and export actions. |
| `finding-studio.css` | Tokens, severity/state/confidence/remediation tones, layout, cards, panes, tables, dialogs, empty states, and responsive rules for every `v6-*` class. |

## Domain model

A `Finding` carries workflow state, severity, confidence, a `CvssScore`, CWE and
CVE lists, tags, assets, evidence links, reproduction steps, remediation steps,
references, ownership, dedupe metadata, timestamps, and a monotonically
increasing revision. `FindingDigest` is the list projection used by cards and
pagination so the list view does not need full evidence payloads.

Enums are string-valued and have stable order arrays and weights:

- `Severity`: info, low, medium, high, critical.
- `FindingState`: draft, triage, validated, reported, duplicate, rejected,
  archived.
- `Confidence`: speculative, low, medium, high, confirmed.
- `RemediationState`: proposed, accepted, in_progress, resolved, deferred,
  wont_fix.

## CVSS behavior

The scorer implements the CVSS 3.1 and 3.0 equations:

- Base score uses attack vector, attack complexity, privileges required, user
  interaction, scope, and the three CIA impacts.
- Temporal score applies exploit code maturity, remediation level, and report
  confidence.
- Environmental score applies security requirements and modified base metrics.
- Optional metrics use `X` for "not defined"; modified metrics are typed to
  allow `X` while the resolved base metrics remain concrete.
- `roundUp` follows the one-decimal CVSS rounding rule.
- Parsing reports empty vectors, malformed tokens, unknown metrics, invalid
  values, duplicates, missing required metrics, unsupported versions, and
  environmental metrics on CVSS 3.0.
- Explanations expose per-metric lines plus notes about impact, exploitability,
  scope changes, temporal adjustments, and environmental overrides.

## State and selectors

`initialStudioState` selects the first finding and starts with an empty history.
Every mutating action records the previous findings array in `past`, clears
`future`, bumps `revision`, and raises a notice. Undo/redo are bounded to 100
entries. Non-mutating actions such as selection, view changes, query changes,
and notices do not touch history.

Workflow transitions are data-driven. Each transition declares requirements
such as a title, non-info severity, reproduction, evidence, remediation, or a
dedupe key. `evaluateTransition` returns permission and blockers, and the
reducer refuses blocked transitions without mutating findings.

Dedupe is deterministic: a normalized explicit dedupe key wins, otherwise one
is generated from the title and first asset. Candidate scoring combines key
equality, title-token overlap, shared CWE, and shared assets. Merging keeps the
primary finding, unions tags/assets/CWE/CVE, optionally unions evidence,
reproduction, and references, and removes duplicates.

Selectors cover the selected finding, filtered and sorted findings, paged
digests with facets, stats, dedupe groups and candidates, available transitions,
history availability, bulk helpers, workflow/risk sorting, and overdue
remediation counts.

## API contract

`FindingStudioClient` has two modes:

- Local mode mutates an in-memory store and returns `ApiEnvelope<T>` values.
  It supports query-string list filters, revision conflicts, workflow errors,
  dedupe suggestions and merges, CVSS previews, severity-floored exports, stats,
  and meta information.
- Request mode receives a `request` callback and issues `Request` objects with a
  `content-type` header and `x-v6-request-id`. Failures shaped as `ApiFailure`
  become `FindingClientError` with `code`, `message`, and `details`.

Serializers:

- JSON exports findings with computed dedupe keys.
- Markdown exports headings, severity/state/confidence/CVSS, assets, tags,
  summary, evidence, ordered reproduction steps, and remediation.
- CSV exports a stable header and escapes quotes, commas, and newlines.

## UI surface

`FindingSurface` wires the reducer to components:

- Toolbar with counts and list/detail/CVSS/dedupe view switching.
- Filter bar with text, state, severity, confidence, tag, assignee, dedupe key,
  archived toggle, sort, direction, page size, and facet chips.
- List pane with digests, multi-select, empty states, and pagination.
- Detail pane with CVSS editor, reproduction, evidence, remediation, references,
  workflow buttons, and dedupe metadata.
- Dedupe pane showing groups, candidate scores, reasons, and merge actions.
- Keyboard helpers for next/previous selection, undo/redo, escape, and
  list/detail transitions.
- Notices for success, info, warning, and error outcomes.

CSS uses `v6-` prefixed classes and custom properties for severity, state,
confidence, and remediation tones, with layout and responsive rules for narrow
viewports.

## Testing

`frontend/scripts/v6-finding-studio.test.ts` runs under the repository test
harness (`node:test` with esbuild bundling). It covers:

- Constant, guard, ordering, and transition metadata behavior.
- Known CVSS vectors, round-trip parsing, errors, temporal/environmental
  adjustments, presets, diffs, and explanations.
- Formatting labels, tones, ranks, dates, numbers, tags, CSV, and summaries.
- Reducer history, CRUD, workflow, dedupe, bulk helpers, selectors, and stats.
- Component model helpers and surface helpers.
- Local client endpoints, revision/workflow failures, request mode, exports,
  etags, and snapshot isolation.

## Verification

Run from `frontend`:

```sh
npm run format
npm test
npm run format:check
npm run typecheck
npm run build
```

The feature is intentionally isolated from the Python v6 package and shared
frontend code, so integration is limited to importing `FindingSurface` and its
CSS from an application entry point.
