# RedScribe v6 - Theme & motion frontend

This document describes the TypeScript/React half of `dev/v6-17-theme-motion`.
It owns `frontend/src/features/v6-theme-motion/`,
`frontend/scripts/v6-theme-motion.test.ts` and
`frontend/scripts/test-suites/v6-17.json`.

## Layout

```
frontend/src/features/v6-theme-motion/
  types.ts          shared enums, interfaces and guards
  palette.ts        color math, palette derivation, WCAG contrast
  tokens.ts         token vocabulary, merging, diffs, density profiles
  motion.ts         transition catalog and policy resolution
  manifest.ts       CSS custom properties and JSON manifest round-trip
  state.ts          pure reducer + Zustand store + selectors
  api.ts            typed client over the theme JSON routes
  components.tsx    accessible theme lab (React)
  theme-motion.css  scoped styles, density/motion data attributes
frontend/scripts/
  v6-theme-motion.test.ts   node:test suite (33 tests)
  test-suites/v6-17.json    ["v6-theme-motion.test.ts"]
```

## Modules

### types.ts

Mirrors the Python vocabulary: `TokenGroup`, `TokenKind`, `ColorRole`
(22 roles), `ThemeMode`, `Density`, `MotionPolicy`, `MotionKind`, `Easing`,
`WcagLevel` and `ChangeKind`, plus readonly interfaces `TokenSpec`, `Token`,
`Palette`, `ContrastSample`, `ContrastReport`, `DensityProfile`,
`TransitionSpec`, `ResolvedTransition`, `MotionPlan`, `ThemeSpec`,
`TokenChange`, `ThemeDiff`, `ThemeManifest`, `ThemeSummary` and
`ValidationIssue`. Guards (`isHexColor`, `isThemeId`, `isTokenName`,
`isTokenGroup`, `isDensity`, `isMotionPolicy`, ...) validate untrusted wire
values; `normalizeHex`, `levelForRatio`, `requiredRatio`, `themeIdFor` and
`tokenKindFromValue` are the shared helpers.

### palette.ts

sRGB/HSL conversion, `relativeLuminance`, `contrastRatio`,
`bestForeground`, `derivePalette(seed, mode)` (same per-role recipes as the
backend), `paletteMap`, `auditPair`, `auditPalette` over
`DEFAULT_CONTRAST_PAIRS`, `describeRatio`, `composite` and `mix`.

### tokens.ts

`TOKEN_SPECS` is the canonical 75-token vocabulary; `BASE_TOKEN_VALUES` holds
mode-independent values; `buildTokens` combines them with a derived palette.
`mergeTokens`, `tokenList`, `tokensByGroup`, `tokenValue`, `diffTokens`,
`summarizeChanges`, `missingRequiredTokens` and `validateTokenMap` operate on
flat `TokenMap` records. Theme builders (`themeSpec`, `buildTheme`,
`withTokens`, `withDensity`, `withMotion`) return immutable `ThemeSpec`
values, and `DENSITY_METRICS`/`densityOverrides`/`densityProfile` implement the
compact/comfortable/spacious overrides.

### motion.ts

`TRANSITIONS` declares ten named transitions; `resolveMotion(policy)` returns
a `MotionPlan` with halved durations for `subtle` (emphasis capped at
`EMPHASIS_CAP_MS`) and zeroed durations for `off`. `motionVariables` renders
`--rs-motion-*` custom properties, and `transitionByName`,
`transitionsByKind`, `animatedTransitions`, `motionSummary` and
`describeTransition` support the inspector.

### manifest.ts

CSS rendering: `escapeIdentifier`, `escapeCssValue` (rejects declaration
breakers), `cssVariableName`, `validateSelector`, `declaration`, `tokensToCss`,
`valuesToCss`, `themeStylesheet`, `minifyCss`, `countDeclarations`. Manifest
handling: `manifestFromTheme`, `manifestDocument`, `manifestToJson`,
`validateManifest` (structured issues), `manifestFromJson` (throws
`ManifestValidationError`), `manifestToTheme`, `manifestRoundTrip` and
`manifestSummary`. Canonical JSON is implemented locally so the bundle has no
Node-only dependencies.

### state.ts

A pure reducer (`themeLabReducer`) over `ThemeLabState`
(`theme`, `density`, `motion`, `selectedTransition`, `playing`, `overrides`,
`status`, `revision`) with actions `seed/set`, `mode/set`, `mode/toggle`,
`density/set`, `motion/set`, `transition/select`, `transition/play`,
`transition/stop`, `tokens/override`, `status/set` and `state/reset`. Invalid
seeds leave the theme untouched and set an error status; every action bumps the
monotonic revision. The Zustand hook wraps the reducer, and selectors
(`paletteOf`, `contrastOf`, `motionPlanOf`, `metricsOf`, `profileOf`,
`stylesheetOf`, `diffAgainst`) derive views without storing them.

### api.ts

`ThemeRoute` lists the 20 backend routes. `ThemeClient` wraps a
`ThemeTransport` function and decodes `ApiEnvelope`/`ApiFailure` replies,
throwing `ThemeClientError` with the backend code, details and `issues()`.
Methods cover health, list, get, tokens, palette, derive, contrast, css,
manifest get/put, register, activate, density, motion resolve/set, diff,
revisions, rollback, snapshot and validate.

### components.tsx + theme-motion.css

`ThemeLab` composes `SeedPicker` (labelled hex input with `aria-invalid`,
mode toggle), `DensitySwitcher` (a `radiogroup` with roving tabindex and
arrow/Home/End keys), `MotionInspector` (labelled selects, play/stop buttons
disabled when motion resolves static, live summary), `PaletteSwatches` (a
semantic list of 22 role swatches), `ContrastChecker` (a captioned table with
pass/fail badges and an inline contrast chip) and `TokenTable` (collapsible
groups). Status text is in polite live regions. The CSS is scoped to
`.v6-theme`, driven by `data-density`/`data-motion`, respects
`prefers-reduced-motion`, and defines visible focus styles and sample
keyframes.

## Usage

```tsx
import { ThemeLab } from "./features/v6-theme-motion/components";

export function App() {
  return <ThemeLab />;
}
```

Pure logic without React:

```ts
import { derivePalette, auditPalette } from "./features/v6-theme-motion/palette";
import { resolveMotion } from "./features/v6-theme-motion/motion";
import { buildTheme, diffTokens } from "./features/v6-theme-motion/tokens";

const palette = derivePalette("#ff8800", "light");
const report = auditPalette(palette);
const plan = resolveMotion("subtle");
const theme = buildTheme("#ff8800", "light");
diffTokens(theme.tokens, buildTheme("#3366ff", "dark").tokens);
```

## Invariants

1. Pure modules import only other feature modules - no browser globals, no
   Node built-ins - so node:test can bundle and run them.
2. `derivePalette` is deterministic and returns every `ColorRole`.
3. Derived palettes pass `DEFAULT_CONTRAST_PAIRS`; `primary-contrast` clears
   4.5:1 on `primary`.
4. `resolveMotion("off")` yields no animated transitions; `subtle` halves
   durations and caps emphasis.
5. CSS values are escaped; a token can never close a declaration or rule.
6. `manifestRoundTrip(theme)` preserves id, tokens, density and motion.
7. Every reducer action increments `revision`; `state/reset` returns the
   initial state.
8. Interactive controls are labelled, keyboard reachable and have visible
   focus.

## Verification

```bash
cd frontend
npm run typecheck
npm test
node node_modules/prettier/bin/prettier.cjs --check src/features/v6-theme-motion scripts/v6-theme-motion.test.ts
```
