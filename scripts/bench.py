#!/usr/bin/env python3
"""Dependency-free benchmark harness for the RedScribe v6 kernels.

The harness measures the public v6 APIs (foundation, search, graph_intel and
query_lang) against deterministic in-memory data sets. Every benchmark is a
typed definition: a ``setup`` callable that prepares one sample context and a
``run`` callable that performs the measured work. Setup is never timed.

Usage::

    python3 scripts/bench.py --list
    python3 scripts/bench.py --only search.
    python3 scripts/bench.py --json
    python3 scripts/bench.py --check

Exit codes: 0 on success, 1 when ``--check`` finds an exceeded budget and 2 for
usage or configuration errors.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import math
import statistics
import sys
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Generic, TextIO, TypeVar

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from redscribe.v6.foundation import (  # noqa: E402
    DEFAULT_COMMANDS,
    Capability,
    CommandRegistry,
    CommandSpec,
    EventBus,
    EventCursor,
    EventKind,
    Severity,
)
from redscribe.v6.graph_intel import (  # noqa: E402
    GraphDocument,
    GraphEdge,
    GraphIndex,
    GraphNode,
    LayoutOptions,
    NodeKind,
    Relation,
)
from redscribe.v6.query_lang import evaluate, parse_query  # noqa: E402
from redscribe.v6.query_lang.evaluator import (  # noqa: E402
    cluster_records,
    facet_records,
)
from redscribe.v6.search import SearchDocument, SearchIndex  # noqa: E402

DEFAULT_SAMPLES = 5
DEFAULT_WARMUP = 1
REPORT_SCHEMA = 1
BUDGET_SCHEMA = 1
DEFAULT_BUDGETS = ROOT / "benchmarks" / "budgets.json"

STATUS_PASS = "pass"
STATUS_FAIL = "fail"
STATUS_UNBUDGETED = "unbudgeted"

T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class Benchmark(Generic[T]):
    """One typed benchmark definition.

    ``setup`` builds a fresh context for a sample (or returns a cached,
    read-only one) and ``run`` performs the measured work ``iterations`` times
    per sample.
    """

    name: str
    group: str
    setup: Callable[[], T]
    run: Callable[[T], object]
    iterations: int = 1
    description: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Benchmark name must be non-empty text")
        if not isinstance(self.group, str) or not self.group.strip():
            raise ValueError("Benchmark group must be non-empty text")
        if not callable(self.setup) or not callable(self.run):
            raise ValueError("Benchmark setup and run must be callable")
        if not isinstance(self.iterations, int) or isinstance(self.iterations, bool):
            raise ValueError("Benchmark iterations must be an integer")
        if self.iterations < 1:
            raise ValueError("Benchmark iterations must be positive")
        if not isinstance(self.description, str):
            raise ValueError("Benchmark description must be text")


class BenchmarkRegistry:
    """A duplicate-free, name-ordered catalog of benchmarks."""

    def __init__(self, benchmarks: Iterable[Benchmark[Any]] = ()) -> None:
        self._benchmarks: dict[str, Benchmark[Any]] = {}
        for benchmark in benchmarks:
            self.register(benchmark)

    def register(self, benchmark: Benchmark[Any]) -> Benchmark[Any]:
        """Register a benchmark, rejecting duplicate names."""
        if not isinstance(benchmark, Benchmark):
            raise ValueError("Registry only accepts Benchmark values")
        if benchmark.name in self._benchmarks:
            raise ValueError(f"Duplicate benchmark: {benchmark.name}")
        self._benchmarks[benchmark.name] = benchmark
        return benchmark

    def get(self, name: str) -> Benchmark[Any] | None:
        """Return a benchmark by exact name."""
        return self._benchmarks.get(name)

    def names(self) -> tuple[str, ...]:
        """Return every registered name in stable sorted order."""
        return tuple(sorted(self._benchmarks))

    def benchmarks(self) -> tuple[Benchmark[Any], ...]:
        """Return every benchmark in stable sorted order."""
        return tuple(self._benchmarks[name] for name in self.names())

    def select(self, patterns: Sequence[str] = ()) -> tuple[Benchmark[Any], ...]:
        """Return benchmarks matching any glob or substring pattern."""
        if not patterns:
            return self.benchmarks()
        needles = []
        for pattern in patterns:
            needle = pattern.strip().casefold()
            if not needle:
                raise ValueError("Benchmark pattern cannot be empty")
            needles.append(needle)
        return tuple(
            benchmark
            for benchmark in self.benchmarks()
            if any(_pattern_matches(benchmark.name, needle) for needle in needles)
        )


def _pattern_matches(name: str, needle: str) -> bool:
    """Match a benchmark name by shell glob or plain substring."""
    candidate = name.casefold()
    return fnmatch.fnmatchcase(candidate, needle) or needle in candidate


@dataclass(frozen=True, slots=True)
class TimingResult:
    """Per-operation timing statistics for one benchmark run."""

    name: str
    group: str
    iterations: int
    samples_ms: tuple[float, ...]
    median_ms: float
    min_ms: float
    max_ms: float
    mean_ms: float
    stdev_ms: float
    ops_per_second: float


def measure(
    benchmark: Benchmark[Any],
    *,
    samples: int = DEFAULT_SAMPLES,
    warmup: int = DEFAULT_WARMUP,
    timer: Callable[[], float] = time.perf_counter,
) -> TimingResult:
    """Time one benchmark and return per-operation statistics.

    Each sample runs ``setup`` outside the timer, then times ``iterations``
    calls of ``run``. The reported values are per single operation so
    benchmarks with different iteration counts stay comparable.
    """
    if samples < 1:
        raise ValueError("samples must be at least 1")
    if warmup < 0:
        raise ValueError("warmup cannot be negative")

    def sample_once() -> float:
        context = benchmark.setup()
        started = timer()
        for _ in range(benchmark.iterations):
            benchmark.run(context)
        elapsed = timer() - started
        if elapsed <= 0.0:
            elapsed = 1e-12
        return elapsed / benchmark.iterations

    for _ in range(warmup):
        sample_once()
    per_operation = tuple(sample_once() for _ in range(samples))
    samples_ms = tuple(value * 1000.0 for value in per_operation)
    median_ms = statistics.median(samples_ms)
    return TimingResult(
        name=benchmark.name,
        group=benchmark.group,
        iterations=benchmark.iterations,
        samples_ms=samples_ms,
        median_ms=median_ms,
        min_ms=min(samples_ms),
        max_ms=max(samples_ms),
        mean_ms=statistics.fmean(samples_ms),
        stdev_ms=statistics.stdev(samples_ms) if len(samples_ms) > 1 else 0.0,
        ops_per_second=1000.0 / median_ms,
    )


class BudgetError(ValueError):
    """Raised when the budgets file is missing or malformed."""


def load_budgets(path: Path) -> dict[str, float]:
    """Load and validate per-benchmark ``max_median_ms`` budgets."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise BudgetError("Budgets file must contain a JSON object")
    if payload.get("schema") != BUDGET_SCHEMA:
        raise BudgetError(f"Unsupported budgets schema: {payload.get('schema')!r}")
    raw = payload.get("budgets")
    if not isinstance(raw, dict) or not raw:
        raise BudgetError("Budgets file must define a non-empty 'budgets' object")
    budgets: dict[str, float] = {}
    for name, entry in raw.items():
        if not isinstance(name, str) or not name.strip():
            raise BudgetError("Budget names must be non-empty strings")
        if not isinstance(entry, dict):
            raise BudgetError(f"Budget for {name} must be an object")
        value = entry.get("max_median_ms")
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise BudgetError(f"Budget for {name} needs a numeric max_median_ms")
        number = float(value)
        if not math.isfinite(number) or number <= 0.0:
            raise BudgetError(f"Budget for {name} must be positive and finite")
        budgets[name] = number
    return budgets


