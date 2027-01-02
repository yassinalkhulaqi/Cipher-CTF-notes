"""Import CherryTree documents into a RedScribe vault.

Supports the two unencrypted CherryTree formats:

* ``.ctb`` — a SQLite database (``node`` / ``children`` tables).
* ``.ctd`` — a plain XML document (``<cherrytree><node>…``).

CherryTree nodes form an arbitrary tree where every node can carry text *and*
children, while RedScribe separates folders from notes and only folders can
contain children. A CherryTree node with children therefore becomes a folder;
when that node also has body text, a same-named note holding the text is
created inside the folder. Leaf nodes become notes.

Rich-text run markup is converted best-effort to Markdown (bold, italic,
strikethrough, links, list items and code boxes). Encrypted/password-protected
CherryTree files are detected and reported with an actionable error.
"""

from __future__ import annotations

import re
import sqlite3
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

from redscribe.content.markdown import safe_url
from redscribe.storage.db import Vault

SQLITE_MAGIC = b"SQLite format 3\x00"
_CHERRY_XML_MARKERS = ("<cherrytree", "<node", "<?xml")


class CherryTreeImportError(ValueError):
    """The CherryTree document could not be read or imported."""


class CherryTreeEncryptedError(CherryTreeImportError):
    """The file looks encrypted or is not an unencrypted CherryTree document."""


@dataclass(slots=True)
class CherryNode:
    """A parsed CherryTree node, independent of the source format."""

    key: str
    name: str
    content: str
    tags: str = ""
    order: int = 0
    children: list[CherryNode] = field(default_factory=list)


@dataclass(slots=True)
class CherryImportResult:
    """Counts for one import operation."""

    kind: str
    roots: int
    folders: int
    notes: int

    def as_dict(self) -> dict[str, int | str]:
        return {
            "kind": self.kind,
            "roots": self.roots,
            "folders": self.folders,
            "notes": self.notes,
        }


def _encrypted_or_invalid(suffix: str) -> CherryTreeEncryptedError:
    return CherryTreeEncryptedError(
        f"This {suffix} file is not an unencrypted CherryTree document. "
        "It may be password-protected or corrupted. Open it in CherryTree and "
        "use File → Save As / Export to an unencrypted .ctb or .ctd, then try again."
    )


def detect_kind(filename: str, data: bytes) -> str:
    """Return ``"ctb"`` or ``"ctd"`` for supported bytes, else raise."""
    suffix = Path(filename).suffix.lower()
    head = data[:16]
    if suffix == ".ctb":
        if head.startswith(SQLITE_MAGIC):
            return "ctb"
        raise _encrypted_or_invalid(".ctb")
    if suffix == ".ctd":
        prefix = data.lstrip(b"\xef\xbb\xbf").lstrip()[:64].lower()
        if prefix.startswith(b"<?xml") or b"<cherrytree" in prefix or prefix.startswith(b"<node"):
            return "ctd"
        # Some valid .ctd files carry leading comments/whitespace; scan a bit more.
        if b"<cherrytree" in data[:4096].lower() or b"<node " in data[:4096].lower():
            return "ctd"
        raise _encrypted_or_invalid(".ctd")
    if suffix in {".ctz", ".ctx"}:
        raise CherryTreeEncryptedError(
            "Encrypted CherryTree archives (.ctz/.ctx) are not supported. "
            "Export an unencrypted .ctb or .ctd from CherryTree first."
        )
    raise CherryTreeImportError(
        f"Unsupported CherryTree file type '{suffix or 'none'}'; expected .ctb or .ctd."
    )


# --------------------------------------------------------------------------- #
# Rich-text conversion
# --------------------------------------------------------------------------- #

_BOLD_WEIGHTS = {"bold", "heavy", "ultrabold", "black", "semibold", "700", "800", "900"}
_ITALIC_STYLES = {"italic", "oblique"}
_TAG_BOLD = {"b", "strong"}
_TAG_ITALIC = {"i", "em"}
_TAG_STRIKE = {"s", "del", "strike", "strikethrough"}
_TAG_CODE = {"code", "tt", "monospace"}
_TAG_LIST_ITEM = {"li", "listitem"}
_TAG_LINE_BREAK = {"br", "br/"}


