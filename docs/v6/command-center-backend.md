# RedScribe v6 — command center backend

This document describes the Python half of the `dev/v6-18-command-center`
branch. It owns the package `src/redscribe/v6/commands/` and the test package
`tests/v6_commands/`. The TypeScript client mirrors the enums, scoring
constants, when-clause grammar and API route names defined here.

## Design rules

- No wall-clock values. History, storage revisions and API request ids are
  monotonic integers (`InvocationRecord.sequence`, `StoredState.revision`,
  `req-000001`).
- Every model is a frozen slotted dataclass; collections are tuples or fresh
  dictionaries so callers cannot mutate internal state.
- Validators never raise: they accumulate structured `ValidationIssue` values
  with stable codes and dotted paths in a `ValidationReport`.
- JSON is canonical (sorted keys, compact separators, ASCII) so checksums,
  ETags and snapshots are reproducible.
- Handler descriptors are data only. Nothing in this package executes a
  command, spawns a process or performs I/O.

## Module map

### types.py

The shared vocabulary:

- `Platform` (`mac`, `windows`, `linux`) with alias parsing and
  `primary_modifier` (`meta` on macOS, `ctrl` elsewhere).
- `MatchKind` (`exact`, `prefix`, `substring`, `keyword`, `acronym`, `recent`,
  `none`), `ArgumentKind` (`string`, `number`, `boolean`, `choice`, `entity`)
  and `InvocationStatus` (`ok`, `failed`, `denied`, `cancelled`).

Immutable value objects: `KeyStroke(key, modifiers)`,
`KeyChord(strokes)`, `CommandArgument(name, kind, required, default, choices,
description)`, `HandlerDescriptor(kind, target, payload)`,
`CommandDefinition(id, title, category, keywords, bindings, when, enabled,
handler, arguments, description, hidden, priority)`, `MacroStep`,
`MacroDefinition`, `InvocationRecord`.

Helpers: `canonical_modifier(s)`, `canonical_key`,
`normalize_keyword(s)`, `platform_from_system`, `binding_template`,
`is_command_id` and argument coercion. Command ids follow
`^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$`; keywords are lowercased, space
collapsed and unique; bindings are parsed into chords and deduplicated by
canonical identity.

### keybindings.py

`KeyChord.parse` accepts single strokes (`Mod+K`), explicit modifiers
(`Ctrl+Shift+P`) and chords (`g g`). `KeyStroke.resolved(platform)` replaces
`Mod`, `format_binding` renders platform labels (`⌘K` on macOS,
`Ctrl+K` elsewhere) and `binding_key` returns the identity used by conflict
detection. `detect_conflicts` groups resolved bindings; a clash is *definite*
when any when clause is empty (always) or all clauses are equal, and a
*potential* warning otherwise. `KeyEvent`, `match_event`, `chord_from_event`,
`current_platform`, `normalize_binding` and `validate_binding` complete the
module.

### when.py

A safe expression language over a context mapping:

```
expr    := or
or      := and ("||" and)*
and     := unary ("&&" unary)*
unary   := "!" unary | primary
primary := "(" expr ")" | field (("==" | "!=") value)?
field   := IDENT ("." IDENT)*
value   := STRING | NUMBER | true | false | null | IDENT
```

`tokenize_when` is a hand-written lexer with positions, `parse_when` builds an
immutable AST (`WhenLiteral`, `WhenField`, `WhenComparison`, `WhenNot`,
`WhenAnd`, `WhenOr`) and `evaluate_when` walks it with short-circuiting and
strict canonical-JSON equality (so `true` never equals `1`). An empty clause
means *always*. `WhenSyntaxError` carries a code and source position;
`validate_when`, `describe_when`, `collect_fields` and `resolve_field` round
out the module.

### search.py

`score_command(query, command, recency=...)` scores every query token against
the command id, title, keywords and acronyms. Weights, from strongest to
weakest: exact id (1000), id prefix (860), title prefix (820), acronym (760),
keyword exact (720), id segment (660), title word (620), title substring (540),
id substring (480), keyword prefix (420), keyword substring (360), subsequence
(200). Priority adds `2 * priority`; recency adds up to 240. Multi-token
queries require every token to match. `rank_commands` sorts by
`(-score, command_id)` so ties are stable, and filters hidden or disabled
commands by default.

### macros.py

