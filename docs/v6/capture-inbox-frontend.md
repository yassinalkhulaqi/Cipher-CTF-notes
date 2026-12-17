# RedScribe v6 - Capture inbox (frontend)

This document describes the TypeScript/React half of the
`dev/v6-09-capture-inbox` branch. It owns
`frontend/src/features/v6-capture-inbox/`,
`frontend/scripts/v6-capture-inbox.test.ts` and the suite manifest
`frontend/scripts/test-suites/v6-09.json`. It never edits shared frontend
files: the feature CSS is its own file and is imported by its own components.

## Design rules

- Pure logic first. Parsing, classification, fingerprints, triage, template
  expansion, selectors and the state reducer are plain functions with no React
  or DOM dependency, so they can be tested with `node:test`.
- Immutable data. Every model is a `readonly` interface, and reducers return
  new objects instead of mutating state.
- Deterministic output. Item ids come from a monotonic sequence, shapes are
  ranked by score then kind priority, and fingerprints are SHA-256 digests.
- Dependencies are limited to what `frontend/package.json` already declares:
  `react`, `react-dom`, `zustand` and `lucide-react`.
- Accessibility is part of the contract: labelled controls, listbox semantics
  with `aria-activedescendant`, keyboard handlers for every triage action,
  `aria-live` status output and visible `:focus-visible` rings.

## Module map

### `types.ts`

The shared vocabulary: `CaptureKind`, `HashAlgorithm`, `IpScope`,
`TriageState`, `TriageAction`, `AuditAction`, `SortOrder`, their label and
priority maps, constants, every view model (`CaptureItem`, `Candidate`,
`Classification`, `TriageOutcome`, `AuditEntry`, `NoteTemplate`, `NoteDraft`,
`InboxStats`, `ItemPage`, `InboxFilters`, envelopes) and helpers
(`canonicalJson`, `maskSecret`, `truncateText`, `collapseWhitespace`,
`normalizeTags`, `parseKind`, `hashAlgorithmForLength`, `displayText`).

`canonicalJson` mirrors Python's
`json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=True)`, so
checksums computed in the browser equal the backend's.

### `digest.ts`

A synchronous SHA-256 (FIPS 180-4) over UTF-8 bytes. SubtleCrypto is async and
absent in plain node contexts, while fingerprints must be byte-identical to the
Python backend. Verified against the standard empty-string and `abc` vectors.

### `parse.ts`

The parsing phases and classification, mirroring the Python parsers:

- `ClaimSet` prevents double classification;
- `parseUrl`, `parseFlag`, `parseHash`, `parseIpv4`, `parseIpv6`,
  `parseCredentialLine`, `parseCodeBlock`, `looksLikeCode`, `isFencedText`;
- `extractCodeBlocks`, `extractFlags`, `extractUrls`, `extractCredentials`,
  `extractHashes`, `extractIps`, `extractNotes`, `extractCandidates`;
- `shapeScores`, `compareShapes`, `breakTie`, `rankShapes`, `classifyText`,
  `classifyCapture`, `isAmbiguous`.

IPv6 validation is structural (group counts, hex groups, compression) rather
than a full address library; scopes are inferred from well-known prefixes.

### `fingerprint.ts`

`normalizeUrl`, `normalizeFlag`, `normalizeHash`, `normalizeIp`,
`normalizeCode`, `normalizeCredential`, `normalizeNote`, `normalizeFor`,
`fingerprintText`, `fingerprintItem` and `fingerprintGroups`. Credential
secrets are hashed before entering a normalized string.

### `triage.ts`

The transition table (`TRANSITIONS`) plus `findTransition`, `isAllowed`,
`targetState`, `allowedActions`, `reachableStates`, `terminalStates` and
`resolveTransition`, which returns an outcome with the same codes as the
backend (`applied`, `invalid_transition`, `terminal_state`, `reason_required`,
`reason_too_long`).

