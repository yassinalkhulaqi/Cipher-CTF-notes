# v6 security & privacy — frontend

This document covers the TypeScript/React half of the
`dev/v6-15-security-privacy` branch. The Python half lives in
`src/redscribe/v6/security/` and is documented in
`security-privacy-backend.md`. Both halves share the same wire vocabulary:
privacy modes and capabilities, secret kinds, confidence levels, audit kinds,
recovery statuses and the short-key envelope format.

## Scope

Everything lives under `frontend/src/features/v6-security-privacy/`, with one
test entry point (`frontend/scripts/v6-security-privacy.test.ts`) and a suite
manifest (`frontend/scripts/test-suites/v6-15.json`). The stylesheet
`security-privacy.css` is self-contained and consumes the existing `--v6-*` /
`--v5-*` tokens with literal fallbacks; no shared file is edited.

Dependencies are limited to what the workspace already declares: `react`,
`react-dom`, `zustand` and `lucide-react` (unused here).

## Module map

### `types.ts`

The contract layer, mirroring the backend:

- Closed sets as `as const` objects with matching string unions:
  `PrivacyMode`, `PrivacyCapability`, `SecretKind`, `Confidence`, `AuditKind`,
  `RecoveryStatus`, `Severity`.
- Wire interfaces: `SealedEnvelopeWire`, `KeySlotSummary`,
  `SecretRecordSummary`, `SecretAccessWire`, `RecoverySummary`,
  `RecoveryIssueWire`, `RecoveryOutcomeWire`, `ScanFindingWire`,
  `ScanSummaryWire`, `ScanResultWire`, `RedactionSpanWire`,
  `RedactionResultWire`, `PrivacyStateWire`, `RotationResultWire`,
  `PrivacyPostureWire`, `AuditEntryWire`, `AuditQueryWire`, `ApiMeta`,
  `ApiEnvelope<T>`, `ApiFailure`, `ValidationIssue`.
- Pure helpers: `is*`/`parse*` guards for every closed set,
  `capabilitiesForMode` and `allowsCapability` (the default policy),
  `modeLabel`, `modeDescription`, `modeRestricted`, `auditLabel`,
  `maskSecret`, `normalizeRecoveryCode`, `groupRecoveryCode`,
  `isRecoveryCode`, `redactRecoveryCode`, `confidenceRank`,
  `highestConfidence`, `severityForConfidence`, `canonicalJson`,
  `stableChecksum` (FNV-1a), API metadata/envelope guards,
  `validationIssue`, `formatIssue`, `firstIssue`, `issuesAt`,
  `validatePrivacyMode`, `validateRecoveryCodeInput`,
  `validatePassphrasePolicy`, `passphraseScore`, `validateSealedEnvelope`,
  `summarizePosture`, `postureIsHealthy`, `describeFinding`,
  `auditEntryLabel`, `formatBytes`, `truncateText`, `clampLimit`.

Masking rule: a preview keeps at most a two-character prefix and suffix and
always inserts four mask characters, so the full secret is never rendered.

### `scanning.ts`

The client-side detector set mirrors the backend families (`aws.access_key`,
`aws.secret_key`, `github.token`, `slack.token`, `stripe.secret_key`,
`private_key.block`, `jwt.compact`, `password.assignment`, `generic.api_key`,
`bearer.token`, `recovery.code`). `scanText` resolves overlapping matches by
confidence, then span length, then rule id, and returns findings in document
order with masked previews. `shannonEntropy`, `looksHighEntropy` and
`highEntropyCandidates` implement the conservative entropy heuristic.
`summarizeFindings`, `containsSecret`, `redactPreview`, `findingsByKind`,
`ruleIds` and `validateRules` complete the module.

### `redaction.ts`

`RedactionRule` and `DEFAULT_REDACTION_RULES` mirror the backend policy.
`redactText` returns the rewritten text, the replaced `RedactionSpanWire[]`
and per-rule counts; overlaps resolve leftmost-first with declaration order as
the tie-breaker. `policyPreview` renders a truncated, log-safe preview, and
`redactValue` walks nested structures. `mergeRules`, `validateRedactionRules`
and `spanSignature` support policy composition and deterministic tests.

### `state.ts`

A pure reducer plus a zustand vanilla store:

- `SecurityPrivacyCore`: mode, capabilities, posture, scan result, selected
  finding, audit entries, rotation dialog, recovery codes/outcome, status,
  issues and revision.
- `SecurityPrivacyState`: the core plus bounded `past`/`future` history
  (`MAX_HISTORY = 20`).
