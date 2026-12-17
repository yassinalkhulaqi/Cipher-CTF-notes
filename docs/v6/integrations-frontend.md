# RedScribe v6 — Integrations frontend

This document describes the JavaScript half of the `dev/v6-22-integrations`
branch: the feature package `frontend/src/features/v6-integrations/`, its
node:test suite `frontend/scripts/v6-integrations.test.ts` and the manifest
`frontend/scripts/test-suites/v6-22.json`.

## Purpose

The feature surfaces the local adapter framework in the UI:

- an **integration gallery** of adapter cards with capability chips, enabled
  state and revision;
- an **adapter configuration form** driven by manifest config fields
  (text, number, boolean, enum, secret, JSON);
- a **consent dialog** that lists requested capabilities and records an
  explicit grant or denial;
- an **audit log** with adapter filtering and outcome tones.

Everything is local-first. The frontend talks to the same domain through
`LocalIntegrationsService`, an in-memory implementation of the 15 backend
routes, so the UI can run (and be tested) without a server.

## Design rules

- Only existing dependencies are used: React, Zustand, lucide-react (and the
  TypeScript/esbuild toolchain). No network calls, timers, randomness or
  wall-clock values in the logic modules.
- Pure logic is separated from React. `types.ts`, `manifest.ts`, `broker.ts`,
  `registry.ts`, `protocol.ts`, `audit.ts` and `api.ts` contain no JSX and are
  fully unit-tested with node:test.
- State is immutable: every reducer returns a new state object, and the
  Zustand store only composes those reducers.
- Validation produces `ValidationIssue[]` with the same codes and paths as
  the Python validators.
- Secrets are kept in a separate in-memory map and are redacted from audit
  fields and snapshots.

## Module map

### types.ts

Mirrors the Python vocabulary: `AdapterCapability`, `FieldType`,
`ConsentDecision`, `HandoffStatus`, `AuditAction`, `AuditOutcome`, the
`SemanticVersion`/`VersionRange` helpers, `SchemaField`/`SchemaSpec`,
`ConfigField`, `AdapterCommand`, `AdapterManifest`, `ConsentRecord`,
`GrantRecord`, `CapabilityDecision`, `AdapterInstallation`, `AdapterSummary`,
`HandoffRequest`/`HandoffResponse`, `AuditEntry`, API envelope types and
`ValidationIssue`.

Helpers: parsers for every enum, `versionRangeContains`,
`describeVersionRange`, `canonicalJson`, `stableChecksum`,
`makeEnvelope`/`makeApiFailure`, `redactValue`, issue formatting and small
text utilities.

### manifest.ts

Manifest logic: `validateManifest` (structure, ids, versions, capabilities,
schemas, config fields, commands, limits), `validateCompatibility`,
`manifestFromWire`/`manifestToWire` round-tripping, `validateSchemaValue`,
`validateConfigValues`, `resolveConfig` (defaults), `redactConfig`,
`splitSecrets`, `defaultConfig`, `requiredSecretNames`, `manifestSummary`,
`commandFor`, `configFieldFor` and `effectiveSchemas`.

### broker.ts

The consent and grant state machine. `BrokerState` is immutable;
`recordConsent` enforces least privilege, `grantCapability` requires a
covering granted consent, `applyConsent` materializes grants or revocations,
`revokeCapability`/`revokeAll` remove them. `checkCapability` returns a
`CapabilityDecision` and invalidates grants when a newer consent denies or
revokes the capability. `brokerSummary`, `pendingCapabilities`,
`consentCounts` and snapshot/restore helpers complete the module.

### registry.ts

`RegistryState` with install/uninstall, enable/disable (revision bumps),
configuration with secret references, lookup by id or capability, capability
matrix, summaries and snapshot/restore. `RegistryError` carries a stable
`code` (`unknown_adapter`, `duplicate_adapter`, `invalid_config`).

### protocol.ts

The handoff runtime: `RuntimeState` maps `adapter:command` keys to pure
`Handler` functions. `invokeAdapter` performs adapter/enabled/command checks,
capability checks, input validation, config resolution, handler dispatch,
output validation and produces audit drafts. `HandoffResponse` carries status,
output, issues, error code and revision. Example handlers implement the
Markdown exporter, the JSON transformer and a quote-aware CSV importer;
`registerExampleHandlers` binds them.

### audit.ts

`AuditLogState` with append (bounded by `MAX_AUDIT_ENTRIES`), filtering by
adapter/action/outcome, counts, digest (`stableChecksum`), line formatting,
summaries and snapshot/restore.

### demo.ts

Wire definitions for the three example adapters plus a secret-bearing
`webhook-notifier` manifest and per-adapter example payloads. Manifests are
parsed through `manifestFromWire`, which exercises the validator.

### state.ts

The Zustand store `useIntegrationsStore`: registry, broker, runtime, audit,
in-memory secrets, selection, consent prompt, last response and a sequenced
status message. Actions install demo adapters, select, install, uninstall,
toggle, configure, open/resolve consent, revoke and invoke. All actions are
immutable updates built from the pure modules.

### api.ts

`LocalIntegrationsService` implements the 15 routes
(`integrations.list`, `get`, `install`, `uninstall`, `enable`, `disable`,
`configure`, `consent`, `grant`, `revoke`, `invoke`, `audit`, `health`,
`validate`, `snapshot`) with monotonic `ireq-000001` request ids and
`ApiEnvelope`/`ApiFailure` replies. `IntegrationsClient` wraps a transport,
throws `IntegrationsClientError` for failures and offers typed helpers.

### Components

- `IntegrationGallery.tsx` — accessible card list (`aria-pressed` selection,
  capability lists, enable/consent actions).
- `AdapterConfigForm.tsx` — labelled controls per field type with hints and
  error messages (`aria-invalid`, `aria-describedby`).
- `ConsentDialog.tsx` — modal dialog (`role="dialog"`, `aria-modal`,
  focus on open, Escape to close, per-capability checkboxes, grant/deny).
- `AuditLog.tsx` — `role="log"` list with an adapter filter and outcome
  styling.
- `IntegrationsPanel.tsx` — composes gallery, detail/config, invoke preview,
  audit and dialog over the store.
- `integrations.css` — the feature's own stylesheet, built on the `v6` design
  tokens with local fallbacks, including `:focus-visible` outlines and a
  reduced-motion block.

## Invariants

1. Handlers are looked up by `adapter:command`; no dynamic code loading.
2. Capability checks use the broker's latest-consent rule, matching Python.
3. Secret values live in `secrets` and are redacted before auditing.
4. Revisions only increase, and toggling to the current state is a no-op.
5. Request ids and handoff ids are monotonic integers with six digits.
6. Snapshot restore rebuilds registry, broker and audit state and re-binds
   example handlers.
7. Every interactive element is a native control with a visible focus style;
   the dialog is keyboard-dismissable.

## Verification

```bash
cd frontend
npm run typecheck
npm test
node node_modules/prettier/bin/prettier.cjs --check \
  "src/features/v6-integrations/**/*.{ts,tsx,css}" \
  "scripts/v6-integrations.test.ts" "scripts/test-suites/v6-22.json"
```

The node:test suite covers the pure modules: enum parsing, version ranges,
canonical JSON and checksums, manifest validation and round-tripping, schema
and config validation, consent/grant semantics, registry revisions,
snapshot/restore, handoff success/failure paths, audit retention and digests,
and the local API service and client.
