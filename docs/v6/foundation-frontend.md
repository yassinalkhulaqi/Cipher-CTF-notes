# v6 platform foundation — frontend

This document describes the TypeScript/React half of the v6 platform-foundation
branch. The Python half lives in `src/redscribe/v6/foundation/` and is documented
separately in `foundation-backend.md`. The two halves share the same conceptual
vocabulary: typed events, entity references, capabilities, command specs,
preferences, API envelopes and validation issues.

## Scope

The frontend half is additive. It does not modify the v5 interface kernel, the
global stylesheet, the shared test runner, or any other feature's files. Every
module lives under `frontend/src/features/v6-foundation/`, with a single test
entry point in `frontend/scripts/v6-foundation.test.ts` and a suite manifest in
`frontend/scripts/test-suites/v6-01.json`.

The stylesheet `foundation.css` is self-contained and consumes the existing
`--v5-*` token names as fallbacks. Consumers opt in by importing the stylesheet;
no global style file is edited.

## Module map

### `types.ts`

The contract layer. It defines the closed value sets as `as const` objects with
matching string-union types, so both `EventKind.DOMAIN` and the `EventKind` type
are available. The named sets are:

- `ThemeName`: `light`, `dark`, `slate`, `contrast`
- `Density`: `compact`, `comfortable`, `spacious`
- `MotionPolicy`: `reduced`, `normal`, `full`
- `Locale`: `en`, `fr`, `de`, `es`, `ar`
- `Direction`: `ltr`, `rtl`
- `EventKind`: `domain`, `command`, `preference`, `storage`, `security`,
  `system`, `audit`
- `Severity`: `info`, `success`, `warning`, `error`
- `EntityKind`: `note`, `finding`, `evidence`, `engagement`, `report`,
  `playbook`, `user`, `tag`, `artifact`
- `Capability`: `read`, `write`, `export`, `vault`, `automation`, `graph`,
  `admin`
- `CommandStatus`: `ok`, `denied`, `missing`, `ambiguous`, `failed`

The data interfaces mirror the backend wire shapes: `EventRecord`,
`EventCursor`, `EventDigest`, `EntityId`, `EntityRef`, `EntityLink`, `ApiMeta`,
`ApiEnvelope<T>`, `ApiFailure`, `Preference`, `ValidationIssue`, `CommandSpec`
and `CommandResult`.

Helpers are intentionally pure: parsers normalize case and whitespace and throw
stable messages; predicates narrow unknown values; `canonicalJson` and
`stableChecksum` provide deterministic serialization and a small FNV-1a digest;
`canonicalTopic` and `topicMatches` implement `*` and trailing `.*` patterns;
entity helpers produce and parse the canonical `kind:value` wire form. Wire
bridges (`apiMetaFromWire`, `apiMetaToWire`, `preferenceFromWire`,
`preferenceToWire`) keep camelCase frontend fields separate from the snake_case
backend payloads.

### `events.ts`

A pure event log plus an observable store. The pure functions:

- `appendEvent` / `appendEvents` — validate and append in sequence order.
- `queryEvents` — filter by topic, kind, severity floor, entity and sequence
  window, then sort and page.
- `sinceEvents` / `pageEvents` — sequence cursors.
- `byKind` / `bySeverity` / `byTopic` / `byEntity` — common projections.
- `redactEvents` — recursively mask sensitive field names without mutating the
  input records.
- `replayEvents` — restore from an `EventSnapshot`, rejecting unsupported
  versions and non-increasing sequences.
- `digestEvents` — counts by kind and severity plus a checksum over the ordered
  records.
- `compactEvents` — keep the newest N events per topic and report removals.

`EventStore` wraps the pure functions with an append counter, named subscriptions
with topic/kind/severity filters and captured handler failures. A subscription
returns an unsubscribe function. Snapshot/restore keeps the sequence counter
ahead of retained records.

### `tokens.ts`

The design-token engine. `parseHex`, `formatHex`, `mix`, `lighten`, `darken`,
`saturate`, `complement` and `toRgba` implement color arithmetic. WCAG helpers
compute relative luminance, contrast ratio and AA/AAA levels. Four palettes are
defined in `PALETTES`; `paletteFor` applies the high-contrast overrides.

`buildTokenSet` produces definitions in groups (color, space, type, radius,
border, elevation, motion, layout, z-index) from a `Preference`. Density and
scale affect row heights, spacing and type sizes; motion policy and the
reduced-motion flag affect durations. `tokenMap` emits `--v6-*` custom
properties, `cssVariables` renders a selector block, and `applyTokens` /
`clearTokens` operate on an `HTMLElement`. `contrastReport` and `worstPair`
turn the active palette into an accessibility audit.

