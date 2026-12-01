# Interface Kernel (v5 branch 01)

## Delivered

- `src/redscribe/v5/kernel/` — typed domain, registries, token math, undoable
  state, command dispatch, API envelope.
- `frontend/src/features/interface-kernel/` — mirrored TS model, palette
  component, theme provider, design stylesheet.
- `tests/v5_kernel/` — 92 Python tests.
- `frontend/scripts/v5-interface-kernel.test.ts` — 13 frontend tests.
- `docs/V5_MASTER_PLAN.md`, `docs/V5_ARCHITECTURE.md`,
  `docs/DESIGN_SYSTEM_V5.md`, `docs/V5_QUALITY_GATES.md`.

## Public entry points

```python
from redscribe.v5.kernel import InterfaceKernel, KernelApi

kernel = InterfaceKernel()
kernel.dispatch("theme.next")
api = KernelApi(kernel)
reply = api.palette("save", page=1, per_page=5)
assert reply.ok
assert reply.body["meta"]["version"] == "v5"
```

```tsx
import { CommandSurface } from "../features/interface-kernel/CommandSurface";
import { ThemeProvider } from "../features/interface-kernel/ThemeProvider";
```

## Invariants

1. Every command id validates as dotted lowercase segments.
2. Every palette row respects the caller's capabilities.
3. `PreferenceState` never exposes a mutable preference object.
4. `undo` and `redo` are pure inverses at every revision.
5. Token names are canonical kebab-case and start with `--v5-`.
6. No event stream is mutated by redaction.
7. API request ids are monotonic within one `KernelApi` instance.

## Verification

```bash
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib tests/v5_kernel
python3 -m ruff check src/redscribe/v5 tests/v5_kernel
PYTHONPATH=src python3 -m mypy src/redscribe/v5
cd frontend && npm test && npm run format:check && npm run typecheck && npm run build
python3 scripts/loc_gate.py --baseline V5_BASELINE --min-net 2000 --min-test-loc 300
```
