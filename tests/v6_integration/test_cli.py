"""Tests for the ``python -m redscribe.v6.integration`` CLI."""

from __future__ import annotations

import json

import pytest

from redscribe.v6.integration.cli import main


def _json_out(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    captured = capsys.readouterr()
    value = json.loads(captured.out)
    assert isinstance(value, dict)
    return value


def test_list_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--list", "--json"]) == 0
    payload = _json_out(capsys)
    features = payload["features"]
    assert isinstance(features, list)
    slugs = {entry["slug"] for entry in features}
    assert {"theme", "evidence-lab", "vault"} <= slugs
    vault = next(entry for entry in features if entry["slug"] == "vault")
    assert vault["mounted"] is False
    theme = next(entry for entry in features if entry["slug"] == "theme")
    assert theme["mounted"] is True
    assert "theme.health" in theme["routes"]


def test_list_text_and_feature_filter(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--feature", "theme"]) == 0
    out = capsys.readouterr().out
    assert "theme" in out
    assert "ThemeApi" in out
    assert "mounted" in out
    assert "vault" not in out


def test_dispatch_route(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--route", "theme", "theme.health", "--method", "GET"]) == 0
    payload = _json_out(capsys)
    assert payload["data"]["themes"] >= 3
    assert payload["meta"]["request_id"].startswith("v6-")


def test_dispatch_unavailable_feature_exits_nonzero(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["--route", "vault", "documents.list"]) == 1
    payload = _json_out(capsys)
    assert payload["error"]["code"] == "feature_unavailable"


def test_invalid_body_exits_two(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--route", "theme", "theme.health", "--body", "not-json"]) == 2
    assert "error:" in capsys.readouterr().err


def test_invalid_query_exits_two(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--route", "theme", "theme.health", "--query", "broken"]) == 2
    assert "error:" in capsys.readouterr().err
