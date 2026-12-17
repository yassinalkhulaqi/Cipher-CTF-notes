# v6 accessibility & internationalization — frontend

This document covers the TypeScript/React half of the `dev/v6-16-a11y-i18n`
branch. It owns `frontend/src/features/v6-a11y-i18n/`, the node:test suite
`frontend/scripts/v6-a11y-i18n.test.ts` and the manifest
`frontend/scripts/test-suites/v6-16.json`. The Python half is documented in
`a11y-i18n-backend.md`.

## Scope

The frontend half is additive: it does not modify the v5 interface kernel, the
global stylesheet, the shared test runner or any other feature. It is
self-contained and mirrors the backend vocabulary (rule ids, severities,
locales, reading modes, motion levels, shortcut conflicts) without importing
another feature's modules. Only `react`, `react-dom`, `zustand` and
`lucide-react` are available; this feature needs just React and Zustand.

## Module map

### `types.ts`

The contract layer. Closed value sets are `as const` objects with matching
string-union types: `IssueSeverity`, `RuleId` (17 rules), `Direction`,
`PluralCategory`, `ReadingMode`, `MotionPreference`, `MotionLevel`,
`ConflictKind`, `TextSize` and `Modifier`.

Constants mirror the backend: `RULE_META`, role capability lists
(`INTERACTIVE_ROLES`, `LANDMARK_ROLES`, `NAME_REQUIRED_ROLES`,
`CHECKABLE_ROLES`, `EXPANDABLE_ROLES`, `PRESSABLE_ROLES`, `SELECTABLE_ROLES`,
`LEVELLED_ROLES`), `KNOWN_STATES`, `NODE_ROLES`, WCAG thresholds, limits and
`DEFAULT_SETTINGS`.

Interfaces: `UiNode`, `AuditIssue`, `AuditReport`, `ContrastSample`,
`MessageIssue`, `TranslationResult`, `LocaleCatalog`, `ReadingTokens`,
`MotionContext`, `KeyChord`, `ShortcutSpec`, `KeyboardConflict`,
`A11ySettings`, `ServiceEvent` and the API envelope shapes
(`ApiMeta`, `ApiEnvelope<T>`, `ApiErrorBody`, `ApiFailure`, `ApiReply`).

Pure helpers: locale normalization and direction, WCAG level and threshold
helpers, `validationIssue`/`formatIssue`, `canonicalJson` and `stableChecksum`
(FNV-1a), text utilities and tree factories (`makeNode`, `nodeFromWire`,
`nodeToWire`, `demoTree`).

### `contrast.ts`

WCAG math mirrored from the backend: `parseHexColor`, `parseHexAlpha`,
`formatHexColor`, `linearize`, `relativeLuminance`, `contrastRatio`,
`mixColors`, `compositeColor`, `isDarkColor`, `auditPair`, `auditPalette`,
`paletteMatrix`, `failingSamples`, `contrastSummary`, `worstSample`,
`bestForeground`, `adjustForeground`, `describeRatio` and `thresholdFor`.
Invalid colors raise `ContrastError`.

### `locale.ts`

Plural rules (`pluralCategory`), variant keys (`pluralKey`,
`pluralCandidates`, `basePluralKey`), placeholder scanning and message
formatting with escaping (`placeholders`, `formatMessage`,
`formatMessageSafe`, `renderParameter`), fallback chains (`localeChain`,
`fallbackChain`), catalog indexing and merging, resolution
(`resolveMessage`, `resolveText`), gap and validation helpers
(`missingKeys`, `catalogIssues`), pseudo-localization (`pseudoLocalize`,
`pseudoCatalog`) and `directionLabel`.

### `reading.ts`

`READING_TOKENS` for the three reading modes with labels and descriptions,
`mergeReadingTokens` (validated overrides), motion resolution
(`resolveMotion`, `resolveMotionFrom`) using the same preference table as the
backend, `motionScale`, `motionDuration`, `shouldAnimate`, `motionLabel`, and
CSS variable renderers `readingCss` and `motionCss`.

### `keyboard.ts`

Chord parsing and display (`parseChord`, `formatChord`, `chordId`,
`chordFromPayload`, `chordsEqual`, `keyLabel`, `normalizeKey`), conflict
detection (`detectConflicts`) for duplicates, scope shadows and reserved
chords, registry helpers (`registerShortcut`, `unregisterShortcut`,
`shortcutById`, `shortcutsByScope`, `shortcutScopes`, `matchesChord`,
`hasBlockingConflict`, `shortcutRows`) and the documented
`DEFAULT_SHORTCUTS`.