`MacroRegistry` stores `MacroDefinition` values and validates each step
against the command registry: the command must exist, argument names must be
declared by the command (or by the target macro's inputs), `$input.x`
references must be declared inputs, and `${stepN.arg}` references must point
at an earlier step that binds `arg`. `expand` substitutes templates into
concrete `ResolvedStep` values, recursively expanding macro-handler commands
with a depth guard. `cycles(commands)` walks the macro→macro graph and returns
each cycle rotated to its smallest name.

### registry.py

`CommandRegistry` is the authoritative catalogue with `add`/`register`,
`remove`, `require`, `update_enabled`, `update_when`, `update_bindings`,
`by_category`, `available(context)`, `is_available`, `search`,
`resolve_binding`, `conflicts`, `shortcut_map`, `render_shortcuts` and
`validate`. `ShortcutEntry` and `ShortcutGroup` are the documentation rows.
Rendering supports `markdown` tables and plain `text`, always grouped by
category and sorted by binding then command id.

### history.py

`HistoryLog` appends `InvocationRecord` values with monotonic ids and a
bounded retention window. `deduplicated()` keeps the latest record per command
(newest first), `recency_weights()` decays from 6 to 1 by position,
`recent_commands`, `counts`, `failures`, `snapshot`/`restore` and `validate`
cover the rest. Restoring rejects non-increasing sequences and over-limit
payloads.

### storage.py

`StoredState(revision, checksum, payload)` is one checksummed snapshot.
`CommandCenterStore` keeps a bounded revision log with a movable head pointer:
`save` truncates rolled-back revisions and assigns a monotonic revision,
`rollback` moves the head without deleting newer revisions, `integrity_check`
verifies ordering and checksums, and `snapshot`/`restore` round-trip the whole
log.

### validation.py

Payload validators for commands, bindings, platforms, macros, invocations,
history, macro catalogs, command catalogs, argument values and the full
center snapshot. Stable codes include `invalid_type`, `invalid_value`,
`missing_field`, `unknown_field`, `invalid_id`, `invalid_platform`,
`invalid_status`, `invalid_arguments`, `too_many` and `empty`.

### service.py

`CommandCenterService` wires the registry, history, macros and store:

- `register_command`/`replace_command`/`unregister_command`,
  `set_enabled`, `set_when`, `set_bindings`.
- `search`/`palette` (ranked matches with key hints grouped by category).
- `invoke(command_id, arguments, context=..., source=...)` checks existence,
  enabled state and the when clause, binds arguments, expands macro handlers
  and records an `InvocationOutcome` in history. Denied invocations are
  recorded with status `denied`; argument errors raise
  `CommandCenterError`.
- `register_macro` validates a chain and rejects cycles, `expand_macro`
  resolves it.
- `shortcut_map`, `render_shortcuts`, `conflicts`, `history_entries`,
  `recent_commands`.
- `snapshot`/`restore`, `save_state`/`load_state` (with rollback) and
  `health_report` with counts, conflicts, cycles and store revision.
- `default_center()` installs seven demo commands and a `triage` macro.

`CommandCenterError` carries a stable code plus issues and renders an
`ApiError` body.

### api.py

`CommandCenterApi` exposes 20 routes through `handle(route, payload)` and
returns `ApiReply(status, body)` with a success envelope (`data`, `meta`) or an
error envelope (`error`, `meta`). Request ids are monotonic, ETags are
SHA-256-derived, and paginated routes put `items` in `data` with page metadata
in `meta`. Error mapping: unknown command → 404, invalid payload → 400,
disabled/blocked/cycle → 409, invalid snapshot → 422.

Routes: `health`, `commands.list`, `commands.get`, `commands.search`,
`commands.register`, `commands.enable`, `commands.when`, `palette.query`,
`bindings.map`, `bindings.conflicts`, `bindings.resolve`, `macros.list`,
`macros.register`, `macros.expand`, `history.list`, `history.record`,
`docs.shortcuts`, `snapshot`, `restore`, `validate`.

## Invariants

1. Every mutation is validated before it is applied; failures leave state
   untouched.
2. History sequences and store revisions are strictly increasing and never
   reused within a session.
3. Ranking is a pure function of query, commands, priority and recency.
4. The same payload always produces the same checksum, ETag and snapshot.
5. No module imports `eval`/`exec`, network clients or third-party packages.

## Usage

```python
from redscribe.v6.commands import CommandCenterApi, default_center

api = default_center(platform="linux")
reply = api  # a CommandCenterService
palette = reply.palette("note")
outcome = reply.invoke("note.create", {"title": "Recon"})

facade = CommandCenterApi(reply)
envelope = facade.commands_search("vault")
```

## Testing

`tests/v6_commands/` mirrors the module layout with one test module per source
module (types, keybindings, when, search, history, macros, registry,
validation, service, storage, api). Tests are deterministic, use no fixtures
from other branches, and run with
`--import-mode=importlib -p no:asyncio`.
