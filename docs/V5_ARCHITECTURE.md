# RedScribe v5 Architecture

**Scope:** `dev/v5-01-interface-kernel` and `dev/v5-02-workbench-surface`
**Baseline:** `3b1591fde311e73392a25e68241a0278d3d9b945`
**Status:** two independent branches, each cut directly from the baseline.

## 1. Layering

```
Host (CLI / desktop / browser bridge)
        │
        ▼
KernelApi ── Request/Response envelope (v5-*.json request ids, ETags)
        │
        ▼
InterfaceKernel ── dispatch · capabilities · events · navigation
        │
        ├── RegistryBundle ── CommandRegistry · SurfaceRegistry · ThemeRegistry
        ├── PreferenceState ── undoable ThemePreference with transactions
        └── Token engine ── palettes · WCAG contrast · CSS custom properties
        │
        ▼
Frontend features ── CommandSurface · ThemeProvider · Workbench · DataGrid
```

Every arrow is a value-level boundary: no global mutable registry is shared
between branches, and no feature imports another branch's module.

## 2. Why no dynamic discovery in v5

v4 used `pkgutil` discovery in `redscribe.v4.__init__`. That made ten branches
mergeable, but it also meant a `register()` hook from any installed package
could be picked up unexpectedly (one such collision is a known baseline test
failure). v5 keeps the additive benefit by giving each branch its own package
and requiring explicit imports. The cost — adding a new feature means adding an
import in the host — is acceptable for a two-branch program and removes a class
of boot-time surprises.

## 3. Command lifecycle

1. `Request.parse` validates id, surface, focus, selection, and payload.
2. `InterfaceKernel.context` snapshots surface, focus, capabilities, and revision.
3. `CommandRegistry.get` resolves the spec; unknown ids produce `UNKNOWN`.
4. `spec.allowed_for(capabilities)` gates the command; failure produces `FORBIDDEN`.
5. A handler returns a `CommandResult` plus a tuple of effect strings.
6. Invocation, effects, and preference changes are appended to an ordered
   `InterfaceEvent` stream with monotonic sequence numbers.
7. `KernelApi` serializes the outcome into `{ data, meta }` or `{ error, meta }`.

No handler receives raw user text as code. Everything is data.

## 4. Event stream semantics

- Sequence numbers are integers, not timestamps: replay is deterministic.
- `InterfaceEvent.redacted(secrets)` masks any field containing a secret; the
  original event is never mutated.
- `events(since, kind, limit)` supports incremental UI hydration.
- Equity with the event bus in v3/v4 is intentional; v5 does not replace it.

## 5. Frontend mirror

`frontend/src/features/interface-kernel/` mirrors the Python model one-to-one:
`types.ts`, `tokens.ts`, `commands.ts`, `state.ts`, `api.ts`, plus two React
components. The two implementations are tested independently; neither is a
code-generated copy of the other. The shared contracts are the token names
(`--v5-*`) and the command ids (`file.save`, `theme.next`, …).

`ThemeProvider` injects tokens onto `document.documentElement` with
`element.style.setProperty`, sets a predictable set of `data-v5-*` attributes and
`dir`, and cleans up on unmount. `CommandSurface` consumes a reducer state, so
the same palette can be driven from tests, a desktop shell, or a keyboard macro.