@dataclass(frozen=True, slots=True)
class ReportEntry:
    """A timing result paired with its optional budget."""

    result: TimingResult
    budget_ms: float | None = None

    @property
    def status(self) -> str:
        """Return the budget verdict for this entry."""
        if self.budget_ms is None:
            return STATUS_UNBUDGETED
        return STATUS_PASS if self.result.median_ms <= self.budget_ms else STATUS_FAIL

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe, rounded representation."""
        result = self.result
        return {
            "name": result.name,
            "group": result.group,
            "iterations": result.iterations,
            "samples": len(result.samples_ms),
            "median_ms": _round(result.median_ms, 4),
            "min_ms": _round(result.min_ms, 4),
            "max_ms": _round(result.max_ms, 4),
            "mean_ms": _round(result.mean_ms, 4),
            "stdev_ms": _round(result.stdev_ms, 4),
            "ops_per_second": _round(result.ops_per_second, 2),
            "budget_ms": None if self.budget_ms is None else _round(self.budget_ms, 4),
            "status": self.status,
        }


def _round(value: float, digits: int) -> float:
    """Round a float without producing negative zero."""
    rounded = round(value, digits)
    return 0.0 if rounded == 0.0 else rounded


def build_entries(
    results: Iterable[TimingResult],
    budgets: dict[str, float],
) -> tuple[ReportEntry, ...]:
    """Pair timing results with their budgets in name order."""
    return tuple(
        ReportEntry(result=result, budget_ms=budgets.get(result.name))
        for result in sorted(results, key=lambda item: item.name)
    )


def report_payload(
    entries: Sequence[ReportEntry],
    *,
    samples: int,
    warmup: int,
    check: bool,
) -> dict[str, object]:
    """Build the stable JSON report document."""
    ordered = sorted(entries, key=lambda entry: entry.result.name)
    passed = sum(1 for entry in ordered if entry.status == STATUS_PASS)
    failed = sum(1 for entry in ordered if entry.status == STATUS_FAIL)
    unbudgeted = sum(1 for entry in ordered if entry.status == STATUS_UNBUDGETED)
    return {
        "schema": REPORT_SCHEMA,
        "check": check,
        "samples": samples,
        "warmup": warmup,
        "benchmarks": [entry.as_dict() for entry in ordered],
        "summary": {
            "total": len(ordered),
            "passed": passed,
            "failed": failed,
            "unbudgeted": unbudgeted,
            "ok": failed == 0,
        },
    }


def format_table(entries: Sequence[ReportEntry], *, show_budget: bool) -> tuple[str, ...]:
    """Render a human-readable timing table."""
    headers = ["benchmark", "median ms", "min ms", "max ms", "ops/s"]
    if show_budget:
        headers.extend(["budget ms", "status"])
    rows: list[tuple[str, ...]] = [tuple(headers)]
    for entry in sorted(entries, key=lambda item: item.result.name):
        result = entry.result
        row = [
            result.name,
            f"{result.median_ms:.3f}",
            f"{result.min_ms:.3f}",
            f"{result.max_ms:.3f}",
            f"{result.ops_per_second:.1f}",
        ]
        if show_budget:
            row.append("-" if entry.budget_ms is None else f"{entry.budget_ms:.3f}")
            row.append(entry.status)
        rows.append(tuple(row))
    widths = [max(len(row[column]) for row in rows) for column in range(len(headers))]
    lines: list[str] = []
    for position, row in enumerate(rows):
        cells = [row[0].ljust(widths[0])]
        cells.extend(row[column].rjust(widths[column]) for column in range(1, len(row)))
        lines.append("  ".join(cells).rstrip())
        if position == 0:
            lines.append("  ".join("-" * width for width in widths))
    return tuple(lines)


def _lazy(factory: Callable[[], T]) -> Callable[[], T]:
    """Memoize a factory so read-only contexts are shared across samples."""
    cached: list[T] = []

    def load() -> T:
        if not cached:
            cached.append(factory())
        return cached[0]

    return load


SEARCH_TOPICS: tuple[tuple[str, str, str], ...] = (
    ("sql injection", "web", "high"),
    ("cross site scripting", "web", "medium"),
    ("buffer overflow", "binary", "critical"),
    ("phishing email", "email", "medium"),
    ("kerberos ticket", "windows", "high"),
    ("dns tunneling", "network", "low"),
    ("container escape", "cloud", "critical"),
    ("jwt confusion", "web", "high"),
)

SEARCH_FILLER: tuple[str, ...] = (
    "recon",
    "payload",
    "endpoint",
    "credential",
    "session",
    "token",
    "header",
    "proxy",
    "artifact",
    "evidence",
    "triage",
    "mitigation",
    "detection",
    "log",
    "hash",
    "sandbox",
)


def build_search_documents(count: int = 500) -> tuple[SearchDocument, ...]:
    """Generate a deterministic search corpus of ``count`` documents."""
    documents: list[SearchDocument] = []
    for index in range(count):
        topic, tag, severity = SEARCH_TOPICS[index % len(SEARCH_TOPICS)]
        filler = " ".join(
            SEARCH_FILLER[(index * 3 + step) % len(SEARCH_FILLER)] for step in range(12)
        )
        body = (
            f"{topic} analysis for host-{index % 23:02d}. {filler}. "
            f"escalate to {severity} when confirmed."
        )
        documents.append(
            SearchDocument(
                id=f"doc-{index:04d}",
                title=f"{topic} note {index:04d}",
                body=body,
                tags=(tag, severity),
                fields={"target": f"host-{index % 23:02d}.example", "severity": severity},
                revision=1,
                sequence=index + 1,
            )
        )
    return tuple(documents)


def build_search_index() -> SearchIndex:
    """Build the shared read-only search index."""
    index = SearchIndex()
    for document in build_search_documents():
        index.add(document)
    return index


SEARCH_DOCUMENTS = _lazy(build_search_documents)
SEARCH_INDEX = _lazy(build_search_index)

GRAPH_NODE_COUNT = 1000


def build_graph_document(node_count: int = GRAPH_NODE_COUNT) -> GraphDocument:
    """Generate a deterministic 1,000-node graph with chains, skips and cycles."""
    kinds = tuple(NodeKind)
    nodes = tuple(
        GraphNode(
            id=f"host-{index:04d}",
            kind=kinds[index % len(kinds)],
            label=f"Host {index:04d}",
            tags=("bench", f"tier-{index % 5}"),
        )
        for index in range(node_count)
    )
    edges: list[GraphEdge] = []
    for index in range(node_count - 1):
        edges.append(
            GraphEdge(
                source=f"host-{index:04d}",
                target=f"host-{index + 1:04d}",
                relation=Relation.CONNECTS,
                weight=1.0 + (index % 4),
            )
        )
        if index % 3 == 0 and index + 5 < node_count:
            edges.append(
                GraphEdge(
                    source=f"host-{index:04d}",
                    target=f"host-{index + 5:04d}",
                    relation=Relation.DEPENDS_ON,
                )
            )
    for index in range(0, node_count - 12, 97):
        edges.append(
            GraphEdge(
                source=f"host-{index + 10:04d}",
                target=f"host-{index:04d}",
                relation=Relation.AUTHENTICATES,
                weight=0.5,
            )
        )
    return GraphDocument(
        id="bench-graph",
        title="Benchmark graph",
        nodes=nodes,
        edges=tuple(edges),
    )


GRAPH_DOCUMENT = _lazy(build_graph_document)
GRAPH_INDEX = _lazy(lambda: GraphIndex(GRAPH_DOCUMENT()))

QUERY_RECORD_COUNT = 2000
QUERY_KINDS = ("finding", "note", "host", "credential", "artifact")
QUERY_STATUSES = ("open", "triaged", "closed", "duplicate")
QUERY_SEVERITIES = ("low", "medium", "high", "critical")
QUERY_TAGS = ("web", "network", "binary", "cloud", "email", "windows")

QUERY_CORPUS: tuple[str, ...] = (
    'kind = "finding"',
    'kind = "finding" AND severity = "high"',
    'status in ("open", "triaged")',
    'score >= 50 AND status != "closed"',
    'tag = "web" OR tag = "network"',
    'NOT status = "closed"',
    'title ~ "Finding" AND score > 80',
    '(kind = "host" OR kind = "credential") AND severity != "low"',
)


def build_query_records(count: int = QUERY_RECORD_COUNT) -> tuple[dict[str, object], ...]:
    """Generate a deterministic record corpus for the query language."""
    return tuple(
        {
            "id": index,
            "kind": QUERY_KINDS[index % len(QUERY_KINDS)],
            "status": QUERY_STATUSES[index % len(QUERY_STATUSES)],
            "severity": QUERY_SEVERITIES[index % len(QUERY_SEVERITIES)],
            "score": (index * 13) % 101,
            "tag": QUERY_TAGS[index % len(QUERY_TAGS)],
            "title": f"Finding {index:04d}",
        }
        for index in range(count)
    )


QUERY_RECORDS = _lazy(build_query_records)
QUERY_PARSED = _lazy(lambda: tuple(parse_query(text) for text in QUERY_CORPUS))

EVENT_COUNT = 1000
EVENT_TOPICS = ("bench.search", "bench.graph", "bench.query", "bench.vault")
EVENT_SEVERITIES = tuple(Severity)


def build_event_bus(count: int = EVENT_COUNT) -> EventBus:
    """Generate a deterministic event log for read benchmarks."""
    bus = EventBus()
    kinds = tuple(EventKind)
    for index in range(count):
        bus.append(
            kinds[index % len(kinds)],
            EVENT_TOPICS[index % len(EVENT_TOPICS)],
            severity=EVENT_SEVERITIES[index % len(EVENT_SEVERITIES)],
            fields={"index": index},
        )
    return bus


EVENT_BUS = _lazy(build_event_bus)


def build_command_registry() -> CommandRegistry:
    """Build a command catalog large enough to exercise fuzzy ranking."""
    registry = CommandRegistry()
    registry.add_many(DEFAULT_COMMANDS)
    for index in range(48):
        registry.add(
            CommandSpec(
                id=f"bench.action.{index:02d}",
                title=f"Benchmark action {index:02d}",
                category="benchmark",
                summary=f"Synthetic command {index:02d} exercising fuzzy search",
                keywords=("bench", f"action{index:02d}"),
                requires=(Capability.READ,) if index % 2 == 0 else (Capability.WRITE,),
                priority=index % 7,
            )
        )
    return registry


COMMAND_REGISTRY = _lazy(build_command_registry)


def run_index_build(documents: tuple[SearchDocument, ...]) -> int:
    """Index a batch of documents and return the indexed count."""
    index = SearchIndex()
    for document in documents:
        index.add(document)
    return index.document_count


def run_term_query(index: SearchIndex) -> int:
    """Run a single-term search."""
    return index.search("injection").total


def run_boolean_query(index: SearchIndex) -> int:
    """Run a boolean search with a nested group."""
    return index.search("phishing AND (email OR smtp)").total


def run_phrase_query(index: SearchIndex) -> int:
    """Run a quoted phrase search."""
    return index.search('"buffer overflow"').total


def run_suggest(index: SearchIndex) -> int:
    """Request vocabulary suggestions for a typo."""
    return len(index.suggest("injecton"))


def run_graph_index_build(document: GraphDocument) -> int:
    """Validate and index one graph document."""
    return GraphIndex(document).node_count


def run_shortest_path(index: GraphIndex) -> int:
    """Find the shortest path across the whole graph."""
    return index.shortest_path("host-0000", "host-0999").visited


def run_weak_components(index: GraphIndex) -> int:
    """Count weakly connected components."""
    return len(index.weak_components())


def run_pagerank(index: GraphIndex) -> int:
    """Run PageRank over every node."""
    return len(index.pagerank())


def run_condensation(index: GraphIndex) -> int:
    """Collapse strongly connected components."""
    return index.condensation().component_count


def run_layout(index: GraphIndex) -> int:
    """Compute the deterministic layered layout."""
    return len(index.layout(LayoutOptions()).nodes)


def setup_evaluate() -> tuple[Any, tuple[dict[str, object], ...]]:
    """Prepare the parsed query and record corpus for evaluation."""
    return (parse_query('kind = "finding" AND severity = "high"'), QUERY_RECORDS())


def run_parse_corpus(queries: tuple[str, ...]) -> int:
    """Parse the whole query corpus."""
    return sum(parse_query(text).term_count for text in queries)


def run_evaluate(context: tuple[Any, tuple[dict[str, object], ...]]) -> int:
    """Evaluate one selective query over the record corpus."""
    query, records = context
    return evaluate(query, records).total


def run_facets(records: tuple[dict[str, object], ...]) -> int:
    """Aggregate facets for three fields."""
    return len(facet_records(records, ("kind", "status", "severity")))


def run_clusters(records: tuple[dict[str, object], ...]) -> int:
    """Cluster records by status."""
    return cluster_records(records, "status").distinct


def run_event_append(bus: EventBus) -> int:
    """Append a batch of one hundred events."""
    for index in range(100):
        bus.append(
            EventKind.SYSTEM,
            "bench.append",
            fields={"index": index},
        )
    return len(bus)


def run_event_query(bus: EventBus) -> int:
    """Read one bounded event page from a cursor."""
    return len(bus.query(EventCursor(sequence=400, limit=100)))


def run_event_digest(bus: EventBus) -> int:
    """Digest the whole event log."""
    return bus.digest().count


def run_command_search(registry: CommandRegistry) -> int:
    """Rank fuzzy command matches with capability filtering."""
    return len(
        registry.search(
            "action",
            capabilities=(Capability.READ, Capability.WRITE),
            limit=10,
        )
    )


def build_registry() -> BenchmarkRegistry:
    """Assemble the benchmark suite."""
    return BenchmarkRegistry(
        (
            Benchmark(
                name="foundation.command_search",
                group="foundation",
                setup=COMMAND_REGISTRY,
                run=run_command_search,
                iterations=20,
                description="fuzzy command ranking over a 54-command catalog",
            ),
            Benchmark(
                name="foundation.event_append_batch",
                group="foundation",
                setup=EventBus,
                run=run_event_append,
                description="append 100 validated events",
            ),
            Benchmark(
                name="foundation.event_digest",
                group="foundation",
                setup=EVENT_BUS,
                run=run_event_digest,
                iterations=5,
                description="digest a 1,000-event log",
            ),
            Benchmark(
                name="foundation.event_query_page",
                group="foundation",
                setup=EVENT_BUS,
                run=run_event_query,
                iterations=10,
                description="read a 100-record cursor page",
            ),
            Benchmark(
                name="graph.condensation",
                group="graph",
                setup=GRAPH_INDEX,
                run=run_condensation,
                iterations=3,
                description="collapse SCCs of a 1,000-node graph",
            ),
            Benchmark(
                name="graph.index_build",
                group="graph",
                setup=GRAPH_DOCUMENT,
                run=run_graph_index_build,
                iterations=3,
                description="validate and index 1,000 nodes",
            ),
            Benchmark(
                name="graph.layout",
                group="graph",
                setup=GRAPH_INDEX,
                run=run_layout,
                description="layered layout of a 1,000-node graph",
            ),
            Benchmark(
                name="graph.pagerank",
                group="graph",
                setup=GRAPH_INDEX,
                run=run_pagerank,
                description="PageRank over a 1,000-node graph",
            ),
            Benchmark(
                name="graph.shortest_path",
                group="graph",
                setup=GRAPH_INDEX,
                run=run_shortest_path,
                iterations=5,
                description="BFS shortest path across 1,000 nodes",
            ),
            Benchmark(
                name="graph.weak_components",
                group="graph",
                setup=GRAPH_INDEX,
                run=run_weak_components,
                iterations=3,
                description="weakly connected components",
            ),
            Benchmark(
                name="query.cluster",
                group="query",
                setup=QUERY_RECORDS,
                run=run_clusters,
                iterations=10,
                description="cluster 2,000 records by status",
            ),
            Benchmark(
                name="query.evaluate",
                group="query",
                setup=setup_evaluate,
                run=run_evaluate,
                iterations=5,
                description="evaluate a selective query over 2,000 records",
            ),
            Benchmark(
                name="query.facets",
                group="query",
                setup=QUERY_RECORDS,
                run=run_facets,
                iterations=5,
                description="facet three fields over 2,000 records",
            ),
            Benchmark(
                name="query.parse_corpus",
                group="query",
                setup=lambda: QUERY_CORPUS,
                run=run_parse_corpus,
                iterations=3,
                description="parse an 8-query corpus",
            ),
            Benchmark(
                name="search.index_build",
                group="search",
                setup=SEARCH_DOCUMENTS,
                run=run_index_build,
                description="index 500 generated documents",
            ),
            Benchmark(
                name="search.phrase_query",
                group="search",
                setup=SEARCH_INDEX,
                run=run_phrase_query,
                iterations=5,
                description="quoted phrase search",
            ),
            Benchmark(
                name="search.boolean_query",
                group="search",
                setup=SEARCH_INDEX,
                run=run_boolean_query,
                iterations=5,
                description="boolean search with a nested group",
            ),
            Benchmark(
                name="search.suggest",
                group="search",
                setup=SEARCH_INDEX,
                run=run_suggest,
                iterations=5,
                description="edit-distance suggestions for a typo",
            ),
            Benchmark(
                name="search.term_query",
                group="search",
                setup=SEARCH_INDEX,
                run=run_term_query,
                iterations=5,
                description="single-term search over 500 documents",
            ),
        )
    )


BENCHMARKS = build_registry()


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""
    parser = argparse.ArgumentParser(
        prog="bench.py",
        description="Run RedScribe v6 micro-benchmarks.",
    )
    parser.add_argument("--list", action="store_true", help="list benchmarks and exit")
    parser.add_argument(
        "--only",
        action="append",
        default=[],
        metavar="PATTERN",
        help="run benchmarks matching a glob or substring (repeatable)",
    )
    parser.add_argument("--json", action="store_true", help="emit the JSON report")
    parser.add_argument(
        "--check",
        action="store_true",
        help="compare medians against budgets and exit 1 on an exceeded budget",
    )
    parser.add_argument(
        "--samples",
        type=int,
        default=DEFAULT_SAMPLES,
        metavar="N",
        help=f"timed samples per benchmark (default {DEFAULT_SAMPLES})",
    )
    parser.add_argument(
        "--warmup",
        type=int,
        default=DEFAULT_WARMUP,
        metavar="N",
        help=f"discarded warmup samples per benchmark (default {DEFAULT_WARMUP})",
    )
    parser.add_argument(
        "--budgets",
        type=Path,
        default=DEFAULT_BUDGETS,
        metavar="PATH",
        help=f"budgets file (default {DEFAULT_BUDGETS.relative_to(ROOT)})",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    registry: BenchmarkRegistry | None = None,
    timer: Callable[[], float] = time.perf_counter,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    """Run the harness and return the process exit code."""
    stdout = sys.stdout if out is None else out
    stderr = sys.stderr if err is None else err
    args = build_parser().parse_args(argv)
    if args.samples < 1:
        stderr.write("bench: --samples must be at least 1\n")
        return 2
    if args.warmup < 0:
        stderr.write("bench: --warmup cannot be negative\n")
        return 2
    active = BENCHMARKS if registry is None else registry
    try:
        selected = active.select(args.only)
    except ValueError as error:
        stderr.write(f"bench: {error}\n")
        return 2
    if not selected:
        stderr.write(f"bench: no benchmarks matched {' '.join(args.only)}\n")
        return 2
    if args.list:
        for benchmark in selected:
            detail = f"  - {benchmark.description}" if benchmark.description else ""
            stdout.write(
                f"{benchmark.name}  [{benchmark.group}]  "
                f"iterations={benchmark.iterations}{detail}\n"
            )
        return 0
    budgets: dict[str, float] = {}
    if args.check or args.budgets.exists():
        try:
            budgets = load_budgets(args.budgets)
        except (OSError, BudgetError, json.JSONDecodeError) as error:
            if args.check:
                stderr.write(f"bench: cannot load budgets: {error}\n")
                return 2
    if args.check:
        unknown = sorted(set(budgets) - set(active.names()))
        if unknown:
            stderr.write(f"bench: budgets reference unknown benchmarks: {', '.join(unknown)}\n")
            return 2
    results = tuple(
        measure(benchmark, samples=args.samples, warmup=args.warmup, timer=timer)
        for benchmark in selected
    )
    entries = build_entries(results, budgets)
    payload = report_payload(
        entries,
        samples=args.samples,
        warmup=args.warmup,
        check=args.check,
    )
    if args.json:
        stdout.write(json.dumps(payload, indent=2) + "\n")
    else:
        for line in format_table(entries, show_budget=args.check):
            stdout.write(line + "\n")
    failed = sum(1 for entry in entries if entry.status == STATUS_FAIL)
    return 1 if args.check and failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
