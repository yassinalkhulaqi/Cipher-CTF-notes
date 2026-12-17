# RedScribe v6 — block editor engine (Python)

This document describes the Python half of the `dev/v6-10-editor-v6` branch. It
owns the package `src/redscribe/v6/editor/` and the test package
`tests/v6_editor/`. The TypeScript client mirrors the enums, attribute keys,
Markdown grammar and envelope conventions defined here.

The editor is a pure document engine: blocks in, blocks out. Nothing in the
package reads the clock, generates random identifiers, performs I/O or imports
modules by name. Documents, snapshots and diffs are therefore reproducible, and
identical inputs always produce byte-identical canonical JSON.

## Design rules

- No wall-clock values. Ordering uses integer sequences: block ids are assigned
  by scanning the document (`b1`, `b2`, ...), snapshot revisions come from one
  monotonic counter that is never reused, and API request ids are monotonic
  (`req-000001`).
- Every public model is a frozen slotted dataclass. Attribute mappings are
  frozen into read-only views whose sequence values are tuples, so callers
  cannot mutate a block through its attribute dictionary.
- Validators never raise from deep helpers: they return `ValidationIssue`
  values with stable codes and dotted paths. Model constructors still enforce
  type-level invariants and raise `ValueError` for impossible values.
- JSON is encoded with sorted keys and compact separators (`canonical_json`),
  and checksums are SHA-256 over that canonical form.
- Inline content is a small token tree (`Inline`), never raw HTML. The token
  grammar is shared by the Markdown parser and renderer, so parse → render →
  parse is stable.

## Modules

### `types.py`

The shared vocabulary:

- `BlockKind`: `paragraph`, `heading`, `list_item`, `code`, `quote`, `table`,
  `divider`, `callout`. Rich kinds carry inline tokens; `code` carries a raw
  literal; `table` carries columns and rows as attributes.
- `InlineKind`: `text`, `bold`, `italic`, `code`, `link`, `strikethrough`.
- `CalloutTone`: `note`, `tip`, `important`, `warning`, `caution` (GitHub alert
  vocabulary).
- `OperationKind`: `insert`, `split`, `merge`, `move`, `indent`, `outdent`,
  `transform`, `delete`, `set_text`.
- `ChangeKind`: `added`, `removed`, `changed`, `moved`.

Immutable value objects: `Inline(kind, text, href, children)`,
`Block(id, kind, inlines, literal, attributes)`,
`BlockDocument(blocks, title, revision)`, `EditorSnapshot(revision, document,
label, checksum)`, `SaveReceipt`, `HistoryEntry`, `BlockOperation`,
`OperationResult`, `BlockChange`, `DocumentDiff`, `SlashCommand`, `SlashMatch`,
`ValidationIssue`, `EditorReport`, plus the transport types `ApiMeta`,
`ApiEnvelope` and `ApiErrorBody`.

Attribute contract per block kind (`ALLOWED_ATTRIBUTES`):

| Kind      | Attributes                         |
| --------- | ---------------------------------- |
| heading   | `level` (1–6)                      |
| list_item | `ordered`, `checked` (bool or null), `indent` (0–8) |
| code      | `language`                         |
| table     | `columns`, `rows`                  |
| callout   | `tone`                             |

Helpers: `canonical_json`, `render_value`, `checksum`, `clamp`,
`parse_block_id`, `default_attributes`, `freeze_attributes`, `plain_text`,
`next_block_id`.

### `inline.py`

`tokenize_inline(text)` scans Markdown into tokens; `render_inline(tokens)`
renders the canonical form. Supported: `**bold**`/`__bold__`,
`*italic*`/`_italic_` (underscore only at word boundaries), `~~strike~~`, code
spans with matching backtick runs, and `[label](href)` links (angle-bracket
destinations allowed). Backslash escapes `\ \` * _ ~ [ ]`. Emphasis and links
nest; code spans never do. `normalize_inline` returns the re-parsed canonical
tokens, `inline_text` flattens to readable text and `count_tokens` counts the
whole tree.

### `markdown.py`

The canonical codec:

- `parse_markdown(text, title=..., id_prefix=..., revision=...)` recognizes
  ATX headings, paragraphs, bullet/ordered/task list items with space
  indentation, fenced code, quotes, GitHub-style callouts, pipe tables and
  thematic breaks. Ids are assigned in document order.
- `render_markdown(document)` renders canonical Markdown, one block per
  section separated by a blank line, with list numbering tracked per indent.
- `normalize_document(document)` drops blocks with no Markdown
  representation. The round-trip invariant is
  `parse_markdown(render_markdown(doc)) == normalize_document(doc)`; for
  normalized documents the equality is exact.