### `registry.ts`

`Registry<T>` is a generic immutable-by-convention store with CRUD, iteration,
mapping, snapshot/restore and a validation hook. `CommandRegistry` extends it
with normalized command specs, fuzzy scoring that rewards prefixes, word
boundaries and consecutive characters, canonical key bindings (`Ctrl+Shift+K`,
`Meta+Alt+F5`, function keys, modifier aliases), conflict detection, grouped
search, capability filtering and dispatch with typed `CommandResult` statuses.
`CapabilityRegistry` combines direct grants, named roles, role memberships and
explicit denials into an effective capability set.

### `state.ts`

An immutable reducer for shell state. `ShellCore` holds the active surface,
previous surface, three docks, preferences, selection, palette, focus mode,
drawer state, a status message and a revision. `ShellState` adds undo/redo
stacks. Every mutating action routes through `commit`, which pushes the previous
core onto `past`, clears `future` and bumps the revision; transient actions
(palette query/move, status) keep the undo stack untouched. Selectors cover
surfaces, docks, selection, palette, history, status and validation.

### `api.ts`

`KernelFoundationClient` accepts an injectable `Transport`. The default
transport is `LocalFoundationService`, which handles `health`, `entities`,
`entity`, `events`, `commands`, `dispatch`, `preferences`, `snapshot` and
`validate` entirely in memory using `Request` and `Response` objects; no network
call is made. Every response is an `ApiEnvelope<T>` with request id, paging
metadata, version and an ETag. The client caches envelopes, sends
`if-none-match`, handles `304` from cached data and converts structured failures
into `FoundationClientError` with `code`, `status` and `details`.

### `primitives.tsx`

A small accessible component library: `Button`, `Chip`, `Panel`, `Badge`,
`EmptyState`, `Skeleton`, `Tooltip`, `Toast`, `Field`, `Select`, `Toggle`,
`Tabs`, `Divider`, `Progress`, `IconButton`, `StatusDot`, `KeyCap`,
`ScrollRegion` and `Modal`. Markup uses native semantics where available
(`button`, `select`, `role="switch"`, `role="tablist"`, `role="dialog"`) and
ARIA attributes for labels, descriptions, pressed/selected state and progress
values. Pure class-name and state helpers are exported for unit testing.

### `Shell.tsx`

The application shell composes a header, navigation rail, sidebar, content
region, optional inspector and console, a status bar and overlays for the
responsive drawer and command palette. Focus mode hides the docks and rail.
Keyboard handling is factored into the pure `keyboardAction` helper: Ctrl/Cmd+K
opens the palette, Alt+1…7 switches surfaces, Alt+Arrow cycles surfaces,
Alt+F toggles focus mode, Alt+D toggles the drawer, Ctrl/Cmd+[ and
Ctrl/Cmd+] undo and redo, and Escape closes overlays. An `aria-live="polite"`
region announces surface and status changes.

### `widgets.tsx`

Domain widgets built from the primitives: `HealthCard`, `EventFeed`,
`EntityCard`, `CommandHint`, `PreferencePanel`, `ValidationList`, `MetricTile`
and `QuickActions`. Each widget owns only presentational state (expanded rows,
active filters) and reports intent through callbacks. Pure helpers model
severity tones, event rows, entity kinds, validation groups, metric trends and
capability-gated actions.

### `foundation.css`

A scoped design system. The root block provides `--v5-*` fallbacks, then
`--v6-*` tokens derive from them. Theme blocks (`data-v6-theme`), density blocks
(`data-v6-density`) and RTL rules (`dir="rtl"`) override tokens and directional
properties. Focus rings, reduced-motion media queries, skeleton shimmer,
responsive breakpoints (1200/900/640/480px) and styles for every emitted
`v6-*` class are included.

## Testing

`frontend/scripts/test.mjs` discovers suites from `test-suites/*.json`, so adding
`v6-01.json` is enough to register the test file. The suite uses `node:test` and
`node:assert/strict` and is bundled by esbuild before execution. It covers the
type helpers, token math, event log semantics, registries, the immutable reducer,
the API client (including ETag/304 behavior), and the pure helpers exported by
the component modules.

Verification from `frontend/`:

```
npm run format
npm test
npm run format:check
npm run typecheck
npm run build
```

## Invariants

- Event sequences strictly increase; digests and checksums are deterministic.
- Undo/redo never mutates a previous `ShellCore` object.
- Capability checks are evaluated against effective capabilities, not raw
  grants.
- All API failures are typed; callers never parse ad-hoc error strings.
- Components do not import styles or assets; the stylesheet is opted into by
  the host application.
- No third-party service is contacted by the default client transport.
