# Benchmarks

`scripts/bench.py` is a dependency-free micro-benchmark harness for the v6
kernels: foundation, search, graph intelligence and the query language. It runs
entirely in memory against deterministic data generated from the project's own
APIs, so it needs no network, database or third-party benchmark framework.

## Quick start

```bash
python3 scripts/bench.py --list            # show every benchmark
python3 scripts/bench.py                   # run everything with the default 5 samples
python3 scripts/bench.py --only search.    # run the search group
python3 scripts/bench.py --only 'graph.*'  # glob patterns work too
python3 scripts/bench.py --json            # machine-readable report
python3 scripts/bench.py --check           # compare against budgets, exit 1 on failure
python3 scripts/bench.py --samples 9       # more samples for a quieter median
```

No `PYTHONPATH` is needed: the harness adds the repository `src/` directory to
`sys.path` itself.

## What a benchmark is

Every benchmark is a typed definition:

| Field         | Meaning                                                          |
| ------------- | ---------------------------------------------------------------- |
| `name`        | Unique `group.operation` identifier                               |
| `group`       | Owning kernel (`foundation`, `search`, `graph`, `query`)          |
| `setup`       | Builds one sample context; **never timed**                        |
| `run`         | The measured work, executed `iterations` times per sample        |
| `iterations`  | Repetitions inside one timed sample                               |
| `description` | One-line summary shown by `--list`                                |

For each benchmark the harness discards one warmup sample, then records
`samples` timed samples with `time.perf_counter`. Each sample is divided by its
iteration count, so results are always **milliseconds per operation** and
benchmarks with different iteration counts remain comparable. The report keeps
the median, minimum, maximum, mean, standard deviation and operations per
second.

Setup may return a freshly built context (needed when `run` mutates it) or a
memoized read-only context (the 500-document search index, the 1,000-node graph
index, the record corpus and the event log are shared across samples because
they are immutable after construction).

## The data sets

All data is generated arithmetically from fixed word banks and index formulas -
no `random`, no clocks, no files - so every run sees exactly the same input:

- **search**: 500 documents with security-themed titles, bodies, tags and
  fields, indexed through `SearchIndex.add`.
- **graph**: 1,000 nodes and ~1,340 edges built as a chain plus skip edges and
  a handful of back edges, giving real strongly connected components.
- **query**: 2,000 records with mixed scalar fields and an 8-expression query
  corpus parsed with `parse_query` and evaluated with `evaluate`.
- **foundation**: a 1,000-event `EventBus` log and a 54-command
  `CommandRegistry` built from `DEFAULT_COMMANDS` plus synthetic specs.

## Budgets

`benchmarks/budgets.json` maps each benchmark to `max_median_ms`:

```json
{
  "schema": 1,
  "budgets": {
    "search.term_query": { "max_median_ms": 80.0 }
  }
}
```

`--check` compares the measured median against the budget and exits `1` if any
budget is exceeded. A benchmark without a budget is reported as `unbudgeted`
and never fails the check. A budgets file referencing an unknown benchmark is a
configuration error (exit `2`), so renamed benchmarks cannot silently lose
their budget.

### How budgets are chosen

Budgets exist to catch **algorithmic regressions**, not machine noise. Each
budget is roughly ten times the median measured on a development laptop, then
rounded to a friendly number. That headroom absorbs slower CI runners and noisy
neighbours while still failing loudly if a complexity class changes - an
accidental O(n²) over 500 documents is far more than 10x slower, while a 2x
constant-factor wobble is not.

When you intentionally change an algorithm or the data set:

1. Run `python3 scripts/bench.py --only <name> --samples 9` a few times.
2. Take the median across runs, multiply by ~10, and round up.
3. Update `benchmarks/budgets.json` in the same commit as the change.

Never raise a budget just to make `--check` green after an unexplained
slowdown - investigate the regression first.

## Adding a benchmark

1. Add deterministic setup/run functions near the other builders in
   `scripts/bench.py`. `run` must return a value (or `None`) and should do real
   work on the context.
2. Register a `Benchmark(...)` entry inside `build_registry()`. Pick
   `iterations` so one sample takes roughly 1-50 ms: too few and the timer
   resolution dominates, too many and the suite gets slow.
3. Add a `max_median_ms` budget to `benchmarks/budgets.json`.
4. Run `python3 scripts/bench.py --only <name>` and check the numbers are
   plausible, then `python3 scripts/bench.py --check`.
5. Add a harness-level test only if you changed harness behaviour - the suite
   deliberately avoids asserting on wall-clock timings of real benchmarks.

## Interpreting results

```
benchmark                      median ms   min ms   max ms    ops/s
-----------------------------  ---------  -------  -------  -------
search.term_query                 6.503    6.200    6.996    153.8
```

- **median ms** - the reported figure and the one budgets compare against; it
  is robust to a single slow sample.
- **min ms** - best case; a large gap between min and median hints at noise.
- **max ms** - worst case; useful to spot GC pauses or one-off stalls.
- **ops/s** - operations per second implied by the median.

The JSON report (`--json`) has `schema`, `check`, `samples`, `warmup`, a
name-sorted `benchmarks` array and a `summary` with `total`, `passed`, `failed`,
`unbudgeted` and `ok`. Rows are sorted by name and floats are rounded, so two
runs on the same machine produce diffable output.

## Exit codes

| Code | Meaning                                                     |
| ---- | ----------------------------------------------------------- |
| 0    | Success, or `--check` with every budget satisfied            |
| 1    | `--check` found at least one exceeded budget                 |
| 2    | Usage or configuration error (bad flags, budgets, patterns) |

See [docs/BENCHMARKS.md](../docs/BENCHMARKS.md) for the harness internals and
the full benchmark catalog.
