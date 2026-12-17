"""Command-line entry point for the v6 integration gateway.

``python3 -m redscribe.v6.integration --list`` prints every discovered feature,
whether it is mounted, and the routes it exposes. ``--route <slug> <route>``
dispatches one request through the same gateway the app uses.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from redscribe.v6.integration.gateway import V6Gateway
from redscribe.v6.integration.types import GatewayReply, GatewayRequest


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m redscribe.v6.integration",
        description="Inspect and dispatch the v6 feature gateway.",
    )
    parser.add_argument("--list", action="store_true", help="List mounted features (default).")
    parser.add_argument("--json", action="store_true", help="Emit canonical JSON.")
    parser.add_argument("--feature", metavar="SLUG", help="Limit the listing to one feature.")
    parser.add_argument(
        "--route",
        nargs=2,
        metavar=("SLUG", "ROUTE"),
        help="Dispatch one route, for example: --route theme theme.health",
    )
    parser.add_argument(
        "--method",
        default="GET",
        help="Request method used with --route (default: GET).",
    )
    parser.add_argument("--body", default="{}", metavar="JSON", help="JSON body for --route.")
    parser.add_argument(
        "--query",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="Query parameter for --route (repeatable).",
    )
    parser.add_argument("--data-dir", type=Path, help="Optional data directory for factories.")
    parser.add_argument("--role", default="viewer", help="Capability role used by factories.")
    return parser


def _parse_body(raw: str) -> dict[str, Any]:
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("--body must decode to a JSON object")
    return value


def _parse_query(pairs: Sequence[str]) -> dict[str, str]:
    query: dict[str, str] = {}
    for pair in pairs:
        key, separator, value = pair.partition("=")
        if not separator or not key:
            raise ValueError(f"Invalid query parameter: {pair}")
        query[key] = value
    return query


def _render_listing(gateway: V6Gateway, *, feature: str | None, as_json: bool) -> str:
    manifest = gateway.describe()
    features = manifest["features"]
    assert isinstance(features, list)
    if feature:
        features = [entry for entry in features if entry.get("slug") == feature]
    if as_json:
        return json.dumps(
            {"version": manifest["version"], "features": features},
            indent=2,
            sort_keys=True,
        )
    lines = [f"v6 gateway ({manifest['route_pattern']})"]
    for entry in features:
        marker = "mounted" if entry.get("mounted") else "unavailable"
        facade = entry.get("facade") or "-"
        lines.append(f"  {entry['slug']:<16} {facade:<18} {marker}")
        reason = entry.get("reason")
        if reason:
            lines.append(f"      reason: {reason}")
        routes = entry.get("routes") or []
        for route in routes:
            lines.append(f"      {route}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the gateway CLI and return an exit code."""
    args = _build_parser().parse_args(argv)
    gateway = V6Gateway(role=str(args.role), data_dir=args.data_dir)
    if args.route:
        slug, route = args.route
        try:
            body = _parse_body(str(args.body))
            query = _parse_query(list(args.query))
        except (ValueError, json.JSONDecodeError) as error:
            sys.stderr.write(f"error: {error}\n")
            return 2
        request = GatewayRequest(
            method=str(args.method),
            path=f"/api/v6/{slug}/{route}",
            query=query,
            body=body,
        )
        reply: GatewayReply = gateway.dispatch(request)
        sys.stdout.write(json.dumps(dict(reply.envelope()), indent=2, sort_keys=True) + "\n")
        return 0 if reply.ok else 1
    sys.stdout.write(_render_listing(gateway, feature=args.feature, as_json=bool(args.json)) + "\n")
    return 0


if __name__ == "__main__":  # pragma: no cover - module entry point
    raise SystemExit(main())
