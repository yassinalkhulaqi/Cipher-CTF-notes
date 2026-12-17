# RedScribe v6 — Playbook orchestrator (backend)

This document covers the Python half of `dev/v6-11-playbook-orchestrator`. The
branch owns `src/redscribe/v6/playbooks/` and `tests/v6_playbooks/`. The
JavaScript client mirrors the model in
`frontend/src/features/v6-playbook-orchestrator/`.

## What it is

A data-only workflow engine. A playbook is a DAG of steps; every step carries
an **action descriptor** (what a human runner would do), named inputs, declared
outputs and dependencies. The engine validates the graph, orders it
deterministically, simulates a run and records a trace. It never executes an
action, never shells out and never evaluates user code.

```
Playbook ──validate──▶ StepGraph ──plan──▶ ExecutionPlan
     │                     │
     └──dry_run──────────▶ executor ──▶ ExecutionTrace ──▶ RollbackPlan
                                              │
                                              └──▶ RunRecord (history)
```

## Design rules

- No wall-clock values and no random ids. Runs are `run-000001`, …;
  revisions and schedules use monotonic integer sequences and abstract
  **ticks**.
- Every model is a frozen slotted dataclass; every collection is a tuple and
  every mapping is copied into a plain dict.
- Validators never raise from deep helpers: they return `ValidationIssue`
  values with stable codes and dotted paths accumulated in a
  `PlaybookValidationReport`.
- Canonical JSON (sorted keys, compact separators) is the only serialization
  used for checksums and snapshots.
- Expressions are parsed by a closed recursive-descent grammar over literals,
  names, comparisons, `and`/`or`/`not`, `in`, arithmetic and three pure
  functions (`defined`, `empty`, `length`). There is no attribute access, no
  indexing and no call into the host language.

## Modules

### types.py

Enums: `StepStatus` (`pending`, `running`, `ok`, `skipped`, `failed`),
`RunStatus` (`running`, `succeeded`, `partial`, `failed`), `FailureMode`
(`stop`, `continue`, `retry`), `VariableScope` (ranked `default` < `playbook`
< `run` < `step`) and `InputSource` (`variable`, `output`, `literal`).

Models: `ActionDescriptor(kind, target, params)`,
`InputBinding(name, source, ref, required, default)`,
`StepSpec(id, title, action, inputs, outputs, depends_on, when, variables,
fail_attempts)`, `Variable`, `VariableFrame`, `FailurePolicy`,
`Playbook`, `ResolvedInput`, `StepTrace`, `ExecutionTrace`, `RunRecord`,
`Schedule`, `RollbackStep`, `RollbackPlan` and `ExecutionPlan`.

Helpers: `validate_identifier`, `validate_name`, `normalize_action_kind`,
`normalize_tag`, `parse_output_ref`, `freeze_value`, `checksum_of` and
`summarize_issues`.

### expression.py

`tokenize`, `parse_expression` and `evaluate` implement the safe condition
language; `evaluate_condition` returns truthiness; `expression_names` lists
referenced variables. `interpolate` renders `{{ name }}` templates and
`validate_expression` / `validate_template` report structured issues. AST nodes
(`Literal`, `Name`, `Unary`, `Binary`, `Call`) are frozen dataclasses and
`describe_node` renders them back to text.

### dag.py

