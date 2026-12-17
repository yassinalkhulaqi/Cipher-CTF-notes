# v6 accessibility & internationalization — backend

This document covers the Python half of the `dev/v6-16-a11y-i18n` branch. It
owns `src/redscribe/v6/a11y/` and `tests/v6_a11y/`. The frontend half is
documented in `a11y-i18n-frontend.md`.

## Design rules

- Standard library only. No network, no external assets, no telemetry.
- Frozen slotted dataclasses for every model; enumerations are closed
  `str, Enum` classes with `parse` classmethods.
- Deterministic behavior: no wall-clock values and no random ids. The service
  orders activity with monotonic integer sequences and a revision counter.
- Canonical JSON (sorted keys, compact separators) for checksums, ETags and
  snapshots, via `redscribe.v6.foundation.types.canonical_json`.
- Structured `ValidationIssue` values with stable codes and dotted paths.
- The package reuses the v6 foundation primitives (`ValidationIssue`,
  `ValidationReport`, `ApiEnvelope`, `ApiMeta`, `ApiError`) and never edits
  `redscribe.v6.__init__`.

## Module map

### `types.py`

The shared vocabulary:

- `IssueSeverity` (`info`, `warning`, `error`) with an ordering `rank`.
- `RuleId`: 17 stable audit rule ids such as `a11y.name.missing` and
  `a11y.contrast.fail`; `RULE_META` documents each with a title, default
  severity and description.
- `NodeRole`: the supported ARIA roles (`button`, `heading`, `main`,
  `navigation`, ...). `UiNode.role` stays free text so unknown roles can be
  modelled and reported by the audit.
- `Direction` (`ltr`, `rtl`), `PluralCategory`
  (`zero`/`one`/`two`/`few`/`many`/`other`), `ReadingMode`
  (`standard`/`dyslexia`/`high-contrast`), `MotionPreference`
  (`full`/`subtle`/`off`), `MotionLevel` with `scale` and `animates`, and
  `ConflictKind`.

Models: `UiNode` (id, role, label, description, text, state, children,
focusable, colors, text size) with `walk()`, `find()`, `size`, `depth` and
`as_dict()`; `AuditIssue`; `AuditReport` with a deterministic score,
per-severity counts and per-rule counts; `ContrastSample`; `MessageIssue`;
`TranslationResult`; `LocaleCatalog`; `ReadingTokens`; `MotionContext`;
`KeyChord`; `ShortcutSpec`; `KeyboardConflict`; `A11ySettings`; `ServiceEvent`;
`RuleMeta`.

Helpers: `normalize_locale` (language lower, region upper), `language_of`,
`direction_for_locale`, `locale_label`, `wcag_level`, `meets_aa`, `meets_aaa`,
`audit_score`, plus `demo_tree()` and `empty_catalogs()` fixtures.

### `contrast.py`

WCAG 2.x math over `#rgb`/`#rgba`/`#rrggbb`/`#rrggbbaa` hex colors:
`parse_hex_color`, `parse_hex_alpha`, `format_hex_color`, `linearize`,
`relative_luminance`, `contrast_ratio`, `mix`, `composite` (alpha blending),
`is_dark_color`, `required_ratio`, `audit_pair`, `audit_palette`,
`palette_matrix`, `failing_samples`, `worst_sample`, `contrast_summary`,
`best_foreground`, `adjust_foreground` (deterministic ramp toward black/white
until a target ratio), `describe_ratio` and `threshold_for`. Parsing failures
raise `ContrastError`.

### `locale.py`

Message handling with `{name}` placeholders and doubled-brace escaping:
`format_message`, `format_message_safe`, `render_parameter`, `placeholders`.
Plural rules: `plural_category` implements CLDR for English (one/other),
Arabic (zero/one/two/few/many/other) and French (one/many/other), with a
one/other default. `plural_key` and `plural_candidates` build the lookup order.
Fallbacks: `locale_chain` (`ar-EG -> ar -> en`) and `fallback_chain` filtered
by availability. `resolve_message` walks catalogs and variants and returns a
`TranslationResult`; failures never raise. `catalog_index`/`merge_catalogs`
group catalogs, `missing_keys` reports gaps, `catalog_issues` validates plural
coverage and placeholder consistency, and `pseudo_localize`/`pseudo_catalog`
produce the `en-XA` expansion locale while preserving placeholders.

### `reading.py`

Reading profiles as token sets in `READING_TOKENS`: standard, dyslexia
friendly (larger type, wider spacing, shorter measure) and high contrast.
`reading_tokens`, `merge_reading_tokens` (validated overrides),
`reading_mode_label`, `reading_mode_description`, `reading_css`. Motion:
`resolve_motion` applies the table below, `motion_scale`, `motion_duration`,
`should_animate`, `motion_label` and `motion_css`.

| preference | reduced motion | essential | resolved |
| ---------- | -------------- | --------- | -------- |
| full       | no             | no        | full     |
| subtle     | no             | no        | subtle   |
| off        | no             | no        | off      |
| any        | yes            | no        | off      |
| any        | yes            | yes       | subtle   |
| off        | no             | yes       | subtle   |

### `keyboard.py`

