# Benchmarks and performance budgets

RedScribe is local-first: performance matters on the machine of a single
analyst, and the v6 kernels (foundation, search, graph intelligence, query
language) do the hot work. This page documents the benchmark harness, the
benchmark catalog and the budget policy behind
[`scripts/bench.py`](../scripts/bench.py).

The quick-start guide lives in [`benchmarks/README.md`](../benchmarks/README.md).
This page is the reference.

## Design

The harness is deliberately small and dependency-free:

```
Benchmark (typed definition)
   name, group, setup, run, iterations, description
        |
BenchmarkRegistry
   duplicate-free, name-sorted; select() by glob or substring
        |
measure(benchmark, samples, warmup, timer)
   setup outside the timer -> time N iterations -> per-op milliseconds
        |
ReportEntry (TimingResult + optional budget)
        |
report_payload()  ->  stable JSON      format_table()  ->  text table
```

Key properties:

- **Setup is never timed.** A benchmark that needs fresh mutable state
  (`foundation.event_append_batch`) gets a new context per sample; read-only
  contexts are memoized because they are immutable after construction.
- **Everything is per operation.** A sample's elapsed time is divided by the
  benchmark's iteration count, so the numbers do not depend on how many
  repetitions were configured.
- **Statistics, not a single reading.** One warmup sample is discarded, then
  the median, minimum, maximum, mean, standard deviation and ops/sec are
  reported over the timed samples. Budgets compare the median.
- **Deterministic input.** Setup data comes from fixed word banks and index
  arithmetic - no randomness, clocks, files or network - so two runs measure
  the same work.
- **Injectable timer.** `measure()` and `main()` accept a `timer` callable,
  which is how the harness tests exercise statistics without wall-clock
  assertions.

## Benchmark catalog

19 benchmarks across four groups. `python3 scripts/bench.py --list` prints the
live list with iteration counts.

### search - 500 generated documents

| Benchmark               | Iterations | What it measures                          |
| ----------------------- | ---------: | ----------------------------------------- |
| `search.index_build`    |          1 | Inverted-index construction for 500 docs  |
| `search.term_query`     |          5 | Single-term ranked search                 |
| `search.boolean_query`  |          5 | Nested boolean query (`A AND (B OR C)`)    |
| `search.phrase_query`   |          5 | Quoted phrase matching                    |
| `search.suggest`        |          5 | Edit-distance vocabulary suggestions       |

### graph - 1,000 nodes, ~1,340 edges

| Benchmark                | Iterations | What it measures                          |
| ------------------------ | ---------: | ----------------------------------------- |
| `graph.index_build`      |          3 | Validation plus adjacency construction     |
| `graph.shortest_path`    |          5 | Deterministic BFS shortest path           |
| `graph.weak_components`  |          3 | Weakly connected components              |
| `graph.pagerank`         |          1 | Fixed-iteration PageRank                 |
| `graph.condensation`     |          3 | Strongly connected components + DAG      |
| `graph.layout`           |          1 | Layered layout geometry                  |

The graph intentionally contains back edges, so condensation sees real
strongly connected components rather than a trivial DAG.

### query - 2,000 records, 8-expression corpus

| Benchmark             | Iterations | What it measures                            |
| --------------------- | ---------: | ------------------------------------------- |
| `query.parse_corpus`  |          3 | Parsing the whole query corpus              |
| `query.evaluate`      |          5 | Selective predicate over every record       |
| `query.facets`        |          5 | Facet aggregation over three fields         |
| `query.cluster`       |         10 | Clustering 2,000 records by one field        |

### foundation - event log and command palette

| Benchmark                       | Iterations | What it measures                        |
| ------------------------------- | ---------: | --------------------------------------- |
| `foundation.event_append_batch` |          1 | 100 validated appends to an event bus   |
| `foundation.event_query_page`   |         10 | 100-record cursor page from 1,000 events |
| `foundation.event_digest`       |          5 | Digest (counts + checksum) of 1,000 events |
| `foundation.command_search`     |         20 | Fuzzy ranking over a 54-command catalog  |

## Running in CI

The gate is:

```bash
PYTHONPATH=src python3 scripts/bench.py --check
```

`--check` exits `1` when any median exceeds its budget, `2` for configuration
problems (bad flags, malformed budgets, unknown budget names, unmatched
patterns) and `0` otherwise. The JSON report can be archived as an artifact:

```bash
PYTHONPATH=src python3 scripts/bench.py --check --json > bench-report.json
```

Because budgets carry roughly 10x headroom, the gate is stable on shared CI
runners while still catching complexity regressions.

## Budget policy

`benchmarks/budgets.json` is the single source of truth:

```json
{
  "schema": 1,
  "budgets": {
    "graph.pagerank": { "max_median_ms": 150.0 }
  }
}
```

Rules of thumb:

1. **Ten times the observed median, rounded up.** Enough headroom for slower
   hardware, tight enough that a changed complexity class fails.
2. **One budget per benchmark.** A benchmark without a budget is allowed but
   reported as `unbudgeted`; the suite test asserts the real budgets file
   covers every registered benchmark.
3. **No silent renames.** A budget naming an unregistered benchmark is a
   configuration error, so renaming a benchmark forces a budgets update.
4. **Re-baseline deliberately.** When an algorithm or data set changes on
   purpose, measure with `--samples 9`, multiply by ~10 and update the budget
   in the same commit. Do not raise a budget to mask an unexplained slowdown.

## Interpreting a failure

`--check` prints the table with `budget ms` and `status` columns:

```
benchmark                 median ms  ...  budget ms  status
------------------------  ---------  ---  ---------  ------
search.term_query             6.503  ...     80.000  pass
graph.pagerank               11.649  ...    150.000  pass
```

When a row says `fail`:

1. Re-run only that benchmark with more samples:
   `python3 scripts/bench.py --only graph.pagerank --samples 9`.
2. Compare `min ms` with `median ms`. A wide spread suggests a noisy machine,
   not a regression - re-run on a quiet host before concluding anything.
3. Check whether the algorithm or data set changed recently
   (`git log -p -- scripts/bench.py`).
4. Profile the operation (for example with `cProfile`) before touching the
   budget.

## Limits

Micro-benchmarks measure Python-level CPU work on in-memory data. They do not
cover SQLite I/O, HTTP latency, the frontend, memory usage or end-to-end
startup. Treat the suite as a regression tripwire for the kernels, not as a
capacity plan.