def _is_bold(element: ET.Element) -> bool:
    tag = element.tag.lower()
    if tag in _TAG_BOLD:
        return True
    weight = (element.get("weight") or element.get("font_weight") or "").lower()
    return weight in _BOLD_WEIGHTS


def _is_italic(element: ET.Element) -> bool:
    tag = element.tag.lower()
    if tag in _TAG_ITALIC:
        return True
    style = (element.get("style") or element.get("font_style") or "").lower()
    return style in _ITALIC_STYLES


def _is_strike(element: ET.Element) -> bool:
    tag = element.tag.lower()
    if tag in _TAG_STRIKE:
        return True
    return (element.get("strikethrough") or "").lower() in {"true", "1", "single"}


def _wrap_preserving_space(text: str, marker: str) -> str:
    if not text or not text.strip():
        return text
    leading = len(text) - len(text.lstrip())
    trailing = len(text) - len(text.rstrip())
    core = text.strip()
    return f"{text[:leading]}{marker}{core}{marker}{text[len(text) - trailing :]}"


def _apply_inline_style(element: ET.Element, text: str) -> str:
    link = element.get("link") or element.get("href") or element.get("url")
    if link:
        safe = safe_url(link)
        if safe and text.strip():
            lead = text[: len(text) - len(text.lstrip())]
            trail = text[len(text.rstrip()) :]
            text = f"{lead}[{text.strip()}]({safe}){trail}"
    if _is_strike(element):
        text = _wrap_preserving_space(text, "~~")
    if _is_italic(element):
        text = _wrap_preserving_space(text, "*")
    if _is_bold(element):
        text = _wrap_preserving_space(text, "**")
    return text


def _render_element(element: ET.Element) -> str:
    tag = element.tag.lower()
    if tag in _TAG_LINE_BREAK:
        return "\n"
    if tag in _TAG_LIST_ITEM:
        body = _render_children(element).strip()
        return f"\n- {body}"
    if tag in _TAG_CODE:
        return f"`{''.join(element.itertext()).strip()}`"
    inner = _render_children(element)
    return _apply_inline_style(element, inner)


def _render_children(element: ET.Element) -> str:
    parts: list[str] = [element.text or ""]
    for child in element:
        parts.append(_render_element(child))
        if child.tail:
            parts.append(child.tail)
    return "".join(parts)


def _rich_fragment_to_markdown(fragment: str) -> str:
    """Convert a CherryTree rich-text XML fragment (or plain text) to Markdown."""
    if not fragment:
        return ""
    if "<" not in fragment:
        return fragment
    try:
        root = ET.fromstring(f"<root>{fragment}</root>")
    except ET.ParseError:
        # Tolerant fallback: drop tags but keep the readable text.
        without_tags = re.sub(r"<[^>]+>", "", fragment)
        return without_tags.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    markdown = _render_children(root)
    # Collapse excessive blank lines introduced by block elements.
    markdown = re.sub(r"\n{3,}", "\n\n", markdown)
    return markdown.strip()


def _codebox_to_markdown(language: str, text: str) -> str:
    lang = (language or "").strip().lower()
    lang = re.sub(r"[^a-z0-9_+-]", "", lang)[:24]
    body = (text or "").strip("\n")
    return f"\n\n```{lang}\n{body}\n```\n"


# --------------------------------------------------------------------------- #
# .ctb (SQLite)
# --------------------------------------------------------------------------- #


def _table_columns(connection: sqlite3.Connection, table: str) -> set[str]:
    try:
        rows = connection.execute(f'PRAGMA table_info("{table}")').fetchall()
    except sqlite3.DatabaseError:
        return set()
    return {str(row[1]) for row in rows}


def _first_column(columns: set[str], *candidates: str) -> str | None:
    for candidate in candidates:
        if candidate in columns:
            return candidate
    return None


def _connect_readonly(path: Path) -> sqlite3.Connection:
    uri = f"file:{quote(str(path.resolve()))}?mode=ro"
    try:
        return sqlite3.connect(uri, uri=True)
    except sqlite3.DatabaseError:
        immutable = f"file:{quote(str(path.resolve()))}?immutable=1"
        return sqlite3.connect(immutable, uri=True)


