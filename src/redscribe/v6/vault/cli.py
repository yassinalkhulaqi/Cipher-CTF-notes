from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from .api import VaultApi
from .store import VaultStore


@dataclass(frozen=True, slots=True)
class CliResult:
    exit_code: int
    stdout: str
    stderr: str
    data: Any = None


def parse_argv(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="redscribe-vault", add_help=False)
    parser.add_argument("--root", default=".vault")
    parser.add_argument("--help", action="store_true", dest="show_help")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("list", add_help=False)
    get_p = sub.add_parser("get", add_help=False)
    get_p.add_argument("doc_id")
    get_p.add_argument("--revision", type=int, default=None)

    put_p = sub.add_parser("put", add_help=False)
    put_p.add_argument("--kind", required=True)
    put_p.add_argument("--value", required=True)
    put_p.add_argument("--title", required=True)
    put_p.add_argument("--body", required=True)
    put_p.add_argument("--tick", type=int, required=True)
    put_p.add_argument("--tag", action="append", default=[])

    del_p = sub.add_parser("delete", add_help=False)
    del_p.add_argument("doc_id")
    del_p.add_argument("--tick", type=int, required=True)

    sub.add_parser("verify", add_help=False)
    sub.add_parser("stats", add_help=False)

    snap_p = sub.add_parser("snapshot", add_help=False)
    snap_sub = snap_p.add_subparsers(dest="snapshot_command")
    snap_create = snap_sub.add_parser("create", add_help=False)
    snap_create.add_argument("snapshot_id")
    snap_create.add_argument("--tick", type=int, required=True)
    snap_create.add_argument("--label", default="")
    snap_sub.add_parser("list", add_help=False)

    args = parser.parse_args(argv)
    return args


def render_help() -> str:
    return (
        "redscribe-vault commands:\n"
        "  list\n"
        "  get <doc_id> [--revision N]\n"
        "  put --kind KIND --value VALUE --title TITLE --body BODY --tick N [--tag TAG]\n"
        "  delete <doc_id> --tick N\n"
        "  verify\n"
        "  stats\n"
        "  snapshot create <id> --tick N [--label LABEL]\n"
        "  snapshot list\n"
    )


def format_table(rows: list[dict[str, Any]], columns: list[str]) -> str:
    if not rows:
        return "(empty)"
    widths = {col: len(col) for col in columns}
    for row in rows:
        for col in columns:
            widths[col] = max(widths[col], len(str(row.get(col, ""))))
    header = " | ".join(col.ljust(widths[col]) for col in columns)
    sep = "-+-".join("-" * widths[col] for col in columns)
    lines = [header, sep]
    for row in rows:
        lines.append(" | ".join(str(row.get(col, "")).ljust(widths[col]) for col in columns))
    return "\n".join(lines)


class CliRunner:
    def __init__(self, root: str = ".vault") -> None:
        self.root = root

    def run(self, argv: Sequence[str] | None = None) -> CliResult:
        args = parse_argv(argv)
        if args.show_help or not args.command:
            return CliResult(0, render_help(), "")
        store = VaultStore(self.root)
        api = VaultApi(store)
        try:
            if args.command == "list":
                return self._list(api)
            if args.command == "get":
                return self._get(api, args.doc_id, args.revision)
            if args.command == "put":
                return self._put(api, args)
            if args.command == "delete":
                return self._delete(api, args.doc_id, args.tick)
            if args.command == "verify":
                return self._verify(api)
            if args.command == "stats":
                return self._stats(api)
            if args.command == "snapshot":
                return self._snapshot(api, args)
            return CliResult(2, "", f"unknown command: {args.command}\n")
        except Exception as exc:
            return CliResult(1, "", f"error: {exc}\n")

    def _list(self, api: VaultApi) -> CliResult:
        reply = api.list_documents()
        if not reply.ok:
            return CliResult(reply.status, "", json.dumps(reply.body) + "\n", reply.body)
        docs = reply.body.get("data", [])
        rows = []
        for doc in docs:
            rows.append(
                {
                    "id": doc.get("id", {}).get("text", ""),
                    "revision": doc.get("revision", ""),
                    "size": doc.get("size", ""),
                    "title": doc.get("title", ""),
                }
            )
        return CliResult(
            0, format_table(rows, ["id", "revision", "size", "title"]) + "\n", "", reply.body
        )

    def _get(self, api: VaultApi, doc_id: str, revision: int | None) -> CliResult:
        reply = api.get_document(doc_id, revision=revision)
        if not reply.ok:
            return CliResult(reply.status, "", json.dumps(reply.body) + "\n", reply.body)
        return CliResult(0, json.dumps(reply.body["data"], sort_keys=True) + "\n", "", reply.body)

    def _put(self, api: VaultApi, args: argparse.Namespace) -> CliResult:
        payload = {
            "kind": args.kind,
            "value": args.value,
            "title": args.title,
            "body": args.body,
            "created_tick": args.tick,
            "updated_tick": args.tick,
            "tags": list(args.tag),
        }
        reply = api.put_document(payload)
        if not reply.ok:
            return CliResult(reply.status, "", json.dumps(reply.body) + "\n", reply.body)
        return CliResult(0, json.dumps(reply.body["data"], sort_keys=True) + "\n", "", reply.body)

    def _delete(self, api: VaultApi, doc_id: str, tick: int) -> CliResult:
        reply = api.delete_document(doc_id, tick=tick)
        if not reply.ok:
            return CliResult(reply.status, "", json.dumps(reply.body) + "\n", reply.body)
        return CliResult(0, json.dumps(reply.body["data"], sort_keys=True) + "\n", "", reply.body)

    def _verify(self, api: VaultApi) -> CliResult:
        reply = api.verify()
        if not reply.ok:
            return CliResult(reply.status, "", json.dumps(reply.body) + "\n", reply.body)
        return CliResult(0, json.dumps(reply.body["data"], sort_keys=True) + "\n", "", reply.body)

    def _stats(self, api: VaultApi) -> CliResult:
        reply = api.stats()
        if not reply.ok:
            return CliResult(reply.status, "", json.dumps(reply.body) + "\n", reply.body)
        return CliResult(0, json.dumps(reply.body["data"], sort_keys=True) + "\n", "", reply.body)

    def _snapshot(self, api: VaultApi, args: argparse.Namespace) -> CliResult:
        cmd = getattr(args, "snapshot_command", None)
        if cmd == "create":
            reply = api.create_snapshot(
                {"id": args.snapshot_id, "created_tick": args.tick, "label": args.label}
            )
            if not reply.ok:
                return CliResult(reply.status, "", json.dumps(reply.body) + "\n", reply.body)
            return CliResult(
                0, json.dumps(reply.body["data"], sort_keys=True) + "\n", "", reply.body
            )
        if cmd == "list":
            reply = api.list_snapshots()
            if not reply.ok:
                return CliResult(reply.status, "", json.dumps(reply.body) + "\n", reply.body)
            rows = [
                {"id": snap["id"], "kind": snap["kind"], "entries": len(snap.get("entries", []))}
                for snap in reply.body.get("data", [])
            ]
            return CliResult(
                0, format_table(rows, ["id", "kind", "entries"]) + "\n", "", reply.body
            )
        return CliResult(2, "", "snapshot requires create|list\n")
