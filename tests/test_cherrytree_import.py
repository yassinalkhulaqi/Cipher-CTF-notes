from __future__ import annotations

import base64
import json
import sqlite3
from pathlib import Path

import pytest

from redscribe.app import main
from redscribe.content.cherrytree import (
    CherryTreeEncryptedError,
    CherryTreeImportError,
    detect_kind,
    import_cherrytree,
    parse_cherrytree,
)
from redscribe.storage.db import Vault
from redscribe.ui.web.api import Api, ApiError


def _write_ctb(path: Path) -> Path:
    connection = sqlite3.connect(path)
    try:
        connection.executescript(
            """
            CREATE TABLE node (
                node_id INTEGER PRIMARY KEY, name TEXT, txt TEXT,
                syntax TEXT, tags TEXT, is_richtxt INTEGER, level INTEGER
            );
            CREATE TABLE children (
                node_id INTEGER PRIMARY KEY, father_id INTEGER, sequence INTEGER
            );
            """
        )
        connection.execute(
            "INSERT INTO node VALUES (1, 'CTF Notes', ?, 'rich-text', 'ctf', 1, 0)",
            ("<rich_text>Parent intro</rich_text>",),
        )
        connection.execute(
            "INSERT INTO node VALUES (2, 'Web challenge', ?, 'rich-text', 'web', 1, 1)",
            (
                '<rich_text weight="heavy">Bold</rich_text>'
                "<rich_text> normal </rich_text>"
                '<rich_text link="https://example.test">link</rich_text>',
            ),
        )
        connection.execute(
            "INSERT INTO node VALUES (3, 'Plain code', 'nmap -sV', 'bash', 'recon', 0, 1)"
        )
        connection.execute("INSERT INTO children VALUES (1, 0, 0)")
        connection.execute("INSERT INTO children VALUES (2, 1, 0)")
        connection.execute("INSERT INTO children VALUES (3, 1, 1)")
        connection.commit()
    finally:
        connection.close()
    return path


def _write_ctd(path: Path) -> Path:
    path.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<cherrytree>
  <node unique_id="10" name="CTD Root" tags="ctf,web">
    <rich_text>Hello </rich_text><rich_text weight="bold">world</rich_text>
    <node unique_id="11" name="Child note">
      <rich_text>Child body</rich_text>
    </node>
  </node>