`StepGraph` is an immutable dependency graph built from steps. It exposes
`topological_order` (Kahn's algorithm with a lexicographic ready queue),
`levels` (longest-path parallel groups), `cycles` (normalized, deduplicated,
bounded), `ancestors`, `descendants`, `roots`, `leaves`, `longest_chain` and
`summary`. `DagError` signals cyclic or dangling graphs. Edges are sorted by
source then target.

### validation.py

`validate_playbook` checks duplicate ids, unknown dependencies, self
dependencies, cycles, output bindings (unknown step, unknown output, missing
dependency), step variable scoping, conditions, templates, retry policy and
advisory warnings (unused variable, orphan output, unknown variable).
`validate_playbook_payload` adds shape and unknown-field checks before parsing.
`PlaybookValidationReport` accumulates issues and can render an `ApiError`;
`ensure_valid` raises `PlaybookValidationError`.

### executor.py

`execute_dry_run(playbook, run_id=..., options=...)` walks the topological
order and produces an `ExecutionResult(trace, rollback, variables)`:

- inputs resolve from the `VariableFrame` (default < playbook < run < step) or
  from the simulated outputs of upstream steps;
- `when` conditions are evaluated against the frame;
- a step costs `1 + inputs + outputs` ticks per attempt;
- `fail_attempts` injects deterministic failures so retry policies can be
  exercised;
- `stop` leaves later steps `pending`, `continue` marks dependents `skipped`
  and `retry` spends the attempt budget before stopping;
- `plan_rollback` orders compensating steps by descending execution position,
  including the failed step by default.

`plan_playbook` returns the `ExecutionPlan` (order, levels, edges, estimate).

### service.py

`PlaybookService` is the use-case facade: `register`, `get`, `list`, `search`,
`delete`, `validate`, `graph`, `plan`, `plan_summary`, `preview` (not
recorded), `dry_run` (recorded), `runs`, `recent_runs`, `run`, `trace`,
`rollback_plan`, `schedule`, `schedules`, `due_schedules`, `advance_schedules`,
`tick`, `health_report`, `snapshot`, `restore` and `validate_all`.

### storage.py

`PlaybookStore` keeps documents, append-only `PlaybookRevision` history,
monotonic `RunRecord` history and `Schedule` entries. It supports
`snapshot`/`restore` with an embedded checksum and `integrity_check` for
revision continuity, head checksums, run sequences and dangling schedule
references. `PlaybookIntegrityError` signals violations. Codecs:
`encode_playbook`/`decode_playbook`, `encode_snapshot`/`decode_snapshot`.

### api.py

`PlaybookApi` exposes 18 routes (`playbook.health`, `create`, `get`, `list`,
`delete`, `validate`, `plan`, `preview`, `run`, `runs`, `run.get`, `rollback`,
`schedule`, `schedules`, `tick`, `snapshot`, `restore`, `search`) through
`handle(route, payload)` returning a foundation `ApiReply`. Request ids are
monotonic (`pb-000001`), ETags are SHA-256 based, paginated routes put `items`
in `data` and page metadata in `meta`. Errors map to stable codes:
`unknown_route`, `invalid_request`, `not_found`, `validation_failed`,
`integrity_error`.

## Invariants

1. A playbook is executable only when `validate_playbook` reports no hard
   errors.
2. `topological_order` is unique for a given step set: ready steps are always
   popped lexicographically.
3. A run never assigns ids out of order: `PlaybookStore.record_run` rejects a
   trace whose `run_id` is not the next monotonic value.
4. Outputs consumed by a step must be declared by a direct dependency.
5. A dry run is a pure function of (playbook, variables, run id, options).
6. Nothing in the package reads the clock, generates randomness, executes a
   command or evaluates host code.

## Usage

```python
from redscribe.v6.playbooks import (
    ActionDescriptor,
    InputBinding,
    InputSource,
    Playbook,
    PlaybookService,
    StepSpec,
)

playbook = Playbook(
    id="triage",
    title="Triage",
    steps=(
        StepSpec(
            id="scout",
            title="Scout hosts",
            action=ActionDescriptor(kind="collect", target="hosts"),
            outputs=("hosts",),
        ),
        StepSpec(
            id="scan",
            title="Scan hosts",
            action=ActionDescriptor(kind="scan", target="ports"),
            inputs=(
                InputBinding(name="targets", source=InputSource.OUTPUT, ref="scout.hosts"),
            ),
            depends_on=("scout",),
        ),
    ),
)

service = PlaybookService()
service.register(playbook)
record = service.dry_run("triage", {"threshold": 2})
print(record.trace.ticks, record.trace.status)
print(service.rollback_plan(record.run_id).step_ids())
```

## Verification

```bash
python3 -m ruff check src/redscribe/v6/playbooks tests/v6_playbooks
python3 -m ruff format --check src/redscribe/v6/playbooks tests/v6_playbooks
PYTHONPATH=src python3 -m mypy src/redscribe/v6/playbooks
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib tests/v6_playbooks/
```
