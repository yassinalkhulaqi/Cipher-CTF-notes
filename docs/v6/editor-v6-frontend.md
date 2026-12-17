# RedScribe v6 — block editor workbench (frontend)

This document describes the TypeScript/React half of the `dev/v6-10-editor-v6`
branch. It owns `frontend/src/features/v6-editor/`, the node:test suite
`frontend/scripts/v6-editor.test.ts` and the suite manifest
`frontend/scripts/test-suites/v6-10.json`.

The feature mirrors the Python engine's wire values and attribute contract so a
document serialized by the backend can be rendered, edited and diffed in the
browser. It uses only the dependencies already declared by the frontend
(`react`, `react-dom`, `zustand`, `lucide-react`) and ships its own stylesheet
(`editor.css`), so no shared file changes were needed.

## Design rules

- No wall-clock values and no random ids. Block ids are derived from the
  document (`nextBlockId`), and snapshot revisions come from one monotonic
  counter.
- Deterministic serialization: `canonicalJson` sorts object keys, and
  `stableChecksum` (FNV-1a, eight hex characters) provides cheap ETags for the
  local transport. The Python side uses SHA-256; both are stable identifiers of
  the same canonical payload.
- Pure logic lives outside React: tokenizer, codec, operations, diff, slash
  registry, snapshot store, keymap and reducer are plain modules covered by
  node:test. Components are thin renderers.
- Accessibility: every input has an `aria-label`, toggles use `aria-pressed`,
  the slash menu is a combobox/listbox pair with `aria-activedescendant`, the
  diff gutter is a labelled list, and all interactive elements have visible
  `:focus-visible` styles.

## Module map

| Module | Responsibility |
| ------ | -------------- |
| `types.ts` | Enums, constants, value types, canonical JSON, checksum, block helpers, document validation, envelope helpers |
| `inline.ts` | Inline tokenizer/renderer shared by parser and renderer |
| `markdown.ts` | Markdown → blocks and blocks → canonical Markdown |
| `operations.ts` | Insert, split, merge, move, indent, transform, delete, set text |
| `diff.ts` | Id-based alignment producing added/removed/changed/moved changes |
| `slash.ts` | Slash command catalogue, registry and prefix search |
| `snapshots.ts` | Checksummed autosave snapshots with monotonic revisions |
| `keymap.ts` | Pure keyboard → action mapping |
| `state.ts` | Pure reducer plus the Zustand store |
| `api.ts` | `EditorClient` transport and the in-memory `LocalEditorService` |
| `EditorSurface.tsx` | Block list with editable inputs, table/divider widgets and slash menu |
| `SlashMenu.tsx` | Accessible combobox/listbox for block commands |
| `BlockPicker.tsx` | Labelled select that transforms the active block |
| `DiffGutter.tsx` | Change summary, counts and per-block markers |
| `EditorToolbar.tsx` | Undo/redo, focus, diff, snapshot save/restore |
| `EditorWorkbench.tsx` | Store-connected composition of the whole feature |
| `editor.css` | Scoped styles, focus rings, responsive layout, reduced motion |

## Data model

Blocks mirror the backend exactly:

```ts
interface EditorBlock {
  id: string;
  kind: BlockKind; // paragraph | heading | list_item | code | quote | table | divider | callout
  inlines: InlineToken[]; // rich kinds
  literal: string; // code
  attributes: Record<string, unknown>; // level, ordered/checked/indent, language, columns/rows, tone
}
```

`attribute(block, name, fallback)` and its typed variants read attributes
without casts leaking into components. `blockText` flattens a block to text and
`blockIsEmpty` implements the Markdown normalization rule (dividers, callouts
and empty code blocks are always representable).

## Markdown codec

`parseMarkdown` handles headings, paragraphs, list items (bullet, ordered,
task, indented), fenced code, quotes, callouts, tables and dividers.
`renderMarkdown` emits canonical Markdown with list numbering per indent and
escaped pipes/backslashes in table cells. Paragraphs that would re-parse as a
block are guarded with a leading backslash. The round-trip invariant matches
the backend: `parse(render(doc))` equals `normalizeDocument(doc)`.

## Operations and history

Operations are plain objects (`{ kind, blockId, index, block, offset,
targetKind, text }`) applied by `applyOperation`, which validates first and
returns `{ document, issues, changed, label }`. `applyOperations` folds a
sequence and stops at the first failure. The reducer records one history entry
per successful operation, clears the redo stack on new edits and bounds history
at `MAX_HISTORY`.

## Slash commands

`DEFAULT_SLASH_COMMANDS` mirrors the Python catalogue (14 commands across
`basic`, `lists`, `callouts` and `advanced`, covering all eight block kinds).
`SlashRegistry.search` ranks prefix matches over id, title, aliases and
keywords, adds priority and sorts deterministically. The reducer's
`slash/apply` action converts the active block with the selected command's
preset attributes and records history.

## Keyboard map

`keymapAction(input, context)` is pure and fully tested:

| Keys | Action |
| ---- | ------ |
| Ctrl/Cmd+Z, Ctrl/Cmd+Shift+Z, Ctrl+Y | undo / redo |
| Ctrl/Cmd+S | save snapshot |
| Enter (rich block) | split at the end of the block |
| Enter inside slash menu | apply the active command |
| ArrowUp/Down inside slash menu | move the selection |
| Tab / Shift+Tab | indent / outdent |
| Alt+ArrowUp/Down | move between blocks |
| Backspace on an empty block | merge into the previous block |
| `/` | open the slash menu |
| Escape | close the slash menu, otherwise toggle focus mode |

## State

`editorReducer` is a pure function over `EditorState` (document, active block,
focus mode, slash menu, diff mode, history, snapshots, status). Selectors
`canUndo`, `canRedo`, `documentIsSaved`, `activeSlashMatch` and `slashMatches`
keep components declarative. `useEditorStore` is a Zustand store that simply
runs the reducer.

## Transport

`EditorClient` speaks the same route names as the Python `EditorApi`
(`editor.state`, `editor.apply`, ...). A `Transport` function turns
`EditorRequest` values into `EditorResponse` values; the default is an
in-memory `LocalEditorService` implementing every route over the pure modules.
In production the transport forwards to the loopback JSON API. Failures raise
`EditorClientError` with the backend's `code`, `status` and `details`.

## Usage

```tsx
import { EditorWorkbench } from "./features/v6-editor/EditorWorkbench";

export function Surface() {
  return <EditorWorkbench />;
}
```

Programmatic use:

```ts
const client = new EditorClient();
const parsed = await client.parse("# Title\n\nbody");
await client.apply({ kind: "transform", blockId: "b1", targetKind: "quote" });
await client.autosave("checkpoint");
```

## Invariants

1. Every module is deterministic and free of side effects except the Zustand
   store and the in-memory service.
2. Documents round-trip through Markdown exactly after normalization.
3. Snapshot revisions are unique and never reused.
4. All interactive controls are keyboard reachable and labelled.
5. The feature touches no shared frontend file: styles are in `editor.css` and
   the test suite is registered through its own manifest.
