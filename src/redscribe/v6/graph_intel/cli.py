"""Deterministic text front end for the graph intelligence engine.

The CLI is a thin renderer over ``GraphIndex``: it decodes one graph document
from JSON, runs a single command and writes either a compact table or canonical
JSON to stdout. It never prints from library code paths and never touches the
network.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from redscribe.v6.graph_intel.service import GraphIndex
from redscribe.v6.graph_intel.storage import GraphIntegrityError, decode_graph
from redscribe.v6.graph_intel.types import (
    Cycle,
    GraphDocument,
    GraphFilter,
    GraphLayout,
    LayoutOptions,
    NodeKind,
    PathResult,
    Relation,
)
from redscribe.v6.graph_intel.validation import GraphValidationOptions, validate_graph


@dataclass(frozen=True, slots=True)
class CliOption:
    """One documented command-line option."""

    name: str
    summary: str
    required: bool = False
    default: str = ""

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "summary": self.summary,
            "required": self.required,
            "default": self.default,
        }


@dataclass(frozen=True, slots=True)
class CliCommand:
    """One documented command with its options."""

    name: str
    summary: str
    options: tuple[CliOption, ...] = ()

    def option(self, name: str) -> CliOption | None:
        """Return an option by name."""
        for entry in self.options:
            if entry.name == name:
                return entry
        return None

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-safe representation."""
        return {
            "name": self.name,
            "summary": self.summary,
            "options": [option.as_dict() for option in self.options],
        }


CLI_COMMANDS: tuple[CliCommand, ...] = (
    CliCommand("analyze", "Print stats, components, cycles and ranking"),
    CliCommand(
        "path",
        "Print the deterministic shortest path",
        (
            CliOption("--source", "Start node id", required=True),
            CliOption("--target", "End node id", required=True),
        ),
    ),
    CliCommand(
        "cycles",
        "Enumerate elementary cycles",
        (CliOption("--limit", "Maximum cycles to report", default="20"),),
    ),
    CliCommand(
        "layout",
        "Print the layered layout",
        (
            CliOption("--direction", "vertical or horizontal", default="vertical"),
            CliOption("--json", "Emit the layout as canonical JSON", default="false"),
        ),
    ),
    CliCommand(
        "filter",
        "Print a filtered graph",
        (
            CliOption("--kind", "Node kind to keep"),
            CliOption("--relation", "Relation to keep"),
            CliOption("--min-weight", "Minimum edge weight", default="0"),
            CliOption("--tag", "Tag to keep"),
            CliOption("--query", "Text query over ids, labels and tags"),
        ),
    ),
    CliCommand(
        "validate",
        "Validate the graph",
        (
            CliOption(
                "--self-loop-policy",
                "allow, warn or reject",
                default="warn",
            ),
        ),
    ),
)


def command_names() -> tuple[str, ...]:
    """Return the supported command names."""
    return tuple(command.name for command in CLI_COMMANDS)


def find_command(name: str) -> CliCommand:
    """Return a command definition or raise ``KeyError``."""
    for command in CLI_COMMANDS:
        if command.name == name:
            return command
    raise KeyError(name)


def parse_args(argv: Sequence[str]) -> tuple[str, dict[str, str]]:
    """Parse ``command --flag value`` arguments into a command and options."""
    args = [str(entry) for entry in argv]
    if not args:
        raise ValueError("A command is required")
    command = find_command(args[0])
    options: dict[str, str] = {}
    position = 1
    while position < len(args):
        token = args[position]
        if not token.startswith("--"):
            raise ValueError(f"Unexpected argument: {token}")
        name = token[2:]
        if name != "file" and command.option(f"--{name}") is None:
            raise ValueError(f"Unknown option for {command.name}: {token}")
        if position + 1 >= len(args):
            raise ValueError(f"Option requires a value: {token}")
        options[f"--{name}"] = args[position + 1]
        position += 2
    for option in command.options:
        if option.required and option.name not in options:
            raise ValueError(f"Missing required option: {option.name}")
    return command.name, options


def render_help() -> str:
    """Return the full command reference as text."""
    lines = ["usage: graph <command> [options]", "", "commands:"]
    for command in CLI_COMMANDS:
        lines.append(f"  {command.name:<10} {command.summary}")
        for option in command.options:
            flag = f"{option.name} <value>" if option.default == "" else f"{option.name}"
            suffix = " (required)" if option.required else f" (default: {option.default})"
            lines.append(f"      {flag:<24} {option.summary}{suffix}")
    return "\n".join(lines)