### `templates.ts`

`BUILTIN_TEMPLATES` mirrors the seven backend templates,
`DEFAULT_TEMPLATE_IDS` maps each kind to its default, `renderPattern`
substitutes from a closed value map, `expandTemplate` validates tags and
required fields and computes the draft checksum, and `TemplateCatalog` manages
registration. `defaultTemplateFor` and `templateFor` expose the catalog.

### `selectors.ts`

View-model helpers: `sortItems` (recent, oldest, kind, state), `matchesQuery`,
`filterItems`/`visibleItems`, `clampIndex`, `moveSelection`, `selectedItem`,
`shortcutAction`, `countKinds`, `countStates`, `duplicateCounts` and
`itemBadges`.

### `state.ts`

`InboxState` holds items, duplicates, audit entries, the sequence, the capture
draft, filters, sort, query, selection, status and the last outcome.
`inboxReducer` is a pure reducer over `InboxAction` (`draft`, `capture`,
`filter/*`, `select`, `move`, `triage`, `convert`, `batch`, `reset`);
`captureIntoState` classifies text, fingerprints candidates, skips duplicates,
allocates sequences and appends audit entries; `applyTriage` and `applyBatch`
drive the state machine. `useInboxStore` wraps the reducer with zustand and
`keyboardIntent` maps `j`/`k` and the action shortcuts.

### `api.ts`

The typed client: route names (`ROUTES`), `Transport`, envelope/error guards,
`CaptureInboxApiError`, `httpTransport(baseUrl)`, wire mappers
(`itemFromWire`, `templateFromWire`, `statsFromWire`, ...) and
`CaptureInboxClient` with `capture`, `captureBatch`, `classify`, `preview`,
`listItems`, `getItem`, `triage`, `batch`, `convert`, `expand`, `templates`,
`registerTemplate`, `duplicates`, `audit`, `stats`, `validate`, `snapshot`,
`restore`, `transitions` and `health`.

## Components

- `KindBadge` - icon, label and confidence for a capture kind.
- `CaptureBar` - labelled quick-capture textarea with a live classification
  preview, Ctrl/Cmd+Enter submit and a clear action.
- `InboxList` - a `listbox` of items with kind badges, triage state, duplicate
  indicators and fingerprint prefixes. Keyboard: `j`/`k` (or arrows) move,
  `Home`/`End` jump, `a` accept, `r` reject, `s` snooze, `w` wake, `c` convert,
  `o` reopen.
- `ItemDetail` - metadata table, masked credential text, state-aware action
  buttons, a reason field (required for reject), template selection and the
  conversion preview with draft title, tags, body and checksum.
- `CaptureInboxSurface` - composes the bar, batch actions, shortcut legend,
  filters (search, kind, state, sort), list, detail and the `aria-live`
  status line.

## Styling

`capture-inbox.css` imports the shared v4 design tokens and defines only
`ci-*` classes: a three-column work area that collapses to one column below
1100px, per-kind badge colors, state chips, focus-visible rings and a
`prefers-reduced-motion` fallback.

## Usage

```tsx
import { CaptureInboxSurface } from "./features/v6-capture-inbox";
import { CaptureInboxClient, httpTransport } from "./features/v6-capture-inbox/api";

const client = new CaptureInboxClient(httpTransport("/api/v6/capture-inbox"));

export function InboxRoute() {
  return <CaptureInboxSurface title="Capture inbox" subtitle="Triage everything" />;
}
```

The surface currently drives the local zustand store; pass the client into your
own container to persist captures through the loopback API.

## Testing

`frontend/scripts/v6-capture-inbox.test.ts` is a `node:test` suite covering
helpers, SHA-256 vectors, parsers, classification tie-breaking, extraction,
fingerprints, triage, templates, selectors, the reducer and the API client with
a fake transport. It is registered in `scripts/test-suites/v6-09.json`, which
`scripts/test.mjs` discovers automatically.