def _parse_ctb(path: Path) -> list[CherryNode]:
    connection = _connect_readonly(path)
    try:
        tables = {
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if "node" not in tables:
            raise CherryTreeImportError("CherryTree database is missing the 'node' table.")
        node_columns = _table_columns(connection, "node")
        id_col = _first_column(node_columns, "node_id", "id")
        name_col = _first_column(node_columns, "name", "title")
        text_col = _first_column(node_columns, "txt", "content", "text")
        tags_col = _first_column(node_columns, "tags", "tag")
        rich_col = _first_column(node_columns, "is_richtxt", "is_rich_text", "richtxt")
        syntax_col = _first_column(node_columns, "syntax", "prog_lang", "language")
        if not id_col or not name_col or not text_col:
            raise CherryTreeImportError("CherryTree 'node' table is missing required columns.")

        select_cols = [id_col, name_col, text_col]
        if tags_col:
            select_cols.append(tags_col)
        if rich_col:
            select_cols.append(rich_col)
        if syntax_col:
            select_cols.append(syntax_col)
        rows = connection.execute(f"SELECT {', '.join(select_cols)} FROM node").fetchall()

        nodes: dict[str, CherryNode] = {}
        for row in rows:
            node_id = str(row[0])
            name = str(row[1] or "Untitled")
            raw_text = str(row[2] or "")
            offset = 3
            tags = ""
            if tags_col:
                tags = str(row[offset] or "")
                offset += 1
            is_rich = True
            if rich_col:
                is_rich = bool(row[offset])
                offset += 1
            syntax = ""
            if syntax_col:
                syntax = str(row[offset] or "")
            content = raw_text if not is_rich else _rich_fragment_to_markdown(raw_text)
            plain_syntax = {"plain text", "plain-text", "plain", "text", "none", "markdown"}
            if not is_rich and syntax and syntax.lower() not in plain_syntax:
                content = _codebox_to_markdown(syntax, raw_text)
            nodes[node_id] = CherryNode(key=node_id, name=name, content=content, tags=tags)

        # Code boxes are stored in their own table in modern CherryTree.
        if "codebox" in tables:
            code_columns = _table_columns(connection, "codebox")
            cb_node = _first_column(code_columns, "node_id", "id_node", "nodeid")
            cb_text = _first_column(code_columns, "txt", "content", "text")
            cb_lang = _first_column(code_columns, "syntax", "highlighting", "lang")
            if cb_node and cb_text:
                lang_select = f", {cb_lang}" if cb_lang else ", ''"
                for cb_row in connection.execute(
                    f"SELECT {cb_node}, {cb_text}{lang_select} FROM codebox"
                ).fetchall():
                    parent = nodes.get(str(cb_row[0]))
                    if parent is not None:
                        parent.content += _codebox_to_markdown(
                            str(cb_row[2] or "") if cb_lang else "", str(cb_row[1] or "")
                        )

        child_parent: dict[str, tuple[str, int]] = {}
        if "children" in tables:
            child_columns = _table_columns(connection, "children")
            child_col = _first_column(child_columns, "node_id", "id", "child_id")
            father_col = _first_column(
                child_columns, "father_id", "parent_id", "parent_node_id", "father"
            )
            order_col = _first_column(child_columns, "sequence", "sort_order", "position", "level")
            if child_col and father_col:
                order_select = f", {order_col}" if order_col else ", 0"
                for child_row in connection.execute(
                    f"SELECT {child_col}, {father_col}{order_select} FROM children"
                ).fetchall():
                    child_parent[str(child_row[0])] = (
                        str(child_row[1]),
                        int(child_row[2] or 0) if order_col else 0,
                    )
        elif "father_id" in node_columns or "parent_id" in node_columns:
            father_col = _first_column(node_columns, "father_id", "parent_id")
            order_col = _first_column(node_columns, "sequence", "sort_order", "level")
            order_select = f", {order_col}" if order_col else ", 0"
            for row in connection.execute(
                f"SELECT {id_col}, {father_col}{order_select} FROM node"
            ).fetchall():
                child_parent[str(row[0])] = (
                    str(row[1]),
                    int(row[2] or 0) if order_col else 0,
                )

        roots: list[CherryNode] = []
        for node_id, node in nodes.items():
            parent_info = child_parent.get(node_id)
            if parent_info is not None:
                node.order = parent_info[1]
            father_id = parent_info[0] if parent_info is not None else None
            if father_id is None or father_id in {"0", "", node_id} or father_id not in nodes:
                roots.append(node)
            else:
                nodes[father_id].children.append(node)

        def _sort_tree(items: list[CherryNode]) -> None:
            # CherryTree stores an explicit sequence; fall back to the name.
            items.sort(key=lambda item: (item.order, item.name.casefold()))
            for item in items:
                _sort_tree(item.children)

        _sort_tree(roots)
        return roots
    finally:
        connection.close()


# --------------------------------------------------------------------------- #
# .ctd (XML)
# --------------------------------------------------------------------------- #


def _xml_node_content(element: ET.Element) -> str:
    parts: list[str] = []
    if element.text and element.text.strip():
        parts.append(element.text)
    for child in element:
        if child.tag.lower() == "node":
            continue
        if child.tag.lower() == "codebox":
            language = child.get("syntax") or child.get("highlighting") or ""
            text = "".join(child.itertext())
            parts.append(_codebox_to_markdown(language, text))
        else:
            parts.append(_render_element(child))
            if child.tail and child.tail.strip():
                parts.append(child.tail)
    return re.sub(r"\n{3,}", "\n\n", "".join(parts)).strip()


def _parse_ctd(data: bytes) -> list[CherryNode]:
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise CherryTreeImportError(f"Invalid CherryTree XML (.ctd): {exc}") from exc

    # The document root is <cherrytree>; its direct <node> children are roots.
    top_elements = [child for child in root if child.tag.lower() == "node"]
    if not top_elements and root.tag.lower() == "node":
        top_elements = [root]

    def build(element: ET.Element) -> CherryNode:
        key = element.get("unique_id") or element.get("id") or element.get("node_id") or ""
        name = element.get("name") or element.get("title") or "Untitled"
        tags = element.get("tags") or ""
        node = CherryNode(key=key, name=name, content=_xml_node_content(element), tags=tags)
        for child in element:
            if child.tag.lower() == "node":
                node.children.append(build(child))
        return node

    return [build(element) for element in top_elements]


# --------------------------------------------------------------------------- #
# Vault import
# --------------------------------------------------------------------------- #


def parse_cherrytree(source: str | Path) -> tuple[str, list[CherryNode]]:
    """Read and parse a .ctb/.ctd file, returning its kind and root nodes."""
    path = Path(source)
    if not path.is_file():
        raise CherryTreeImportError(f"CherryTree file not found: {path}")
    data = path.read_bytes()
    kind = detect_kind(path.name, data)
    if kind == "ctb":
        return kind, _parse_ctb(path)
    return kind, _parse_ctd(data)


def _import_tree(
    vault: Vault, nodes: list[CherryNode], parent_folder_id: int | None, counters: dict[str, int]
) -> None:
    for node in nodes:
        if node.children:
            folder = vault.create_node(node.name, parent_folder_id, kind="folder", tags=node.tags)
            counters["folders"] += 1
            if node.content.strip():
                vault.create_node(node.name, folder.id, content=node.content, tags=node.tags)
                counters["notes"] += 1
            _import_tree(vault, node.children, folder.id, counters)
        else:
            vault.create_node(node.name, parent_folder_id, content=node.content, tags=node.tags)
            counters["notes"] += 1


def import_cherrytree(
    vault: Vault, source: str | Path, *, parent_id: int | None = None
) -> CherryImportResult:
    """Import a CherryTree .ctb/.ctd file into the vault.

    ``parent_id`` must reference a folder (or be ``None`` for the vault root).
    """
    if parent_id is not None:
        parent = vault.get_node(parent_id)
        if parent is None:
            raise CherryTreeImportError(f"Parent node {parent_id} does not exist.")
        if not parent.is_folder:
            raise CherryTreeImportError("CherryTree nodes can only be imported into a folder.")

    kind, roots = parse_cherrytree(source)
    counters = {"folders": 0, "notes": 0}
    _import_tree(vault, roots, parent_id, counters)
    return CherryImportResult(
        kind=kind,
        roots=len(roots),
        folders=counters["folders"],
        notes=counters["notes"],
    )
