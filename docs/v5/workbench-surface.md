# Workbench Surface (v5 branch 02)

## Delivered

- `src/redscribe/v5/workbench/` — typed dock model, deterministic layout
  engine, grid execution, activity aggregation, session service, API envelope.
- `frontend/src/features/workbench-surface/` — workbench shell, virtualized
  grid, inspector, activity timeline, pure layout/grid helpers, stylesheet.
- `tests/v5_workbench/` — 62 Python tests.
- `frontend/scripts/v5-workbench-surface.test.ts` — 13 frontend tests.
- `docs/V5_WORKBENCH_DESIGN.md`, `docs/v5/workbench-surface.md`.

## Public entry points

```python
from redscribe.v5.workbench import PanelCatalog, WorkbenchApi, WorkbenchService

service = WorkbenchService(PanelCatalog.from_specs(specs), columns, rows)
service.toggle_panel("nav.files")
page = service.run_grid(GridQuery(search="alpha", per_page=20))
reply = WorkbenchApi(service).handle({"action": "layout.read"})
assert reply.ok
```

```tsx
import { Workbench } from "../features/workbench-surface/Workbench";
import { DataGrid } from "../features/workbench-surface/DataGrid";
```

## Invariants

1. Every layout transformation returns a new `DockLayout`.
2. `computeColumns` never yields a negative center width.
3. Grid rows are filtered → sorted → grouped → paginated, in that order.
4. `virtual_window` returns a half-open range bounded by the row count.
5. Activity sequence numbers increase monotonically even when the store trims.
6. Workspace restore refuses checksum mismatches and invalid layouts.
7. Sensitive inspector values are masked unless explicitly revealed.
8. `focusMode` never mutates the stored layout.

## Verification

```bash
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib tests/v5_workbench
python3 -m ruff check src/redscribe/v5 tests/v5_workbench
PYTHONPATH=src python3 -m mypy src/redscribe/v5
cd frontend && npm test && npm run format:check && npm run typecheck && npm run build
python3 scripts/loc_gate.py --baseline V5_BASELINE --min-net 2000 --min-test-loc 300
```