def render_analysis(index: GraphIndex) -> str:
    """Render a compact analysis table."""
    stats = index.stats()
    ranking = index.ranking()
    components = index.weak_components()
    cycles = index.cycles(limit=10)
    lines = [
        f"graph {index.graph_id}",
        f"  nodes       {stats.node_count}",
        f"  edges       {stats.edge_count}",
        f"  components  {stats.component_count}",
        f"  density     {stats.density:.4f}",
        f"  isolated    {stats.isolated_nodes}",
        f"  self loops  {stats.self_loops}",
        f"  weight      {stats.total_weight:g}",
        f"  cycles      {len(cycles)}{'+' if len(cycles) == 10 else ''}",
        "",
        "top influence",
    ]
    for entry in ranking[:5]:
        lines.append(
            f"  {entry.rank:>2}. {entry.node_id:<24} "
            f"deg={entry.degree:<3} influence={entry.influence:.4f}"
        )
    lines.append("")
    lines.append("components")
    for component in components[:10]:
        lines.append(
            f"  #{component.index:<2} size={component.size:<3} edges={component.edge_count}"
        )
    return "\n".join(lines)


def render_path(result: PathResult) -> str:
    """Render a shortest-path result."""
    if not result.found:
        return f"no path from {result.source} to {result.target} ({result.visited} visited)"
    route = " -> ".join(result.path)
    return f"{route}\n  hops={result.hops} weight={result.total_weight:g}"


def render_cycles(cycles: Sequence[Cycle]) -> str:
    """Render cycles one per line."""
    if not cycles:
        return "no cycles"
    lines = [f"{len(cycles)} cycle(s)"]
    for cycle in cycles:
        lines.append(f"  {' -> '.join((*cycle.nodes, cycle.nodes[0]))}")
    return "\n".join(lines)


def render_layout(layout: GraphLayout) -> str:
    """Render layout coordinates as a compact table."""
    lines = [
        f"layout {layout.graph_id} {layout.width}x{layout.height} levels={layout.levels}",
        f"  {'id':<24} {'level':>5} {'order':>5} {'x':>6} {'y':>6}",
    ]
    for node in layout.nodes:
        lines.append(f"  {node.id:<24} {node.level:>5} {node.order:>5} {node.x:>6} {node.y:>6}")
    return "\n".join(lines)


def run_command(command: str, document: GraphDocument, options: Mapping[str, str]) -> str:
    """Run one command against a document and return rendered text."""
    index = GraphIndex(document)
    if command == "analyze":
        return render_analysis(index)
    if command == "path":
        found_path = index.shortest_path(options["--source"], options["--target"])
        return render_path(found_path)
    if command == "cycles":
        limit = int(options.get("--limit", "20"))
        return render_cycles(index.cycles(limit=limit))
    if command == "layout":
        layout = index.layout(LayoutOptions(direction=options.get("--direction", "vertical")))
        if options.get("--json", "false").casefold() == "true":
            return json.dumps(layout.as_dict(), sort_keys=True, separators=(",", ":"))
        return render_layout(layout)
    if command == "filter":
        criteria = GraphFilter(
            kinds=(
                frozenset([NodeKind.parse(options["--kind"])])
                if "--kind" in options
                else frozenset()
            ),
            relations=(
                frozenset([Relation.parse(options["--relation"])])
                if "--relation" in options
                else frozenset()
            ),
            min_weight=float(options.get("--min-weight", "0")),
            tags=frozenset([options["--tag"]]) if "--tag" in options else frozenset(),
            query=options.get("--query", ""),
        )
        filtered = index.filtered(criteria)
        return json.dumps(filtered.as_dict(), sort_keys=True, separators=(",", ":"))
    if command == "validate":
        policy = GraphValidationOptions(self_loop_policy=options.get("--self-loop-policy", "warn"))
        result = validate_graph(index.document, policy)
        return json.dumps(result.as_dict(), sort_keys=True, separators=(",", ":"))
    raise ValueError(f"Unknown command: {command}")


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI, returning a process exit code."""
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"-h", "--help", "help"}:
        sys.stdout.write(f"{render_help()}\n")
        return 0
    try:
        command, options = parse_args(args)
        file_path = options.pop("--file", "-")
        if file_path == "-":
            text = sys.stdin.read()
        else:
            with open(file_path, encoding="utf-8") as handle:
                text = handle.read()
        document = decode_graph(text)
        output = run_command(command, document, options)
    except (KeyError, ValueError, OSError, GraphIntegrityError) as error:
        sys.stderr.write(f"error: {error}\n")
        return 1
    sys.stdout.write(f"{output}\n")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
