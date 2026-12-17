# RedScribe v6 - Capture inbox (backend)

This document describes the Python half of the `dev/v6-09-capture-inbox`
branch. It owns the package `src/redscribe/v6/capture_inbox/` and the test
package `tests/v6_capture_inbox/`. The TypeScript client mirrors the enums,
scores, fingerprints and invariants defined here.

The capture inbox is a universal intake pipeline: raw pasted text is parsed
into typed items, de-duplicated, stored with a monotonic sequence and audit
trail, triaged through an explicit state machine, and expanded into structured
note drafts.

## Design rules

- No wall-clock values and no random identifiers. Every ingest attempt gets
  the next integer of a capture sequence, and an item id is derived from it:
  `cap-<sequence:06d>`. Audit entries are numbered `1..head`.
- Every public model is a frozen slotted dataclass. Queries return immutable
  tuples or fresh dictionaries; callers cannot mutate internal state.
- Validators are deterministic and report structured `ValidationIssue` values
  with stable codes and dotted paths instead of raising from deep helpers. The
  service converts a failed report into `CaptureInboxError`, and the API
  adapter converts that into an error envelope.
- JSON is always encoded with sorted keys and compact separators, so
  fingerprints, draft checksums and snapshot checksums are reproducible.
- The package is self-contained: it imports only the standard library and its
  own modules.

## Module map

### `types.py`

Vocabulary and immutable value objects:

- `CaptureKind`: `url`, `flag`, `hash`, `ip`, `code`, `credential`, `note`
  with `label`, a tie-break `priority` (flag 10 ... note 90), `structured`.
- `HashAlgorithm`: `md5` (32), `sha1` (40), `sha256` (64) with `for_length`.
- `IpScope`: `loopback`, `private`, `link-local`, `multicast`, `reserved`,
  `public`.
- `TriageState`: `new`, `accepted`, `converted`, `rejected`, `snoozed` with
  `terminal` and `open`.
- `TriageAction`: `accept`, `reject`, `snooze`, `wake`, `convert`, `reopen`
  with `label` and `shortcut`.
- `AuditAction`: `captured`, `duplicate`, `triaged`, `converted`, `batch`,
  `template_registered`, `restored`, `cleared`.
- Value objects: `Span`, `UrlParts`, `FlagToken`, `HashToken`, `IpToken`,
  `CodeSnippet`, `CredentialPair` (whose `as_dict` never contains the secret),
  `ShapeScore`, `Classification`, `Candidate`, `Fingerprint`, `CaptureItem`,
  `DuplicateRecord`, `IngestRecord`/`IngestEntry`, `CaptureResult`,
  `TransitionRule`, `AuditEntry`, `NoteTemplate`, `TemplateSection`,
  `NoteDraft`, `ExpansionResult`, `TriageOutcome`, `BatchTriageResult`,
  `ConversionResult`, `ItemPage`, `InboxStats`, `ApiMeta`, `ApiEnvelope`,
  `ApiError`, `ValidationIssue`.
- Helpers: `canonical_json`, `render_value`, `sha256_hex`, `checksum_value`,
  `mask_secret`, `truncate_text`, `collapse_whitespace`, `normalize_tag(s)`,
  `count_by`, `dedupe_preserving_order`.

### `parsers.py`

Span-aware extraction. `ClaimSet` records consumed character ranges so a
character is classified at most once. Phases run by specificity:

1. fenced and indented code blocks;
2. CTF flag tokens (`flag{...}`, `HTB{...}`, any `*CTF{...}` prefix, with body
   validation);
3. absolute URLs (`http`, `https`, `ftp`) decomposed into scheme, host, port,
   path, query and fragment;
4. credential-looking pairs (`user=... password=...`, bare `user:secret`,
   excluding schemes, hosts with ports and times);
5. hex digests (MD5/SHA-1/SHA-256 by length);
6. IPv4 and structurally validated IPv6 addresses with scope classification;
7. free notes, built from the unclaimed fragments of each line and merged
   across consecutive lines.

Public entry points: `extract_candidates`, every `extract_*` phase,
`parse_url`, `parse_flag`, `parse_hash`, `parse_ip`, `parse_credential_line`,
`parse_code_block`, `shape_scores` and `rank_shapes`.

### `classifier.py`

`classify_text` scores the shapes that match a whole piece of text and picks a
winner with deterministic tie-breaking: highest score, then lower
`CaptureKind.priority`, then lexicographic kind value. `classify_capture`
extracts candidates and attaches the ranked alternatives each one could have
matched. `compare_shapes`, `break_tie`, `ranked_kinds` and `is_ambiguous`
expose the ordering directly.

### `fingerprints.py`

Canonical identity per kind, digested as `sha256("<kind>\n<normalized>")`:

| Kind | Normalization |
| --- | --- |
| url | lowercase scheme/host, default ports dropped, `/` for empty path, trailing slash dropped, query pairs sorted |
| flag | lowercase prefix, case-sensitive body |
| hash | lowercase hex with the algorithm prefix |
| ip | compressed address with `v4:`/`v6:` |
| code | newlines normalized, tabs expanded, lines right-stripped, outer blank lines and common indentation removed |
| credential | lowercase identity plus `sha256(secret)` - a fingerprint never embeds a password |
| note | whitespace collapsed, case-folded |

### `triage.py`

The transition table is declared once in `TRANSITIONS`:

```
new ──accept──▶ accepted ──convert──▶ converted (terminal)
 │  │              │  │
 │  └──reject──▶ rejected ──reopen──▶ new
 │  └──snooze──▶ snoozed ──wake──▶ new
 └─────snooze──▶ snoozed ──accept──▶ accepted
```

Rejecting requires a non-blank reason. `resolve` returns a `TriageOutcome` with
`applied`, `invalid_transition`, `terminal_state`, `reason_required` or
`reason_too_long`; `allowed_actions`, `target_state`, `reachable_states` and
`terminal_states` derive everything from the table.

### `templates.py`

Declarative templates: a title pattern, tag patterns and labelled sections
whose fields name item values (`text`, `kind`, `host`, `masked`, ...).
`render_pattern` substitutes only from a closed value map - there is no
expression language and no attribute access. `expand` renders title, tags and
body, validates each tag, and reports unknown placeholders, invalid tags,
missing required fields or an empty body instead of emitting a broken draft.
`TemplateRegistry` seeds the seven built-in templates, enforces unique ids and
validates placeholders. Credential secrets are masked unless
`include_secret=True` is passed explicitly.

### `validation.py`

`ValidationReport` accumulates issues (`error`, `check`, `merge`, `first`,
`as_error`, `as_dict`). Validators cover capture text, kind/state/action values,
tags, fingerprints, reasons, item ids and payloads, template payloads, batch
id lists, audit entries and snapshots. Codes are constants
(`CODE_EMPTY_TEXT`, `CODE_INVALID_KIND`, `CODE_BATCH_TOO_LARGE`, ...).

### `storage.py`

`AuditLog` is append-only with contiguous sequences, paged reads
(`since`, `limit`, `item_id`), per-item and per-action views and snapshots.
`InboxStore` keeps items in capture order, a fingerprint index for
de-duplication, duplicate records and the audit log. `ingest` either stores a
new item or records a duplicate; `set_state` applies a triage result and
appends its audit entry; `snapshot`/`restore` serialize the whole store with a
checksum; `validate` checks id/sequence agreement, fingerprint index
consistency, duplicate references and audit continuity.

### `service.py`

`CaptureInboxService` orchestrates the pipeline: `capture`, `capture_many`,
`preview`, `classify`, `items`, `get`, `triage`, `accept`, `reject`, `snooze`,
`wake`, `reopen`, `convert`, `expand`, `batch_triage`, `templates`,
`register_template`, `duplicates`, `audit_entries`, `stats`,
`health_report`, `validate`, `snapshot`, `restore` and `reset`.
`CaptureInboxError` carries an API error `code`.

### `api.py`

`CaptureInboxApi` is a stateless router returning `ApiReply` values with a
success or error envelope, deterministic ETags and monotonic request ids.
Routes:

| Route | Purpose |
| --- | --- |
| `capture`, `capture.batch` | classify and store raw text |
| `classify`, `preview` | classify without storing |
| `items.list`, `items.get` | filtered, paginated reads |
| `items.triage`, `items.batch` | apply triage actions |
| `items.convert`, `items.expand` | expand a template into a draft |
| `templates.list`, `templates.register` | manage note templates |
| `duplicates.list`, `audit.list` | de-duplication and history |
| `stats`, `validate`, `health` | counters and integrity |
| `snapshot`, `restore` | full state transfer |
| `transitions` | describe the state machine |

## Usage

```python
from redscribe.v6.capture_inbox import CaptureInboxApi, create_service

service = create_service()
api = CaptureInboxApi(service)
reply = api.capture("flag{picoCTF_demo} https://example.com/a?b=1\nnote")
item_id = reply.data()["entries"][0]["item_id"]

api.triage(item_id, "accept")
converted = api.convert(item_id)
print(converted.data()["draft"]["title"])
```

## Invariants

- `cap-<sequence:06d>` always matches its item sequence, and the sequence is
  monotonic across stored items and duplicates.
- A fingerprint digest maps to exactly one stored item; later captures become
  `DuplicateRecord` entries.
- Audit sequences are contiguous from 1; a batch appends one summary entry on
  top of per-item entries.
- Triage only moves along `TRANSITIONS`; `converted` is terminal, and reject
  always records a reason.
- A `NoteDraft` checksum covers its title, body, tags, kind and template id.

## Testing

`tests/v6_capture_inbox/` contains unit suites for types, parsers, classifier,
fingerprints, triage, templates, validation, storage, service and API.