- `reduceSecurity(state, action)` handles `mode/set`, `posture/set`,
  `scan/*`, `audit/set`, `rotation/*`, `recovery/*`, `issues/set`,
  `status/set`, `history/*` and `state/hydrate`. Undoable actions are recorded
  in history; transient actions are not.
- `createSecurityStore()` wraps the reducer with `createStore` from
  `zustand/vanilla` and exposes `dispatch`, `getState` and the raw store.
- Selectors and helpers: `can`, `findingCount`, `activeFinding`,
  `modeSummary`, `rotationReady`, `rotationIssues`, `replayActions`,
  `actionLabel`, `historyDepth`, `futureDepth`, `lastHistoryLabel`.

Rotation validation is client-side and mirrors the server: a current
passphrase, a new passphrase of at least twelve characters, a matching
confirmation and a new value distinct from the old one.

### `api.ts`

`SecurityClient` is a typed HTTP client over an injectable `Transport`
(`fetch` by default). It exposes every backend route as a method (`posture`,
`mode`, `setMode`, `createKeyring`, `rotateKeyring`, `sealSecret`,
`openSecret`, `secrets`, `issueRecoveryCodes`, `consumeRecoveryCode`,
`recovery`, `scan`, `redact`, `audit`, `integrity`, `snapshot`, `restore`,
`validate`, `describe`). Requests carry `x-v6-request-id` (monotonic,
`sec-000001`) and `x-v6-version`. Failures raise `SecurityClientError` with the
structured `code`, `status` and `details`; malformed envelopes raise
`invalid_envelope`. Helpers: `queryString`, `routeUrl`, `padRequestId`,
`envelopeOf`, `envelopeData`, `describeClientError`, `issuesFromError`,
`sealedEnvelopeSize`, `isRedactedAccess`.

### Components

- `PosturePanel` (`PosturePanel.tsx`): an accessible summary of mode, slots,
  sealed records, recovery inventory, audit head and checksum, with an
  optional refresh action and a live health pill.
- `PrivacyModeSwitcher` (`PrivacyModeSwitcher.tsx`): a `radiogroup` of the
  three modes with roving tabindex and Arrow/Home/End keyboard navigation,
  per-mode descriptions and capability counts, and a proof badge when leaving
  a locked mode.
- `SecretScanResults` (`SecretScanResults.tsx`): a keyboard-navigable
  `listbox` of masked findings with confidence badges, a live detail region
  for the selected span and the redacted text preview.
- `KeyRotationDialog` (`KeyRotationDialog.tsx`): a modal dialog with labelled
  password fields, an accessible strength meter, inline validation, Escape to
  close, focus moved to the first field on open, and a success summary.
- `index.ts` re-exports the components, client and store.

### `security-privacy.css`

Panel, stat grid, pills, mode cards, badges, findings listbox, dialog, form,
strength meter and audit list styles. Every interactive element has a
`:focus-visible` ring, and motion is disabled under `prefers-reduced-motion`.

## Invariants

1. Components render only masked values; the backend never sends plaintext in
   restricted modes anyway.
2. All parsing helpers throw stable messages and never coerce unknown enum
   values silently.
3. The reducer is pure: the same state and action always produce the same
   result, and history is bounded.
4. The store is a thin wrapper: every transition goes through
   `reduceSecurity`.
5. The client sends canonical, versioned requests and maps every failure mode
   (structured error, HTTP error, malformed envelope) to a typed exception.

## Usage

```tsx
import {
  KeyRotationDialog,
  PosturePanel,
  PrivacyModeSwitcher,
  SecretScanResults,
  createSecurityStore,
} from "./features/v6-security-privacy";

const store = createSecurityStore();
store.dispatch({ type: "mode/set", mode: "redacted" });

<PosturePanel posture={posture} mode={store.getState().mode} />
<PrivacyModeSwitcher
  mode={store.getState().mode}
  onChange={(mode) => store.dispatch({ type: "mode/set", mode })}
/>
<SecretScanResults result={scan} selected={0} onSelect={() => {}} />
<KeyRotationDialog
  open={dialogOpen}
  onSubmit={(oldPassphrase, newPassphrase) =>
    client.rotateKeyring(oldPassphrase, newPassphrase)
  }
  onClose={() => setDialogOpen(false)}
/>
```

## Tests

`frontend/scripts/v6-security-privacy.test.ts` is a node:test suite covering
the pure layers: enum guards and masking, recovery helpers, canonical JSON,
API envelope guards, validation helpers, entropy heuristics, scanner overlap
resolution and preview masking, redaction spans and policies, the full state
reducer (mode, scan, rotation, recovery, history, hydration), the zustand
store and the API client against stub transports (success, structured failure,
HTTP failure, malformed envelope, request ids and bodies).

```
cd frontend && npm test
```
