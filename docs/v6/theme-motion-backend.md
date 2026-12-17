# RedScribe v6 - Theme & motion backend

This document describes the Python half of `dev/v6-17-theme-motion`. It owns
`src/redscribe/v6/theme/` and `tests/v6_theme/`. The TypeScript client mirrors
the enums, token vocabulary, envelopes and routes defined here; see
`theme-motion-frontend.md`.

## Design rules

- **No clocks, no randomness.** Ordering uses monotonic integer sequences
  (`ServiceEvent.sequence`, `ThemeStore` revisions, API request ids).
- **Frozen slotted dataclasses.** Every model is immutable and validated in
  `__post_init__`; collections are copied into tuples or fresh dicts.
- **Canonical JSON.** Checksums, ETags and manifests use
  `canonical_json` (sorted keys, compact separators, ASCII), so two processes
  produce byte-identical output.
- **Structured validation.** Validators never raise from deep helpers; they
  return a `ValidationReport` of `ValidationIssue(code, message, path)` values
  with stable codes.
- **Deterministic derivation.** A palette depends only on `(seed, mode)`, and a
  motion plan depends only on `(policy, transitions)`.

## Module map

### types.py - the contracts

Enums: `TokenGroup` (`color`, `spacing`, `radius`, `typography`, `elevation`,
`z`, `motion`), `TokenKind`, `ColorRole` (22 semantic roles such as
`background`, `surface`, `text-muted`, `primary-contrast`, `focus`),
`ThemeMode`, `Density`, `MotionPolicy` (`full`/`subtle`/`off`), `MotionKind`
(`enter`/`exit`/`emphasis`/`layout`), `Easing`, `WcagLevel` and `ChangeKind`.

Models: `TokenSpec`, `Token`, `TokenSet`, `Swatch`, `Palette`,
`ContrastSample`, `ContrastReport`, `DensityProfile`, `TransitionSpec`,
`ResolvedTransition`, `MotionPlan`, `ThemeSpec`, `ThemeSummary`,
`TokenChange`, `ThemeDiff`, `ThemeRevision`, `ThemeManifest` and
`ServiceEvent`.

Helpers: `normalize_hex`, `normalize_theme_id`, `theme_id_for`,
`token_group_from_name`, `token_kind_from_value`, `level_for_ratio`,
`required_ratio`, `token_spec`, `base_token_values`, `density_overrides` and
`density_profile`.

The canonical vocabulary is `DEFAULT_TOKEN_SPECS` (75 tokens): 22 color roles,
11 spacing steps, 6 radii, 16 typography tokens, 5 elevations, 6 z-layers, 4
durations and 5 easings.

### palette.py - color math

sRGB/HSL conversion (`hex_to_rgb`, `rgb_to_hsl`, `hsl_to_hex`, `shift_hsl`),
WCAG luminance and contrast (`relative_luminance`, `contrast_ratio`), and
`derive_palette(seed, mode)`, which applies a fixed per-role recipe to the
seed hue. `primary-contrast` is picked from black/white by measured contrast,
not by a lightness threshold. `audit_palette` measures the default semantic
pairs (text on background/surface, muted text, primary contrast, focus,
strong border) at 4.5:1 for normal text and 3:1 for large text/UI.

### motion.py - choreography

`BUILTIN_TRANSITIONS` declares ten named transitions across all four motion
kinds. `resolve_motion(policy)` returns a `MotionPlan`:

| Policy   | Duration             | Emphasis                    | `animate` |
| -------- | -------------------- | --------------------------- | --------- |
| `full`   | authored             | authored                    | yes       |
| `subtle` | halved (floor)       | capped at `EMPHASIS_CAP_MS`  | yes       |
| `off`    | `0ms`, easing linear | `0ms`                       | no        |

`motion_css_variables` renders the plan as `--rs-motion-*` properties.

### css.py - custom properties

`css_variable_name` escapes token names into `--rs-<group>-<name>`.
`escape_css_value` rejects `;`, braces, angle brackets, quotes, backslashes and
control characters so a token cannot terminate a declaration; `validate_selector`
does the same for selectors. `tokens_to_css`, `palette_css`, `density_css`,
`motion_css`, `theme_variables` and `theme_stylesheet` emit sorted,
deterministic CSS; `minify_css` and `count_declarations` help tests.

### manifest.py - interchange

`manifest_from_theme` projects a theme onto `ThemeManifest`;
`manifest_to_json` serializes it canonically with a SHA-256 checksum over the
payload minus the checksum; `manifest_from_json` validates and verifies it,
raising `ManifestError` with structured issues. `manifest_roundtrip` proves the
encode/decode pair is lossless, and `manifest_diff`/`manifest_summary` support
review tooling.