- Escaping rules: inline markers are backslash-escaped by the inline renderer;
  a paragraph whose text would start a block construct is prefixed with a
  backslash guard that the parser strips. Code fences grow longer than any
  backtick run in their content, and table cells escape `|` and `\`.
- `document_from_markdown` / `document_to_markdown` wrap the codec for
  transport, and `code_fence`, `split_table_row`, `default_document` are
  reusable helpers.

### `operations.py`

`apply_operation(document, operation)` returns an `OperationResult` with the
new document, structured issues and a `changed` flag. The input is never
mutated and failures leave the document untouched.

| Operation | Behavior |
| --------- | -------- |
| insert    | insert a block at a clamped index (`-1` appends); duplicate ids rejected |
| split     | split rich text at an inline offset or code at a character offset; tables and dividers are rejected |
| merge     | merge with the next block when both are rich or both are code; the left block keeps its kind and attributes |
| move      | move a block to a final index |
| indent/outdent | adjust `indent` of list items by `offset` steps |
| transform | convert kinds, mapping text into inlines/literals/table cells |
| delete    | remove a block; deleting the last block leaves an empty paragraph |
| set_text  | re-tokenize rich text or replace a code literal |

`apply_operations` folds a sequence and stops at the first failure;
`convert_block` is the pure kind conversion shared with the slash registry and
the frontend.

### `diff.py`

`diff_documents(before, after)` aligns blocks by id with
`difflib.SequenceMatcher` and classifies the result:

- aligned ids with different content → `changed`, with the changed field names
  (`kind`, `inlines`, `literal`, `attributes`);
- ids present on both sides but outside the alignment → `moved`;
- otherwise `added` or `removed`.

`DocumentDiff` exposes per-kind filters, `counts()` and `summary()`; helpers
include `changed_fields`, `added_blocks`, `removed_blocks`, `moved_blocks`,
`change_at` and `diff_is_empty`.

### `validation.py`

Structured validators for inlines (empty tokens, control characters, unsafe or
malformed hrefs, nesting depth), blocks (kind-specific attributes, table shape,
literal/inline exclusivity), documents (block cap, duplicate ids, title and
revision), operations (required fields, target existence), snapshots
(checksum) and slash commands (ids, blanks, duplicates). `EditorReport`
accumulates issues and converts them into an `ApiErrorBody`.

### `storage.py`

`SnapshotStore` is a bounded, append-only history of checksummed snapshots:
`record`, `get`/`require`, `latest`/`first`, `restore`, `diff`, `prune`,
`export`/`from_export`, `verify` and `clear`. Revisions are monotonic and never
reused after a prune; duplicate or corrupt snapshots are rejected on
construction with `SnapshotError`.

### `slash.py`

`SlashCommand` entries are data only. `SlashRegistry` supports `register`,
`unregister`, `get`, `all`, `categories`, `by_category`, `for_kind`, `search`
and `best`. Search normalizes a typed prefix, scores id/title/alias/keyword
matches (`score_term`), adds the command priority and orders deterministically.
`DEFAULT_SLASH_COMMANDS` covers all eight block kinds; `command_attributes` and
`apply_slash_command` turn a command into a block transformation.

### `service.py`

`EditorService` owns the working document, a bounded undo/redo stack and a
snapshot store. Mutations go through `apply` (single) or `apply_all`
(sequential, stops on failure); convenience methods cover every operation.
`undo`/`redo` restore whole documents, `autosave` records a snapshot only when
the document checksum changed, `restore` re-opens a revision and records
history, and `diff_since`/`diff_between`/`diff_last` expose the differ.
`load_markdown`/`render_markdown` bridge the codec, `validate` merges document,
snapshot and registry checks, and `health`/`state` return deterministic
summaries.

### `api.py`

`EditorApi` exposes 14 routes through `handle(route, payload)` and returns
`ApiReply(status, body)` with a success or error envelope. Request ids are
monotonic, ETags are checksums of the response data, and errors map to stable
codes (`unknown_route`, `invalid_request`, `invalid_operation`,
`unknown_revision`, `empty_history`, `invalid_markdown`, `editor_error`).

Routes: `editor.state`, `editor.apply`, `editor.undo`, `editor.redo`,
`editor.history`, `editor.parse`, `editor.render`, `editor.autosave`,
`editor.snapshots`, `editor.restore`, `editor.diff`, `editor.slash`,
`editor.validate`, `editor.health`.

## Usage

```python
from redscribe.v6.editor import EditorApi, EditorService, parse_markdown

service = EditorService(parse_markdown("# Notes\n\nfirst **draft**"))
api = EditorApi(service)

reply = api.handle("editor.apply", {"operation": {"kind": "split", "block_id": "b1", "offset": 1}})
assert reply.ok
receipt = api.handle("editor.autosave", {"label": "checkpoint"}).data()
restored = api.handle("editor.restore", {"revision": receipt["revision"]})
```

## Invariants

1. Pure and deterministic: no clock, randomness, network or filesystem access.
2. Operations are immutable and total: failures return issues, never partial
   mutations.
3. Block ids are unique within a document; snapshot revisions are unique
   forever within a store.
4. `parse(render(doc)) == normalize(doc)` for every supported document.
5. Canonical JSON and checksums are stable across processes and Python
   versions.
