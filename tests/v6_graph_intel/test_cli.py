"""Tests for the deterministic text front end."""

from __future__ import annotations

import json

import pytest

from redscribe.v6.graph_intel.cli import (
    CLI_COMMANDS,
    CliCommand,
    CliOption,
    command_names,
    find_command,
    main,
    parse_args,
    render_analysis,
    render_cycles,
    render_help,
    render_layout,
    render_path,
    run_command,
)
from redscribe.v6.graph_intel.service import GraphIndex
from redscribe.v6.graph_intel.storage import encode_graph
from redscribe.v6.graph_intel.types import Cycle, GraphDocument, GraphEdge, GraphNode, PathResult


def document() -> GraphDocument:
    return GraphDocument(
        id="g1",
        nodes=(GraphNode(id="a", kind="host"), GraphNode(id="b", kind="user")),
        edges=(GraphEdge(source="a", target="b", relation="owns"),),
    )


class TestCommandModel:
    def test_names(self) -> None:
        assert command_names() == ("analyze", "path", "cycles", "layout", "filter", "validate")
        assert len(CLI_COMMANDS) == 6

    def test_option_lookup(self) -> None:
        command = find_command("path")
        assert command.option("--source") is not None
        assert command.option("--nope") is None
        assert command.as_dict()["name"] == "path"
        assert CliOption("--x", "X").as_dict()["required"] is False

    def test_find_command_rejects(self) -> None:
        with pytest.raises(KeyError):
            find_command("paint")


class TestParseArgs:
    def test_simple(self) -> None:
        assert parse_args(["analyze"]) == ("analyze", {})

    def test_options(self) -> None:
        command, options = parse_args(["path", "--source", "a", "--target", "b"])
        assert command == "path"
        assert options == {"--source": "a", "--target": "b"}

    def test_file_is_global(self) -> None:
        command, options = parse_args(["analyze", "--file", "graph.json"])
        assert command == "analyze"
        assert options["--file"] == "graph.json"

    def test_missing_command(self) -> None:
        with pytest.raises(ValueError, match="command is required"):
            parse_args([])

    def test_unknown_command(self) -> None:
        with pytest.raises(KeyError):
            parse_args(["paint"])

    def test_unexpected_argument(self) -> None:
        with pytest.raises(ValueError, match="Unexpected argument"):
            parse_args(["analyze", "extra"])

    def test_unknown_option(self) -> None:
        with pytest.raises(ValueError, match="Unknown option"):
            parse_args(["analyze", "--zoom", "2"])

    def test_option_requires_value(self) -> None:
        with pytest.raises(ValueError, match="requires a value"):
            parse_args(["analyze", "--file"])

    def test_required_option(self) -> None:
        with pytest.raises(ValueError, match="Missing required option"):
            parse_args(["path", "--source", "a"])


class TestRendering:
    def test_help(self) -> None:
        text = render_help()
        assert "usage: graph" in text
        assert "analyze" in text
        assert "--source" in text

    def test_analysis(self) -> None:
        text = render_analysis(GraphIndex(document()))
        assert "graph g1" in text
        assert "nodes       2" in text
        assert "top influence" in text

    def test_path(self) -> None:
        found = PathResult(
            source="a",
            target="b",
            found=True,
            path=("a", "b"),
            hops=1,
            total_weight=1.0,
            visited=2,
        )
        assert render_path(found) == "a -> b\n  hops=1 weight=1"
        missing = PathResult(source="a", target="z", found=False, visited=1)
        assert "no path" in render_path(missing)

    def test_cycles(self) -> None:
        assert render_cycles(()) == "no cycles"
        text = render_cycles((Cycle(("a", "b")),))
        assert text == "1 cycle(s)\n  a -> b -> a"

    def test_layout(self) -> None:
        layout = GraphIndex(document()).layout()
        text = render_layout(layout)
        assert "layout g1" in text
        assert "level" in text


class TestRunCommand:
    def test_analyze(self) -> None:
        assert "graph g1" in run_command("analyze", document(), {})

    def test_path(self) -> None:
        text = run_command("path", document(), {"--source": "a", "--target": "b"})
        assert text.startswith("a -> b")

    def test_cycles(self) -> None:
        assert run_command("cycles", document(), {}) == "no cycles"
        assert run_command("cycles", document(), {"--limit": "5"}) == "no cycles"

    def test_layout(self) -> None:
        table = run_command("layout", document(), {})
        assert "layout g1" in table
        raw = run_command("layout", document(), {"--json": "true"})
        decoded = json.loads(raw)
        assert decoded["graph_id"] == "g1"

    def test_filter(self) -> None:
        raw = run_command("filter", document(), {"--kind": "host", "--query": "a"})
        decoded = json.loads(raw)
        assert [node["id"] for node in decoded["nodes"]] == ["a"]
        weighted = json.loads(run_command("filter", document(), {"--min-weight": "0.5"}))
        assert weighted["edges"]

    def test_filter_by_relation_and_tag(self) -> None:
        tagged = GraphDocument(
            id="tagged",
            nodes=(
                GraphNode(id="a", kind="host", tags=("prod",)),
                GraphNode(id="b", kind="user", tags=("prod",)),
            ),
            edges=(GraphEdge(source="a", target="b", relation="owns"),),
        )
        raw = run_command(
            "filter",
            tagged,
            {"--relation": "owns", "--tag": "prod"},
        )
        assert json.loads(raw)["edges"]

    def test_validate(self) -> None:
        decoded = json.loads(run_command("validate", document(), {}))
        assert decoded["ok"] is True
        rejected = json.loads(
            run_command(
                "validate",
                GraphDocument(id="g", nodes=(GraphNode(id="a"),), edges=(GraphEdge("a", "a"),)),
                {"--self-loop-policy": "reject"},
            )
        )
        assert rejected["ok"] is False
        assert "self_loop" in rejected["codes"]

    def test_unknown(self) -> None:
        with pytest.raises(ValueError, match="Unknown command"):
            run_command("paint", document(), {})


class TestMain:
    def test_help(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["--help"]) == 0
        assert "usage: graph" in capsys.readouterr().out

    def test_file_input(
        self, tmp_path: pytest.TempPathFactory, capsys: pytest.CaptureFixture[str]
    ) -> None:
        target = tmp_path / "graph.json"  # type: ignore[operator]
        target.write_text(encode_graph(document()), encoding="utf-8")
        assert main(["analyze", "--file", str(target)]) == 0
        assert "graph g1" in capsys.readouterr().out

    def test_error_exit(
        self, tmp_path: pytest.TempPathFactory, capsys: pytest.CaptureFixture[str]
    ) -> None:
        target = tmp_path / "graph.json"  # type: ignore[operator]
        target.write_text("{", encoding="utf-8")
        assert main(["analyze", "--file", str(target)]) == 1
        assert "error:" in capsys.readouterr().err

    def test_cli_command_shape(self) -> None:
        command = CliCommand("x", "Summary", (CliOption("--y", "Y"),))
        assert command.option("--y") is not None