### validation.py - structured checks

Codes: `invalid_token`, `unknown_token`, `missing_token`, `token_group_mismatch`,
`token_kind_mismatch`, `invalid_color`, `invalid_seed`, `invalid_mode`,
`invalid_density`, `invalid_motion`, `invalid_transition`, `duplicate`,
`unsupported_schema`, `contrast_failure` and `invalid_manifest`.

Entry points: `validate_token_name`, `validate_token_value`, `validate_token`,
`validate_token_payload`, `validate_token_map` (with `require_specs` and
`allowed`), `validate_palette_payload`, `validate_palette`,
`validate_transition_payload`, `transition_from_payload`,
`validate_manifest_payload`, `manifest_from_payload`,
`validate_theme_payload`, `theme_from_payload`, `validate_theme_spec` and
`contrast_issues`.

### storage.py - the registry

`ThemeStore` keeps the current `StoredTheme` per id plus a bounded
append-only history (`MAX_REVISIONS = 32`, `MAX_THEMES = 128`). Every entry
is checksummed with SHA-256 over canonical JSON and verified on read.
Operations: `put`, `get`, `require`, `list`, `revisions`, `rollback`, `diff`,
`delete`, `integrity_check`, `snapshot`, `snapshot_json` and `restore`.
`encode_theme`/`decode_theme` are the document codecs.

### service.py - orchestration

`ThemeService` installs the three built-in themes (`redscribe-light`,
`redscribe-dark`, `redscribe-contrast`), tracks the active theme, density and
motion policy, and records sequenced events. Methods: `themes`, `theme`,
`register`, `activate`, `set_density`, `set_motion_policy`, `palette`,
`contrast`, `stylesheet`, `manifest`, `export_manifest`, `import_manifest`,
`derive`, `diff`, `revisions`, `rollback`, `checksum`, `validate`, `health`,
`snapshot`, `restore` and `summary`. `ThemeError` carries a stable code and
issues and renders to `ApiError`.

Module helpers `build_theme`, `tokens_for_palette` and `builtin_themes` are
pure and shared with tests.

### api.py - the envelope facade

20 routes handled by `ThemeApi.handle(route, payload)` returning
`ThemeReply(status, body)`:

`theme.health`, `theme.tokens`, `theme.palette`, `theme.derive`,
`theme.contrast`, `theme.css`, `theme.manifest.get`, `theme.manifest.put`,
`theme.list`, `theme.get`, `theme.register`, `theme.activate`,
`theme.density.set`, `theme.motion.resolve`, `theme.motion.set`, `theme.diff`,
`theme.revisions`, `theme.rollback`, `theme.snapshot`, `theme.validate`.

Request ids are monotonic (`theme-000001`), ETags are SHA-256 over canonical
JSON, and errors map to stable codes (`not_found`, `invalid_request`,
`invalid_theme`, `invalid_manifest`, `invalid_seed`, `invalid_density`,
`invalid_motion`, `invalid_snapshot`, `storage_error`, `unknown_route`).

### cli.py - the command facade

`ThemeCli.run(argv)` dispatches `themes`, `show`, `derive`, `contrast`, `css`,
`manifest`, `diff`, `density`, `motion`, `health` and `help`. Output is an
aligned table or canonical JSON; `parse_options` splits `--key value` pairs.

### __init__.py

Re-exports the public surface in a sorted `__all__` (228 names).

## Usage

```python
from redscribe.v6.theme import ThemeService, build_theme, derive_palette

service = ThemeService()
service.activate("redscribe-dark")
service.set_density("compact")
service.set_motion_policy("subtle")

palette = derive_palette("#ff8800", "light")
print(palette.color("primary-contrast"))

custom = build_theme("theme-custom-aa00ff", "Brand", "#aa00ff", "dark")
service.register(custom)
print(service.stylesheet("theme-custom-aa00ff"))
print(service.export_manifest("theme-custom-aa00ff"))
```

## Invariants

1. `derive_palette(seed, mode)` is idempotent and defines every `ColorRole`.
2. `primary-contrast` always reaches at least 4.5:1 on `primary`.
3. `resolve_motion("off")` returns every transition name with `animate=False`
   and `duration_ms == 0`.
4. `manifest_roundtrip(theme).as_dict() == theme.as_dict()`.
5. A `ThemeStore` revision is immutable; `rollback` appends a new revision.
6. Snapshot restore reproduces the exact store contents and checksums.
7. No module reads the clock, the environment or a random source.

## Verification

```bash
python3 -m ruff check .
python3 -m ruff format --check .
PYTHONPATH=src python3 -m mypy src
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib tests/v6_theme/
```