### `audit.ts`

The audit engine over `UiNode`: `walkTree`, `accessibleName`,
`isNodeFocusable`, `isNodeTabbable`, `nodeTabindex`, `validateStateValue`,
`stateRoleMismatch`, `auditTree`, `buildReport`, `auditScore`, `byRule`,
`summarizeReport`, `ruleCatalog`, `issuesForNode` and `issuesByRule`. It
applies the same rule families as the Python audit and never throws on bad
tree content.

### `state.ts`

A pure reducer plus a Zustand store. `A11yState` holds settings, the tree, the
latest report, catalogs, shortcuts, the resolved motion level, a status line
and a monotonic revision. `A11yAction` covers tree, locale, reading, motion,
settings, shortcut and status transitions. Selectors: `conflictsOf`,
`directionOf`, `tokensOf`, `availableLocales`, `activeCatalog`,
`issuesBySeverity`, `issueCounts`, `failingRules`, `describeState`,
`resolveCatalogLocale`, `canSwitchTo` and `readingModeOptions`.
`useA11yStore` wraps `reduceA11y` for React consumers.

### `api.ts`

A transport-agnostic client. `A11yRoute` names all 20 backend routes;
`A11yTransport` turns an `A11yRequest` into an `ApiReply`. Wire decoders
normalize snake_case payloads (`decodeAuditReport`, `decodeTranslation`,
`decodeSettings`, `decodeShortcut`, `decodeKeyboardConflict`,
`decodeLocaleSummary`, `decodeReadingModeInfo`, `decodeMotionResolution`,
`decodeHealth`, `decodeLocaleCatalog`, `decodeValidationIssues`).
`A11yClient` unwraps envelopes and throws `A11yClientError` (status, code,
details, issues) on error replies. `routingTransport` builds an in-memory
transport from a handler map for tests and the desktop shell.

### `components.tsx`

Accessible React components: `A11yWorkbench` (the composed surface),
`FocusVisibleDemo` (roving tabindex inside a `toolbar` with arrow/Home/End
handling), `LocaleSwitcher` (native radio group with visible labels),
`RtlPreview` (mirrored card driven by `dir`), `ReadingModeSwitcher`
(`radiogroup` with arrow navigation and a live token sample), `MotionControl`,
`AuditResults` (severity filter chips with `aria-pressed`, live region,
per-issue fix hints), `AuditIssueItem`, `ShortcutTable`, `Kbd`,
`ContrastBadge`, `ReadingSample`.

### `a11y-i18n.css`

Scoped under `.v6-a11y`. Uses logical properties throughout
(`padding-inline`, `border-inline-start`, `inset-inline-start`,
`text-align: start`) so RTL mirrors without duplicate rules. Includes
`:focus-visible` outlines, high-contrast and dyslexia reading adjustments,
`prefers-reduced-motion` and `forced-colors` handling, and a
`.v6-a11y__visually-hidden` utility.

## Accessibility notes

- Every interactive element is a native control or a button with the right
  ARIA role, state and keyboard behavior.
- The toolbar and radiogroup implement roving focus; Home/End and arrow keys
  are handled with `preventDefault`.
- Status and filter-count changes are announced through polite live regions.
- Tables use `caption`, `scope="col"` and `scope="row"`; the shortcut table
  is captioned for screen readers.
- Color is never the only signal: severities carry text badges and conflict
  kinds are written out.

## Testing

`frontend/scripts/v6-a11y-i18n.test.ts` contains 56 node:test cases covering
every pure module: locale and contrast math, plural formatting, pseudo
localization, reading tokens, motion resolution, chord parsing and conflict
classes, audit rules, the reducer and selectors, wire decoders and the API
client against an injected transport. Run it through the shared runner:

```bash
cd frontend && npm test
```

The manifest `scripts/test-suites/v6-16.json` lists the suite so the runner
picks it up automatically.

## Usage

```tsx
import { A11yWorkbench } from "./features/v6-a11y-i18n/components";

export function Screen() {
  return <A11yWorkbench />;
}
```

```ts
import { A11yClient, routingTransport } from "./features/v6-a11y-i18n/api";

const client = new A11yClient(routingTransport({ "a11y.health": () => health }));
const summary = await client.health();
```
