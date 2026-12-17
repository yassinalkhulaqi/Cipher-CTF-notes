# RedScribe v6 - Automation CLI backend

This document describes the Python half of the `dev/v6-12-automation-cli`
branch. It owns the package `src/redscribe/v6/automation_cli/` and the test
package `tests/v6_automation_cli/`.

The automation CLI is a **data-only command language toolkit** for scripts and
macros. It tokenizes and parses command lines, validates declarations, renders
help and tables, expands macros, suggests completions and dispatches commands
against a simulated in-memory notebook. It never spawns a process, imports a
shell, reads the wall clock or generates random identifiers.

## Design rules

- Python 3.10+, standard library only, no network access.
- All public models are frozen slotted dataclasses; collections are tuples or
  immutable mappings. Mutable accumulators (`ValidationReport`,
  `SimulatedContext`) are internal builders, never exported state.
- Deterministic ordering: command names, flags, notes and findings are sorted;
  ids are monotonic (`note-0001`, `finding-0001`); request ids are
  `req-000001`. No timestamps or random values appear anywhere.
- Canonical JSON everywhere: sorted keys, compact separators, ASCII only
  (`types.canonical_json`).
- Validators report structured `ValidationIssue(code, message, path)` values
  with stable codes instead of raising from deep helpers.
- Errors carry stable codes (`unknown_command`, `missing_flag_value`,
  `macro_cycle`, `resource_not_found`, ...) that the API, frontend and tests
  share.

## Module map

| Module | Responsibility |
| --- | --- |
| `types.py` | Enums, immutable models, constants, canonical JSON, checksums, API envelope types. |
| `tokenize.py` | Shell-like scanner: quotes, escapes, comments, `;`/newline separators, positions. |
| `registry.py` | Alias-aware `CommandRegistry` with deterministic fuzzy scoring. |
| `parse.py` | Token-to-invocation parser: long/short flags, clusters, `--`, defaults, choices, positionals. |
| `formatting.py` | Unicode-width table, canonical JSON, RFC 4180 CSV, Markdown and plain renderers. |
| `help.py` | Per-command and overview help pages generated from specs. |
| `macros.py` | Variable substitution, binding resolution, cycle detection, recursive expansion. |
| `dispatch.py` | Simulated context and dry-run dispatcher for the default command set. |
| `completion.py` | Prefix completion for commands, flags, choices and positionals. |
| `validation.py` | `ValidationReport` and validators for specs, invocations, macros, scripts, context. |
| `storage.py` | Revisioned macro store with checksummed canonical-JSON snapshots. |
| `service.py` | `AutomationService` facade wiring every subsystem together. |
| `api.py` | Envelope-based route facade (`automation.*`) with monotonic request ids. |
| `cli.py` | Pure CLI front end returning rendered text and an exit code. |

## The command language

```
line       := command (argument | flag)*
command    := NAME | ALIAS
flag       := "--" NAME ("=" VALUE)?
            | "--no-" NAME              # boolean negation
            | "-" SHORT+                # clustered shorts
separator  := ";" | NEWLINE
```

Tokenization rules:

- Whitespace separates words; `;` and newline emit separator tokens.
- `'single quoted'` is fully literal.
- `"double quoted"` honours `\\ \" \n \r \t \0 \$`; unknown escapes keep the
  backslash.
- Bare `\x` escapes one character (`\n` becomes a newline, `\ ` a space).
- `#` starts a comment only at the beginning of a word and runs to end of line.

Parsing rules:

- The first word resolves a command name or alias to its canonical spec.
- `--flag value`, `--flag=value`, `-f value`, `-fvalue`, `-f=value` are all
  accepted; boolean shorts cluster (`-qv`).
- `--` ends option parsing; everything after it is positional.
- Defaults fill omitted flags; required flags and positionals must be present.
- Integer flags reject non-numeric text; choice flags and positionals reject
  values outside their declared set.
- Repeating a non-repeatable flag reports `duplicate_flag`.

## Default commands

`dispatch.DEFAULT_COMMANDS` registers a small notebook vocabulary:
`note.create`, `note.list`, `note.show`, `note.tag`, `note.delete`,
`finding.create`, `finding.list`, `search`, `export` and `macro.run`.
`SimulatedContext` stores notes and findings; `seed_context()` returns a fixed
demo dataset. A dry-run dispatch runs the handler against a clone, so a
successful dry run leaves the real context byte-identical.

## Macros

A `MacroDefinition` is a named sequence of command templates with declared
variables. Templates may reference `${name}` or `$name`; `$$` is a literal
dollar. `expand_macro` substitutes bindings (falling back to defaults), parses
each step through the registry and recursively expands `macro.run` steps.
Cycles, unknown variables, missing bindings and depth overruns are reported as
issues rather than raised. `MacroStore` versions every change with a monotonic
revision and round-trips through checksummed snapshots.

## API routes

`AutomationApi.handle(route, payload)` always returns an `ApiReply` with an
`ApiMeta` (request id, version, page, per-page, total, ETag) and either `data`
or a structured `error`.

| Route | Purpose |
| --- | --- |
| `automation.describe` | Manifest of commands, formats, macros and routes. |
| `automation.health` | Subsystem counts plus validation status. |
| `automation.commands.list` | Filter/search specs with pagination. |
| `automation.commands.get` | One spec by name or alias. |
| `automation.commands.search` | Scored fuzzy matches. |
| `automation.parse` / `automation.parse.script` | Parse one line or a script. |
| `automation.complete` | Prefix completions. |
| `automation.help` | Plain text or structured help. |
| `automation.format` | Render rows in one output format. |
| `automation.macro.list` / `.get` / `.save` / `.delete` / `.expand` | Macro lifecycle. |
| `automation.dispatch` / `automation.script.run` | Dry-run or apply commands. |
| `automation.context` / `automation.context.reset` | Inspect or reset the simulated context. |
| `automation.validate` / `automation.validate.script` | Validate the service or a script. |
| `automation.snapshot` / `automation.restore` | Checksummed state round-trip. |

Status codes: `200` success, `201` macro created, `400` invalid request,
`404` unknown route or resource, `409` conflict or invalid macro, `422`
reserved for migration-style failures.

## Usage

```python
from redscribe.v6.automation_cli import create_api, create_service

service = create_service()
parsed = service.parse("note.create 'Recon plan' --tag recon")
assert parsed.ok and parsed.invocation is not None
print(parsed.invocation.command)  # note.create

result = service.dispatch("note.create 'Recon plan' --tag recon", dry_run=True)
assert result.ok and result.dry_run

api = create_api()
reply = api.handle("automation.commands.list", {"query": "note", "per_page": 5})
assert reply.status == 200

print(service.format(("id", "title"), (("note-0001", "Kickoff"),), "markdown"))
```

## Invariants

- Same input, same output: every renderer, parser, formatter and dispatcher is
  pure apart from the explicitly mutated context.
- Dry runs never mutate the context; failed applies do not either.
- Sequence counters (dispatch, request ids, macro revisions) only increase.
- Snapshots are canonical JSON with SHA-256 checksums; restore rejects
  tampering before replacing state.
- Tables are measured in terminal cells, so wide CJK characters align.

## Verification

From the worktree root:

```bash
python3 -m ruff check .
python3 -m ruff format --check .
PYTHONPATH=src python3 -m mypy src
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib tests/v6_automation_cli
```