</cherrytree>
""",
        encoding="utf-8",
    )
    return path


def test_detect_kind_and_encrypted_files(tmp_path: Path) -> None:
    ctb = _write_ctb(tmp_path / "a.ctb")
    assert detect_kind(ctb.name, ctb.read_bytes()[:16]) == "ctb"
    ctd = _write_ctd(tmp_path / "a.ctd")
    assert detect_kind(ctd.name, ctd.read_bytes()[:64]) == "ctd"

    locked_ctb = tmp_path / "locked.ctb"
    locked_ctb.write_bytes(b"not a sqlite database")
    with pytest.raises(CherryTreeEncryptedError):
        parse_cherrytree(locked_ctb)

    locked_ctd = tmp_path / "locked.ctd"
    locked_ctd.write_bytes(b"\x00\x01\x02 binary")
    with pytest.raises(CherryTreeEncryptedError):
        parse_cherrytree(locked_ctd)

    unknown = tmp_path / "notes.txt"
    unknown.write_text("hi", encoding="utf-8")
    with pytest.raises(CherryTreeImportError):
        detect_kind(unknown.name, unknown.read_bytes())


def test_parse_ctb_hierarchy_and_markdown(tmp_path: Path) -> None:
    _kind, roots = parse_cherrytree(_write_ctb(tmp_path / "sample.ctb"))
    assert len(roots) == 1
    root = roots[0]
    assert root.name == "CTF Notes"
    assert root.content == "Parent intro"
    assert [child.name for child in root.children] == ["Web challenge", "Plain code"]
    web = root.children[0]
    assert "**Bold**" in web.content
    assert "[link](https://example.test)" in web.content
    assert web.tags == "web"
    code = root.children[1]
    # A non-rich node with a code syntax is wrapped in a fenced block.
    assert "```bash" in code.content
    assert "nmap -sV" in code.content


def test_import_ctb_creates_folder_note_tree(tmp_path: Path) -> None:
    vault_path = tmp_path / "v.db"
    with Vault(vault_path) as vault:
        result = import_cherrytree(vault, _write_ctb(tmp_path / "sample.ctb"))
        assert result.kind == "ctb"
        assert result.folders == 1
        assert result.notes == 3
        titles = [(n.kind, n.title) for n in vault.live_nodes()]
        assert ("folder", "CTF Notes") in titles
        assert ("note", "CTF Notes") in titles
        assert ("note", "Web challenge") in titles
        assert ("note", "Plain code") in titles
        folder = next(n for n in vault.live_nodes() if n.kind == "folder")
        children = vault.children(folder.id)
        assert {c.title for c in children} == {"CTF Notes", "Web challenge", "Plain code"}
        web = next(c for c in children if c.title == "Web challenge")
        assert "**Bold**" in web.content


def test_parse_and_import_ctd(tmp_path: Path) -> None:
    ctd = _write_ctd(tmp_path / "sample.ctd")
    _kind, roots = parse_cherrytree(ctd)
    assert roots[0].name == "CTD Root"
    assert "**world**" in roots[0].content
    assert roots[0].children[0].name == "Child note"

    with Vault(tmp_path / "v.db") as vault:
        result = import_cherrytree(vault, ctd)
        assert result.kind == "ctd"
        assert result.folders == 1
        assert result.notes == 2
        assert any(n.title == "Child note" for n in vault.live_nodes())


def test_import_into_note_parent_is_rejected(tmp_path: Path) -> None:
    ctb = _write_ctb(tmp_path / "sample.ctb")
    with Vault(tmp_path / "v.db") as vault:
        note = vault.create_node("Not a folder")
        with pytest.raises(CherryTreeImportError, match="folder"):
            import_cherrytree(vault, ctb, parent_id=note.id)


def test_cli_import_cherrytree_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ctb = _write_ctb(tmp_path / "cli.ctb")
    vault_path = tmp_path / "cli-vault.db"
    code = main(["import", str(ctb), "--vault", str(vault_path), "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["kind"] == "ctb"
    assert payload["notes"] == 3
    with Vault(vault_path) as vault:
        assert any(n.title == "Web challenge" for n in vault.live_nodes())


def test_cli_import_markdown_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    md = tmp_path / "note.md"
    md.write_text("# A Markdown Note\n\nbody", encoding="utf-8")
    vault_path = tmp_path / "md-vault.db"
    code = main(["import", str(md), "--vault", str(vault_path)])
    assert code == 0
    assert "Imported 1 file" in capsys.readouterr().out
    with Vault(vault_path) as vault:
        assert any(n.title == "A Markdown Note" for n in vault.live_nodes())


def test_api_import_document_from_base64(tmp_path: Path) -> None:
    ctb_bytes = _write_ctb(tmp_path / "upload.ctb").read_bytes()
    encoded = base64.b64encode(ctb_bytes).decode("ascii")
    with Vault(tmp_path / "api-vault.db") as vault:
        api = Api(vault)
        result = api.handle(
            "import_document",
            {"filename": "upload.ctb", "content_base64": encoded},
        )
        assert result["kind"] == "ctb"
        assert result["notes"] == 3
        assert any(n.title == "Web challenge" for n in vault.live_nodes())


def test_api_import_document_rejects_bad_input(tmp_path: Path) -> None:
    with Vault(tmp_path / "api-vault.db") as vault:
        api = Api(vault)
        with pytest.raises(ApiError) as exc_info:
            api.handle(
                "import_document",
                {"filename": "evil.exe", "content_base64": base64.b64encode(b"x").decode()},
            )
        assert exc_info.value.status == 400
        with pytest.raises(ApiError):
            api.handle(
                "import_document",
                {"filename": "x.ctb", "content_base64": "not base64!!!"},
            )
