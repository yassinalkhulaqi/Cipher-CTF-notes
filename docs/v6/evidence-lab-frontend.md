# RedScribe v6 — Evidence lab (frontend)

This document describes the TypeScript/React half of the
`dev/v6-05-evidence-lab` branch. It owns
`frontend/src/features/v6-evidence-lab/`, the node:test suite
`frontend/scripts/v6-evidence-lab.test.ts` and the manifest
`frontend/scripts/test-suites/v6-05.json`.

## Design rules

- Only dependencies already declared by the frontend are used: `react`,
  `react-dom`, `zustand`, `lucide-react` (the feature itself needs only React
  and Zustand).
- Domain logic lives in pure modules with no React imports, so it can be
  tested by node:test without a DOM.
- Every derived value is computed from state; there is no clock, randomness or
  network access. Digest and chain values are deterministic.
- Components are accessible: labelled controls, listbox/option roles, tablist
  keyboard support, grid keyboard navigation, `aria-live` status lines, focus
  visible outlines and reduced-motion support.
- One CSS file (`evidence-lab.css`) scoped under `.evl-surface`.

## Module map

### `types.ts`

String-union enums mirroring the backend (`EvidenceKind`, `CustodyAction`) with
label/mime tables, guards and total coercions; interfaces for hex dumps,
string hits, entropy reports, digests, signatures, custody events and
verification, bundle items/bundles/diffs, secret rules, redaction hits,
inspection results and API envelopes; limits and helpers (`clamp`,
`utf8Bytes`, `utf8Text`, `toHex`, `fromHex`, `parseOffset`, `formatOffset`,
`formatSize`, `shortDigest`, `canonicalJson`, `countBy`, `bytesEqual`).

### `magic.ts`

The signature table (PNG, JPEG, PDF, ELF, ZIP, GZIP, SQLite), PE/MZ handling,
printable-text fallback, `matchSignature`, `sniffKind`, `hexSignature` and
`signatureFromJson`.

### `hex.ts`

`hexRows(bytes, {offset, length, width})`, ASCII gutter, row rendering
(`00000010  41 42 …  |AB…|`), offset lookups, byte tones, `parseByteRange`
(`start:end`, `start-length`, `start+length`, bare `start`) and paging helpers.

### `strings.ts`

`extractStrings(bytes, {minLength, maxStrings, encoding})` with byte offsets,
`printableRatio`, filtering by text or hex offset, statistics and
`longestString`.

### `entropy.ts`

Shannon entropy per buffer and per window, labels (`very low` … `near random`),
tones, percentages, peak/floor windows, buckets and uniformity checks.

### `digest.ts`

A compact, dependency-free SHA-256 implementation (verified against known
vectors for the empty string, `abc`, multi-block padding boundaries and
UTF-8), `sha256Hex`, `fnv1aHex` and constant-time `digestEqual`.

### `custody.ts`

The same hash-chain construction as the backend:
`expectedChain(event) = sha256(canonicalJson(payload))`, `makeCustodyEvent`,
`appendCustody`, `verifyCustody` (sequence → previous link → chain digest),
grouping, actor filters and timeline summaries.

### `bundles.ts`

Item validation/normalization, sorted unique bundles, manifest rendering and
SHA-256 manifest digests, `diffBundles` (added/removed/changed with field
names), counts, names, stats and immutable `withItem` / `withoutItems` updates.

### `redaction.ts`

Default secret rules (AWS access key, bearer token, JWT, private-key header,
assigned secret, long hex run), `findSecrets` with fresh global regexes (no
`lastIndex` leakage), `redactText`, bounded `redactPreview`, `maskValue` and
`hasSecrets`.

### `api.ts`

Envelope helpers (`makeMeta`, `success`, `failure`, `isApiSuccess`,
`isApiFailure`, `describeEnvelope`, `dataOr`) and `LocalEvidenceClient`: an
in-memory transport with monotonic request ids that registers evidence items,
runs the domain pipeline, maintains a custody chain and a bundle registry, and
dispatches dotted routes (`evidence.inspect`, `custody.append`,
`bundle.diff`, …) returning typed `ApiResult` values.

### `state.ts`

`LabState` plus a pure `reduceLab(state, action)` reducer and selectors
(`selectedItem`, `selectedBytes`, `currentDump`, `currentEntropy`,
`currentStrings`, `currentSignature`, `currentDigest`, `currentPreview`,
`tabBadge`, `diffBadge`, `cycleTab`). A Zustand store
(`useEvidenceLabStore`) exposes the same reducer for embedding.

### `format.ts`

Deterministic text formatting: grouped counts, entropy, ratios, spans,
middle truncation, pluralization, labels, verification text and diff
summaries.

### `components.tsx`

`ItemPicker` (listbox with arrow/Home/End/Enter), `HexViewer` (grid with
offset gutter, byte tones, ASCII gutter, arrow/PageUp/PageDown navigation and a
live byte readout), `StringsTable` (filtered, focusable rows), `EntropyBar`
(`role="meter"` plus window sparkline), `DigestPanel`, `PreviewPane`,
`CustodyTimeline` (form + ordered event list + verification badge),
`BundleDiffView`, `LabTabs` (tablist with roving tabindex), `StatusBar`
(`aria-live`), `PanelHeader` and `EmptyState`.

### `EvidenceLabSurface.tsx`

The composed workspace: header counts, evidence rail with shortcuts, tabbed
main panel, custody form, bundle registration/diff controls and status bar.
`[` / `]` cycle views, `Escape` clears the string filter, and arrow keys move
the hex cursor. Seed items are deterministic buffers (text with fake secrets,
a PNG, a byte ramp and Markdown notes).

## Invariants

1. `hexRows` never returns a row wider than the requested width and its rows
   are contiguous from `baseOffset`.
2. SHA-256 output is 32 bytes; `sha256Hex` is 64 lowercase hex characters.
3. Custody chains start at 64 zeros, are numbered from 1 and verify only when
   every previous link and content digest matches.
4. Bundle manifests sort items by name and reject duplicates; the manifest
   digest ignores the bundle name.
5. Redaction rules are stateless between calls; a shared `RegExp` is never
   reused with `lastIndex` set.
6. The reducer is pure: same state + same action ⇒ same state, and notices use
   a monotonic `tick` instead of a timestamp.

## Accessibility

- Every control has a visible label or `aria-label`; form fields are linked
  with `htmlFor`/`id` from `useId`.
- The hex viewer is a `role="grid"` with row headers, a focusable container
  and a polite status line describing the selected byte.
- Item and bundle lists use listbox semantics with roving `tabIndex`.
- Tabs follow the WAI-ARIA tabs pattern (arrow keys, Home/End, roving
  tabindex, `aria-controls`/`aria-labelledby`).
- The entropy meter exposes `aria-valuemin/max/now/valuetext`.
- All interactive elements have `:focus-visible` outlines; motion is disabled
  under `prefers-reduced-motion`.

## Testing

`frontend/scripts/v6-evidence-lab.test.ts` is a pure-logic node:test suite
covering types, magic, hex, strings, entropy, SHA-256 vectors, custody
tampering, bundles, redaction, the API client, the reducer/selectors and
formatting:

```bash
cd frontend
npm run typecheck
npm test
```

The manifest `scripts/test-suites/v6-05.json` contains
`["v6-evidence-lab.test.ts"]` so `scripts/test.mjs` picks the suite up
automatically.