Chord parsing and a shortcut registry. `parse_chord` accepts aliases
(`cmd`/`super`/`win` -> meta, `option` -> alt, `control` -> ctrl, `esc` ->
escape, arrow shorthands), `format_chord` renders generic or macOS labels,
`chord_id` returns the canonical id and `chord_from_payload` rebuilds a chord
from a string or decoded mapping. `detect_conflicts` reports `duplicate`
(error, same scope), `shadowed` (warning, several scopes) and `reserved`
(warning, browser/OS chords in `RESERVED_CHORDS`). `KeyboardMap` registers,
replaces, removes and snapshots shortcuts, and `DEFAULT_SHORTCUTS` documents
the shipped bindings (`Ctrl+K` palette, `Ctrl+Shift+F` search, ...).

### `validation.py`

The audit engine and payload validators. `audit_ui_tree` walks the tree and
applies: invalid roles, missing accessible names, heading level and order,
empty headings, duplicate ids, missing landmarks/main, positive tabindex,
focusable hidden nodes, unreachable widgets, unknown/invalid/mismatched ARIA
states, contrast failures and invalid colors, list structure and depth guards.
`parse_node_payload` validates and builds a node; `validate_node_payload`,
`validate_settings_payload`, `validate_catalog_payload`,
`validate_catalog_messages`, `validate_contrast_payload`,
`validate_palette_payload`, `validate_shortcut_payload` and
`validate_keyboard_payload` return `ValidationReport` values. `rule_catalog`
feeds API discovery, and `resolve_checked` attaches a `missing_message` issue
to unresolved translations.

### `storage.py`

`A11yStore` is a checksummed document store with an append-only revision log.
`StoredDocument` validates its canonical-JSON body, size and SHA-256 checksum;
`StoredRevision` records version, checksum, label, keys and deletion markers.
The store supports `put`, `get`, `require`, `delete`, `list`, `history`,
`snapshot`/`restore`, `integrity_check`, `is_valid` and `clear`. Codecs
`encode_document`/`decode_document` and `validate_store_payload` mirror the
vault conventions.

### `service.py`

`A11yService` owns the tree, catalogs, settings, keyboard map and store.
Mutations are audited: `set_tree`, `add_catalog`, `switch_locale`,
`set_reading_mode`, `set_motion`, `patch_settings` and `register_shortcut` each
bump the revision counter, append a `ServiceEvent` and persist settings or
catalogs. Regional tags resolve to the closest catalog (`ar-EG` activates
`ar`). Reads: `audit`, `translate`, `motion_level`, `reading_tokens`,
`reading_modes`, `shortcuts`, `conflicts`, `palette_report`, `validate`,
`health`, `snapshot` and `restore`. Failures raise `A11yError(code, message,
issues)` which renders a foundation `ApiError`.

### `api.py`

`A11yApi` exposes 20 routes through `handle(route, payload)` and returns
`A11yReply(status, body)` with a success or error envelope. Request ids are
monotonic (`a11y-000001`), ETags are SHA-256 tags. Routes:

| route | purpose |
| ----- | ------- |
| `a11y.health` | counts and integrity |
| `a11y.rules` | rule metadata |
| `a11y.audit` | audit a payload tree or the current tree |
| `a11y.contrast` | measure one pair |
| `a11y.palette` | audit a named palette |
| `a11y.locales` | catalog listing |
| `a11y.translate` | resolve a key with params/count |
| `a11y.locale.set` | activate a locale |
| `a11y.catalog.put` | add or merge a catalog |
| `a11y.reading.modes` | reading mode catalog |
| `a11y.reading.set` | switch reading mode |
| `a11y.motion.resolve` | resolve without persisting |
| `a11y.motion.set` | persist motion preferences |
| `a11y.shortcuts` | shortcuts and conflicts |
| `a11y.shortcuts.register` | register a shortcut |
| `a11y.shortcuts.conflicts` | conflict listing |
| `a11y.settings.get` / `a11y.settings.set` | preferences |
| `a11y.snapshot` | full snapshot |
| `a11y.validate` | validation and health |

Errors map to stable codes: `unknown_route`, `invalid_request`, `not_found`,
`unknown_locale`, `invalid_tree`, `invalid_settings`, `invalid_shortcut`,
`invalid_catalog`, `invalid_snapshot` and `storage_error`.

### `cli.py`

`A11yCli.run(argv)` renders commands without printing: `audit`, `rules`,
`contrast <fg> <bg> [--large]`, `locales`, `modes`, `translate <key>
[--locale] [--count]`, `keys`, `conflicts` and `help`, with `--json` for
canonical JSON. It returns a `CliResult(exit_code, output)`.

## Invariants

- `UiNode` and every other model is immutable after construction; nested
  mappings and sequences are copied.
- A report's issues are ordered by descending severity, then path, then rule.
- The audit score is `max(0, 100 - 12*errors - 4*warnings - infos)`.
- Request ids, event sequences and revisions only ever increase.
- Snapshots carry a checksum over the canonical payload; restoring an invalid
  snapshot raises `A11yError` with structured issues.

## Usage

```python
from redscribe.v6.a11y import A11yApi, A11yService, UiNode

service = A11yService()
reply = A11yApi(service).audit({"id": "root", "role": "main"})
assert reply.ok
service.switch_locale("ar")
assert service.translate("audit.issues", count=2).text == "مشكلتان"
service.set_tree(UiNode(id="main", role="main"))
assert service.health()["status"] == "ok"
```
