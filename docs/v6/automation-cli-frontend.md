# RedScribe v6 - Automation CLI frontend

This document describes the TypeScript half of the `dev/v6-12-automation-cli`
branch. It owns `frontend/src/features/v6-automation-cli/`, the node:test suite
`frontend/scripts/v6-automation-cli.test.ts` and the suite manifest
`frontend/scripts/test-suites/v6-12.json`.

The feature is a **command reference browser** and **output format
previewer**. The Python package `redscribe.v6.automation_cli` is the source of
truth for the wire shapes; the frontend mirrors them, decodes defensively and
re-implements the pure tokenizer, parser and formatters so the UI can preview
behaviour without a round trip.

## Module map

| Module | Responsibility |
| --- | --- |
| `types.ts` | Wire types, enum constants, defensive decoders, canonical JSON, display helpers. |
| `tokenize.ts` | Shell-like tokenizer mirroring the Python scanner, with positions and stable error codes. |
| `parse.ts` | Invocation parser: flags, clusters, negation, `--`, defaults, choices, positionals. |
| `format.ts` | Unicode-width tables, canonical JSON, CSV, Markdown and plain renderers. |
| `help.ts` | Structured help pages and plain-text rendering generated from specs. |
| `state.ts` | Pure reducer, selectors and the Zustand store for the browser. |
| `api.ts` | Transport-agnostic typed client for the `automation.*` routes. |
| `CommandBrowser.tsx` | Searchable, keyboard-navigable spec list plus detail panel. |
| `CommandDetail.tsx` | Arguments, options, aliases and examples for one command. |
| `OutputPreview.tsx` | Parses a command line and previews the resolved invocation in every format. |
| `automation-cli.css` | Scoped `.ac-*` styles, focus rings, responsive layout, reduced motion. |

## Data flow

1. The host passes `CommandSpec[]` (decoded with `commandSpecFromWire`) into
   `CommandBrowser` and `OutputPreview`.
2. `CommandBrowser` keeps `query`, `category` and `selected` in the Zustand
   store. `filterCommands` scores and orders visible specs; the detail panel
   always shows the effective selection.
3. Arrow keys, Home and End move the selection; every list entry is a real
   button with `aria-current`, and the result count is announced through
   `aria-live`.
4. `OutputPreview` tokenizes and parses the typed command line. On success it
   renders `previewRows(invocation)` through the selected formatter; on failure
   it lists the structured issues.

## Accessibility

- Every input has an associated `<label>`; tables have `<th scope="col">` and
  `aria-labelledby` headings.
- The command list is a labelled `<ul>` of buttons; selection uses
  `aria-current="true"` and keyboard handlers on the list.
- Focus is always visible through `:focus-visible` outlines; motion is disabled
  under `prefers-reduced-motion`.
- Status output (parse success, issues, result counts) uses `aria-live`.

## Invariants

- Decoders never throw on shape drift: missing fields fall back to documented
  defaults, and malformed entries are filtered out.
- Formatters are pure and deterministic; JSON is canonical, CSV is RFC 4180,
  Markdown escapes table delimiters, and table widths use East Asian widths.
- The reducer is a pure function exported beside the store so tests never need
  React.
- The API client turns non-2xx envelopes into `AutomationApiError` carrying the
  backend code, status and issues.

## Usage

```tsx
import { CommandBrowser } from "./features/v6-automation-cli/CommandBrowser";
import { OutputPreview } from "./features/v6-automation-cli/OutputPreview";
import { commandSpecFromWire } from "./features/v6-automation-cli/types";

const specs = wireCommands.map(commandSpecFromWire);

export function AutomationWorkbench() {
  return (
    <main>
      <CommandBrowser specs={specs} />
      <OutputPreview specs={specs} />
    </main>
  );
}
```

## Testing

The suite covers the tokenizer, parser, formatters, help generation, reducer,
selectors and the API client against fake transports:

```bash
cd frontend
npm run typecheck
npm test
npm run format:check
```
