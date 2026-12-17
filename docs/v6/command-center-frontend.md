# RedScribe v6 — command center frontend

This document describes the TypeScript/React half of the
`dev/v6-18-command-center` branch. It owns
`frontend/src/features/v6-command-center/`, the node:test suite
`frontend/scripts/v6-command-center.test.ts` and the suite manifest
`frontend/scripts/test-suites/v6-18.json`. The Python half lives in
`src/redscribe/v6/commands/` and is documented in
`command-center-backend.md`.

## Scope

The feature is additive: it does not modify the shared test runner, the global
stylesheet, the v5 interface kernel or any other feature. The stylesheet
`command-center.css` is self-contained and falls back to `--v5-*` tokens when
the host does not provide the v6 command-center variables.

Dependencies are limited to what `frontend/package.json` already declares:
`react`, `react-dom`, `zustand` and `lucide-react` (the components currently
use no icons, so lucide is not imported).

## Module map

### `types.ts`

The contract layer: closed `as const` value sets with matching string unions
(`Platform`, `MatchKind`, `ArgumentKind`, `InvocationStatus`, `HandlerKind`),
readonly interfaces mirroring the backend wire models (`KeyStroke`, `KeyChord`,
`CommandArgument`, `HandlerDescriptor`, `CommandDefinition`, `MacroStep`,
`MacroDefinition`, `ResolvedStep`, `InvocationRecord`, `InvocationOutcome`,
`SearchMatch`, `BindingConflict`, `ShortcutEntry`, `ShortcutGroup`,
`PaletteItem`, `PaletteGroup`, `PaletteResult`, `ValidationIssue`, `ApiMeta`,
`ApiEnvelope<T>`, `ApiErrorBody`, `ApiFailure`).

Pure helpers: platform parsing with aliases, closed-set guards,
`isCommandId`/`requireCommandId`, keyword normalization,
`makeArgument`/`coerceArgumentValue`, `canonicalJson`/`jsonNormalize` and the
FNV-1a `stableChecksum`, envelope/failure constructors and guards, and small
text utilities.

### `keybindings.ts`

Mirrors the Python binding engine: modifier aliases (`control` → `ctrl`,
`cmd` → `meta`, `option` → `alt`), `Mod` resolution (`⌘` on macOS, `Ctrl`
elsewhere), platform-aware labels with macOS symbols (`⌃⌥⇧⌘`), chord parsing
(`g g`), event matching (`eventToChord`, `matchesChord`),
`normalizeBindingText`, `validateBindingText` and
`detectBindingConflicts` with definite vs. potential classification.

### `when.ts`

The same grammar as the backend: dotted fields, `==`/`!=`, bare-field
truthiness, `&&`, `||`, `!` and parentheses. `tokenizeWhen` records source
positions, `parseWhen` produces a discriminated-union AST, and `evaluateWhen`
walks it with strict canonical-JSON equality. `WhenError` carries a code and
position; `validateWhenText`, `describeWhen`, `collectWhenFields` and
`resolveField` are exported for forms and documentation.

### `search.ts`

`scoreCommand` implements the backend weights; `rankCommands` sorts by score
then command id and filters hidden/disabled commands; `bestMatch` returns the
top hit. `highlightSegments` returns matched/unmatched text runs for rendering
emphasis in the palette.

### `macros.ts`

`validateMacro` checks command existence, argument names, declared inputs and
earlier-step references. `expandMacro` substitutes `$input.x` and
`${stepN.arg}` templates (recursively through macro handlers, with a depth
guard) into `ResolvedStep` values. `detectMacroCycles` walks the macro graph
and returns cycles rotated to their smallest name. `MacroError` renders a
structured issue.

### `history.ts`

Pure functions over `InvocationRecord[]`: `appendInvocation` (monotonic
sequence, bounded retention), `dedupeHistory` (latest per command),
`recentCommands`, `recencyWeights` (decaying 6→1), `historyCounts`,
`failedInvocations`, wire conversion and `validateHistory`.

### `state.ts`

`PaletteState` and the `PaletteAction` union drive `reducePalette`, a pure
reducer that bumps a monotonic `revision` on every action. Selectors:
`availableCommands` (enabled + when clause over the context),
`scopedCommands` (all/recent/category), `rankedMatches`, `paletteGroups`,
`paletteItems`, `activeItem`, `paletteStatus`. `createCommandCenterStore`
wraps the reducer in a zustand vanilla store, `dispatchPalette` applies an
action to the singleton store and `useCommandCenter` subscribes React
components to slices.

### `api.ts`

`CommandCenterClient` is a typed facade over the backend route names
(`Routes`) with an injected `Transport`. It tracks request ids and the request
log, converts replies through `parseReply` and raises
`CommandCenterClientError` with a code, status and details. URL helpers
(`queryString`, `routeUrl`), envelope helpers (`envelopeOf`,
`successResponse`, `failureResponse`) and `etagForValue` are exported
separately for tests.

### `demo.ts`

`DEFAULT_COMMANDS` and `DEFAULT_MACROS` mirror the Python fixtures so the
palette, shortcut map and history components can render meaningful content in
stories and tests.

### Components

- `CommandPalette.tsx` — an accessible dialog with a labelled combobox input,
  a listbox of grouped options, `aria-activedescendant`, arrow/Home/End/Enter/
  Tab/Escape handling, key hints and a live status footer.
- `ShortcutMap.tsx` — grouped tables per category with a local text filter,
  optional platform switcher and a caption per table.
- `HistoryList.tsx` — the invocation log with status tones, a
  latest-per-command toggle and optional selection callback.

All interactive elements are reachable by keyboard and styled with
`:focus-visible` outlines; the stylesheet also honors `forced-colors` and
`prefers-reduced-motion`.

### `command-center.css`

Self-contained styles for the palette, shortcut tables and history list. All
colors resolve through `--v6-cc-*` variables that fall back to v5 tokens.

## State flow

1. A host loads commands into the store (`commands/set`) and optionally sets a
   context (`context/set`) such as `{ engagement: { active: true } }`.
2. Typing dispatches `query/set`; arrow keys dispatch `list/move`; the list is
   recomputed by selectors, never stored.
3. `Enter` dispatches `palette/activate` and `invocation/record`; a command
   with arguments stays pending (`argument/set`) until `palette/commit`.
4. `Tab` cycles the scope (all → recent → category); `category/set` switches
   to the category scope.
5. The history fed back into the palette raises recency weights, so recently
   used commands rank first for equal queries.

## Testing

`frontend/scripts/v6-command-center.test.ts` runs under node:test through the
shared runner. It covers the contracts, keybinding parsing and conflicts,
when-clause tokenizing/parsing/evaluation, search scoring and ranking,
macro validation/expansion/cycles, history helpers, the palette reducer and
selectors, the zustand store, and the API client with a fake transport. The
suite is registered in `frontend/scripts/test-suites/v6-18.json`.

Run it with:

```
cd frontend && npm run typecheck && npm test
```
